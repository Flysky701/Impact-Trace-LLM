"""Build architecture views and map analysis paths to the same node IDs."""
import re
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

from . import code_graph, repo_analyzer


SUBMODULE_CATALOG = {
    "labyrinth": "迷宫自动化",
    "clanbattle": "公会战业务",
    "automation": "自动任务",
    "gamedata": "游戏数据",
    "protocol": "协议通信",
    "desktop": "桌面适配",
    "recognition": "画面识别",
    "vision": "视觉识别",
    "ocr": "文字识别",
    "control": "控制调度",
    "controller": "控制调度",
    "dispatch": "控制调度",
    "scheduler": "任务调度",
    "policy": "决策策略",
    "processor": "流程处理器",
    "classifier": "状态分类器",
    "mapper": "坐标映射",
    "scorer": "评分筛选",
    "overlay": "状态浮层",
    "local": "本地存储",
    "db": "本地存储",
    "database": "本地存储",
    "data": "本地存储",
    "storage": "本地存储",
    "network": "网络通信",
    "api": "网络通信",
    "http": "网络通信",
    "ui": "界面交互",
    "view": "界面交互",
    "screen": "界面交互",
    "strategy": "策略评估",
    "device": "设备控制",
    "adb": "设备控制",
    "capture": "画面采集",
    "auth": "账号认证",
    "account": "账号管理",
    "session": "会话管理",
    "config": "运行配置",
    "settings": "运行配置",
    "cache": "缓存管理",
    "model": "数据模型",
    "entity": "数据模型",
    "repository": "数据读取与保存",
    "logic": "业务规则",
    "rules": "业务规则",
    "service": "业务处理",
    "workflow": "业务流程",
    "sync": "数据同步",
    "entry": "业务入口",
    "main": "程序入口",
    "graph": "组件装配",
    "util": "通用工具",
    "utils": "通用工具",
    "types": "数据类型",
    "user": "用户管理",
    "record": "业务记录",
}
OTHER_MODULE = "@other"
OTHER_TITLE = "其他辅助组件"


def _words(value):
    value = re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", value)
    return re.findall(r"[a-z]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", value).lower())


def _role(value):
    for word in _words(value):
        label = SUBMODULE_CATALOG.get(word) or SUBMODULE_CATALOG.get(word.removesuffix("s"))
        if label:
            return label
    return ""


def _module_id(file):
    if file["origin"] != "python":
        return file["module"]
    dirs = file["path"].split("/")[:-1]
    if not dirs:
        return "root"
    return dirs[1] if len(dirs) > 1 and dirs[0] in ("src", "app", "lib") else dirs[0]


def _by_size(groups):
    return sorted(groups, key=lambda key: (-sum(f["lines"] for f in groups[key]), key))


def _merge_small_groups(groups, limit, keep, remainder):
    ranked = _by_size(groups)
    if len(ranked) <= limit:
        return {key: groups[key] for key in ranked}
    return {key: groups[key] for key in ranked[:keep]} | {
        remainder: [file for key in ranked[keep:] for file in groups[key]],
    }


def _subdomains(files):
    directories = {}
    for file in files:
        path = file["path"]
        if file["origin"] != "python":
            path = re.split(r"(?:^|/)src/(?:main|test)/(?:kotlin|java)/", path, maxsplit=1)[-1]
        directories[file["path"]] = tuple(path.split("/")[:-1])
    depth = 0
    # Strip the common source/package prefix until files or real sibling directories appear.
    while all(len(parts) > depth for parts in directories.values()):
        children = {parts[depth] for parts in directories.values()}
        if len(children) != 1:
            break
        depth += 1

    groups = defaultdict(list)
    for file in files:
        dirs = directories[file["path"]]
        if len(dirs) > depth:
            key = "/".join(dirs[:depth + 1])
        else:
            key = "@root"
        groups[key].append(file)
    if len(groups) > 1:
        dominant = max(groups, key=lambda key: len(groups[key]))
        if dominant != "@root" and len(groups[dominant]) >= 20 and len(groups[dominant]) > len(files) * 0.6:
            expanded = _subdomains(groups.pop(dominant))
            for sub_key, sub_files in expanded.items():
                merged_key = f"{dominant}/{sub_key}" if sub_key.startswith("@") else sub_key
                groups[merged_key].extend(sub_files)
        return _merge_small_groups(groups, 9, 8, "@other")

    # A flat module can still contain distinct responsibilities.
    by_role = defaultdict(list)
    for file in files:
        role = _role(PurePosixPath(file["path"]).stem)
        by_role[f"@role/{role}" if role else "@core"].append(file)
    if len(by_role) == 1 and depth:
        directory = "/".join(next(iter(directories.values()))[:depth])
        return {directory: files}
    return _merge_small_groups(by_role, 4, 3, "@other")


def _partition(snapshot):
    grouped = defaultdict(list)
    prod_files = {f["path"]: f for f in snapshot["files"] if not f["test"]}
    for file in sorted(prod_files.values(), key=lambda f: f["path"]):
        grouped[_module_id(file)].append(file)
    modules = _merge_small_groups(grouped, 8, 7, OTHER_MODULE)
    subdomains = {
        module: {f"{module}:{key}": group for key, group in _subdomains(files).items()}
        for module, files in modules.items()
    }
    locations = {file["path"]: (module, sub_id) for module, groups in subdomains.items()
                 for sub_id, group in groups.items() for file in group}
    return modules, subdomains, locations


def _anchor(path, line, end, label):
    return {"path": path, "line": line, "end": max(end, line), "label": label}


def _file_anchor(file):
    return _anchor(file["path"], 1, min(file["lines"], 40), PurePosixPath(file["path"]).name)


def _title_from_files(files, fallback):
    roles = Counter(filter(None, (_role(PurePosixPath(f["path"]).stem) for f in files)))
    if roles:
        return roles.most_common(1)[0][0]
    topics = Counter(
        topic for f in files for s in f["symbols"]
        if (topic := repo_analyzer._split_words(s["name"])) != "核心步骤"
    )
    return topics.most_common(1)[0][0] if topics else fallback


def _module_title(module, profile, files):
    if module == OTHER_MODULE:
        return OTHER_TITLE, "集中呈现其余顶层模块的源码和依赖关系"
    key = re.split(r"[:/.]", module)[-1].lower()
    if key in repo_analyzer.ROLE_CATALOG:
        return repo_analyzer.ROLE_CATALOG[key]
    hint = (profile.get("moduleLabels") or {}).get(module, "").split("·")[0].strip()
    title = hint if re.search(r"[\u4e00-\u9fff]", hint) else _role(key)
    title = title or _title_from_files(files, "业务功能")
    return title, f"承载{title}相关逻辑，覆盖 {len(files)} 个源码文件"


def _subdomain_title(sub_id, files):
    key = sub_id.rsplit(":", 1)[-1]
    if key == "@other":
        return OTHER_TITLE
    if key.startswith("@role/"):
        return key.removeprefix("@role/")
    return _role(key.rsplit("/", 1)[-1]) or _title_from_files(files, "核心功能")


def _component_title(file, sub_title):
    stem = PurePosixPath(file["path"]).stem
    if stem == "__init__":
        return "包初始化"
    if any(e.get("isTable") for e in file["entities"]) or (
        file["entities"] and not any(s["kind"] == "function" for s in file["symbols"])
    ):
        return "数据结构定义"
    matched = [
        label for word in reversed(_words(stem))
        if (label := SUBMODULE_CATALOG.get(word) or SUBMODULE_CATALOG.get(word.removesuffix("s")))
    ]
    specific = next((m for m in matched if m != sub_title), matched[0] if matched else "")
    return specific or _title_from_files([file], f"{sub_title}实现")


def _group_node(node_id, title, description, files):
    anchors = [_file_anchor(f) for f in sorted(files, key=lambda f: (-f["lines"], f["path"]))[:3]]
    return {
        "id": node_id, "title": title, "description": description,
        "fileCount": len(files), "lineCount": sum(f["lines"] for f in files),
        "anchors": anchors, "issueCount": 0,
    }


def _file_dependencies(snapshot, locations):
    symbols = {s["id"]: s for f in snapshot["files"] if f["path"] in locations for s in f["symbols"]}
    evidence = {}
    for edge in snapshot.get("importEdges", []):
        evidence[edge["source"], edge["target"], edge["line"], "import"] = f"导入 {edge['symbol']}"
    for symbol in symbols.values():
        for call in symbol["calls"]:
            for target in call.get("targets", []):
                if target in symbols:
                    evidence[symbol["path"], symbols[target]["path"], call["line"], "call"] = (
                        f"{symbol['qualified']} 调用 {call['expression']}")
    links = defaultdict(list)
    for (source, target, line, kind), label in sorted(evidence.items()):
        if source != target and source in locations and target in locations:
            links[(source, target)].append((kind, source, line, label))
    return links


def _edge(source, target, evidence):
    counts = Counter(kind for kind, *_ in evidence)
    # Keep at least one source location per kind even on very busy links.
    primary = next(k for k in ("build", "call", "import") if counts[k])
    representatives = {}
    anchors = {}
    for kind, path, line, label in evidence:
        anchor = (path, line, label)
        representatives.setdefault(kind, anchor)
        if len(anchors) < 8:
            anchors[anchor] = None
    selected = dict.fromkeys([representatives[primary], *representatives.values(), *anchors])
    return {"from": source, "to": target, "weight": len(evidence) + 9 * counts["build"],
            "evidence": dict(sorted(counts.items())), "kind": primary,
            "anchors": [{"path": p, "line": line, "label": label} for p, line, label in list(selected)[:8]]}


def _edge_views(links, *, internal=False):
    # Preserve one weighted link per pair, including the legacy mixed L2 shape.
    # The semantic view allows opening each kind separately at every level.
    aggregates, semantic = [], []
    for (source, target), evidence in sorted(links.items()):
        edge = _edge(source, target, evidence)
        if len(edge["evidence"]) == 1:
            aggregates.append(edge)
            semantic.append(edge)
            continue
        aggregates.append({k: edge[k] for k in ("from", "to", "weight", "evidence")} if internal else edge)
        for kind in edge["evidence"]:
            semantic.append(_edge(source, target, [item for item in evidence if item[0] == kind]))
    return {"edges": aggregates, "semanticEdges": semantic}


def _topology_edges(snapshot, modules, locations, file_links):
    system = defaultdict(list)
    internal = defaultdict(lambda: defaultdict(list))
    external = defaultdict(lambda: defaultdict(list))
    components = defaultdict(lambda: defaultdict(list))
    build_aliases = defaultdict(set)
    for module, files in modules.items():
        build_aliases[module].add(module)
        for file in files:
            if file["origin"] != "python":
                build_aliases[file["module"]].add(module)
                for marker in ("/src/main/", "/src/test/"):
                    if marker in file["path"]:
                        project_path = file["path"].split(marker, 1)[0].replace("/", ":")
                        build_aliases[project_path].add(module)
    for edge in snapshot.get("buildEdges", []):
        source_path = edge["path"].rpartition("/")[0].replace("/", ":") or "root"
        source = build_aliases.get(source_path) or build_aliases.get(edge["source"], set())
        target = build_aliases.get(edge["target"], set())
        if len(source) == len(target) == 1 and source != target:
            system[(next(iter(source)), next(iter(target)))].append(
                ("build", edge["path"], edge["line"], f"{edge['kind']} · {edge['target']}"))
    for (source, target), evidence in file_links.items():
        sm, ss = locations[source]
        tm, ts = locations[target]
        if sm != tm:
            system[(sm, tm)].extend(evidence)
            external[sm][(ss, tm)].extend(evidence)
            external[tm][(sm, ts)].extend(evidence)
        elif ss != ts:
            internal[sm][(ss, ts)].extend(evidence)
        else:
            components[ss][(source, target)].extend(evidence)
    return system, internal, external, components


def _flow_steps(symbol, title):
    steps = repo_analyzer._summarize_symbol_steps(symbol, 6)
    if len(steps) >= 3:
        return steps
    anchor = _anchor(symbol["path"], symbol["line"], symbol["end"], symbol["qualified"])
    steps.insert(0, {"what": f"进入{title}处理", "anchors": [anchor]})
    if len(steps) < 3:
        steps.append({"what": "结束本次处理并把控制权交回调用方", "anchors": [anchor]})
    return [step | {"stepNo": index} for index, step in enumerate(steps, 1)]


def _macro_flows(title, files, scores, sources, language):
    funcs = [(f, s) for f in files for s in f["symbols"] if s["kind"] == "function" and not s["parseError"]]
    ranked = sorted(funcs, key=lambda fs: (
        -(fs[1]["branches"] * 6 + len(fs[1]["calls"]) * 3 + min(fs[1]["lines"], 80)),
        -scores[fs[0]["path"]], fs[1]["id"],
    ))
    flows = []
    seen = set()
    for file, symbol in ranked:
        if len(flows) == 2 or (flows and symbol["lines"] < 3 and not symbol["calls"]):
            break
        topic = repo_analyzer._split_words(symbol["name"])
        if topic in seen:
            continue
        seen.add(topic)
        if language == "kotlin" and not symbol.get("flow") and file["path"] in sources:
            parsed = code_graph.parse_kotlin(file["path"], sources[file["path"]], file["module"],
                                             file["origin"], flows=(symbol["qualified"],))
            match = next((s for s in parsed["symbols"] if s["id"] == symbol["id"]), None)
            if match:
                symbol = symbol | {"flow": match.get("flow", [])}
        topic = title if topic == "核心步骤" else topic
        flows.append({
            "id": symbol["id"], "filePath": file["path"],
            "title": f"{topic}流程", "when": f"调用方进入{topic}环节时",
            "outcome": f"完成{topic}处理并将控制权交回调用方",
            "steps": _flow_steps(symbol, topic),
        })
    return flows


def _data_graph(files):
    all_entities = [entity for file in files for entity in file["entities"]]
    table_entities = [entity for entity in all_entities if entity.get("isTable")]
    entities = table_entities if table_entities else all_entities[:12]
    aliases = defaultdict(set)
    nodes = []
    for entity in entities:
        for name in (entity["name"], entity["table"]):
            aliases[name].add(entity["id"])
        fields = sorted(entity["fields"], key=lambda f: not f["primary"])
        rules = {column: fk["onDelete"] for fk in entity["foreignKeys"] if fk.get("onDelete")
                 for column in fk["childColumns"]}
        visible = [f | {"onDelete": rules[f["name"]]} if f["name"] in rules else f for f in fields[:20]]
        title = _role(entity["table"]) or repo_analyzer._split_words(entity["table"])
        if title == "核心步骤":
            title = "业务数据"
        nodes.append({
            "id": entity["id"], "title": f"{title}表", "subtitle": entity["table"],
            "fieldCount": len(fields), "fields": visible,
            "anchors": [_anchor(entity["path"], entity["line"], entity["end"], entity["table"])],
        })
    edges = []
    for entity in entities:
        for idx, fk in enumerate(entity["foreignKeys"]):
            matches = aliases[fk["target"]]
            if len(matches) == 1:
                line = entity["foreignKeyLines"][idx] if "foreignKeyLines" in entity else fk.get("line", entity["line"])
                label = f"{entity['table']}.{', '.join(fk['childColumns'])} → {fk['target']}"
                edge = {"from": entity["id"], "to": next(iter(matches)), "kind": "foreignKey",
                        "childColumns": fk["childColumns"], "parentColumns": fk["parentColumns"],
                        "anchors": [{"path": entity["path"], "line": line, "label": label}]}
                if fk.get("onDelete"):
                    edge["onDelete"] = fk["onDelete"]
                edges.append(edge)
    # Keep the original shape for relations without an explicit delete rule.
    legacy = [e if "onDelete" in e else {k: v for k, v in e.items() if k != "anchors"} for e in edges]
    return {"nodes": nodes, "edges": legacy, "semanticEdges": edges}


def build_topology(repo: Path, repo_name: str, revision: str, open_notes: list[dict] | None = None) -> dict:
    language, profile, snapshot = repo_analyzer.load_snapshot(repo, revision)
    modules, subdomains, locations = _partition(snapshot)
    file_links = _file_dependencies(snapshot, locations)
    system, internal, external, components = _topology_edges(snapshot, modules, locations, file_links)
    inbound = Counter()
    for (_, target), evidence in file_links.items():
        inbound[target] += len(evidence)
    l1_nodes, l2, l3 = [], {}, {}
    for module, files in modules.items():
        title, description = _module_title(module, profile, files)
        l1_nodes.append(_group_node(module, title, description, files) | {
            "submoduleCount": len(subdomains[module]),
            "sourceModules": sorted({f["module"] for f in files}),
        })
        l2_nodes = []
        for sub_id, group in subdomains[module].items():
            title = _subdomain_title(sub_id, group)
            l2_nodes.append(_group_node(sub_id, title, f"负责{title}相关处理", group) | {
                "filePaths": [f["path"] for f in group],
            })
            scores = {f["path"]: 8 * inbound[f["path"]] + 4 * sum(s["branches"] for s in f["symbols"]) + f["lines"]
                      for f in group}
            core = sorted(group, key=lambda f: (-scores[f["path"]], f["path"]))[:12]
            core_paths = {f["path"] for f in core}
            l3[sub_id] = {
                "nodes": [
                    {"id": f["path"], "path": f["path"], "title": _component_title(f, title),
                     "subtitle": PurePosixPath(f["path"]).name, "lineCount": f["lines"],
                     "anchors": [_file_anchor(f)], "issueCount": 0}
                    for f in core
                ],
                **_edge_views({pair: evidence for pair, evidence in components[sub_id].items()
                               if core_paths.issuperset(pair)}),
                "macroFlows": _macro_flows(title, group, scores, snapshot.get("_sources", {}), language),
            }
        outward = _edge_views(external[module])
        l2[module] = {"nodes": l2_nodes, **_edge_views(internal[module], internal=True),
                      "externalLinks": outward["edges"], "semanticExternalLinks": outward["semanticEdges"]}
    topology = {
        "repoName": repo_name, "language": language, "revision": snapshot["revision"],
        "commit": snapshot["commit"], "stats": snapshot["metrics"],
        "l1": {"nodes": l1_nodes, **_edge_views(system)}, "l2": l2, "l3": l3,
        "dataGraph": _data_graph(f for files in modules.values() for f in files),
    }
    return overlay_note_counts(topology, open_notes) if open_notes else topology


def overlay_note_counts(topology: dict, notes: list[dict]) -> dict:
    if not notes:
        return topology
    modules = {node["id"]: node["id"] for node in topology["l1"]["nodes"]}
    aliases = defaultdict(set)
    for node in topology["l1"]["nodes"]:
        for alias in node["sourceModules"]:
            aliases[alias].add(node["id"])
    for alias, ids in aliases.items():
        if len(ids) == 1:
            modules.setdefault(alias, next(iter(ids)))
    parents = {node["id"]: module for module, graph in topology["l2"].items() for node in graph["nodes"]}
    paths = {path: node["id"] for graph in topology["l2"].values() for node in graph["nodes"]
             for path in node["filePaths"]}
    flow_paths = {flow["id"]: flow["filePath"] for graph in topology["l3"].values() for flow in graph["macroFlows"]}
    counts = Counter()

    def count(sub_id, path=None):
        counts[parents[sub_id]] += 1
        counts[sub_id] += 1
        if path:
            counts[path] += 1

    for note in notes:
        if note.get("resolved"):
            continue
        key = note["target_key"]
        kind = note["target_type"]
        path = (note.get("file_path") or flow_paths.get(key) or key.split("::", 1)[0]).replace("\\", "/")
        if kind == "module" and key in modules:
            counts[modules[key]] += 1
        elif kind == "submodule" and key in parents:
            count(key)
        elif path in paths:
            count(paths[path], path)

    def with_counts(graph):
        return graph | {"nodes": [node | {"issueCount": counts[node["id"]]} for node in graph["nodes"]]}

    return topology | {
        "l1": with_counts(topology["l1"]),
        "l2": {key: with_counts(graph) for key, graph in topology["l2"].items()},
        "l3": {key: with_counts(graph) for key, graph in topology["l3"].items()},
    }


def impact_topology(before, after, changes, callers):
    _, _, previous = _partition(before)
    _, _, current = _partition(after)
    changed, affected = set(), set()
    for change in changes:
        path = change["path"]
        old_path = change.get("oldPath", path)
        if change["status"] != "deleted" and path in current:
            changed.add(current[path])
        if change["status"] != "added" and old_path in previous and (old_path != path or path not in current):
            changed.add(previous[old_path])
    for caller in callers:
        anchor = caller["anchor"]
        path = anchor["path"]
        location = previous.get(path) if anchor.get("revision") == "base" else current.get(path) or previous.get(path)
        if location:
            affected.add(location)
    return {
        "changedL1": sorted({module for module, _ in changed}),
        "affectedL1": sorted({module for module, _ in affected}),
        "changedL2": sorted({sub for _, sub in changed}),
        "affectedL2": sorted({sub for _, sub in affected}),
        "changedFiles": sorted({change["path"] for change in changes}),
    }
