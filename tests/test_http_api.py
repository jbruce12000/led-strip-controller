"""HTTP API coverage for the split web simulator."""

import importlib
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def server(tmp_path):
    os.environ["PIXELFX_DB"] = str(tmp_path / "lights.db")
    ws = importlib.reload(importlib.import_module("scripts.controller"))
    ws.init_db()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), ws.Handler)
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    yield ws, f"http://127.0.0.1:{httpd.server_port}"
    ws.SIM.stop_current()
    deadline = time.time() + 2
    while time.time() < deadline and ws.SIM.running:
        time.sleep(0.01)
    httpd.shutdown()
    httpd.server_close()
    thread.join(2)


def request(base, method, path, body=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode("utf-8") if body is not None else None)
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as res:
            status = res.status
            text = res.read().decode("utf-8")
            ctype = res.headers.get("Content-Type", "")
    except urllib.error.HTTPError as err:
        status = err.code
        text = err.read().decode("utf-8")
        ctype = err.headers.get("Content-Type", "")
    payload = json.loads(text) if "application/json" in ctype else text
    return status, payload


def test_static_and_metadata_routes(server):
    ws, base = server

    status, html = request(base, "GET", "/")
    assert status == 200 and html == ws.HTML

    status, data = request(base, "GET", "/effects")
    assert status == 200 and "blink" in data["effects"]

    status, data = request(base, "GET", "/effect-params?effect=blink")
    assert status == 200 and data["effect"] == "blink"
    assert {f["name"] for f in data["params"]["fields"]} >= {"color", "times"}

    status, data = request(base, "GET", "/themes")
    assert status == 200 and data["default"] in {t["id"] for t in data["themes"]}

    for path in ("/health", "/healthz", "/api/health"):
        assert request(base, "GET", path) == (200, {"status": "ok"})

    status, data = request(base, "GET", "/controllers/status")
    assert status == 200 and isinstance(data["controllers"], list)
    assert request(base, "GET", "/strips/status") == (200, data)

    assert request(base, "GET", "/sequences/export") == (200, {"sequences": []})
    status, text = request(base, "GET", "/does-not-exist")
    assert status == 404 and text == "Not found"


def test_sequence_crud_and_bulk_routes(server):
    _, base = server
    item = {"kind": "effect", "effect": "clear", "theme": "classic", "cycles": 1}

    assert request(base, "GET", "/sequences") == (200, {"sequences": []})
    assert request(base, "GET", "/sequences?id=not-an-id")[0] == 400
    assert request(base, "GET", "/sequences?id=999")[0] == 404

    status, data = request(base, "POST", "/sequences", {"name": "A", "repeat_count": 1, "items": [item]})
    assert status == 200 and data["sequence"]["name"] == "A"
    seq_id = data["sequence"]["id"]

    assert request(base, "GET", f"/sequence?id={seq_id}")[1]["sequence"]["id"] == seq_id

    status, data = request(base, "PUT", f"/sequences?id={seq_id}", {"name": "A2", "repeat_count": 2, "items": [item]})
    assert status == 200 and data["sequence"]["name"] == "A2"
    assert request(base, "PUT", "/sequences?id=bad", {})[0] == 400
    assert request(base, "PUT", "/sequences?id=999", {})[0] == 404

    status, data = request(base, "POST", f"/sequences?id={seq_id}", {"name": "A3", "repeat_count": 3, "items": [item]})
    assert status == 200 and data["sequence"]["name"] == "A3"

    # invalid JSON body -> default sequence; self-reference -> 400
    assert request(base, "POST", "/sequences", raw=b"not json")[1]["sequence"]["name"] == "Untitled sequence"
    status, data = request(base, "POST", f"/sequences?id={seq_id}",
                           {"name": "Loop", "items": [{"kind": "sequence", "sequence_id": seq_id}]})
    assert status == 400 and "cannot include itself" in data["error"]

    status, data = request(base, "POST", "/sequences", {"name": "B", "repeat_count": 0, "items": [item]})
    seq_b = data["sequence"]["id"]
    assert request(base, "POST", "/sequences/reorder", {"ids": [seq_b, seq_id]})[1]["sequences"][0]["id"] == seq_b

    status, data = request(base, "POST", "/sequences/export", {})[0], None
    assert status == 404  # export is GET-only

    _, exported = request(base, "GET", "/sequences/export")
    status, data = request(base, "POST", "/sequences/import", exported)
    assert status == 200 and data["imported"] == len(exported["sequences"])
    bad = {"sequences": [
        {"id": 1000, "name": "X", "items": [{"kind": "sequence", "sequence_id": 1001}]},
        {"id": 1001, "name": "Y", "items": [{"kind": "sequence", "sequence_id": 1000}]},
    ]}
    assert request(base, "POST", "/sequences/import", bad)[0] == 400

    assert request(base, "DELETE", "/sequences?id=bad")[0] == 400
    assert request(base, "DELETE", "/sequences?id=999")[0] == 404
    assert request(base, "DELETE", f"/sequences?id={seq_id}") == (200, {"deleted": True, "id": seq_id})


def test_group_and_strip_crud_routes(server):
    _, base = server

    assert request(base, "GET", "/groups") == (200, {"groups": []})
    assert request(base, "GET", "/groups?id=abc")[0] == 400
    assert request(base, "GET", "/groups?id=999")[0] == 404
    assert request(base, "POST", "/groups", raw=b"not json")[1]["group"]["name"] == "New group"

    status, data = request(base, "POST", "/groups", {"name": "G1"})
    assert status == 200 and data["group"]["name"] == "G1"
    group_id = data["group"]["id"]
    assert request(base, "GET", f"/group?id={group_id}")[1]["group"]["id"] == group_id

    assert request(base, "PUT", f"/groups?id={group_id}", {"name": "G2"})[1]["group"]["name"] == "G2"
    assert request(base, "POST", f"/groups?id={group_id}", {"name": "G3"})[1]["group"]["name"] == "G3"
    assert request(base, "PUT", "/groups?id=bad", {})[0] == 400
    assert request(base, "PUT", "/groups?id=999", {})[0] == 404
    assert request(base, "DELETE", "/groups?id=bad")[0] == 400
    assert request(base, "DELETE", "/groups?id=999")[0] == 404
    assert request(base, "DELETE", f"/groups?id={group_id}") == (200, {"deleted": True, "id": group_id})

    assert request(base, "GET", "/strips") == (200, {"strips": [], "active": None})
    assert request(base, "GET", "/strips?id=abc")[0] == 400
    assert request(base, "GET", "/strips?id=999")[0] == 404
    assert request(base, "POST", "/strips", raw=b"not json")[1]["strip"]["name"] == "Main strip"

    status, data = request(base, "POST", "/strips", {"name": "S1", "num_pixels": 8})
    assert status == 200 and data["strip"]["num_pixels"] == 8
    strip_id = data["strip"]["id"]
    assert request(base, "GET", f"/strip?id={strip_id}")[1]["strip"]["id"] == strip_id

    assert request(base, "PUT", f"/strips?id={strip_id}", {"name": "S2"})[1]["strip"]["name"] == "S2"
    assert request(base, "POST", f"/strips?id={strip_id}", {"name": "S3"})[1]["strip"]["name"] == "S3"
    assert request(base, "PUT", "/strips?id=bad", {})[0] == 400
    assert request(base, "PUT", "/strips?id=999", {})[0] == 404
    assert request(base, "DELETE", "/strips?id=bad")[0] == 400
    assert request(base, "DELETE", "/strips?id=999")[0] == 404

    assert request(base, "POST", "/strips/active", {})[0] == 400
    assert request(base, "POST", "/strips/active?id=999", {})[0] == 404
    status, data = request(base, "POST", "/strips/active", {"id": strip_id})
    assert status == 200 and data["strip"]["is_active"] is True
    assert request(base, "GET", "/strips")[1]["active"]["id"] == strip_id

    assert request(base, "DELETE", f"/strips?id={strip_id}") == (200, {"deleted": True, "id": strip_id})


def test_run_and_run_sequence_routes(server):
    ws, base = server
    strip = ws.save_strip({"name": "Sim", "pin": "D18", "num_pixels": 5, "is_active": True})
    seq = ws.save_sequence({
        "name": "Quick",
        "repeat_count": 1,
        "items": [{"kind": "effect", "effect": "blink", "cycles": 1,
                   "params": {"times": 1, "on_time": 0.001, "off_time": 0.001}}],
    })
    group = ws.save_group({"name": "G", "sequence_id": seq["id"], "strip_ids": [strip["id"]]})

    status, data = request(base, "GET", "/run?effect=clear&n=4&theme=unknown")
    assert status == 200 and data == {"started": True, "effect": "clear", "n": 4, "theme": "classic"}

    status, data = request(base, "POST", "/run", {
        "effect": "blink", "n": "not-a-number", "theme": "bad", "strip_id": "bad",
        "params": {"times": 1, "on_time": 0.001, "off_time": 0.001},
    })
    assert status == 200 and data["started"] is True and data["n"] == 100 and data["theme"] == "classic"

    assert request(base, "POST", "/run", {"effect": "blink", "n": 5, "params": {}})[1]["started"] is True
    assert request(base, "POST", "/stop") == (200, {"stopped": True})

    status, data = request(base, "POST", "/run-sequence", {"group_id": group["id"], "n": 5})
    assert status == 200 and data["started"] is True and data["group"] == "G" and data["sequence"] == "Quick"
    assert request(base, "POST", "/run-sequence", {"group_id": 999})[0] == 404
    assert request(base, "POST", "/stop") == (200, {"stopped": True})

    status, data = request(base, "POST", "/run-sequence", {"id": seq["id"], "n": 5})
    assert status == 200 and data["started"] is True and data["preview"] is True
    assert request(base, "POST", "/stop") == (200, {"stopped": True})

    status, data = request(base, "GET", f"/run-sequence?id={seq['id']}&n=bad")
    assert status == 200 and data["started"] is True and data["n"] == 100
    assert request(base, "POST", "/stop") == (200, {"stopped": True})

    inline = {"name": "Inline", "items": seq["items"]}
    status, data = request(base, "POST", "/run-sequence", inline)
    assert status == 200 and data["started"] is True and data["sequence"] == "Inline"
    assert request(base, "POST", "/stop") == (200, {"stopped": True})

    assert request(base, "POST", "/run-sequence", {})[0] == 400
    assert request(base, "POST", "/run-sequence", {"id": 999})[0] == 404
    assert request(base, "POST", "/run-sequence", {"id": "bad"})[0] == 404


def test_hardware_test_route(server):
    ws, base = server
    calls = []
    ws.hardware.test_hardware = lambda strip_id: calls.append(strip_id) or {"ok": True, "backend": "fake"}
    assert request(base, "POST", "/hardware/test", {"id": "3"}) == (200, {"ok": True, "backend": "fake"})
    assert calls == [3]
    assert request(base, "POST", "/hardware/test?id=4", {}) == (200, {"ok": True, "backend": "fake"})
    assert calls == [3, 4]
    assert request(base, "POST", "/hardware/test", {}) == (200, {"ok": True, "backend": "fake"})
    assert calls == [3, 4, None]
    assert request(base, "POST", "/hardware/test", {"id": "bad"})[0] == 400

    def fail(_strip_id):
        raise RuntimeError("no device")

    ws.hardware.test_hardware = fail
    assert request(base, "POST", "/hardware/test", {}) == (400, {"error": "no device"})


def test_theme_editor_routes(server):
    ws, base = server

    status, data = request(base, "GET", "/themes")
    assert status == 200
    assert data["default"] == "classic"
    assert set(ws.BUILTIN_THEMES) <= {t["id"] for t in data["themes"]}
    assert all(t["is_builtin"] for t in data["themes"])

    status, data = request(base, "POST", "/themes", {
        "label": "Sunset Glow", "primary": "#ff5500", "secondary": [255, 200, 0],
        "palette": ["#ff5500", "#ffc800", "#c400ff"],
    })
    assert status == 200
    theme = data["theme"]
    assert theme["id"] == "sunset_glow" and theme["is_builtin"] is False
    assert theme["primary"] == [255, 85, 0]
    assert "sunset_glow" in ws.THEMES

    assert request(base, "GET", "/themes?id=sunset_glow")[1]["theme"] == theme
    assert request(base, "GET", "/themes?id=missing")[0] == 404

    status, data = request(base, "PUT", "/themes?id=sunset_glow", {"label": "Sunset Glow 2", "primary": "#001122"})
    assert status == 200 and data["theme"]["label"] == "Sunset Glow 2"
    assert data["theme"]["primary"] == [0, 17, 34]
    assert request(base, "PUT", "/themes?id=missing", {})[0] == 404

    # Custom themes are usable immediately via /run and sequence items.
    status, data = request(base, "POST", "/run", {"effect": "clear", "n": 4, "theme": "sunset_glow"})
    assert status == 200 and data["started"] is True and data["theme"] == "sunset_glow"
    assert request(base, "POST", "/stop") == (200, {"stopped": True})

    assert request(base, "DELETE", "/themes?id=classic")[0] == 400
    assert request(base, "DELETE", "/themes?id=missing")[0] == 404
    assert request(base, "DELETE", "/themes?id=sunset_glow") == (200, {"deleted": True, "id": "sunset_glow"})
    assert "sunset_glow" not in ws.THEMES

    status, data = request(base, "PUT", "/themes?id=ocean", {"label": "Changed Ocean"})
    assert status == 200 and data["theme"]["label"] == "Changed Ocean"
    status, data = request(base, "POST", "/themes/reset", {"id": "ocean"})
    assert status == 200 and data["theme"]["label"] == ws.BUILTIN_THEMES["ocean"]["label"]
    assert request(base, "POST", "/themes/reset", {"id": "missing"})[0] == 404


def test_random_theme_routes(server):
    ws, base = server
    before = len(ws.list_themes())

    # Preview-only shuffle: no DB row created, locked colors preserved.
    status, data = request(base, "POST", "/themes/random", {
        "method": "split-complementary",
        "locked": ["#ff0000", None, None, None, None],
        "save": False,
    })
    assert status == 200
    preview = data["theme"]
    assert "id" not in preview
    assert preview["palette"][0] == [255, 0, 0]
    assert len(preview["palette"]) == 5
    assert len(preview["palette_alt"]) >= 6
    assert len(ws.list_themes()) == before

    # Persisted random theme is immediately usable.
    status, data = request(base, "POST", "/themes/random", {
        "method": "triadic",
        "locked": [None, "#00ff00", None, None, None],
        "label": "Lucky Triad",
    })
    assert status == 200
    theme = data["theme"]
    assert theme["label"] == "Lucky Triad"
    assert theme["is_builtin"] is False
    assert theme["palette"][1] == [0, 255, 0]
    assert theme["id"] in ws.THEMES
    assert len(ws.list_themes()) == before + 1
    assert request(base, "GET", f"/themes?id={theme['id']}")[1]["theme"] == theme
    assert request(base, "POST", "/run", {
        "effect": "clear", "n": 4, "theme": theme["id"],
    })[1]["theme"] == theme["id"]
    assert request(base, "POST", "/stop") == (200, {"stopped": True})

    # Unknown harmonies fall back to AUTO; invalid counts are clamped.
    status, data = request(base, "POST", "/themes/random", {
        "method": "unknown", "count": 3, "save": False,
    })
    assert status == 200 and len(data["theme"]["palette"]) == 3
