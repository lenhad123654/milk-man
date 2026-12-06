import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from milk_man.db.database import save_endpoints_to_file
from milk_man.discover import traffic
from milk_man.discover.openapi import import_openapi
from milk_man.discover.traffic import build_body, upstream_headers


def make_request(
    body: bytes = b"",
    headers: list[tuple[bytes, bytes]] | None = None,
) -> Request:
    request_headers = headers or []
    sent = False

    async def receive() -> dict:
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/users",
        "raw_path": b"/api/users",
        "query_string": b"page=1&page=2",
        "headers": request_headers,
        "scheme": "http",
        "server": ("127.0.0.1", 12345),
        "client": ("127.0.0.1", 54321),
    }
    return Request(scope, receive)


def test_build_body_extracts_json_payload():
    request = make_request(
        body=b'{"name": "Ada", "active": true}',
        headers=[(b"content-type", b"application/json")],
    )

    result = asyncio.run(build_body(request))

    assert result == {"page": ["1", "2"], "name": "Ada", "active": True}


def test_build_body_preserves_non_object_json_payload():
    request = make_request(
        body=b'["one", "two"]',
        headers=[(b"content-type", b"application/json")],
    )

    result = asyncio.run(build_body(request))

    assert result == {"page": ["1", "2"], "_json": ["one", "two"]}


def test_upstream_headers_remove_proxy_and_hop_by_hop_headers():
    request = make_request(
        headers=[
            (b"host", b"127.0.0.1:12345"),
            (b"content-length", b"3"),
            (b"connection", b"keep-alive"),
            (b"x-request-id", b"abc"),
        ]
    )

    result = upstream_headers(request)

    assert result == {"x-request-id": "abc"}


def test_get_listening_pid_linux_ss(monkeypatch):
    import subprocess

    from milk_man.discover import traffic

    # Simulate ss output
    def fake_run(cmd, **kwargs):
        if cmd[0] == "ss":
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout='LISTEN 0 128 127.0.0.1:12345 0.0.0.0:* users:(("python",pid=9988,fd=3))\n',
            )
        raise FileNotFoundError()

    monkeypatch.setattr(traffic, "_read_proxy_pid", lambda: None)
    monkeypatch.setattr(subprocess, "run", fake_run)

    pid = traffic._get_listening_pid(12345)
    assert pid == 9988


def test_get_listening_pid_macos_lsof(monkeypatch):
    import subprocess

    from milk_man.discover import traffic

    # ss not found, lsof returns process
    def fake_run(cmd, **kwargs):
        if cmd[0] == "ss":
            raise FileNotFoundError("ss not found on macOS")
        if cmd[0] == "lsof":
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout="COMMAND   PID USER   FD   TYPE DEVICE SIZE/OFF NODE NAME\npython3 7766 user    3u  IPv4 ... 0t0  TCP 127.0.0.1:12345 (LISTEN)\n",
            )
        raise FileNotFoundError()

    monkeypatch.setattr(traffic, "_read_proxy_pid", lambda: None)
    monkeypatch.setattr(subprocess, "run", fake_run)

    pid = traffic._get_listening_pid(12345)
    assert pid == 7766


def test_get_listening_pid_windows_netstat(monkeypatch):
    import subprocess

    from milk_man.discover import traffic

    # ss and lsof not found, netstat returns Windows connection
    def fake_run(cmd, **kwargs):
        if cmd[0] in ("ss", "lsof"):
            raise FileNotFoundError()
        if cmd[0] == "netstat":
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout="  TCP    127.0.0.1:12345        0.0.0.0:0              LISTENING       5544\n",
            )
        raise FileNotFoundError()

    monkeypatch.setattr(traffic, "_read_proxy_pid", lambda: None)
    monkeypatch.setattr(subprocess, "run", fake_run)

    pid = traffic._get_listening_pid(12345)
    assert pid == 5544


def test_get_listening_pid_pid_file_fallback(tmp_path, monkeypatch):
    from milk_man import work_path
    from milk_man.discover import traffic

    monkeypatch.setattr(work_path, "path", str(tmp_path))
    monkeypatch.setattr(traffic, "proxy_is_listening", lambda port: True)
    monkeypatch.setattr(traffic, "_is_process_alive", lambda pid: True)

    traffic._save_proxy_pid(1234)
    assert traffic._read_proxy_pid() == 1234
    assert traffic._get_listening_pid(traffic.proxy_port()) == 1234

    traffic._remove_proxy_pid()
    assert traffic._read_proxy_pid() is None


# --- Proxy end to end, in-process ---


@pytest.fixture
def proxy(fake_project: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """The real proxy app, forwarding to a fake backend that echoes the path it received."""

    def backend(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"echo_path": request.url.path})

    monkeypatch.setattr(
        traffic,
        "client",
        httpx.AsyncClient(
            transport=httpx.MockTransport(backend), base_url="http://backend"
        ),
    )
    return TestClient(traffic.app)


@pytest.fixture
def stored(
    read_endpoints: Callable[[], list[dict[str, Any]]],
) -> Callable[[], dict[tuple[str, str | None], dict[str, Any]]]:
    """Returns a helper mapping (route, method) to each stored record."""

    def _stored() -> dict[tuple[str, str | None], dict[str, Any]]:
        return {(r["route"], r["method"]): r for r in read_endpoints()}

    return _stored


def test_proxy_records_concrete_path_as_example_route(proxy, stored):
    save_endpoints_to_file(["/users/{user_id}"], method="GET")

    proxy.get("/users/42?token=secret")

    assert stored()[("/users/**var**", "GET")]["example_route"] == "/users/42"


def test_proxy_sets_no_example_route_on_fixed_routes(proxy, stored):
    save_endpoints_to_file(["/users/{user_id}", "/users/me"], method="GET")

    proxy.get("/users/me")

    assert stored()[("/users/me", "GET")]["example_route"] is None


def test_import_then_traffic_keeps_documented_and_observed_views_apart(
    proxy, stored, write_spec
):
    pet_schema = {"type": "object", "properties": {"name": {"type": "string"}}}
    import_openapi(
        write_spec(
            {
                "/pets/{petId}": {
                    "delete": {"responses": {"204": {"description": "gone"}}},
                    "put": {
                        "requestBody": {
                            "content": {"application/json": {"schema": pet_schema}}
                        },
                        "responses": {"200": {"description": "ok"}},
                    },
                }
            }
        )
    )

    proxy.put("/pets/7", json={"name": "Rex"})
    proxy.delete("/pets/7")

    records = stored()
    put = records[("/pets/**var**", "PUT")]
    assert put["body_schema"] == {
        "type": "object",
        "properties": {"name": {"type": "string"}},
    }
    assert put["body"] == {"name": "Rex"}
    assert put["response_body"] == {"echo_path": "/pets/7"}
    assert put["example_route"] == "/pets/7"

    delete = records[("/pets/**var**", "DELETE")]
    assert delete["documented_status"] == 204
    assert delete["response_status"] == 200
    assert delete["observed_by"] == {
        "source_code": False,
        "live_traffic": True,
        "imported": True,
    }


# --- Proxy response handling and recording safety ---


def _proxy_to(
    monkeypatch: pytest.MonkeyPatch, backend: Callable[[httpx.Request], httpx.Response]
) -> TestClient:
    monkeypatch.setattr(
        traffic,
        "client",
        httpx.AsyncClient(transport=httpx.MockTransport(backend), base_url="http://backend"),
    )
    return TestClient(traffic.app)


def test_corrupt_endpoints_file_does_not_break_proxied_response(
    fake_project, endpoints_file, monkeypatch
):
    endpoints_file.write_text("{not json", encoding="utf-8")

    def backend(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    response = _proxy_to(monkeypatch, backend).get("/health")

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_proxy_gzip_response_is_not_double_encoded(fake_project, monkeypatch):
    import gzip

    payload = b'{"message": "hello hello hello hello"}'

    def backend(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=gzip.compress(payload),
            headers={"content-encoding": "gzip", "content-type": "application/json"},
        )

    response = _proxy_to(monkeypatch, backend).get("/greeting")

    assert response.content == payload
    assert "content-encoding" not in response.headers
    assert response.headers["content-length"] == str(len(payload))
    assert response.headers["content-type"] == "application/json"


def test_proxy_keeps_repeated_set_cookie_headers(fake_project, monkeypatch):
    def backend(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers=[("set-cookie", "a=1; Path=/"), ("set-cookie", "b=2; Path=/")]
        )

    response = _proxy_to(monkeypatch, backend).get("/login")

    assert response.headers.get_list("set-cookie") == ["a=1; Path=/", "b=2; Path=/"]


@pytest.mark.parametrize(
    ("error", "status"),
    [(httpx.ConnectError("refused"), 502), (httpx.ReadTimeout("slow"), 504)],
)
def test_proxy_upstream_failure_returns_gateway_error(fake_project, monkeypatch, error, status):
    def backend(request: httpx.Request) -> httpx.Response:
        raise error

    response = _proxy_to(monkeypatch, backend).get("/anything")

    assert response.status_code == status


def test_proxy_forwards_query_without_rewriting_it(fake_project, monkeypatch):
    seen = []

    def backend(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200)

    client = _proxy_to(monkeypatch, backend)
    client.get("/search?next=http://testserver/x&q=1")

    assert seen == ["http://backend/search?next=http://testserver/x&q=1"]


def test_proxy_stores_secrets_redacted(fake_project, monkeypatch, stored):
    def backend(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"access_token": "eyJ.secret", "user": {"id": 1, "password": "x"}}
        )

    client = _proxy_to(monkeypatch, backend)
    client.post(
        "/login?api_key=abc&page=2",
        json={"username": "ada", "password": "hunter2", "author": "ada"},
    )

    record = stored()[("/login", "POST")]
    assert record["body"] == {
        "api_key": "[REDACTED]",
        "page": "2",
        "username": "ada",
        "password": "[REDACTED]",
        "author": "ada",
    }
    assert record["response_body"] == {
        "access_token": "[REDACTED]",
        "user": {"id": 1, "password": "[REDACTED]"},
    }
