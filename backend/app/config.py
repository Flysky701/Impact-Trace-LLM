import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


def public_origin(value: str) -> str:
    error = "IMPACT_PUBLIC_URL 必须是单一 HTTP(S) 地址，可指定端口，不可包含路径、参数或认证信息。"
    try:
        parsed = urlsplit(value)
        host, port = parsed.hostname, parsed.port
    except ValueError as exc:
        raise ValueError(error) from exc
    if (parsed.scheme not in ("http", "https") or not host or parsed.username is not None
            or parsed.path not in ("", "/") or port == 0 or parsed.netloc.endswith(":")
            or re.search(r"[\s\\?#\x00-\x1f\x7f]", value)
            or not re.fullmatch(r"[a-zA-Z0-9.:%-]+", host)):
        raise ValueError(error)
    authority = f"[{host}]" if ":" in host else host
    default_port = 443 if parsed.scheme == "https" else 80
    if port is not None and port != default_port:
        authority = f"{authority}:{port}"
    return f"{parsed.scheme}://{authority}"


@dataclass(frozen=True)
class Settings:
    database_url: str
    repository_roots: tuple[Path, ...]
    session_seconds: int = 8 * 60 * 60
    secure_cookies: bool | None = None
    frontend_dist: Path = ROOT / "frontend" / "dist"
    llm_provider: str = "openai_compatible"
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"
    mode: str = "local"
    public_url: str = ""

    def __post_init__(self):
        if self.mode not in ("local", "server"):
            raise ValueError("IMPACT_MODE 必须为 local 或 server。")
        if self.mode == "server" and not self.public_url:
            raise ValueError("server 模式必须配置 IMPACT_PUBLIC_URL。")
        if self.public_url:
            object.__setattr__(self, "public_url", public_origin(self.public_url))
        if self.secure_cookies is None:
            object.__setattr__(self, "secure_cookies", self.mode == "server" and self.public_url.startswith("https://"))

    @classmethod
    def from_env(cls, env_file: Path | None = None):
        dotenv_path = env_file if env_file is not None else ROOT / ".env"
        if dotenv_path.is_file():
            load_dotenv(dotenv_path, override=False)
        mode = os.environ.get("IMPACT_MODE", "local").strip().lower()
        if mode not in ("local", "server"):
            raise ValueError("IMPACT_MODE 必须为 local 或 server。")
        instance = ROOT / "data" / mode
        default_roots = instance / "repositories" if mode == "server" else instance
        roots = os.environ.get("IMPACT_REPOSITORY_ROOTS", str(default_roots))
        default_database = f"sqlite:///{instance / 'impacttrace.db'}"
        database_url = os.environ.get("IMPACT_DATABASE_URL") or default_database
        secure_cookies = os.environ.get("IMPACT_SECURE_COOKIES")
        if secure_cookies not in (None, "", "0", "1"):
            raise ValueError("IMPACT_SECURE_COOKIES 必须为 0 或 1。")
        settings = cls(
            database_url=database_url,
            repository_roots=tuple(Path(p).resolve() for p in roots.split(os.pathsep) if p.strip()),
            secure_cookies=None if not secure_cookies else secure_cookies == "1",
            llm_provider=os.environ.get("IMPACT_LLM_PROVIDER", "openai_compatible").strip() or "openai_compatible",
            llm_base_url=os.environ.get("IMPACT_LLM_BASE_URL", "https://api.deepseek.com/v1").strip(),
            llm_api_key=os.environ.get("IMPACT_LLM_API_KEY", "").strip(),
            llm_model=os.environ.get("IMPACT_LLM_MODEL", "deepseek-chat").strip() or "deepseek-chat",
            mode=mode,
            public_url=os.environ.get("IMPACT_PUBLIC_URL", "").strip(),
        )
        if database_url == default_database:
            instance.mkdir(parents=True, exist_ok=True)
        if roots == str(default_roots):
            default_roots.mkdir(parents=True, exist_ok=True)
        return settings
