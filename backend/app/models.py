from sqlalchemy import CheckConstraint, Float, ForeignKey, String, Text, UniqueConstraint, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    password_hash: Mapped[str]
    role: Mapped[str] = mapped_column(String(20))


class LoginSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[int]


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(default="")
    repository_path: Mapped[str]
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[int]


class ProjectMember(Base):
    __tablename__ = "project_members"
    __table_args__ = (CheckConstraint("access_level IN ('maintainer', 'collaborator', 'viewer')"),)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)
    access_level: Mapped[str] = mapped_column(String(20), default="collaborator")
    created_at: Mapped[int] = mapped_column(default=0)


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[int] = mapped_column(default=0)


class ModelBudget(Base):
    __tablename__ = "model_budgets"
    key_digest: Mapped[str] = mapped_column(primary_key=True)
    limit_microusd: Mapped[int]
    used_microusd: Mapped[int] = mapped_column(default=0)


class RepoOverview(Base):
    __tablename__ = "repo_overviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    revision: Mapped[str] = mapped_column(String(64))
    language: Mapped[str] = mapped_column(String(40))
    source_mode: Mapped[str] = mapped_column(String(30), default="heuristic")
    model_name: Mapped[str] = mapped_column(String(100), default="")
    overview_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[int]


class RepoTopologyCache(Base):
    __tablename__ = "repo_topologies"
    __table_args__ = (UniqueConstraint("project_id", "revision"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    revision: Mapped[str] = mapped_column(String(64))
    topology_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[int]


class CoverageReport(Base):
    __tablename__ = "coverage_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    revision: Mapped[str] = mapped_column(String(64), index=True)
    source_name: Mapped[str] = mapped_column(String(120), default="")
    format: Mapped[str] = mapped_column(String(30))
    scope: Mapped[str] = mapped_column(String(200), default="full")
    collected_at: Mapped[str] = mapped_column(String(64), default="")
    line_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    branch_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    lines_covered: Mapped[int] = mapped_column(default=0)
    lines_valid: Mapped[int] = mapped_column(default=0)
    branches_covered: Mapped[int] = mapped_column(default=0)
    branches_valid: Mapped[int] = mapped_column(default=0)
    file_count: Mapped[int] = mapped_column(default=0)
    payload_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[int]


class AnalysisTask(Base):
    __tablename__ = "analysis_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    parent_task_id: Mapped[int | None] = mapped_column(ForeignKey("analysis_tasks.id"), nullable=True, default=None)
    task_type: Mapped[str] = mapped_column(String(30), default="commit_compare")
    title: Mapped[str] = mapped_column(String(200))
    user_prompt: Mapped[str] = mapped_column(Text, default="")
    raw_log: Mapped[str] = mapped_column(Text, default="")
    raw_log_source: Mapped[str] = mapped_column(String(200), default="", server_default="")
    missing_stages: Mapped[str] = mapped_column(Text, default="", server_default="")
    base_ref: Mapped[str] = mapped_column(String(100))
    head_ref: Mapped[str] = mapped_column(String(100))
    base_sha: Mapped[str] = mapped_column(String(64))
    head_sha: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(30), default="completed")
    error_message: Mapped[str] = mapped_column(Text, default="", server_default="")
    llm_status: Mapped[str] = mapped_column(String(30), default="not_requested")
    llm_meta_json: Mapped[str] = mapped_column(Text, default="{}", server_default="{}")
    result_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[int]


class ReviewRecord(Base):
    __tablename__ = "review_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("analysis_tasks.id"))
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    verdict: Mapped[str] = mapped_column(String(30))
    comment: Mapped[str] = mapped_column(Text)
    test_status: Mapped[str] = mapped_column(String(30), default="not_run")
    test_notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[int]


class MaintenanceNote(Base):
    __tablename__ = "maintenance_notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    target_type: Mapped[str] = mapped_column(String(30), default="module")
    target_key: Mapped[str] = mapped_column(String(300))
    target_label: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30), default="pitfall")
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    file_path: Mapped[str] = mapped_column(String(500), default="", server_default="")
    line_number: Mapped[int] = mapped_column(default=0, server_default="0")
    task_id: Mapped[int | None] = mapped_column(ForeignKey("analysis_tasks.id"), nullable=True, default=None)
    resolved: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[int]


class ChatThread(Base):
    __tablename__ = "chat_threads"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200), default="默认对话")
    created_at: Mapped[int]
    updated_at: Mapped[int]


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    thread_id: Mapped[int] = mapped_column(ForeignKey("chat_threads.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    meta_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[int]


def database(url):
    parsed = make_url(url)
    sqlite = parsed.get_backend_name() == "sqlite"
    kwargs = {"connect_args": {"check_same_thread": False}} if sqlite else {}
    if sqlite and parsed.database in (None, "", ":memory:"):
        kwargs["poolclass"] = StaticPool
    engine = create_engine(parsed, **kwargs)

    if sqlite:
        @event.listens_for(engine, "connect")
        def foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        with engine.begin() as connection:
            # Serialize startup across processes so each column is added at most once.
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            Base.metadata.create_all(connection)
            columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(maintenance_notes)")}
            for name, definition in (
                ("file_path", "VARCHAR(500) NOT NULL DEFAULT ''"),
                ("line_number", "INTEGER NOT NULL DEFAULT 0"),
                ("task_id", "INTEGER REFERENCES analysis_tasks (id) DEFAULT NULL"),
            ):
                if name not in columns:
                    connection.exec_driver_sql(f"ALTER TABLE maintenance_notes ADD COLUMN {name} {definition}")
            columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(analysis_tasks)")}
            for name, definition in (
                ("parent_task_id", "INTEGER REFERENCES analysis_tasks (id) DEFAULT NULL"),
                ("error_message", "TEXT NOT NULL DEFAULT ''"),
                ("llm_meta_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("raw_log_source", "VARCHAR(200) NOT NULL DEFAULT ''"),
                ("missing_stages", "TEXT NOT NULL DEFAULT ''"),
            ):
                if name not in columns:
                    connection.exec_driver_sql(f"ALTER TABLE analysis_tasks ADD COLUMN {name} {definition}")
    else:
        Base.metadata.create_all(engine)
    return engine, sessionmaker(engine, expire_on_commit=False)
