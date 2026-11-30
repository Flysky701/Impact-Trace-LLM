"""Initialize the database or provision an account with an interactive password."""
import argparse
from functools import lru_cache
from getpass import getpass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .config import ROOT, Settings
from .models import User, database
from .security import PASSWORDS


DEMO_PASSWORD = "12345678"
DEMO_ROLES = ("developer", "reviewer", "admin")
USER_ROLES = ("admin", "user", "developer", "reviewer")


@lru_cache(maxsize=8)
def uses_demo_password(password_hash: str) -> bool:
    return PASSWORDS.verify(DEMO_PASSWORD, password_hash)


def bootstrap(settings=None, credential_file: Path | None = None):
    settings = settings or Settings.from_env()
    engine, sessions = database(settings.database_url)
    if settings.mode == "server":
        engine.dispose()
        return 0, None
    credential_file = credential_file or ROOT / "data/local/demo-credentials.txt"
    created = []
    try:
        with sessions() as db:
            if db.bind.dialect.name == "sqlite":
                db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            for name in ("admin", "developer", "reviewer"):
                if db.scalar(select(User).where(User.username == name)):
                    continue
                db.add(User(username=name, role=name, password_hash=PASSWORDS.hash(DEMO_PASSWORD)))
                created.append((name, DEMO_PASSWORD))
            if created:
                credential_file.parent.mkdir(parents=True, exist_ok=True)
                with credential_file.open("a", encoding="utf-8") as output:
                    output.write("\n".join(f"{name}: {password}" for name, password in created) + "\n")
                db.commit()
    finally:
        engine.dispose()
    return len(created), credential_file


def create_user(username: str, password: str, role: str, settings=None):
    name = username.strip()
    if role not in USER_ROLES:
        raise ValueError("账号角色必须为 admin、user、developer 或 reviewer。")
    if not name or len(name) > 80:
        raise ValueError("请输入 1 至 80 个字符的账号名称。")
    if role == "admin" and name in ("developer", "reviewer"):
        raise ValueError("请使用独立的管理员账号名称，长度为 1 至 80 个字符。")
    if not password.strip() or not 8 <= len(password) <= 256:
        raise ValueError("请输入 8 至 256 个字符的密码。")
    settings = settings or Settings.from_env()
    if settings.mode == "server" and password == DEMO_PASSWORD:
        raise ValueError("服务器模式禁止使用演示密码。")
    engine, sessions = database(settings.database_url)
    try:
        with sessions() as db:
            db.add(User(username=name, password_hash=PASSWORDS.hash(password), role=role))
            db.commit()
    except IntegrityError as exc:
        raise ValueError("账号名称已被使用，请选择新的名称。") from exc
    finally:
        engine.dispose()


def create_admin(username: str, password: str, settings=None):
    create_user(username, password, "admin", settings)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    account = parser.add_mutually_exclusive_group()
    account.add_argument("--create-admin", metavar="USERNAME", help="Create a dedicated system administrator")
    account.add_argument("--create-user", metavar="USERNAME", help="Create an account with the specified role")
    parser.add_argument("--role", choices=USER_ROLES)
    args = parser.parse_args()
    if (args.create_user is not None) != bool(args.role):
        parser.error("--create-user and --role must be used together.")
    if args.create_admin is None and args.create_user is None:
        count, path = bootstrap()
        print(f"Created {count} demo accounts. Credentials: {path}" if path else "Server database initialized.")
    else:
        password = getpass("New account password: ")
        if password != getpass("Confirm account password: "):
            parser.exit(1, "Passwords do not match.\n")
        try:
            if args.create_user is not None:
                create_user(args.create_user, password, args.role)
            else:
                create_admin(args.create_admin, password)
        except ValueError as exc:
            parser.exit(1, f"{exc}\n")
        print("Account created.")
