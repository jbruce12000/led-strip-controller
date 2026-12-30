"""HTTP request handler for the browser simulator."""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

from . import config, db, hardware, simulator, themes, ui

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # quieter logs
        sys.stderr.write(fmt % args + "\n")

    def _send(self, code: int, content_type: str, body: bytes):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code: int, payload: dict):
        self._send(code, "application/json", json.dumps(payload).encode("utf-8"))

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b""
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    def _handle_sequences(self, method: str, parsed):
        params = parse_qs(parsed.query)
        id_raw = (params.get("id") or [None])[0]

        if method == "GET" and id_raw is None:
            self._send_json(200, {"sequences": db.list_sequences()})
            return True

        if method == "GET" and id_raw is not None:
            try:
                seq_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            seq = db.get_sequence(seq_id)
            if not seq:
                self._send_json(404, {"error": "Sequence not found"})
                return True
            self._send_json(200, {"sequence": seq})
            return True

        if method == "POST" and id_raw is None:
            data = self._read_json_body()
            try:
                seq = db.save_sequence(data, seq_id=None)
            except ValueError as e:
                self._send_json(400, {"error": str(e)})
                return True
            self._send_json(200, {"sequence": seq})
            return True

        if method in ("PUT", "POST") and id_raw is not None:
            try:
                seq_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            if not db.get_sequence(seq_id):
                self._send_json(404, {"error": "Sequence not found"})
                return True
            data = self._read_json_body()
            try:
                seq = db.save_sequence(data, seq_id=seq_id)
            except ValueError as e:
                self._send_json(400, {"error": str(e)})
                return True
            self._send_json(200, {"sequence": seq})
            return True

        if method == "DELETE" and id_raw is not None:
            try:
                seq_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            deleted = db.delete_sequence(seq_id)
            if not deleted:
                self._send_json(404, {"error": "Sequence not found"})
                return True
            self._send_json(200, {"deleted": True, "id": seq_id})
            return True

        return False

    def _handle_groups(self, method: str, parsed):
        params = parse_qs(parsed.query)
        id_raw = (params.get("id") or [None])[0]

        if method == "GET" and id_raw is None:
            self._send_json(200, {"groups": db.list_groups()})
            return True
        if method == "GET" and id_raw is not None:
            try:
                group_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            group = db.get_group(group_id)
            if not group:
                self._send_json(404, {"error": "Group not found"})
                return True
            self._send_json(200, {"group": group})
            return True
        if method == "POST" and id_raw is None:
            group = db.save_group(self._read_json_body(), group_id=None)
            self._send_json(200, {"group": group})
            return True
        if method in ("PUT", "POST") and id_raw is not None:
            try:
                group_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            if not db.get_group(group_id):
                self._send_json(404, {"error": "Group not found"})
                return True
            group = db.save_group(self._read_json_body(), group_id=group_id)
            self._send_json(200, {"group": group})
            return True
        if method == "DELETE" and id_raw is not None:
            try:
                group_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            if not db.delete_group(group_id):
                self._send_json(404, {"error": "Group not found"})
                return True
            self._send_json(200, {"deleted": True, "id": group_id})
            return True
        return False

    def _handle_strips(self, method: str, parsed):
        params = parse_qs(parsed.query)
        id_raw = (params.get("id") or [None])[0]

        if method == "GET" and id_raw is None:
            active = db.get_active_strip()
            self._send_json(200, {"strips": db.list_strips(), "active": active})
            return True

        if method == "GET" and id_raw is not None:
            try:
                strip_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            strip = db.get_strip(strip_id)
            if not strip:
                self._send_json(404, {"error": "Strip not found"})
                return True
            self._send_json(200, {"strip": strip})
            return True

        if method == "POST" and id_raw is None:
            strip = db.save_strip(self._read_json_body(), strip_id=None)
            self._send_json(200, {"strip": strip})
            return True

        if method in ("PUT", "POST") and id_raw is not None:
            try:
                strip_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            if not db.get_strip(strip_id):
                self._send_json(404, {"error": "Strip not found"})
                return True
            strip = db.save_strip(self._read_json_body(), strip_id=strip_id)
            self._send_json(200, {"strip": strip})
            return True

        if method == "DELETE" and id_raw is not None:
            try:
                strip_id = int(id_raw)
            except ValueError:
                self._send_json(400, {"error": "Invalid id"})
                return True
            deleted = db.delete_strip(strip_id)
            if not deleted:
                self._send_json(404, {"error": "Strip not found"})
                return True
            self._send_json(200, {"deleted": True, "id": strip_id})
            return True

        return False

    def _handle_themes(self, method: str, parsed):
        params = parse_qs(parsed.query)
        id_raw = (params.get("id") or [None])[0]

        if method == "GET" and id_raw is None:
            self._send_json(200, {"themes": db.list_themes(), "default": themes.DEFAULT_THEME})
            return True
        if method == "GET" and id_raw is not None:
            theme = db.get_theme(id_raw)
            if not theme:
                self._send_json(404, {"error": "Theme not found"})
                return True
            self._send_json(200, {"theme": theme})
            return True
        if method == "POST" and id_raw is None:
            theme = db.save_theme(self._read_json_body(), theme_id=None)
            self._send_json(200, {"theme": theme})
            return True
        if method in ("PUT", "POST") and id_raw is not None:
            if not db.get_theme(id_raw):
                self._send_json(404, {"error": "Theme not found"})
                return True
            theme = db.save_theme(self._read_json_body(), theme_id=id_raw)
            self._send_json(200, {"theme": theme})
            return True
        if method == "DELETE" and id_raw is not None:
            try:
                deleted = db.delete_theme(id_raw)
            except ValueError as e:
                self._send_json(400, {"error": str(e)})
                return True
            if not deleted:
                self._send_json(404, {"error": "Theme not found"})
                return True
            self._send_json(200, {"deleted": True, "id": id_raw})
            return True
        return False

    def _route(self, method: str):
        parsed = urlparse(self.path)
        if method == "GET" and parsed.path == "/":
            self._send(200, "text/html; charset=utf-8", ui.HTML.encode("utf-8"))
            return

        if method == "GET" and parsed.path == "/effects":
            names = themes.discover_effects()
            self._send_json(200, {"effects": names})
            return

        if method == "GET" and parsed.path == "/effect-params":
            name = (parse_qs(parsed.query).get("effect") or [""])[0]
            self._send_json(200, {"effect": name, "params": themes.effect_param_schema(name)})
            return

        if method == "POST" and parsed.path == "/themes/random":
            body = self._read_json_body()
            try:
                if body.get("save", True):
                    theme = db.create_random_theme(body)
                else:
                    theme = db.generate_random_theme(body)
            except (TypeError, ValueError) as e:
                self._send_json(400, {"error": str(e)})
                return
            self._send_json(200, {"theme": theme})
            return

        if method == "POST" and parsed.path == "/themes/reset":
            body = self._read_json_body()
            theme_id = str(body.get("id") or (parse_qs(parsed.query).get("id") or [""])[0])
            theme = db.reset_theme(theme_id)
            if not theme:
                self._send_json(404, {"error": "Built-in theme not found"})
                return
            self._send_json(200, {"theme": theme})
            return

        if parsed.path in ("/themes", "/theme"):
            if self._handle_themes(method, parsed):
                return

        if method == "GET" and parsed.path in ("/health", "/healthz", "/api/health"):
            self._send_json(200, {"status": "ok"})
            return

        if method == "GET" and parsed.path in ("/controllers/status", "/strips/status"):
            self._send_json(200, {"controllers": simulator.SIM.controller_status()})
            return

        if method == "GET" and parsed.path == "/sequences/export":
            self._send_json(200, {"sequences": db.list_sequences()})
            return

        if method == "POST" and parsed.path == "/sequences/import":
            try:
                imported = db.import_sequences(self._read_json_body())
            except ValueError as e:
                self._send_json(400, {"error": str(e)})
                return
            self._send_json(200, {"imported": len(imported), "sequences": imported})
            return

        if method == "POST" and parsed.path == "/sequences/reorder":
            body = self._read_json_body()
            sequences = db.reorder_sequences(body.get("ids") or [])
            self._send_json(200, {"sequences": sequences})
            return

        if parsed.path in ("/sequences", "/sequence"):
            if self._handle_sequences(method, parsed):
                return

        if parsed.path in ("/groups", "/group"):
            if self._handle_groups(method, parsed):
                return

        if method == "POST" and parsed.path == "/strips/active":
            params = parse_qs(parsed.query)
            body = self._read_json_body()
            id_raw = (params.get("id") or [body.get("id")])[0]
            try:
                strip_id = int(id_raw)
            except (TypeError, ValueError):
                self._send_json(400, {"error": "Invalid id"})
                return
            strip = db.set_active_strip(strip_id)
            if not strip:
                self._send_json(404, {"error": "Strip not found"})
                return
            self._send_json(200, {"strip": strip})
            return

        if parsed.path in ("/strips", "/strip"):
            if self._handle_strips(method, parsed):
                return

        if method == "POST" and parsed.path == "/hardware/test":
            body = self._read_json_body()
            id_raw = body.get("id") or (parse_qs(parsed.query).get("id") or [None])[0]
            try:
                strip_id = int(id_raw) if id_raw not in (None, "") else None
            except (TypeError, ValueError):
                self._send_json(400, {"error": "Invalid strip id"})
                return
            try:
                result = hardware.test_hardware(strip_id)
            except Exception as e:
                self._send_json(400, {"error": str(e)})
                return
            self._send_json(200, result)
            return

        if method in ("GET", "POST") and parsed.path == "/run":
            params = parse_qs(parsed.query)
            body = self._read_json_body() if method == "POST" else {}
            name = str(body.get("effect") or (params.get("effect") or ["clear"])[0])
            theme_name = str(body.get("theme") or (params.get("theme") or [themes.DEFAULT_THEME])[0])
            if theme_name not in themes.THEMES:
                theme_name = themes.DEFAULT_THEME
            try:
                n = int(body.get("n") if body.get("n") is not None else (params.get("n") or [str(config.NUM_PIXELS)])[0])
            except (TypeError, ValueError):
                n = config.NUM_PIXELS
            n = max(1, min(300, n))
            effect_params = body.get("params") if isinstance(body.get("params"), dict) else None
            strip_raw = body.get("strip_id") if body.get("strip_id") is not None else (params.get("strip_id") or [None])[0]
            try:
                strip_id = int(strip_raw) if strip_raw not in (None, "") else None
            except (TypeError, ValueError):
                strip_id = None
            started = simulator.SIM.start_effect(
                name, n, theme_name=theme_name, params=effect_params, strip_id=strip_id
            )
            msg = {"started": started, "effect": name, "n": n, "theme": theme_name}
            if not started:
                msg["error"] = simulator.SIM.status or "An effect is already running"
            self._send_json(200, msg)
            return

        if method in ("GET", "POST") and parsed.path == "/run-sequence":
            params = parse_qs(parsed.query)
            body = self._read_json_body() if method == "POST" else {}
            try:
                n = int(body.get("n") if body.get("n") is not None else (params.get("n") or [str(config.NUM_PIXELS)])[0])
            except (TypeError, ValueError):
                n = config.NUM_PIXELS
            n = max(1, min(300, n))

            group_raw = body.get("group_id") if body.get("group_id") is not None else (params.get("group_id") or [None])[0]
            try:
                group_id = int(group_raw) if group_raw not in (None, "") else None
            except (TypeError, ValueError):
                group_id = None

            if group_id is not None:
                group = db.get_group(group_id)
                if not group:
                    self._send_json(404, {"error": "Group not found"})
                    return
                seq = db.get_sequence(int(group["sequence_id"])) if group.get("sequence_id") not in (None, "") else None
                started = simulator.SIM.start_sequence(group_id, n)
                msg = {"started": started, "group": group.get("name"), "sequence": (seq or {}).get("name"), "n": n}
                if not started:
                    msg["error"] = simulator.SIM.status or "Sequence could not be started"
                self._send_json(200, msg)
                return

            # Preview path: run a saved sequence (or inline payload) on the active strip.
            seq = None
            seq_id = body.get("id") if body.get("id") is not None else (params.get("id") or [None])[0]
            if body.get("items") is not None or body.get("name") is not None:
                seq = {
                    "name": body.get("name") or "Sequence",
                    "repeat_count": body.get("repeat_count", 0),
                    "items": body.get("items") or [],
                }
            if seq is None and seq_id is not None:
                try:
                    seq = db.get_sequence(int(seq_id))
                except (TypeError, ValueError):
                    seq = None
                if seq is None:
                    self._send_json(404, {"error": "Sequence not found"})
                    return
            if seq is None:
                self._send_json(400, {"error": "group_id or sequence id is required"})
                return

            started = simulator.SIM.start_sequence_preview(seq, n)
            msg = {"started": started, "sequence": seq.get("name"), "n": n, "preview": True}
            if not started:
                msg["error"] = simulator.SIM.status or "Sequence could not be started"
            self._send_json(200, msg)
            return

        if method in ("GET", "POST") and parsed.path == "/stop":
            simulator.SIM.stop_current()
            self._send_json(200, {"stopped": True})
            return

        if method == "GET" and parsed.path == "/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            # Fail stalled/half-open connections instead of blocking forever.
            self.connection.settimeout(30)
            client = simulator.SIM.add_client()
            try:
                # Initial status plus the last frame so a reconnecting browser
                # immediately shows the current strip instead of a blank one.
                with simulator.SIM.lock:
                    initial = {
                        "type": "status",
                        "message": simulator.SIM.status,
                        "strip_id": simulator.SIM.run_strip_id,
                        "source": simulator.SIM.run_source,
                        "frame": simulator.SIM.last_frame,
                    }
                self.wfile.write(f"data: {json.dumps(initial)}\n\n".encode())
                self.wfile.flush()
                while True:
                    msg = client.get(timeout=15)
                    if msg is None:
                        # keepalive comment also probes the connection
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                        continue
                    payload = json.dumps(msg)
                    self.wfile.write(f"data: {payload}\n\n".encode())
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                simulator.SIM.remove_client(client)
            return

        self._send(404, "text/plain; charset=utf-8", b"Not found")

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PUT(self):
        self._route("PUT")

    def do_DELETE(self):
        self._route("DELETE")

