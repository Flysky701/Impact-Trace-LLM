import re
import sqlite3
import sys
from pathlib import Path

from fastapi import HTTPException, Request, Response

from app import git_service, topology_builder
from app.bootstrap import DEMO_PASSWORD, bootstrap
from app.config import Settings
from app.main import AnalysisInput, Credentials, ReviewInput, create_app


repo, scratch = (Path(value) for value in sys.argv[1:])
scratch.mkdir(parents=True, exist_ok=True)
settings = Settings(f"sqlite:///{scratch / 'check.db'}", (scratch,))
app = create_app(settings)
schema = app.openapi()
project = schema["components"]["schemas"]["ProjectInput"]
assert project["properties"]["name"]["minLength"] == 1
assert project["properties"]["name"]["maxLength"] == 100
assert project["properties"]["description"]["maxLength"] == 2000
assert project["properties"]["description"]["default"] == ""
prefix = "/api/projects/{project_id}"
commits = {p["name"]: p for p in schema["paths"][prefix + "/commits"]["get"]["parameters"]}
assert [commits["limit"]["schema"][k] for k in ("minimum", "maximum", "default")] == [1, 50, 20]
files = {p["name"]: p for p in schema["paths"][prefix + "/files"]["get"]["parameters"]}
assert files["revision"]["required"]
assert [files["limit"]["schema"][k] for k in ("minimum", "maximum", "default")] == [1, 5000, 1000]
assert schema["components"]["schemas"]["HTTPValidationError"]["properties"]["detail"]["type"] == "array"
print("A01–A04, A06: project and query bounds match actual OpenAPI. Validation detail is an array.")

revision = "76d21d26c682e1ca6ca25bd8e81edf9f609ac52f"
tree = git_service.tree(repo, revision, limit=4)
assert set(tree) == {"revision", "files", "truncated"}
assert set(tree["files"][0]) == {"path", "oid"}
topology = topology_builder.build_topology(repo, "TinyDB", revision)
assert {"l1", "l2", "l3", "dataGraph"} <= set(topology)
assert {"nodes", "edges"} == set(topology["l1"])
print("A07–A08: TinyDB response fields", sorted(tree["files"][0]), sorted(topology))

docs = Path("../docs/api.md").read_text(encoding="utf-8")
login_example = docs.split("# 1. 登录", 1)[1].split("# 2. 当前用户", 1)[0]
headers = [
    (k.lower().encode(), v.encode())
    for k, v in (value.split(": ", 1) for value in re.findall(r"-H '([^']+)'", login_example))
]
assert (b"x-requested-with", b"ImpactTrace") in headers
dispatch = next(m.kwargs["dispatch"] for m in app.user_middleware if "dispatch" in m.kwargs)
login = next(r.endpoint for r in app.routes if r.path == "/api/auth/login")


async def login_with(request_headers):
    request = Request({
        "type": "http", "method": "POST", "path": "/api/auth/login",
        "headers": request_headers, "scheme": "http", "server": ("127.0.0.1", 8765),
    })

    async def handle(req):
        response = Response()
        with app.state.sessions() as db:
            try:
                user = login(Credentials(username="developer", password=DEMO_PASSWORD), req, response, db)
                assert user["username"] == "developer"
            except HTTPException as exc:
                return Response(status_code=exc.status_code)
        return response

    return await dispatch(request, handle)


def execute_login(request_headers):
    coroutine = login_with(request_headers)
    try:
        coroutine.send(None)
    except StopIteration as finished:
        return finished.value
    finally:
        coroutine.close()
    raise AssertionError("Unexpected asynchronous I/O")


initial_status = execute_login(headers).status_code
assert initial_status == (200 if (scratch / "credentials.txt").exists() else 401)
bootstrap(settings, scratch / "credentials.txt")
assert execute_login([]).status_code == 403
response = execute_login(headers)
cookie = response.headers["set-cookie"].lower()
assert response.status_code == 200 and "httponly" in cookie and "samesite=strict" in cookie
print(f"A05, A09–A10: initial login {initial_status}; after bootstrap 200 plus cookie, missing write header 403.")

assert AnalysisInput(task_type="pull_request", title="演示审阅", base_ref="main", head_ref="feature/demo").head_ref
assert ReviewInput(verdict="attention", comment="checked", test_status="not_run").verdict == "attention"
route = next(r for r in app.routes if r.path == prefix + "/overview/generate")
assert "project_access" in {dep.call.__name__ for dep in route.dependant.dependencies}
with sqlite3.connect(":memory:") as db:
    print("Python SQLite", db.execute("select sqlite_version()").fetchone()[0])
print("A11–A12, A15: supplied values accepted; overview uses project access dependency.")
print("A13–A14, A16: verification by source inspection is recorded in document-audit.md.")
