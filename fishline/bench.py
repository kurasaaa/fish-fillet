"""Bench checks on the real hardware, one part at a time. Belt and light use the normal firmware
commands; the chute servo is driven straight from the Pi GPIO in pins.pi.chute_servo.
Stop the fishline program first (sudo systemctl stop fishline): it owns the serial ports and the GPIO.

    python -m fishline bench all [move]                every part in one run (move = also servo + belt)
    python -m fishline bench sensors [seconds]          live station IR and E-STOP levels (Pi GPIO)
    python -m fishline bench chute FRESH|REVIEW|SPOILED move the servo; watch it, nothing confirms the move
    python -m fishline bench belt 3                     run the belt forward for 3 s, then stop
    python -m fishline bench light on|off               switch the inspection light relay
    python -m fishline bench demo [dry]                 type CNN/VOC results, real fusion picks the bin, servo moves
                                                        ("dry" = no servo, just print the decision and angle)
"""
import time

CNN_ANSWERS = {"f": "fresh", "s": "spoiled", "u": "unsure", "x": "failed"}
VOC_ANSWERS = {"f": "fresh", "s": "spoiled", "n": "no verdict", "x": "failed"}


def demo_decide(cfg, cnn_ans, voc_ans):
    """Turn typed answers into the inputs fusion.decide() gets from the real CNN/VOC stages."""
    from .fusion import decide
    cnn = {"valid": cnn_ans != "failed", "label": cnn_ans, "domain_ok": True,
           "confident": cnn_ans in ("fresh", "spoiled"), "confidence": 0.95 if cnn_ans in ("fresh", "spoiled") else 0.40}
    voc = {"valid": voc_ans != "failed", "verdict": voc_ans if voc_ans in ("fresh", "spoiled") else None}
    # no bruise scan in the demo: treat it as clean so only CNN + VOC decide
    return decide(cfg["fusion"], cnn, {"verdict": "clean"}, voc)


def _ask(prompt, answers):
    keys = "/".join(f"{k}={v}" for k, v in answers.items())
    while True:
        a = input(f"{prompt} [{keys}, q=quit]: ").strip().lower()[:1]
        if a == "q":
            return None
        if a in answers:
            return answers[a]
        print("  type one of:", keys)


def move_chute(cfg, chute, pos):
    """Point the chute at an outlet and wait the travel time. Nothing confirms the move."""
    angle = cfg["chute"]["angle_" + pos.lower()]
    us = chute.move(angle, pos=pos)
    time.sleep(cfg["chute"]["travel_ms"] / 1000)
    return f"{pos}: {angle} deg = {us} us on {chute.where} (watch it, no position sensor)"


def open_chute(cfg, link=None):
    from .hw.real import MotorChute, PiChute
    pin = cfg["pins"]["pi"]["chute_servo"]
    if pin != -1:
        return PiChute(pin)
    if link is None:
        raise SystemExit("the chute servo is on the motor node: use 'bench all move' or the dashboard Test parts page")
    return MotorChute(link, cfg["pins"]["motor_node"]["servo"])


def demo(cfg, chute=None):
    print(f"VOC mode = {cfg['fusion']['voc_mode']!r}, disagreement -> {cfg['fusion']['disagreement']!r} "
          "(change in [fusion] of the config)")
    n = 0
    while True:
        cnn = _ask("\nCNN result", CNN_ANSWERS)
        voc = cnn and _ask("VOC result", VOC_ANSWERS)
        if not voc:
            return
        n += 1
        outcome, reasons = demo_decide(cfg, cnn, voc)
        angle = cfg["chute"]["angle_" + outcome.lower()]
        print(f"  fillet #{n}: -> {outcome}  (servo {angle} deg)   because: {'; '.join(reasons)}")
        if chute:
            print("  ", move_chute(cfg, chute, outcome))


def talk(link, clock, typ, *args, timeout=3.0):
    """Send one command and wait for its ACK/NAK/timeout; returns the result text."""
    seq = link.send(typ, *args)
    end = clock.now() + timeout
    while clock.now() < end:
        link.poll()
        r = link.result(seq)
        if r:
            return r
        time.sleep(0.01)
    return "timeout"


def sensors(cfg, seconds):
    from .hw.real import PiGpio
    gpio = PiGpio(cfg["pins"]["pi"])
    end = time.time() + seconds
    try:
        while time.time() < end:
            print({k: ("BLOCKED" if v else "clear") for k, v in gpio.ir().items()}, "ESTOP" if gpio.estop() else "run", flush=True)
            time.sleep(0.25)
    finally:
        gpio.close()


def check_all(cfg, move=False):
    """One pass over every part: prints OK / FAIL / CHECK per line. Moves the servo and belt only with move=True.
    Relays, fan and servo are command-only: OK means the node accepted it, so watch/listen for the click."""
    from . import config as C, voc
    from .hw.link import NodeLink
    from .hw.real import SerialPort, WallClock, PiGpio, Bme680
    results = []

    def report(part, status, detail=""):
        results.append(status)
        print(f"[{status:5}] {part:22} {detail}", flush=True)

    def step(part, fn):
        try:
            fn()
        except Exception as e:                  # one dead part must not hide the others
            report(part, "FAIL", f"{type(e).__name__}: {e}")

    def gpio():
        g = PiGpio(cfg["pins"]["pi"])
        try:
            for k, v in g.ir().items():
                report(f"IR {k}", "OK" if not v else "CHECK", "clear" if not v else "BLOCKED (remove anything in the beam; if empty, check wiring/ir_active_low)")
            report("E-STOP input", "OK" if not g.estop() else "CHECK", "run" if not g.estop() else "reads STOPPED: button pressed or wire open")
        finally:
            g.close()

    def env():
        t, rh, err = Bme680(C.get(cfg, "environment.bme680_bus"), C.get(cfg, "environment.bme680_address")).read()
        report("BME680 temp/RH", "FAIL" if err else "OK", err or f"{t} C, {rh} %RH")

    def camera():
        import numpy as np
        from .vision.worker import UsbCamera, CsiCamera
        c = cfg["camera"]
        cam = UsbCamera(c) if c["backend"] == "usb" else CsiCamera(c)
        frame = cam.grab()
        mean = float(np.mean(frame))
        report(f"camera ({c['backend']})", "OK" if 15 < mean < 240 else "CHECK", f"{frame.shape[1]}x{frame.shape[0]}, mean brightness {mean:.0f}/255")
        (cam.cap.release() if hasattr(cam, "cap") else cam.cam.close())

    step("Pi GPIO (IR, E-STOP)", gpio)
    step("BME680 temp/RH", env)
    step("camera", camera)

    clock = WallClock()
    links = {}
    for name in ("sensor", "motor"):
        def hello(name=name):
            link = NodeLink(name, SerialPort(C.get(cfg, f"nodes.{name}.port"), C.get(cfg, "link.baud")), clock, cfg["link"])
            time.sleep(3)                       # opening the port resets the board
            r = talk_seq(link, clock, link.request_hello())
            report(f"{name} node", "OK" if r == "ack" else "FAIL", f"{C.get(cfg, f'nodes.{name}.port')} hello: {r}")
            if r == "ack":
                link.hb_enabled = True
                links[name] = link
        step(f"{name} node", hello)
    s, m = links.get("sensor"), links.get("motor")

    def pump(sec):
        end = clock.now() + sec
        while clock.now() < end:
            for link in links.values():
                link.poll()
            time.sleep(0.01)

    def gas():
        talk(s, clock, "SAMPLE", 20, 250, "chk")
        rows, end = [], clock.now() + 8
        while clock.now() < end and len(rows) < 20:
            s.poll()
            m and m.poll()
            rows += [[int(x) for x in msg["args"][3:]] for msg in s.take("inbox") if msg["type"] == "S" and msg["args"][0] == "chk"]
            time.sleep(0.01)
        r, faults = voc.evaluate(cfg, rows)
        for name, d in r["sensors"].items():
            span = (d.get("max_v") or 0) - (d.get("min_v") or 0)
            # shortcut: 1 V swing in 5 s of clean air is a wiring hint, not a calibrated limit
            status = "FAIL" if not d["valid"] else ("CHECK" if span > 1.0 else "OK")
            hint = f"{d['reason']}" if not d["valid"] else f"mean {d['mean_v']} V, swing {span:.2f} V"
            report(f"gas {name}", status, hint + ("  <- jumping: signal wire loose/floating or heater unpowered" if status == "CHECK" else ""))
        if faults:
            report("gas faults", "FAIL", str(faults))

    def relay(part, link, typ, key):
        on = talk(link, clock, typ, "ON")
        pump(1.5)
        seen = link.status.get(key)
        off = talk(link, clock, typ, "OFF")
        pump(0.6)
        ok = on == "ack" and seen == "1" and off == "ack" and link.status.get(key) == "0"
        report(part, "OK" if ok else "FAIL", f"on:{on} off:{off} (command only: did you hear/see it switch?)")

    if s:
        step("gas sensors", gas)
        step("fan relay", lambda: relay("fan relay", s, "FAN", "fan"))
    if m:
        step("light relay", lambda: relay("light relay", m, "LIGHT", "light"))
        if move:
            def chute():
                ch = open_chute(cfg, m)
                try:
                    for pos in ("FRESH", "SPOILED", "REVIEW"):
                        report(f"servo -> {pos}", "OK", move_chute(cfg, ch, pos))
                finally:
                    ch.close()
            def belt():
                r = talk(m, clock, "BELT", "FWD")
                pump(2.0)
                talk(m, clock, "BELT", "STOP")
                pump(0.5)
                report("belt 2 s", "OK" if r == "ack" else "FAIL", f"{r} (watch the belt move)")
            step("servo", chute)
            step("belt", belt)
        else:
            report("servo + belt", "SKIP", "add 'move' to test motion: python -m fishline bench all move")
        talk(m, clock, "BELT", "STOP")
    print(f"\n{results.count('OK')} OK, {results.count('CHECK')} CHECK, {results.count('FAIL')} FAIL")


def run(cfg, what, value):
    from . import config as C
    from .hw.link import NodeLink
    from .hw.real import SerialPort, WallClock
    if what == "all":
        return check_all(cfg, value == "move")
    if what == "sensors":
        return sensors(cfg, float(value or 20))
    if what == "demo" and value == "dry":
        return demo(cfg)
    if what in ("demo", "chute"):
        ch = open_chute(cfg)
        try:
            if what == "demo":
                return demo(cfg, ch)
            pos = (value or "").upper()
            if pos not in ("FRESH", "REVIEW", "SPOILED"):
                raise SystemExit("use: bench chute FRESH|REVIEW|SPOILED")
            print(move_chute(cfg, ch, pos))
            input("press Enter to release the servo (pulses stop) ")
        finally:
            ch.close()
        return
    clock = WallClock()
    link = NodeLink("motor", SerialPort(C.get(cfg, "nodes.motor.port"), C.get(cfg, "link.baud")), clock, cfg["link"])
    time.sleep(2)                       # opening the port resets the Uno
    hello = link.request_hello()
    if talk_seq(link, clock, hello) != "ack":
        raise SystemExit("motor node did not answer: check USB and port in [nodes.motor]")
    link.hb_enabled = True
    try:
        if what == "light":
            print("command:", talk(link, clock, "LIGHT", value.upper()))
            time.sleep(0.5)
        elif what == "belt":
            print("command:", talk(link, clock, "BELT", "FWD"))
            end = clock.now() + float(value)
            while clock.now() < end:
                link.poll()
                time.sleep(0.01)
    finally:
        talk(link, clock, "BELT", "STOP")
        link.poll()
        print("status:", link.status)


def talk_seq(link, clock, seq, timeout=4.0):
    end = clock.now() + timeout
    while clock.now() < end:
        link.poll()
        r = link.result(seq)
        if r:
            return r
        time.sleep(0.01)
    return "timeout"
