"""The checks that a build goes through before anybody downloads it, and the workflow that publishes it.

Synthetic data only. Run:  cd helper && pytest -q tests/test_packaging.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "helper" / "packaging"))
import check_build  # noqa: E402

PAGE = '<link href="./favicon.svg"><script src="/assets/a.js"></script><link href="/assets/a.css"><div id="unbubble"></div>'
WHOLE = {"/": ("text/html", PAGE), "/assets/a.js": ("text/javascript", "run()"), "/assets/a.css": ("text/css", "a{}"),
         "/status": ("application/json", json.dumps({"app": "Unbubble", "version": "1.0"}))}


@contextmanager
def serving(files: dict[str, tuple[str, str]], missing: int = 404):
    """With `missing` 200, what isn't there is answered with the page, as Unbubble 1.3.0 did at first."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            kind, body = files.get(self.path, files.get("/", ("text/html", "")))
            self.send_response(200 if self.path in files else missing)
            self.send_header("Content-Type", kind)
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()


def without(name: str) -> dict:
    return {k: v for k, v in WHOLE.items() if k != name}


def test_the_build_check_sees_a_missing_script_or_style():
    with serving(WHOLE) as port:
        check_build.check_window(port)
    for lost in ("/assets/a.js", "/assets/a.css"):
        for missing in (200, 404):
            with serving(without(lost), missing) as port, pytest.raises(AssertionError, match=lost):
                check_build.check_window(port)
    with serving({**WHOLE, "/": ("text/html", '<div id="unbubble"></div>')}) as port, pytest.raises(AssertionError, match="names only"):
        check_build.check_window(port)


def test_the_build_check_never_takes_another_unbubble_for_the_build(monkeypatch):
    with serving({"/status": ("application/json", '{"app": "Something"}')}) as other, serving(without("/status"), 200) as page, serving(WHOLE) as port:
        monkeypatch.setattr(check_build, "PORTS", (other, page))
        assert check_build.running() is None
        monkeypatch.setattr(check_build, "PORTS", (other, page, port))
        assert check_build.running() == (port, {"app": "Unbubble", "version": "1.0"})
        monkeypatch.setattr(sys, "argv", ["check_build.py", "Unbubble"])
        with pytest.raises(AssertionError, match=f"already answers on port {port}"):
            check_build.main()


def test_a_missing_part_of_the_page_isnt_answered_with_the_page(tmp_path, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    from unbubble import server

    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(PAGE, encoding="utf-8")
    (tmp_path / "assets/a.js").write_text("run()", encoding="utf-8")
    monkeypatch.setattr(server, "UI_DIR", tmp_path)

    async def go():
        async with TestClient(TestServer(server.build_app())) as client:
            answers = {}
            for path in ("/", "/library/1", "/assets/a.js", "/assets/gone.js", "/assets/../assets/gone.js"):
                async with client.get(path) as r:
                    answers[path] = r.status, await r.text()
            return answers

    a = asyncio.run(go())
    assert a["/"] == a["/library/1"] == (200, PAGE) and a["/assets/a.js"] == (200, "run()")
    assert a["/assets/gone.js"][0] == a["/assets/../assets/gone.js"][0] == 404


def test_only_the_job_that_publishes_can_change_the_repository():
    text = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    build, publish = text.split("\n  publish:\n")
    assert "\npermissions: { contents: read }\n" in build and "write" not in build and "persist-credentials: false" in build
    assert publish.startswith("    if: github.ref_type == 'tag'\n    needs: windows\n") and "permissions: { contents: write }" in publish
    assert "checkout" not in publish and " run:" not in publish  # nothing of the repository runs with that permission
