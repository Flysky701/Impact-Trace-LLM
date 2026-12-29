"""Multi-provider LLM adapter with strict source-anchor verification and graceful fallback."""
import json
import os
import re
import time
from urllib.parse import quote, urlsplit
import httpx

from .models import SystemSetting
from .openai_budget import Budget, BudgetError, MAX_OUTPUT_TOKENS, MODEL as SOL_MODEL
from .security import timestamp

PROVIDERS = {"openai_compatible", "gemini", "anthropic"}
PROMPT_VERSION = "impact-explain-v2"

PRESETS = [
    {"id": "deepseek", "label": "DeepSeek", "provider": "openai_compatible",
     "base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat"},
    {"id": "openai", "label": "OpenAI / 通用兼容", "provider": "openai_compatible",
     "base_url": "https://api.openai.com/v1", "model": SOL_MODEL},
    {"id": "siliconflow", "label": "硅基流动", "provider": "openai_compatible",
     "base_url": "https://api.siliconflow.cn/v1", "model": "deepseek-ai/DeepSeek-V3"},
    {"id": "qwen", "label": "通义千问", "provider": "openai_compatible",
     "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-plus"},
    {"id": "gemini", "label": "Google Gemini", "provider": "gemini",
     "base_url": "https://generativelanguage.googleapis.com/v1beta", "model": "gemini-2.5-flash"},
    {"id": "anthropic", "label": "Claude", "provider": "anthropic",
     "base_url": "https://api.anthropic.com/v1", "model": "claude-sonnet-4-5"},
]


class LLMError(RuntimeError):
    pass


def mask_key(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    if len(value) <= 8:
        return "••••••••"
    return f"{value[:4]}••••{value[-4:]}"


def get_llm_config(db, settings) -> dict:
    stored = {
        row.key: row.value
        for row in db.query(SystemSetting).filter(
            SystemSetting.key.in_(("llm_provider", "llm_base_url", "llm_api_key", "llm_model"))
        )
    }
    provider = stored.get("llm_provider") or settings.llm_provider or "openai_compatible"
    if provider not in PROVIDERS:
        provider = "openai_compatible"
    api_key = (stored["llm_api_key"] if "llm_api_key" in stored else settings.llm_api_key or "").strip()
    return {
        "provider": provider,
        "base_url": (stored.get("llm_base_url") or settings.llm_base_url or "https://api.deepseek.com/v1").strip(),
        "api_key": api_key,
        "budget": Budget.for_key(db, api_key),
        "model": (stored.get("llm_model") or settings.llm_model or "deepseek-chat").strip(),
    }


def public_llm_config(cfg: dict) -> dict:
    return {
        "provider": cfg["provider"],
        "base_url": cfg["base_url"],
        "model": cfg["model"],
        "configured": bool(cfg["api_key"]),
        "masked_key": mask_key(cfg["api_key"]),
        "lifetime_limit_usd": cfg["budget"].limit_microusd / 1_000_000 if cfg.get("budget") else None,
        "presets": PRESETS,
    }


def save_llm_config(db, settings, provider: str, base_url: str, model: str,
                    api_key: str | None = None, clear_key: bool = False) -> dict:
    current = get_llm_config(db, settings)
    proposed = resolve_llm_config(current, provider, base_url, api_key, clear_key, model)
    if current["api_key"] and not proposed["api_key"] and not clear_key:
        raise LLMError("接口地址或协议已变更。请输入该服务的 API Key，或选择清除已存密钥。")
    updates = {f"llm_{key}": value for key, value in proposed.items()}
    now = timestamp()
    for key, value in updates.items():
        row = db.get(SystemSetting, key)
        if row:
            row.value = value
            row.updated_at = now
        else:
            db.add(SystemSetting(key=key, value=value, updated_at=now))
    db.commit()
    return get_llm_config(db, settings)


def _service_root(provider: str, base_url: str) -> str:
    url = urlsplit(base_url.rstrip("/"))
    origin = f"{url.scheme}://{url.netloc}"
    path = url.path
    if provider == "openai_compatible" and url.hostname == "api.deepseek.com":
        if re.fullmatch(r"(?:/v1)?(?:/models|/chat/completions)?", path):
            return origin
    if provider == "gemini":
        model_endpoint = re.search(r"/models(?:/|$)", path)
        if model_endpoint:
            path = path[:model_endpoint.start()]
        if model_endpoint or re.search(r"/v\d+(?:beta\d*)?$", path):
            return f"{origin}{path}"
        return f"{origin}{path}/v1beta"
    suffix = "/messages" if provider == "anthropic" else "/chat/completions"
    if path.endswith(suffix):
        return f"{origin}{path.removesuffix(suffix)}"
    if path.endswith("/models"):
        return f"{origin}{path.removesuffix('/models')}"
    if re.search(r"/v\d+(?:beta\d*)?$", path):
        return f"{origin}{path}"
    return f"{origin}{path}/v1"


def _base_url(value: str) -> str:
    clean = value.strip().rstrip("/")
    try:
        parsed = urlsplit(clean)
        if (parsed.scheme in {"http", "https"} and parsed.hostname
                and parsed.username is None and not parsed.query and not parsed.fragment
                and not re.search(r"[\s\\?#\x00-\x1f\x7f]", clean)):
            url = httpx.URL(clean)
            if url.host:
                return str(url).rstrip("/")
    except (ValueError, httpx.InvalidURL):
        pass
    raise LLMError("请输入有效的 HTTP 或 HTTPS 接口地址，密钥请填在 API Key 栏。")


def resolve_llm_config(current: dict, provider: str, base_url: str, api_key: str | None = None,
                       clear_key: bool = False, model: str | None = None) -> dict:
    if provider not in PROVIDERS:
        raise LLMError("不支持的模型接口类型。")
    base = _base_url(base_url)
    key = "" if clear_key else (api_key or "").strip()
    if not clear_key and not key and provider == current["provider"] and current["api_key"]:
        try:
            saved_base = _base_url(current["base_url"])
        except LLMError:
            saved_base = ""
        if saved_base and _service_root(provider, base) == _service_root(provider, saved_base):
            key = current["api_key"]
    cfg = {"provider": provider, "base_url": base, "api_key": key}
    if model is not None:
        if not model.strip():
            raise LLMError("请填写模型名称。")
        cfg["model"] = model.strip()
    return cfg


def _openai_url(base_url: str) -> str:
    return f"{_service_root('openai_compatible', base_url)}/chat/completions"


def _openai_proxy(url: str) -> str | None:
    return os.getenv("IMPACT_OPENAI_PROXY") if urlsplit(url).hostname == "api.openai.com" else None


def list_models(cfg: dict) -> list[dict]:
    provider = cfg["provider"]
    root = _service_root(provider, cfg["base_url"])
    url = f"{root}/models"
    key = cfg["api_key"]
    budget = cfg.get("budget")
    if budget and (provider != "openai_compatible" or url != "https://api.openai.com/v1/models"):
        raise LLMError("这把限额密钥仅用于 OpenAI 官方接口。")
    headers = {"Accept": "application/json"}
    if provider == "anthropic":
        headers["anthropic-version"] = "2023-06-01"
    if key:
        auth_headers = {
            "gemini": ("x-goog-api-key", key),
            "anthropic": ("x-api-key", key),
            "openai_compatible": ("Authorization", f"Bearer {key}"),
        }
        name, value = auth_headers[provider]
        headers[name] = value
    proxy = _openai_proxy(url) if provider == "openai_compatible" else None
    params: dict[str, str | int] = {}
    if provider == "gemini":
        params["pageSize"] = 100
    elif provider == "anthropic":
        params["limit"] = 100

    models: dict[str, dict] = {}
    cursors: set[str] = set()
    deadline = time.monotonic() + 20
    try:
        with httpx.Client(proxy=proxy, follow_redirects=False) as client:
            for _ in range(20):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise LLMError("读取模型列表超时。")
                response = client.get(url, headers=headers, params=params, timeout=min(10, remaining))
                if response.status_code in (401, 403):
                    raise LLMError("读取模型列表需要有效的 API Key，请核对密钥与接口地址。")
                if not response.is_success:
                    raise LLMError(f"无法读取模型列表（HTTP {response.status_code}），可手动填写模型名称。")
                payload = response.json()
                items = payload.get("models" if provider == "gemini" else "data") if isinstance(payload, dict) else None
                if not isinstance(items, list):
                    raise LLMError("模型列表格式与所选协议不符。")
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    if provider == "gemini":
                        methods = item.get("supportedGenerationMethods")
                        if not isinstance(methods, list) or "generateContent" not in methods:
                            continue
                        raw_name = item.get("name")
                        model_id = raw_name.removeprefix("models/") if isinstance(raw_name, str) else None
                        label = item.get("displayName")
                    else:
                        model_id = item.get("id")
                        label = item.get("display_name") if provider == "anthropic" else item.get("name")
                    if isinstance(model_id, str) and model_id.strip():
                        model_id = model_id.strip()
                        if budget and model_id != SOL_MODEL:
                            continue
                        models.setdefault(model_id, {
                            "id": model_id, "label": label.strip() if isinstance(label, str) and label.strip() else model_id,
                        })

                if provider == "gemini":
                    cursor_key, cursor = "pageToken", payload.get("nextPageToken")
                    if not cursor:
                        return list(models.values())
                elif provider == "anthropic" and payload.get("has_more"):
                    cursor_key, cursor = "after_id", payload.get("last_id")
                else:
                    return list(models.values())
                if not isinstance(cursor, str) or not cursor or cursor in cursors:
                    raise LLMError("模型服务返回了无效的分页标记。")
                cursors.add(cursor)
                params = {**params, cursor_key: cursor}
    except httpx.TimeoutException as exc:
        raise LLMError("读取模型列表超时。") from exc
    except httpx.HTTPError as exc:
        raise LLMError("无法连接模型接口，请检查接口地址与本机网络。") from exc
    except ValueError as exc:
        raise LLMError("模型列表格式与所选协议不符。") from exc
    raise LLMError("模型列表超过可读取的页数，可手动填写模型名称。")


def call_llm(cfg: dict, system_prompt: str, user_prompt: str,
             temperature: float = 0.2, timeout: float = 65.0, *, metadata: dict | None = None) -> str:
    api_key = cfg.get("api_key", "").strip()
    if not api_key:
        raise LLMError("尚未配置 API Key，请先在右上角「AI 模型设置」中填入密钥。")
    provider = cfg.get("provider", "openai_compatible")
    model = cfg.get("model", "deepseek-chat")
    base = cfg.get("base_url", "").rstrip("/")
    budget = cfg.get("budget")
    if budget and (provider != "openai_compatible" or model != SOL_MODEL
                   or _openai_url(base) != "https://api.openai.com/v1/chat/completions"):
        raise LLMError(f"这把限额密钥仅用于 OpenAI 官方接口的 {SOL_MODEL} 模型。")
    try:
        if provider == "gemini":
            root = _service_root(provider, base)
            url = f"{root}/models/{quote(model.removeprefix('models/'), safe='')}:generateContent"
            resp = httpx.post(
                url,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json={
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": {"temperature": temperature},
                },
                timeout=timeout,
            )
        elif provider == "anthropic":
            url = f"{_service_root(provider, base)}/messages"
            resp = httpx.post(
                url,
                headers={"x-api-key": api_key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "max_tokens": 4096,
                    "temperature": temperature,
                    "system": system_prompt,
                    "messages": [{"role": "user", "content": user_prompt}],
                },
                timeout=timeout,
            )
        else:
            url = _openai_url(base)
            proxy = _openai_proxy(url)
            body = {
                "model": model,
                "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            }
            if model == SOL_MODEL:
                body.update(service_tier="default", max_completion_tokens=MAX_OUTPUT_TOKENS)
            else:
                body["temperature"] = temperature
            if budget:
                reserved = budget.reserve(system_prompt, user_prompt)
            resp = httpx.post(
                url,
                proxy=proxy,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=body,
                timeout=timeout,
            )
            if budget:
                budget.settle(reserved, resp)
    except BudgetError as exc:
        raise LLMError(str(exc)) from exc
    except httpx.TimeoutException as exc:
        raise LLMError("模型响应超时，请稍后重试或切换更快的模型。") from exc
    except httpx.HTTPError as exc:
        raise LLMError("无法连接模型接口，请检查接口地址与本机网络。") from exc

    if resp.status_code in (401, 403):
        raise LLMError("API Key 认证失败或无权限，请核对密钥与接口地址。")
    if resp.status_code == 429:
        raise LLMError("模型调用触发限流或额度不足，请稍后再试。")
    if resp.status_code >= 400:
        raise LLMError(f"模型服务返回错误（HTTP {resp.status_code}），请检查模型名称与地址。")

    try:
        payload = resp.json()
        if metadata is not None:
            usage = payload.get("usageMetadata" if provider == "gemini" else "usage")
            metadata["usage"] = usage if isinstance(usage, dict) else None
        if provider == "gemini":
            parts = payload["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts).strip()
        if provider == "anthropic":
            return "".join(b.get("text", "") for b in payload["content"] if b.get("type") == "text").strip()
        return payload["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
        raise LLMError("模型返回格式无法解析，请确认接口兼容所选协议。") from exc


def extract_json(raw: str) -> dict:
    if not isinstance(raw, str):
        raise LLMError("模型未返回 JSON 文本。")
    cleaned = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, re.S)
    if fence:
        cleaned = fence.group(1)
    elif not cleaned.startswith(("[", "{", '"')):
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            cleaned = cleaned[start:end + 1]
    try:
        parsed = json.loads(cleaned)
    except ValueError as exc:
        raise LLMError("模型未返回有效的结构化 JSON 结果。") from exc
    if not isinstance(parsed, dict):
        raise LLMError("模型返回根节点不是 JSON 对象。")
    return parsed


def _line_number(value):
    if type(value) is int:
        return value if value > 0 else 0
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,18}", value.strip()):
        return int(value)
    return 0


def sanitize_anchors(items, valid_paths: set[str], file_line_counts: dict[str, int] | None = None,
                     *, stats: dict | None = None) -> list[dict]:
    if not isinstance(items, list):
        items = [] if items is None else [items]
    verified = []
    for item in items:
        if len(verified) == 6:
            break
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            continue
        path = item["path"].strip()
        line = _line_number(item.get("line"))
        if path not in valid_paths or not line:
            continue
        end = max(line, _line_number(item.get("end")))
        if file_line_counts is not None:
            limit = file_line_counts.get(path, 0)
            if line > limit:
                continue
            end = min(limit, end)
        label = item.get("label")
        verified.append({
            "path": path,
            "line": line,
            "end": end,
            "label": (label if isinstance(label, str) and label else path.rsplit("/", 1)[-1])[:120],
        })
    if stats is not None:
        stats["droppedAnchorsCount"] = stats.get("droppedAnchorsCount", 0) + len(items) - len(verified)
    return verified


def test_connection(cfg: dict) -> dict:
    started = time.monotonic()
    reply = call_llm(
        cfg,
        "你是连通性检测助手。",
        "请只回复两个字母：OK",
        temperature=0.0,
        timeout=20.0,
    )
    elapsed_ms = int((time.monotonic() - started) * 1000)
    return {"ok": True, "model": cfg["model"], "latency_ms": elapsed_ms, "reply": reply[:60]}


def generate_overview_with_llm(cfg: dict, context_pack: dict, valid_paths: set[str], fallback: dict) -> dict:
    system_prompt = (
        "你是一位极其擅长把复杂代码讲成大白话的首席软件导览员。"
        "你的读者是刚接触这个仓库的人（可能是审阅者或懂一点逻辑但不想看生涩术语的协作者）。"
        "严格遵守以下铁律：\n"
        "1. 第一层展示文字（headline、narrative、roles.title、roles.subtitle、roleFlows.action、storylines.title、storylines.steps.what/why）"
        "绝对禁止出现具体类名、函数名、包名、import、UML术语！必须用人人能懂的业务角色和动作语言描述程序怎么流动。\n"
        "2. 在 plainHow / howPlain 字段用通俗中文解释底层代码大概是怎么配合实现的。\n"
        "3. anchors 只能引用输入数据中真实存在的 path 和行号，绝不能编造路径。\n"
        "4. 只输出纯 JSON 对象，结构包含：headline(字符串), narrative(字符串), "
        "roles(数组: id,title,subtitle,plainHow,anchors), "
        "roleFlows(数组: from,to,action,detail), "
        "storylines(数组: id,title,when,outcome,steps[数组: stepNo,what,why,howPlain,moduleId,anchors]), "
        "hotspots(数组: id,title,whyHard,splitIdea,severity,metrics,moduleId,anchors)。"
    )
    raw = call_llm(cfg, system_prompt, json.dumps(context_pack, ensure_ascii=False))
    parsed = extract_json(raw)

    result = dict(fallback)
    result["sourceMode"] = "llm"
    result["modelName"] = cfg["model"]
    if isinstance(parsed.get("headline"), str) and parsed["headline"].strip():
        result["headline"] = parsed["headline"].strip()[:240]
    if isinstance(parsed.get("narrative"), str) and parsed["narrative"].strip():
        result["narrative"] = parsed["narrative"].strip()[:600]

    fallback_roles = {r["id"]: r for r in fallback.get("roles", [])}
    if isinstance(parsed.get("roles"), list) and parsed["roles"]:
        merged_roles = []
        for idx, item in enumerate(parsed["roles"][:8]):
            if not isinstance(item, dict):
                continue
            rid = str(item.get("id") or f"role-{idx + 1}")
            base_role = fallback_roles.get(rid, {})
            anchors = sanitize_anchors(item.get("anchors"), valid_paths) or base_role.get("anchors", [])
            merged_roles.append({
                "id": rid,
                "title": str(item.get("title") or base_role.get("title") or rid)[:60],
                "subtitle": str(item.get("subtitle") or base_role.get("subtitle") or "")[:160],
                "plainHow": str(item.get("plainHow") or base_role.get("plainHow") or "")[:400],
                "fileCount": base_role.get("fileCount", 0),
                "lineCount": base_role.get("lineCount", 0),
                "anchors": anchors,
            })
        if merged_roles:
            result["roles"] = merged_roles

    valid_role_ids = {r["id"] for r in result["roles"]}
    if isinstance(parsed.get("roleFlows"), list) and parsed["roleFlows"]:
        flows = []
        for item in parsed["roleFlows"][:12]:
            if not isinstance(item, dict):
                continue
            src, dst = str(item.get("from", "")), str(item.get("to", ""))
            if src in valid_role_ids and dst in valid_role_ids and src != dst and item.get("action"):
                flows.append({
                    "from": src,
                    "to": dst,
                    "action": str(item["action"])[:60],
                    "detail": str(item.get("detail") or "")[:200],
                })
        if flows:
            result["roleFlows"] = flows

    if isinstance(parsed.get("storylines"), list) and parsed["storylines"]:
        stories = []
        for idx, st in enumerate(parsed["storylines"][:5]):
            if not isinstance(st, dict) or not st.get("title") or not isinstance(st.get("steps"), list):
                continue
            steps = []
            for s_idx, step in enumerate(st["steps"][:7]):
                if not isinstance(step, dict) or not step.get("what"):
                    continue
                steps.append({
                    "stepNo": s_idx + 1,
                    "what": str(step["what"])[:100],
                    "why": str(step.get("why") or "")[:160],
                    "howPlain": str(step.get("howPlain") or "")[:350],
                    "moduleId": str(step.get("moduleId") or ""),
                    "anchors": sanitize_anchors(step.get("anchors"), valid_paths),
                })
            if steps:
                stories.append({
                    "id": str(st.get("id") or f"story-{idx + 1}"),
                    "title": str(st["title"])[:80],
                    "when": str(st.get("when") or "")[:140],
                    "outcome": str(st.get("outcome") or "")[:160],
                    "steps": steps,
                })
        if stories:
            result["storylines"] = stories

    if isinstance(parsed.get("hotspots"), list) and parsed["hotspots"]:
        hotspots = []
        for idx, hp in enumerate(parsed["hotspots"][:6]):
            if not isinstance(hp, dict) or not hp.get("title"):
                continue
            base_hp = fallback["hotspots"][idx] if idx < len(fallback.get("hotspots", [])) else {}
            anchors = sanitize_anchors(hp.get("anchors"), valid_paths) or base_hp.get("anchors", [])
            hotspots.append({
                "id": str(hp.get("id") or f"hotspot-{idx + 1}"),
                "title": str(hp["title"])[:90],
                "whyHard": str(hp.get("whyHard") or base_hp.get("whyHard") or "")[:300],
                "splitIdea": str(hp.get("splitIdea") or base_hp.get("splitIdea") or "")[:320],
                "severity": hp.get("severity") if hp.get("severity") in ("high", "medium", "low") else base_hp.get("severity", "medium"),
                "metrics": str(hp.get("metrics") or base_hp.get("metrics") or "")[:80],
                "moduleId": str(hp.get("moduleId") or base_hp.get("moduleId") or ""),
                "anchors": anchors,
            })
        if hotspots:
            result["hotspots"] = hotspots

    return result


def _text_field(item, key, limit):
    value = item.get(key, "")
    if not isinstance(value, str):
        raise LLMError(f"模型返回的 {key} 不是文本。")
    return value.strip()[:limit]


def explain_change_with_llm(cfg: dict, change_pack: dict, valid_paths: set[str],
                            file_line_counts: dict[str, int] | None = None) -> dict:
    system_prompt = (
        "你是一位资深的团队代码审阅搭档。请用大白话向提交者和审阅者解释这次代码变更：\n"
        "1. 先不堆砌类名，直接说清楚：这次动了哪块业务能力、修改前后程序的运行步骤有什么不同。\n"
        "2. 对照提交者的修改意图（若有），指出审阅者最该核对的边界风险与回归测试重点。\n"
        "3. anchors 只能引用输入变更中真实存在的 path 与行号。\n"
        "只输出纯 JSON 对象：{headline, beforeVsAfter, riskPoints:[{title,detail,anchors}], testSuggestions:[字符串]}。"
    )
    metadata = {"promptVersion": PROMPT_VERSION, "usage": None, "droppedAnchorsCount": 0}
    started = time.monotonic()
    raw = call_llm(cfg, system_prompt, json.dumps(change_pack, ensure_ascii=False), metadata=metadata)
    metadata["latencyMs"] = int((time.monotonic() - started) * 1000)
    parsed = extract_json(raw)
    risk_items = parsed.get("riskPoints", [])
    suggestions = parsed.get("testSuggestions", [])
    if isinstance(suggestions, str):
        suggestions = [suggestions]
    if not isinstance(risk_items, list) or not isinstance(suggestions, list):
        raise LLMError("模型返回的风险点或测试建议格式无效。")
    extra = {key: _text_field(parsed, key, 600) for key in ("summary", "impactSummary", "flowNarrative")
             if key in parsed}
    headline = _text_field(parsed, "headline", 220) or extra.get("summary", "")[:220]
    comparison = (_text_field(parsed, "beforeVsAfter", 600) or extra.get("flowNarrative")
                  or extra.get("impactSummary", ""))
    if "anchors" in parsed:
        extra["anchors"] = sanitize_anchors(parsed["anchors"], valid_paths, file_line_counts, stats=metadata)
    risks = []
    for item in risk_items[:5]:
        if isinstance(item, dict) and (title := _text_field(item, "title", 100)):
            risks.append({
                "title": title,
                "detail": _text_field(item, "detail", 320),
                "anchors": sanitize_anchors(item.get("anchors"), valid_paths, file_line_counts, stats=metadata),
            })
    tests = [x.strip()[:160] for x in suggestions[:5] if isinstance(x, str) and x.strip()]
    if (risk_items and not risks) or (suggestions and not tests) or not (headline or comparison or tests or risks):
        raise LLMError("模型未返回可用的变更解读。")
    return {
        "mode": "llm",
        "model": cfg.get("model", "deepseek-chat"),
        "headline": headline or "已完成变更白话解读",
        "beforeVsAfter": comparison,
        "riskPoints": risks,
        "testSuggestions": tests,
        "metadata": metadata,
        **extra,
    }


def answer_question_with_llm(cfg: dict, question_pack: dict, valid_paths: set[str]) -> dict:
    system_prompt = (
        "你是当前代码仓库的随身导览与维护顾问。请根据提供的仓库结构、源码片段、调用关系、近期对话上下文(conversationHistory)和历史避坑便签，"
        "先用通俗直白的语言回答用户问题（讲清程序流怎么走、职责在哪），再给出需要关注的实现位置。"
        "若现有证据不足以确定某件事，请诚实说明“根据当前静态证据尚不能完全确定”，不要编造不存在的文件。"
        "只输出纯 JSON 对象：{answer: 字符串, keyPoints: [字符串], anchors: [{path, line, end, label}]}。"
    )
    raw = call_llm(cfg, system_prompt, json.dumps(question_pack, ensure_ascii=False))
    parsed = extract_json(raw)
    items = parsed.get("keyPoints")
    points = [x[:200] for x in items[:5] if isinstance(x, str) and x.strip()] if isinstance(items, list) else []
    return {
        "mode": "llm",
        "model": cfg["model"],
        "answer": _text_field(parsed, "answer", 1500) or "已根据仓库上下文整理如下线索。",
        "keyPoints": points,
        "anchors": sanitize_anchors(parsed.get("anchors"), valid_paths),
    }
