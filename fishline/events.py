"""Structured events (JSONL, rotated) and per-fillet inspection records (SQLite).

Event status vocabulary (CLAUDE.md §11): REQUESTED, COMMAND_SENT, ELECTRICAL_FEEDBACK_OK,
POSITION_FEEDBACK_OK, DATA_RECEIVED, VERIFIED, UNVERIFIED, FAILED, TIMED_OUT.
"""
import collections
import csv
import io
import json
import logging
import logging.handlers
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

STATUSES = {"INFO", "REQUESTED", "COMMAND_SENT", "ELECTRICAL_FEEDBACK_OK", "POSITION_FEEDBACK_OK",
            "DATA_RECEIVED", "VERIFIED", "UNVERIFIED", "FAILED", "TIMED_OUT", "FAULT"}


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).astimezone().isoformat(timespec="milliseconds")


class EventLog:
    def __init__(self, clock, log_dir=None, rotate_mb=20, keep_files=10, ring=300):
        self.clock = clock
        self.ring = collections.deque(maxlen=ring)
        self._seq = 0
        self._log = None
        if log_dir:
            Path(log_dir).mkdir(parents=True, exist_ok=True)
            self._log = logging.getLogger(f"fishline.events.{id(self)}")
            self._log.propagate = False
            h = logging.handlers.RotatingFileHandler(Path(log_dir) / "events.jsonl", maxBytes=int(rotate_mb * 1e6),
                                                     backupCount=keep_files, encoding="utf-8")
            self._log.addHandler(h)
            self._log.setLevel(logging.INFO)

    def emit(self, status, component, msg, **fields):
        assert status in STATUSES, status
        self._seq += 1
        t = self.clock.now()
        wall = self.clock.wall() if hasattr(self.clock, "wall") else t   # t is monotonic: not a date
        ev = {"n": self._seq, "t": t, "time": iso(wall), "status": status, "component": component, "msg": msg, **fields}
        self.ring.append(ev)
        if self._log:
            self._log.info(json.dumps(ev, default=str))
        return ev

    def close(self):
        if self._log:
            for h in list(self._log.handlers):
                h.close()
                self._log.removeHandler(h)


class RecordStore:
    """One row per fillet. Written INCOMPLETE at cycle start, finalised at the end,
    so an interrupted cycle is never silently lost."""

    def __init__(self, path=":memory:"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.db.execute("""CREATE TABLE IF NOT EXISTS cycles (id TEXT PRIMARY KEY, started REAL, ended REAL,
                           status TEXT, outcome TEXT, data TEXT)""")
        # A cycle still INCOMPLETE at start-up was cut off by a crash or power loss.
        self.db.execute("UPDATE cycles SET status='INTERRUPTED' WHERE status='INCOMPLETE'")
        self.db.commit()

    def next_id(self, now):
        day = datetime.fromtimestamp(now).strftime("%Y%m%d")
        with self.lock:
            n = self.db.execute("SELECT COUNT(*) FROM cycles WHERE id LIKE ?", (f"FL-{day}-%",)).fetchone()[0]
        return f"FL-{day}-{n + 1:04d}"

    def save(self, rec):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO cycles VALUES (?,?,?,?,?,?)",
                            (rec["id"], rec["started"], rec.get("ended"), rec["status"], rec.get("outcome"),
                             json.dumps(rec, default=str)))
            self.db.commit()

    def recent(self, limit=50):
        with self.lock:
            rows = self.db.execute("SELECT data, status FROM cycles ORDER BY started DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for data, status in rows:
            r = json.loads(data)
            r["status"] = status
            out.append(r)
        return out

    def get(self, cid):
        with self.lock:
            row = self.db.execute("SELECT data, status FROM cycles WHERE id=?", (cid,)).fetchone()
        if not row:
            return None
        r = json.loads(row[0])
        r["status"] = row[1]
        return r

    def csv(self):
        cols = ["id", "started", "ended", "status", "outcome", "reason", "cnn_label", "cnn_confidence",
                "anomaly", "voc_verdict", "voc_valid_sensors", "temperature_c", "humidity_pct",
                "chute_target", "chute_feedback", "discharge", "faults", "image"]
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=cols + [f"voc_{s}_{k}" for s in ("mq137", "tgs2603")
                                                   for k in ("mean_v", "ratio", "valid")])
        w.writeheader()
        for r in reversed(self.recent(100000)):
            cnn, voc, env = r.get("cnn") or {}, r.get("voc") or {}, r.get("env") or {}
            row = {"id": r["id"], "started": iso(r["started"]), "ended": iso(r["ended"]) if r.get("ended") else "",
                   "status": r["status"], "outcome": r.get("outcome"), "reason": "; ".join(r.get("reasons", [])),
                   "cnn_label": cnn.get("label"), "cnn_confidence": cnn.get("confidence"),
                   "anomaly": (r.get("anomaly") or {}).get("verdict"), "voc_verdict": voc.get("verdict"),
                   "voc_valid_sensors": voc.get("n_valid"), "temperature_c": env.get("temperature_c"),
                   "humidity_pct": env.get("humidity_pct"), "chute_target": r.get("chute_target"),
                   "chute_feedback": r.get("chute_feedback"), "discharge": r.get("discharge"),
                   "faults": " ".join(f["code"] for f in r.get("faults", [])), "image": cnn.get("image")}
            for s, d in (voc.get("sensors") or {}).items():
                for k in ("mean_v", "ratio", "valid"):
                    row[f"voc_{s}_{k}"] = d.get(k)
            w.writerow({k: v for k, v in row.items() if k in w.fieldnames})
        return buf.getvalue()
