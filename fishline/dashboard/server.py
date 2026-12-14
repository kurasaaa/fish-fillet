"""Operator dashboard server (stdlib only). LAN use: there is no login, so never expose it to the internet.

The dashboard only displays state and forwards the four operator commands and the
allow-listed settings; the machine decides whether a command is allowed (interlocks
live in machine.py and the firmware, never here).
"""
import json
import mimetypes
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .. import config as C

HERE = Path(__file__).resolve().parent
COMMANDS = ("start", "stop", "ack", "reset", "ir")
# Pi actions behind the System buttons; the machine first refuses them mid-cycle and makes outputs safe.
SYSTEM = {"restart_app": ["sudo", "-n", "systemctl", "restart", "fishline"],
          "reboot": ["sudo", "-n", "systemctl", "reboot"],
          "poweroff": ["sudo", "-n", "systemctl", "poweroff"]}
GROUPS = {"conveyor": "Conveyor belt", "pins": "Conveyor belt", "relays": "Camera & light", "model": "Camera & light",
          "voc": "Gas sensors (VOC)", "fusion": "Decision rules", "chute": "Chute", "faults": "Safety limits"}


class _Server(ThreadingHTTPServer):
    request_queue_size = 64             # default 5: a burst of clicks from several phones got connections reset


class Dashboard:
    def __init__(self, machine, config_path, overrides_path, bind="0.0.0.0", port=8080, update_ms=500):
        self.m, self.config_path, self.overrides_path = machine, Path(config_path), Path(overrides_path)
        self.update_s = update_ms / 1000
        dash = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body, ctype="application/json", extra=None):
                data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                u = urlparse(self.path)
                p = u.path
                if p in ("/", "/index.html"):
                    return self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
                if p == "/api/state":
                    return self._send(200, dash.m.snapshot())
                if p == "/api/stream":
                    return dash.stream(self)
                if p == "/api/records":
                    lim = int(parse_qs(u.query).get("limit", ["50"])[0])
                    return self._send(200, dash.m.store.recent(min(lim, 1000)))
                if p == "/api/records.csv":
                    return self._send(200, dash.m.store.csv().encode(), "text/csv; charset=utf-8",
                                      {"Content-Disposition": "attachment; filename=inspections.csv"})
                if p.startswith("/api/record/"):
                    r = dash.m.store.get(unquote(p[12:]))
                    return self._send(200 if r else 404, r or {"error": "not found"})
                if p == "/api/config":
                    return self._send(200, dash.config_view())
                if p.startswith("/images/"):
                    return dash.image(self, unquote(p[8:]))
                self._send(404, {"error": "not found"})

            def do_POST(self):
                try:
                    n = int(self.headers.get("Content-Length", 0))
                    body = json.loads(self.rfile.read(n) or b"{}") if n < 65536 else {}
                except (ValueError, json.JSONDecodeError):
                    return self._send(400, {"ok": False, "msg": "bad JSON"})
                p = urlparse(self.path).path
                if p == "/api/cmd":
                    cmd = body.get("cmd")
                    if cmd not in COMMANDS:
                        return self._send(400, {"ok": False, "msg": f"unknown command {cmd!r}"})
                    ok, msg = dash.m.command(cmd, arg=body.get("arg"))
                    return self._send(200, {"ok": ok, "msg": msg})
                if p == "/api/config":
                    return self._send(200, dash.save_config(body))
                if p == "/api/tool":
                    ok, msg = dash.m.command("tool", tool=body.get("tool"), arg=body.get("arg"))
                    return self._send(200, {"ok": ok, "msg": msg})
                if p == "/api/system":
                    return self._send(200, dash.system(body.get("action")))
                self._send(404, {"error": "not found"})

        self.httpd = _Server((bind, port), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]

    def serve_background(self):
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def shutdown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def stream(self, h):
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.send_header("Cache-Control", "no-store")
        h.end_headers()
        try:
            while True:
                h.wfile.write(b"data: " + json.dumps(self.m.snapshot(), default=str).encode() + b"\n\n")
                h.wfile.flush()
                time.sleep(self.update_s)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            return

    def image(self, h, rel):
        root = C.resolve_path(self.m.cfg, C.get(self.m.cfg, "camera.save_dir")).resolve()
        target = (root / rel).resolve()
        if root not in target.parents or not target.is_file():
            return h._send(404, {"error": "not found"})
        h._send(200, target.read_bytes(), mimetypes.guess_type(target.name)[0] or "application/octet-stream")

    def system(self, action):
        if action not in SYSTEM:
            return {"ok": False, "msg": f"unknown action {action!r}"}
        ok, msg = self.m.command("system")
        if not ok:
            return {"ok": False, "msg": msg}

        def later():                    # let the HTTP reply reach the browser first
            time.sleep(1.5)
            subprocess.run(SYSTEM[action], check=False, timeout=30)
        threading.Thread(target=later, daemon=True).start()
        return {"ok": True, "msg": {"restart_app": "restarting the program — page reconnects in a few seconds",
                                    "reboot": "rebooting the Pi — page reconnects in about 1 minute",
                                    "poweroff": "powering off — wait for the green light to stop blinking, "
                                                "then unplug"}[action]}

    def config_view(self):
        cfg = self.m.cfg
        keys = [{"key": k, "label": lab, "unit": unit, "value": C.get(cfg, k),
                 "group": GROUPS.get(k.split(".")[0], "Other"),
                 "range": list(lo) if typ is str else [True, False] if typ is bool else [lo, hi], "type": typ.__name__}
                for k, (typ, lo, hi, unit, lab) in C.OPERATOR_KEYS.items()]
        eng = {k: C.get(cfg, k, None) for k in ("camera.backend", "model.path", "model.trained_on_camera",
                                                 "model.labels", "conveyor.step_hz", "relays.light.active_low",
                                                 "relays.fan.active_low", "voc.min_valid_sensors", "pins.motor_node",
                                                 "pins.sensor_node", "pins.pi")}
        return {"operator": keys, "engineering_readonly": eng, "config_hash": self.m.cfg_hash,
                "problems": self.m.cfg_problems,
                "note": "Saved values apply as soon as the line is idle; no restart needed. Pins, polarities, "
                        "angles and the model are engineering settings: edit config/machine_config.toml, run "
                        "tools/gen_firmware_config.py, reflash, restart."}

    def save_config(self, changes):
        errors, clean = {}, {}
        for k, v in changes.items():
            val, err = C.check_operator_value(k, v)
            if err:
                errors[k] = err
            else:
                clean[k] = val
        if errors:
            return {"ok": False, "errors": errors}
        current = {}
        if self.overrides_path.exists():
            try:
                current = json.loads(self.overrides_path.read_text())
            except (OSError, json.JSONDecodeError):
                current = {}
        merged = {**current, **clean}
        candidate = C.with_overrides(self.m.cfg, clean)
        problems = C.validate(candidate)
        if problems:
            return {"ok": False, "errors": {k: r for k, r in problems}}
        self.overrides_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.overrides_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(merged, indent=2))
        tmp.replace(self.overrides_path)
        ok, msg = self.m.command("apply_config", cfg=candidate)
        return {"ok": ok, "msg": msg, "saved": clean}
