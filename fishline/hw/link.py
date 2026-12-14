"""Non-blocking link to one Arduino node (protocol v2).

The Pi numbers every command; the node ACKs/NAKs with the same number. Unanswered
commands are re-sent with the SAME number (the node re-sends its previous reply
instead of acting twice). The Pi sends HB every heartbeat_ms; the node answers each
HB with an ST status frame, which is also how the Pi knows the node is alive.
`port` needs write(bytes) and read_lines() -> [bytes] (real serial or simulator).
"""
from .. import protocol


class NodeLink:
    def __init__(self, name, port, clock, lcfg):
        self.name, self.port, self.clock = name, port, clock
        self.ack_timeout = lcfg["ack_timeout_ms"] / 1000
        self.retries = lcfg["retries"]
        self.hb_period = lcfg["heartbeat_ms"] / 1000
        self.alive_timeout = lcfg["pi_timeout_ms"] / 1000
        self.seq = 0
        self.pending = {}           # seq -> {"typ", "args", "t", "tries"}
        self.results = {}           # seq -> "ack" | "nak:<reason>" | "timeout"
        self.hello = None           # dict from the last HELLO
        self.boot_changes = []      # [(old, new)] reboots seen since last take
        self.status = {}
        self.status_t = -1e9
        self.last_rx = None
        self.last_hb = -1e9
        self.inbox = []             # EVT / S frames for the machine
        self.protocol_notes = []    # bad frames, stray replies (COM-004)
        self.hb_enabled = False

    # ------------------------------------------------------------ commands
    def send(self, typ, *args):
        self.seq = self.seq % 65535 + 1
        self.pending[self.seq] = {"typ": typ, "args": args, "t": self.clock.now(), "tries": 1}
        self._write(self.seq, typ, *args)
        return self.seq

    def result(self, seq):
        return self.results.get(seq)

    def request_hello(self):
        self.hello = None
        self.pending.clear()
        return self.send("HELLO")

    def _write(self, seq, typ, *args):
        try:
            self.port.write(protocol.encode(seq, typ, *args))
        except OSError as e:
            self.protocol_notes.append(f"write failed: {e}")

    # ------------------------------------------------------------ polling
    def poll(self):
        now = self.clock.now()
        try:
            lines = self.port.read_lines()
        except OSError as e:
            lines = []
            self.protocol_notes.append(f"read failed: {e}")
        for raw in lines:
            m = protocol.decode(raw)
            if m is None:
                text = raw.decode("ascii", "replace").strip() if isinstance(raw, bytes) else str(raw)
                if text:
                    self.protocol_notes.append(f"bad frame: {text[:60]!r}")
                continue
            self.last_rx = now
            self._handle(m)
        for seq, p in list(self.pending.items()):
            if now - p["t"] >= self.ack_timeout:
                if p["tries"] > self.retries:
                    del self.pending[seq]
                    self.results[seq] = "timeout"
                else:
                    p["tries"] += 1
                    p["t"] = now
                    self._write(seq, p["typ"], *p["args"])
        if self.hb_enabled and now - self.last_hb >= self.hb_period:
            self.last_hb = now
            self._write(0, "HB")
        if len(self.results) > 500:
            for k in sorted(self.results)[:250]:
                del self.results[k]

    def _handle(self, m):
        t, a = m["type"], m["args"]
        if t in ("ACK", "NAK"):
            if m["seq"] in self.pending:
                del self.pending[m["seq"]]
                self.results[m["seq"]] = "ack" if t == "ACK" else "nak:" + (a[1] if len(a) > 1 else "?")
            else:
                self.protocol_notes.append(f"stray {t} for seq {m['seq']} (duplicate or late reply)")
        elif t == "HELLO":
            info = protocol.kv(a)
            if self.hello and info.get("boot") != self.hello.get("boot"):
                self.boot_changes.append((self.hello.get("boot"), info.get("boot")))
            self.hello = info
            self.pending.pop(m["seq"], None)
            if m["seq"]:
                self.results[m["seq"]] = "ack"
        elif t == "ST":
            self.status = protocol.kv(a)
            self.status_t = self.clock.now()
            b = self.status.get("boot")       # a lost EVT,BOOT must not hide a reboot
            if b and self.hello and b != self.hello.get("boot"):
                self.boot_changes.append((self.hello.get("boot"), b))
                self.hello["boot"] = b
        elif t == "EVT" and a and a[0] == "BOOT":
            new = a[1] if len(a) > 1 else "?"
            if self.hello and self.hello.get("boot") != new:
                self.boot_changes.append((self.hello.get("boot"), new))
                self.hello["boot"] = new
            self.inbox.append(m)
        else:
            self.inbox.append(m)

    def alive(self):
        return self.last_rx is not None and self.clock.now() - self.last_rx <= self.alive_timeout

    def take(self, attr):
        v = getattr(self, attr)
        setattr(self, attr, [])
        return v
