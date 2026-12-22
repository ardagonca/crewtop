"""Tests for vendored Three.js assets and their serving/auth contracts."""

import re
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

from crewtop.web.server import Hub, make_app

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "crewtop/web/static"
VENDOR = STATIC / "vendor"


def test_vendor_files_and_relative_imports():
    js_files = list(VENDOR.glob("*.js"))
    assert js_files, "expected vendored JS file(s)"
    assert (VENDOR / "LICENSE.txt").is_file()
    for f in js_files:
        text = f.read_text(encoding="utf-8")
        for imp in re.findall(r"""(?:from|import)\s+['"](\./[^'"]+)['"]""", text):
            assert (VENDOR / imp).is_file(), f"missing relative import {imp} in {f.name}"


async def test_vendor_served_with_js_content_type_behind_auth(tmp_path):
    hub = Hub(demo=True, store=tmp_path)
    app = make_app(hub, "tok", 8000)
    hdrs = {"Host": "127.0.0.1:8000"}
    async with TestClient(TestServer(app)) as c:
        for f in VENDOR.glob("*.js"):
            r_unauth = await c.get(f"/vendor/{f.name}", headers=hdrs)
            assert r_unauth.status == 401
        await c.get("/?t=tok", headers=hdrs)
        for f in VENDOR.glob("*.js"):
            r = await c.get(f"/vendor/{f.name}", headers=hdrs)
            assert r.status == 200
            assert "javascript" in r.headers.get("Content-Type", "").lower()


def test_index_does_not_load_vendor_at_startup():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "vendor/" not in html and "three." not in html
