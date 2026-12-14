"""Serial protocol v2 framing, shared by the Pi, the simulator and (by spec) the firmware.

Frame: $<seq>,<TYPE>[,arg...]*<XX>\\n  where XX = XOR of the bytes between '$' and '*'.
See docs/CONFIGURATION_REFERENCE.md §4.
"""
PROTO_VERSION = 2


def checksum(body: str) -> str:
    x = 0
    for b in body.encode("ascii", "replace"):
        x ^= b
    return f"{x:02X}"


def encode(seq: int, typ: str, *args) -> bytes:
    body = ",".join([str(seq), typ, *(str(a) for a in args)])
    return f"${body}*{checksum(body)}\n".encode("ascii")


def decode(line):
    """bytes|str -> {'seq', 'type', 'args'} or None if malformed / bad checksum."""
    if isinstance(line, bytes):
        line = line.decode("ascii", "replace")
    line = line.strip()
    if len(line) < 6 or line[0] != "$" or line[-3] != "*":
        return None
    body, cs = line[1:-3], line[-2:]
    if checksum(body) != cs.upper():
        return None
    parts = body.split(",")
    if len(parts) < 2 or not parts[0].isdigit() or not parts[1]:
        return None
    return {"seq": int(parts[0]), "type": parts[1], "args": parts[2:]}


def kv(args):
    """['a=1','b=x'] -> {'a':'1','b':'x'} (HELLO / ST payloads)."""
    out = {}
    for a in args:
        k, _, v = a.partition("=")
        out[k] = v
    return out
