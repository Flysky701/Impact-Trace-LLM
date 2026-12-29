import difflib
import os
import re
import shutil
import stat
import subprocess
import threading
from functools import wraps
from pathlib import Path
from tempfile import gettempdir
from urllib.parse import urlsplit
from uuid import uuid4

MAX_SOURCE_BYTES = 1024 * 1024
MAX_PDF_BYTES = 16 * 1024 * 1024
MAX_PR_DIFF_CHARS = 20000
_DIFF_FLAGS = ("--no-ext-diff", "--no-textconv")
_SCP_REMOTE = re.compile(r"([A-Za-z0-9_][A-Za-z0-9_.-]*)@([^@/:]+):(.+)")
_WEB_ROUTES = {"tree", "blob", "commits", "commit", "pull", "issues", "releases"}
_write_locks = {}
_locks_guard = threading.Lock()


def _repository_write(operation):
    @wraps(operation)
    def locked(path, *args, **kwargs):
        key = os.path.normcase(str(Path(path).resolve()))
        with _locks_guard:
            lock = _write_locks.setdefault(key, threading.RLock())
        with lock:
            return operation(path, *args, **kwargs)
    return locked


class RepositoryError(ValueError):
    pass


def _run_git(*args, timeout, noninteractive):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    process_options = {}
    if noninteractive:
        env["SSH_ASKPASS_REQUIRE"] = "never"
        process_options.update(stdin=subprocess.DEVNULL, start_new_session=os.name != "nt")
    return subprocess.run(
        ["git", "--no-pager", "-c", "core.fsmonitor=false", "-c", "core.quotepath=false", *args],
        capture_output=True, timeout=timeout, env=env, check=False, **process_options,
    )


def _disabled_hooks():
    # An absolute, nonexistent path overrides local hooksPath on Git for Windows too.
    path = Path(gettempdir()) / f"impact-no-hooks-{uuid4().hex}"
    return f"core.hooksPath={path.as_posix()}"


def git(path, *args, check=True, timeout=15, noninteractive=False):
    try:
        result = _run_git("-C", str(path), *args, timeout=timeout, noninteractive=noninteractive)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RepositoryError("Git 不可用或读取超时，请检查本机环境。") from exc
    if check and result.returncode:
        stderr = result.stderr.decode("utf-8", errors="replace").strip()
        raise RepositoryError(stderr.splitlines()[0][:180] if stderr else "无法读取仓库或指定版本，请检查路径、访问权限和提交引用。")
    return result.stdout if check else result


def _validate_relpath(filename: str) -> str:
    clean = (filename or "").strip().replace("\\", "/")
    if not clean or len(clean) > 500 or "\0" in clean or clean.startswith(("/", "-")):
        raise RepositoryError("文件路径无效。")
    parts = clean.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise RepositoryError("文件路径无效。")
    return clean


def repository_path(value, roots):
    path = Path(value).expanduser().resolve()
    if not any(path.is_relative_to(root.resolve()) for root in roots):
        raise RepositoryError("仓库路径不在允许的目录内，请放入 data/local 或配置允许目录。")
    if not path.is_dir():
        raise RepositoryError("仓库目录不存在。")
    top = Path(git(path, "rev-parse", "--show-toplevel").decode("utf-8", errors="replace").strip()).resolve()
    if top != path:
        raise RepositoryError("请填写 Git 仓库根目录。")
    resolve_revision(path, "HEAD")
    return path


verify_repository = repository_path


def looks_like_remote_url(value: str) -> bool:
    value = value.strip()
    return value.lower().startswith(("https://", "http://", "ssh://", "git://", "file://")) or bool(
        _SCP_REMOTE.fullmatch(value)
    )


def _safe_slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip(".-")[:100].rstrip(".-")


def normalize_remote_url(raw: str) -> tuple[str, str]:
    if not raw or raw.startswith("-") or re.search(r"[\s\x00-\x1f\x7f]", raw):
        raise RepositoryError("远端仓库地址不能为空、以短横线开头或包含空白及控制字符。")

    web = False
    if match := _SCP_REMOTE.fullmatch(raw):
        user, host, path = match.groups()
        prefix = f"{user}@{host}:"
    else:
        try:
            url = urlsplit(raw)
            port = url.port
        except ValueError as exc:
            raise RepositoryError("远端仓库的主机或端口无效。") from exc
        if url.scheme not in ("https", "http", "ssh"):
            raise RepositoryError("仅支持 HTTPS、HTTP、SSH 或 user@host:path 格式的远端仓库地址。")
        if port == 0 or url.netloc.endswith(":"):
            raise RepositoryError("远端仓库的端口无效。")
        if url.password is not None or (
            url.username is not None and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", url.username)
        ):
            raise RepositoryError("远端仓库地址包含无效的用户名或密码。")
        web = url.scheme in ("https", "http")
        host = url.hostname or ""
        path = url.path.removeprefix("/")
        prefix = f"{url.scheme}://{url.netloc}/"

    if not all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*", label) for label in host.split(".")):
        raise RepositoryError("远端仓库的主机名无效。")
    parts = path.rstrip("/").split("/")
    # GitLab uses /-/ to separate the repository path from its web routes.
    if web and "-" in parts[2:-1]:
        separator = parts.index("-", 2)
        if parts[separator + 1] in _WEB_ROUTES:
            parts.pop(separator)
    if any(p in (".", "..") or p.startswith("-") or not re.fullmatch(r"[\w.+~-]+", p) for p in parts):
        raise RepositoryError("远端仓库路径为空或包含非法路径段。")
    if web:
        for i in range(2, len(parts)):
            if parts[i] in _WEB_ROUTES:
                parts = parts[:i]
                break
        if host in ("github.com", "gitlab.com", "gitee.com", "bitbucket.org"):
            if len(parts) < 2:
                raise RepositoryError("请提供包含项目所有者和仓库名的完整地址。")
            if not parts[-1].endswith(".git"):
                parts[-1] += ".git"

    slug = _safe_slug(parts[-1].removesuffix(".git"))
    if not slug:
        raise RepositoryError("无法从远端地址提取有效的仓库名称。")
    return prefix + "/".join(parts), slug


def _reserve_clone_directory(root: Path, slug: str) -> Path:
    clones = (root / "clones").resolve()
    if root not in clones.parents:
        raise RepositoryError("克隆目录不在允许的仓库根目录内。")
    clones.mkdir(parents=True, exist_ok=True)
    # Reserve an empty directory atomically, so concurrent clones never share cleanup.
    for n in range(1, 1001):
        target = clones / (slug if n == 1 else f"{slug}-{n}")
        try:
            target.mkdir()
            return target
        except FileExistsError:
            continue
    target = clones / f"{slug}-{uuid4().hex[:10]}"
    target.mkdir()
    return target


def _remove_readonly(operation, path, error):
    if not isinstance(error, PermissionError):
        raise error
    os.chmod(path, stat.S_IWRITE)
    operation(path)


def clone_repository(remote_url: str, destination_root: Path, preferred_name: str = "", *, timeout: int = 180) -> Path:
    normalized_url, repo_slug = normalize_remote_url(remote_url)
    try:
        root = Path(destination_root).expanduser().resolve()
        target = _reserve_clone_directory(root, _safe_slug(preferred_name) or repo_slug)
    except OSError as exc:
        raise RepositoryError("无法创建克隆目录，请检查仓库根目录和写入权限。") from exc
    try:
        result = _run_git(
            "-c", _disabled_hooks(), "-c", "credential.interactive=false",
            "clone", "--no-recurse-submodules", "--end-of-options", normalized_url, str(target),
            timeout=timeout, noninteractive=True,
        )
        if result.returncode:
            raise subprocess.CalledProcessError(result.returncode, "git clone")
        return verify_repository(target, (root,))
    except (OSError, subprocess.SubprocessError, RepositoryError) as exc:
        try:
            if target.exists():
                shutil.rmtree(target, onexc=_remove_readonly)
        except OSError as cleanup_error:
            raise RepositoryError("克隆失败且无法清理残留目录，请检查目录的写入权限。") from cleanup_error
        if isinstance(exc, subprocess.TimeoutExpired):
            raise RepositoryError(f"克隆远端仓库超时（{timeout} 秒），请检查网络后重试。") from exc
        if isinstance(exc, RepositoryError):
            raise RepositoryError("克隆后的仓库校验失败，请检查仓库地址、默认分支和访问权限。") from exc
        raise RepositoryError("Git 克隆失败，请检查网络、仓库地址或访问权限。") from exc


def common_git_directory(path: Path) -> Path:
    git_dir = path / ".git"
    if git_dir.is_dir() and not (git_dir / "commondir").exists():
        return git_dir.resolve()
    directory = git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return Path(os.fsdecode(directory.rstrip(b"\r\n"))).resolve()


def same_directory(first: Path, second: Path) -> bool:
    if first == second:
        return True
    try:
        return first.samefile(second)
    except OSError:
        return False


def valid_revision(revision: str) -> bool:
    return not revision.startswith("-") and bool(re.fullmatch(r"[\w./~^@{}-]{1,200}", revision))


def resolve_revision(path, revision):
    if not valid_revision(revision):
        raise RepositoryError("提交引用格式无效。")
    return git(path, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()


@_repository_write
def create_branch(path, name):
    name = name.strip()
    if (not re.fullmatch(r"[\w./-]{1,200}", name) or name.startswith("-")
            or git(path, "check-ref-format", "--branch", name, check=False).returncode):
        raise RepositoryError("分支名可使用字母、数字、短横线、下划线、点和斜杠，请检查名称。")
    git(path, "switch", "-c", name)
    return {"name": name}


def refs(path):
    head_sha = resolve_revision(path, "HEAD")
    sym = git(path, "symbolic-ref", "--short", "-q", "HEAD", check=False)
    current_branch = sym.stdout.decode("utf-8", errors="replace").strip() if sym.returncode == 0 else ""

    branch_raw = git(
        path, "for-each-ref", "--sort=-committerdate",
        "--format=%(refname:short)%00%(objectname)%00%(committerdate:short)%00%(subject)%00%(refname:strip=2)",
        "refs/heads",
    ).decode("utf-8", errors="replace")
    branches = []
    for row in branch_raw.split("\n"):
        if not row.strip():
            continue
        name, sha, date, subject = (row.split("\0") + ["", "", "", ""])[:4]
        branches.append({
            "name": name, "sha": sha, "short_sha": sha[:7],
            "date": date, "subject": subject, "current": name == current_branch,
        })

    tag_raw = git(
        path, "for-each-ref", "--sort=-creatordate",
        "--format=%(refname:short)%00%(objectname:short)%00%(creatordate:short)%00%(refname:strip=2)",
        "refs/tags",
    ).decode("utf-8", errors="replace")
    tags = []
    for row in tag_raw.split("\n")[:50]:
        if not row.strip():
            continue
        name, short_sha, date = (row.split("\0") + ["", "", ""])[:3]
        tags.append({"name": name, "short_sha": short_sha, "date": date})

    ambiguous = {row.rsplit("\0", 1)[-1] for row in (branch_raw + tag_raw).split("\n")}
    remote_raw = git(
        path, "for-each-ref", "--sort=-committerdate",
        "--format=%(refname:strip=2)%00%(objectname)%00%(committerdate:short)%00%(subject)%00%(symref)",
        "refs/remotes/origin",
    ).decode("utf-8", errors="replace")
    remote_branches = []
    for row in remote_raw.split("\n"):
        if not row:
            continue
        name, sha, date, subject, symbolic = row.split("\0", 4)
        if symbolic or name in ambiguous or not valid_revision(name):
            continue
        remote_branches.append({"name": name, "sha": sha, "short_sha": sha[:7], "date": date,
                                "subject": subject, "current": False})

    return {
        "current_branch": current_branch,
        "head_sha": head_sha,
        "branches": branches,
        "tags": tags,
        "has_origin": has_origin(path),
        "remote_branches": remote_branches,
    }


def has_origin(path) -> bool:
    return git(path, "remote", "get-url", "origin", check=False).returncode == 0


@_repository_write
def fetch_origin(path):
    if not has_origin(path):
        raise RepositoryError("仓库尚未配置 origin，请先配置远端仓库。")
    result = git(path, "-c", "credential.interactive=false", "fetch", "--no-tags", "--no-prune-tags",
                 "--no-recurse-submodules", "--no-auto-maintenance", "--no-write-fetch-head", "--prune",
                 "--refmap=", "origin", "+refs/heads/*:refs/remotes/origin/*", check=False,
                 timeout=120, noninteractive=True)
    if result.returncode:
        raise RepositoryError("无法同步 origin，请检查仓库的远端配置和访问权限。")
    return refs(path)


def history(path, revision="HEAD", offset=0, limit=20):
    sha = resolve_revision(path, revision)
    raw = git(
        path, "log", "--format=%H%x00%h%x00%an%x00%cs%x00%s",
        f"--skip={offset}", f"--max-count={limit}", sha, "--",
    ).decode("utf-8", errors="replace")
    commits = []
    for row in raw.splitlines():
        full, short, author, date, subject = row.split("\0", 4)
        commits.append({
            "sha": full, "short_sha": short, "author": author,
            "date": date, "subject": subject,
        })
    return {"revision": sha, "total": int(git(path, "rev-list", "--count", sha)), "commits": commits}


def commit_detail(path, revision: str):
    sha = resolve_revision(path, revision)
    meta = git(
        path, "show", *_DIFF_FLAGS, "-s", "--format=%H%x00%h%x00%an%x00%ae%x00%ci%x00%P%x00%s%x00%b", sha,
    ).decode("utf-8", errors="replace")
    full, short, author, email, date, parents_str, subject, body = (meta.split("\0", 7) + [""] * 8)[:8]
    parents = [p for p in parents_str.split() if p]

    numstat_raw = git(
        path, "diff-tree", *_DIFF_FLAGS, "--root", "--no-commit-id", "--numstat", "-r", "-M", sha,
    ).decode("utf-8", errors="replace")
    status_raw = git(
        path, "diff-tree", *_DIFF_FLAGS, "--root", "--no-commit-id", "--name-status", "-r", "-M", sha,
    ).decode("utf-8", errors="replace")

    status_map = {}
    for line in status_raw.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            code = parts[0][0]
            file_path = parts[-1]
            status_map[file_path] = {"A": "added", "D": "deleted", "R": "renamed"}.get(code, "modified")

    patch_raw = git(
        path, "show", *_DIFF_FLAGS, "--format=", "--unified=3", "-M", sha,
    ).decode("utf-8", errors="replace")
    patches_by_file = _split_git_patches(patch_raw)

    files = []
    for line in numstat_raw.splitlines()[:80]:
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        add_s, del_s, fpath = parts[0], parts[1], parts[-1]
        # Handle rename notation like dir/{old => new}
        clean_path = re.sub(r"\{[^}]* => ([^}]*)\}", r"\1", fpath)
        if " => " in clean_path:
            clean_path = clean_path.split(" => ")[-1]
        additions = int(add_s) if add_s.isdigit() else 0
        deletions = int(del_s) if del_s.isdigit() else 0
        files.append({
            "path": clean_path,
            "status": status_map.get(clean_path, "modified"),
            "additions": additions,
            "deletions": deletions,
            "diff": patches_by_file.get(clean_path, "")[:12000],
        })

    return {
        "sha": full,
        "short_sha": short,
        "author": author,
        "email": email,
        "date": date[:19],
        "parents": parents,
        "subject": subject.strip(),
        "body": body.strip(),
        "files": files,
        "stats": {
            "files": len(files),
            "additions": sum(f["additions"] for f in files),
            "deletions": sum(f["deletions"] for f in files),
        },
    }


def _split_git_patches(patch_text: str) -> dict[str, str]:
    result = {}
    chunks = re.split(r"(?=^diff --git )", patch_text, flags=re.M)
    for chunk in chunks:
        if not chunk.startswith("diff --git "):
            continue
        header = chunk.splitlines()[0]
        match = re.search(r" b/(.+)$", header)
        if match:
            result[match.group(1)] = chunk.strip()
    return result


def pull_request_revisions(path, base_ref: str, head_ref: str) -> tuple[str, str, str]:
    if "WORKTREE" in (base_ref, head_ref):
        raise RepositoryError("Pull Request 必须选择两个已提交的版本，不能使用工作区快照。")
    base_tip = resolve_revision(path, base_ref)
    head = resolve_revision(path, head_ref)
    ancestor = git(path, "merge-base", base_tip, head, check=False)
    if ancestor.returncode == 1:
        raise RepositoryError("目标与来源没有共同的提交祖先，无法创建 Pull Request。")
    if ancestor.returncode != 0:
        raise RepositoryError("无法确定目标与来源的共同提交祖先。")
    return ancestor.stdout.decode("ascii").strip(), head, base_tip


_HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def added_lines(diff):
    """Yield head-side additions from a unified diff, excluding headers and context."""
    old_left = new_left = head = 0
    for line in diff.split("\n"):
        if header := _HUNK.match(line):
            old_left = int(header[1] or 1)
            head = int(header[2])
            new_left = int(header[3] or 1)
        elif line.startswith("+") and new_left:
            # Within a hunk, even "+++" can be a source line.
            if head > 0:
                yield head
            head += 1
            new_left -= 1
        elif line.startswith("-") and old_left:
            old_left -= 1
        elif line.startswith(" ") and old_left and new_left:
            head += 1
            old_left -= 1
            new_left -= 1


def pull_request_files(path, base_sha: str, head_sha: str) -> list[dict]:
    diff_args = ("--no-color", *_DIFF_FLAGS, "--ignore-submodules=none",
                 "--submodule=short", "--find-renames", "-l0")
    changes = iter(git(path, "diff", *diff_args, "--name-status", "-z", base_sha, head_sha, "--")
                   .decode("utf-8", errors="replace").split("\0"))
    raw = git(path, "diff", *diff_args, "--numstat", "-z", "--patch", "--unified=3",
              "--src-prefix=a/", "--dst-prefix=b/", base_sha, head_sha, "--")
    if not raw:
        return []
    stats, _, patch_text = raw.partition(b"\0\0diff --git ")
    patches = iter(re.split(rb"(?m)^diff --git ", b"diff --git " + patch_text)[1:] if patch_text else [])
    records = iter(stats.decode("utf-8", errors="replace").split("\0"))
    files = []
    for entry in records:
        if not entry:
            continue
        additions, deletions, filepath = entry.split("\t", 2)
        old_path = None
        if not filepath:
            old_path, filepath = next(records), next(records)
        code = next(changes)[0]
        if old_path is not None:
            next(changes)
        next(changes)
        # Git emits a deletion and an addition patch for a type change at one path.
        patch_sections = [next(patches, b"") for _ in range(2 if code == "T" else 1)]
        patch = b"".join(b"diff --git " + section for section in patch_sections if section)
        patch = patch.decode("utf-8", errors="replace").rstrip("\n")
        file = {
            "path": filepath,
            "status": _status_word(code),
            "additions": int(additions) if additions.isdigit() else 0,
            "deletions": int(deletions) if deletions.isdigit() else 0,
            "diff": patch[:MAX_PR_DIFF_CHARS],
            "diffTruncated": len(patch) > MAX_PR_DIFF_CHARS,
            "changedHeadLines": sorted(set(added_lines(patch))),
        }
        if old_path is not None:
            file["oldPath"] = old_path
        if additions == "-" and deletions == "-":
            file["binary"] = True
        files.append(file)
    return files


def worktree_status(path):
    info = refs(path)
    raw = git(path, "status", "--porcelain=v1", "-z", "-uall")
    tokens = raw.split(b"\0")
    staged, unstaged, untracked = [], [], []
    i = 0
    while i < len(tokens):
        entry = tokens[i]
        i += 1
        if not entry or len(entry) < 4:
            continue
        xy = entry[:2].decode("ascii", errors="replace")
        filepath = entry[3:].decode("utf-8", errors="replace")
        if xy[0] in ("R", "C") and i < len(tokens):
            i += 1  # Skip original path entry in porcelain -z rename format
        x, y = xy[0], xy[1]
        if xy == "??":
            untracked.append({"path": filepath, "status": "untracked"})
        else:
            if x not in (" ", "?"):
                staged.append({"path": filepath, "status": _status_word(x)})
            if y not in (" ", "?"):
                unstaged.append({"path": filepath, "status": _status_word(y)})

    return {
        "branch": info["current_branch"] or f"DETACHED@{info['head_sha'][:7]}",
        "head_sha": info["head_sha"],
        "clean": not (staged or unstaged or untracked),
        "staged": staged,
        "unstaged": unstaged,
        "untracked": untracked,
    }


def _status_word(code: str) -> str:
    return {"A": "added", "M": "modified", "D": "deleted", "R": "renamed"}.get(code, "modified")


def worktree_diff(path, filename: str, staged: bool = False) -> dict:
    clean = _validate_relpath(filename)
    root = Path(path).resolve()
    pathspec = f":(literal){clean}"
    options = (*_DIFF_FLAGS, "--unified=3", "--", pathspec)
    if staged:
        out = git(path, "diff", "--cached", *options).decode("utf-8", errors="replace")
        return {"path": clean, "staged": True, "diff": out[:20000]}

    out = git(path, "diff", *options).decode("utf-8", errors="replace")
    if out.strip():
        return {"path": clean, "staged": False, "diff": out[:20000]}

    # Untracked file preview as unified addition diff
    entries = git(path, "ls-files", "--others", "--exclude-standard", "-z", "--", pathspec)
    if clean.encode("utf-8") not in entries.split(b"\0"):
        return {"path": clean, "staged": False, "diff": ""}
    target = root / clean
    if target.is_file() and not target.is_symlink() and target.resolve().is_relative_to(root):
        if target.stat().st_size > MAX_SOURCE_BYTES:
            return {"path": clean, "staged": False, "diff": "文件超过 1 MiB，暂不预览。"}
        raw = target.read_bytes()
        if b"\0" in raw:
            return {"path": clean, "staged": False, "diff": "二进制文件，暂不预览。"}
        text = raw.decode("utf-8-sig", errors="replace")
        diff_lines = list(difflib.unified_diff(
            [], text.splitlines(), fromfile="/dev/null", tofile=f"b/{clean}", lineterm="",
        ))
        return {"path": clean, "staged": False, "diff": "\n".join(diff_lines[:300])}
    return {"path": clean, "staged": False, "diff": ""}


@_repository_write
def stage_files(path, files: list[str] | None = None, all_changes: bool = False):
    if all_changes:
        git(path, "add", "-A")
        return worktree_status(path)
    if not files:
        raise RepositoryError("请选择要暂存的文件。")
    cleaned = [_validate_relpath(f) for f in files[:200]]
    git(path, "add", "--", *cleaned)
    return worktree_status(path)


@_repository_write
def unstage_files(path, files: list[str] | None = None, all_changes: bool = False):
    if all_changes:
        git(path, "reset", "-q", "HEAD")
        return worktree_status(path)
    if not files:
        raise RepositoryError("请选择要取消暂存的文件。")
    cleaned = [_validate_relpath(f) for f in files[:200]]
    git(path, "reset", "-q", "HEAD", "--", *cleaned)
    return worktree_status(path)


@_repository_write
def create_commit(path, message: str, *, identity: tuple[str, str] | None = None):
    msg = (message or "").strip()
    if not msg:
        raise RepositoryError("请填写提交说明（Commit Message）。")
    has_staged = git(path, "diff", *_DIFF_FLAGS, "--cached", "--quiet", check=False)
    if has_staged.returncode == 0:
        raise RepositoryError("暂存区为空，请先暂存（Stage）要提交的文件。")
    config = []
    if identity:
        name, email = identity
        for role in ("author", "committer"):
            config.extend(("-c", f"{role}.name={name}", "-c", f"{role}.email={email}"))
    git(path, *config, "-c", _disabled_hooks(), "commit", "-m", msg)
    return commit_detail(path, "HEAD")


def tree(path, revision, limit: int = 1000):
    if revision == "WORKTREE":
        resolve_revision(path, "HEAD")
        raw = git(path, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
        root = Path(path).resolve()
        files = []
        for item in sorted(set(raw.decode("utf-8", errors="replace").split("\0"))):
            if not item:
                continue
            target = root / item
            if target.is_file() and not target.is_symlink() and target.resolve().is_relative_to(root):
                files.append({"path": item, "oid": "WORKTREE"})
        return {"revision": "WORKTREE", "files": files[:limit], "truncated": len(files) > limit}
    sha = resolve_revision(path, revision)
    raw = git(path, "ls-tree", "-r", "-z", sha)
    files = []
    for item in raw.split(b"\0"):
        if not item:
            continue
        meta, name = item.split(b"\t", 1)
        mode, kind, oid = meta.decode().split()
        if kind == "blob" and mode in ("100644", "100755"):
            files.append({"path": name.decode("utf-8", errors="replace"), "oid": oid})
    return {"revision": sha, "files": files[:limit], "truncated": len(files) > limit}


def _file_bytes(path, revision, filename, max_bytes, limit_message):
    if not filename or len(filename) > 500 or any(c in filename for c in ("\0", "\\")):
        raise RepositoryError("文件路径无效。")
    if any(part in ("", ".", "..", ".git") for part in filename.lower().split("/")):
        raise RepositoryError("文件路径无效。")
    if revision == "WORKTREE":
        resolve_revision(path, "HEAD")
        root = Path(path).resolve()
        target = root / filename
        if not target.is_file() or target.is_symlink() or not target.resolve().is_relative_to(root):
            raise RepositoryError("工作区中没有可读取的普通文件。")
        entries = git(path, "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", f":(literal){filename}")
        if filename.encode("utf-8") not in entries.split(b"\0"):
            raise RepositoryError("工作区文件列表中没有该文件。")
        try:
            if target.stat().st_size > max_bytes:
                raise RepositoryError(limit_message)
            with target.open("rb") as handle:
                raw = handle.read(max_bytes + 1)
        except OSError as exc:
            raise RepositoryError("工作区中没有可读取的普通文件。") from exc
        if len(raw) > max_bytes:
            raise RepositoryError(limit_message)
        return "WORKTREE", raw
    sha = resolve_revision(path, revision)
    listing = git(path, "ls-tree", "-r", "-z", sha)
    oid = None
    for item in listing.split(b"\0"):
        if not item:
            continue
        meta, name = item.split(b"\t", 1)
        mode, kind, object_id = meta.decode().split()
        if name.decode("utf-8", errors="replace") == filename and mode in ("100644", "100755"):
            oid = object_id if kind == "blob" else None
            break
    if not oid:
        raise RepositoryError("该版本中没有可读取的普通文件。")
    if int(git(path, "cat-file", "-s", oid)) > max_bytes:
        raise RepositoryError(limit_message)
    return sha, git(path, "cat-file", "blob", oid)


def source(path, revision, filename):
    sha, raw = _file_bytes(path, revision, filename, MAX_SOURCE_BYTES, "文件超过 1 MiB，暂不显示。")
    if b"\0" in raw:
        raise RepositoryError("该文件是二进制文件，暂不显示。")
    encoding = "utf-8-sig" if sha == "WORKTREE" else "utf-8"
    return {"revision": sha, "path": filename, "content": raw.decode(encoding, errors="replace")}


def pdf_content(path, revision, filename):
    if not filename.lower().endswith(".pdf"):
        raise RepositoryError("仅支持预览仓库中的 PDF 文件。")
    _, raw = _file_bytes(path, revision, filename, MAX_PDF_BYTES, "PDF 超过 16 MiB，暂不预览。")
    if not raw.startswith(b"%PDF-"):
        raise RepositoryError("该文件没有有效的 PDF 文件头。")
    return raw
