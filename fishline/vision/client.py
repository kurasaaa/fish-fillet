"""Pi-side handle on the vision worker subprocess (same interface as sim.world.SimVision).
Worker crashes are reported as {"type": "crashed"} and the worker is restarted at most
max_restarts times per 10 minutes (V1 supervision idea, simplified)."""
import collections
import json
import queue
import subprocess
import sys
import threading
import time


class VisionClient:
    def __init__(self, cfg, max_restarts=3):
        self.cfg = {k: cfg[k] for k in ("camera", "model", "anomaly", "_base_dir")}
        self.proc = None
        self.q = queue.Queue()
        self.state, self.detail, self.code = "stopped", "", None
        self.stderr_tail = collections.deque(maxlen=20)
        self.restarts = []
        self.max_restarts = max_restarts

    def start(self):
        self.state, self.detail, self.code = "starting", "", None
        self.proc = subprocess.Popen([sys.executable, "-m", "fishline.vision.worker"], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
                                     cwd=self.cfg["_base_dir"])
        self.proc.stdin.write(json.dumps({"cmd": "init", "cfg": self.cfg}) + "\n")
        self.proc.stdin.flush()
        proc = self.proc
        threading.Thread(target=self._read_out, args=(proc,), daemon=True).start()
        threading.Thread(target=self._read_err, args=(proc,), daemon=True).start()

    def _read_err(self, proc):
        for line in proc.stderr:            # always drained: a full pipe would freeze the worker
            self.stderr_tail.append(line.rstrip())

    def _read_out(self, proc):
        for line in proc.stdout:
            try:
                m = json.loads(line)
            except json.JSONDecodeError:
                continue
            if m.get("type") == "ready":
                self.state = "ready"
            elif m.get("type") == "fatal":
                self.state, self.detail, self.code = "failed", m.get("detail", ""), m.get("code")
            else:
                self.q.put(m)
        if proc is self.proc and self.state != "failed":
            tail = " | ".join(list(self.stderr_tail)[-4:])
            self.q.put({"type": "crashed", "detail": f"worker exited rc={proc.poll()}: {tail}"})
            self._maybe_restart()

    def _maybe_restart(self):
        now = time.monotonic()
        self.restarts = [t for t in self.restarts if now - t < 600]
        if len(self.restarts) >= self.max_restarts:
            self.state, self.detail, self.code = "failed", "worker crashed repeatedly", "CNN-002"
            return
        self.restarts.append(now)
        self.start()

    def status(self):
        return self.state, self.detail, self.code

    def request(self, cycle_id):
        try:
            self.proc.stdin.write(json.dumps({"cmd": "capture", "cycle": cycle_id}) + "\n")
            self.proc.stdin.flush()
        except (OSError, AttributeError) as e:
            self.q.put({"type": "crashed", "detail": f"cannot reach worker: {e}"})

    def poll(self):
        out = []
        while True:
            try:
                out.append(self.q.get_nowait())
            except queue.Empty:
                return out

    def stop(self):
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            try:
                p.stdin.write('{"cmd": "stop"}\n')
                p.stdin.flush()
                p.wait(timeout=5)
            except Exception:
                p.kill()
