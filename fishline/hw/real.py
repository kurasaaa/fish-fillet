"""Real-hardware adapters for the Pi: serial port, GPIO, BME680, wall clock.
Imported only in hardware mode (RPi.GPIO / pyserial / smbus2 are Pi-side packages)."""
import collections
import threading
import time


class WallClock:
    def now(self):
        return time.monotonic()

    def wall(self):
        return time.time()


class SerialPort:
    """pyserial with a reader thread, so the machine loop never blocks on I/O."""

    def __init__(self, path, baud):
        import serial
        self.s = serial.Serial(path, baud, timeout=0.05)
        self.q = collections.deque(maxlen=2000)
        self._partial = b""
        self._stop = False
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        while not self._stop:
            try:
                line = self.s.readline()
            except Exception:       # unplugged: surface as silence -> link timeout fault
                time.sleep(0.2)
                continue
            if line:                      # readline() may return half a frame on timeout: keep it
                self._partial += line
                if self._partial.endswith(b"\n"):
                    self.q.append(self._partial)
                    self._partial = b""
                elif len(self._partial) > 512:
                    self._partial = b""

    def write(self, b):
        self.s.write(b)

    def read_lines(self):
        out = []
        while self.q:
            out.append(self.q.popleft())
        return out

    def close(self):
        self._stop = True
        self.s.close()


class PiGpio:
    def __init__(self, pcfg):
        import RPi.GPIO as GPIO
        self.G = GPIO
        GPIO.setmode(GPIO.BCM)
        self.pins = {k: pcfg[k] for k in ("entry_ir", "cnn_ir", "voc_ir", "exit_ir") if pcfg[k] >= 0}
        self.estop_pin = pcfg["estop_status"]
        # true = open contact reads pressed (NC button: a broken wire stops the line). false = NO button:
        # pressing closes to GND; a broken or missing wire then reads RELEASED, so test the button after wiring.
        self.estop_pressed_high = pcfg.get("estop_pressed_high", True)
        self.active_low = pcfg["ir_active_low"]
        for p in [*self.pins.values(), self.estop_pin]:
            GPIO.setup(p, GPIO.IN, pull_up_down=GPIO.PUD_UP)

    def ir(self):
        """{'entry': bool active, ...} raw (debounced by the machine)."""
        return {k[:-3]: (self.G.input(p) == self.G.LOW) == self.active_low for k, p in self.pins.items()}

    def estop(self):
        return (self.G.input(self.estop_pin) == self.G.HIGH) == self.estop_pressed_high

    def close(self):
        self.G.cleanup()


class PiChute:
    """Chute servo signal straight from a Pi GPIO (servo + on its own external supply, grounds joined).
    Open loop: nothing reports where the chute really is.
    GPIO18 (or 12/13/19) = hardware PWM timer via sysfs: steady pulses; other pins use lgpio software pulses.
    Needs dtoverlay=pwm,pin=18,func=2 in /boot/firmware/config.txt; the gpio group may write the files."""
    MIN_US, MAX_US = 544, 2400          # same 0-180 deg pulse range as the Arduino Servo library
    HW_PWM = {12: 0, 18: 0, 13: 1, 19: 1}   # BCM pin -> pwmchip0 channel (Pi 4)
    SYSFS = "/sys/class/pwm/pwmchip0"

    def __init__(self, pin):
        self.pin, self.h, self.where = pin, None, f"GPIO{pin}"
        self.ch = self.HW_PWM.get(pin)
        if self.ch is not None:
            self._hw_open()
            return
        import lgpio
        self.lg = lgpio
        for chip in (0, 4):             # Pi 4 / newer Pi 5 kernels: gpiochip0; older Pi 5 kernels: gpiochip4
            try:
                self.h = lgpio.gpiochip_open(chip)
                lgpio.gpio_claim_output(self.h, pin, 0)
                return
            except lgpio.error:
                if self.h is not None:
                    lgpio.gpiochip_close(self.h)
                self.h = None
        raise RuntimeError(f"cannot claim GPIO{pin} for the chute servo")

    def _wr(self, name, val):
        with open(f"{self.pwm}/{name}", "w") as f:
            f.write(str(val))

    def _hw_open(self):
        import os, time
        self.pwm = f"{self.SYSFS}/pwm{self.ch}"
        if not os.path.isdir(self.SYSFS):
            raise RuntimeError(f"no hardware PWM for GPIO{self.pin}: add dtoverlay=pwm,pin=18,func=2 to "
                               "/boot/firmware/config.txt and reboot")
        if not os.path.isdir(self.pwm):
            with open(f"{self.SYSFS}/export", "w") as f:
                f.write(str(self.ch))
        for _ in range(20):             # udev hands the new pwmN files to the gpio group a moment after export
            try:
                self._wr("period", 20_000_000)     # 50 Hz
                return
            except PermissionError:
                time.sleep(0.05)
        raise RuntimeError(f"cannot write {self.pwm}: is the service user in the gpio group?")

    def move(self, angle, pos=None):
        """Start 50 Hz pulses for this angle; they keep running (servo holds) until the next move or close()."""
        us = int(self.MIN_US + (self.MAX_US - self.MIN_US) * angle / 180)
        if self.ch is not None:
            self._wr("duty_cycle", us * 1000)
            self._wr("enable", 1)
        else:
            self.lg.tx_servo(self.h, self.pin, us, 50)
        return us

    def close(self):
        if self.ch is not None:
            self._wr("enable", 0)
            self.ch = None
        elif self.h is not None:
            self.lg.tx_servo(self.h, self.pin, 0)
            self.lg.gpiochip_close(self.h)
            self.h = None


class MotorChute:
    """Chute servo on the motor node (Servo.h, 5 V pulses): the Pi sends CHUTE,<pos>,<angle>.
    Open loop like PiChute; the node's EVT,CHUTE only reports the pulse it is putting out."""
    MIN_US, MAX_US = 544, 2400

    def __init__(self, link, pin):
        self.link, self.where, self.seq = link, f"motor node D{pin}", None

    def move(self, angle, pos=None):
        if not self.link.alive():       # nothing would receive it: say so instead of timing a move that never happened
            raise RuntimeError("motor node not connected")
        self.seq = self.link.send("CHUTE", pos, int(angle))
        return int(self.MIN_US + (self.MAX_US - self.MIN_US) * angle / 180)

    def refused(self):
        """The node's NAK reason or "timeout" for the last move; None while pending or ACKed."""
        r = self.link.result(self.seq) if self.seq else None
        return r if r and r != "ack" else None

    def close(self):
        pass                            # the node holds the servo; its heartbeat watchdog does not move it


class Bme680:
    """Temperature/RH context on the Pi's I2C bus. The gas heater stays off: it would warm the
    sensor and skew T/RH, and BME680 gas is not one of the VOC features this line uses."""
    RETRIES = 2

    def __init__(self, bus, address):
        self.bus, self.address = bus, address
        self.i2c = self.sensor = None
        self.lock = threading.Lock()

    def _open(self):
        import bme680
        from smbus2 import SMBus
        self.i2c = SMBus(self.bus)
        self.sensor = bme680.BME680(self.address, self.i2c)
        self.sensor.set_gas_status(bme680.DISABLE_GAS_MEAS)

    def _close(self):
        if self.i2c is not None:
            try:
                self.i2c.close()
            except OSError:
                pass
        self.i2c = self.sensor = None

    def read(self):
        """(temperature_c, humidity_pct, None), or (None, None, reason); never a stale value."""
        with self.lock:
            err = None
            for _ in range(self.RETRIES + 1):
                try:
                    if self.sensor is None:
                        self._open()
                    if self.sensor.get_sensor_data():
                        d = self.sensor.data
                        return round(d.temperature, 2), round(d.humidity, 2), None
                    err = "BME680 returned no new measurement"
                except ImportError:
                    return None, None, "bme680 not installed -- run: pip install bme680"
                except (OSError, RuntimeError) as e:     # RuntimeError: nothing answers at this address
                    err = str(e)
                    self._close()
                time.sleep(0.05)
            return None, None, err


if __name__ == "__main__":      # wiring check: python3 -m fishline.hw.real [bus] [address]
    import sys
    sensor = Bme680(int(sys.argv[1]) if len(sys.argv) > 1 else 1, int(sys.argv[2], 0) if len(sys.argv) > 2 else 0x76)
    while True:
        print(sensor.read())
        time.sleep(2)
