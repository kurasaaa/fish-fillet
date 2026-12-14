"""Vision worker subprocess: camera capture (USB or CSI) + image validation + CNN + defect scan.

Ported from V1 raspberry_pi/cnn_worker.py (webcam discovery/reopen logic kept as-is).
Protocol: JSON lines. stdin: {"cmd":"init","cfg":{...}}, {"cmd":"capture","cycle":ID}, {"cmd":"stop"}.
stdout: {"type":"ready"} | {"type":"fatal","code","detail"} | {"type":"captured",...} | {"type":"result",...}
stderr: human-readable log.

    python -m fishline.vision.worker --list-cameras      # diagnose cameras without TensorFlow
"""
import glob
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np


def emit(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def log(msg):
    print(f"[vision] {msg}", file=sys.stderr, flush=True)


# ====================================================================== USB camera
DEV_ROOT, SYSFS_V4L = "/dev", "/sys/class/video4linux"
NON_WEBCAM_NAME_HINTS = ("bcm2835", "codec", "isp", "hevc", "rpivid", "pispbe", "rp1-cfe", "unicam",
                         "mem2mem", "encoder", "decoder")


def _read_text(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


def _node_info(dev_path):
    real = os.path.realpath(dev_path)
    base = os.path.basename(real)
    return real, _read_text(os.path.join(SYSFS_V4L, base, "name")), _read_text(os.path.join(SYSFS_V4L, base, "index"))


def _video_number(path):
    m = re.search(r"video(\d+)$", path)
    return int(m.group(1)) if m else None


def list_camera_candidates():
    seen, out = set(), []
    for p in sorted(glob.glob(os.path.join(DEV_ROOT, "v4l", "by-id", "*-video-index0"))):
        real, name, _ = _node_info(p)
        if real not in seen:
            seen.add(real)
            out.append((p, f"{name or 'USB camera'} [{real}]"))
    nodes = sorted(glob.glob(os.path.join(DEV_ROOT, "video*")), key=lambda d: _video_number(d) or 1 << 30)
    for d in nodes:
        real, name, index = _node_info(d)
        if real in seen or _video_number(real) is None or index not in ("", "0"):
            continue
        if any(h in name.lower() for h in NON_WEBCAM_NAME_HINTS):
            continue
        seen.add(real)
        out.append((real, f"{name or 'video device'} [{real}]"))
    return out


def _first_good_frame(cap, tries):
    last = None
    for _ in range(tries):
        ok, frame = cap.read()
        if ok and frame is not None and frame.size and frame.ndim == 3:
            last = frame
            if float(frame.mean()) > 2.0:
                return frame
    return last


def open_usb(device, width, height):
    cands = list_camera_candidates() if device == "auto" else [(device if not device.isdigit() else f"/dev/video{device}", device)]
    problems = []
    for dev, label in cands:
        real = os.path.realpath(dev)
        if os.name != "nt" and not os.path.exists(real):
            problems.append(f"{dev} does not exist")
            continue
        n = _video_number(real)
        target = n if n is not None else dev
        for backend in (cv2.CAP_V4L2, cv2.CAP_ANY):
            for fourcc in ("MJPG", "YUYV", None):
                cap = cv2.VideoCapture(target, backend)
                if not cap.isOpened():
                    cap.release()
                    break
                if fourcc:
                    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fourcc))
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                if _first_good_frame(cap, 10) is not None:
                    log(f"USB camera {label} opened")
                    return cap
                cap.release()
        problems.append(f"{label}: opened but no frames")
    raise RuntimeError("no working USB camera: " + (" | ".join(problems) or "none found"))


class UsbCamera:
    def __init__(self, c):
        self.c = c
        self.cap = open_usb(c["usb_device"], c["width"], c["height"])
        af = c.get("af_mode", "continuous") == "continuous"
        self.cap.set(cv2.CAP_PROP_AUTOFOCUS, 1 if af else 0)
        self.fix_exposure()

    def fix_exposure(self):
        """Fixed exposure / gain / white balance so the light, not the camera's auto mode, sets brightness and colour."""
        c, ctl = self.c, []
        if c.get("exposure", 0):
            ctl += ["auto_exposure=1", "exposure_dynamic_framerate=0", f"exposure_time_absolute={c['exposure']}", f"gain={c.get('gain', 0)}"]
        else:
            ctl += ["auto_exposure=3"]
        ctl += [f"white_balance_automatic=0,white_balance_temperature={c['wb_temperature']}"] if c.get("wb_temperature", 0)             else ["white_balance_automatic=1"]
        if c["usb_device"] == "auto" or os.name == "nt":
            log("fixed exposure/white balance not applied: needs a named /dev device and v4l2-ctl")
            return
        for item in ctl:    # one call each: an unsupported control must not stop the others
            r = subprocess.run(["v4l2-ctl", "-d", c["usb_device"], "-c", item], capture_output=True, text=True)
            if r.returncode:
                log(f"camera setting {item} refused: {(r.stderr or r.stdout).strip()}")
        time.sleep(0.5)     # let the sensor settle on the new exposure

    def grab(self):
        for attempt in range(3):
            for _ in range(5):                  # flush stale buffered frames
                self.cap.grab()
            ok, frame = self.cap.read()
            if ok and frame is not None and frame.size:
                return frame
            log(f"capture failed, reopening camera (attempt {attempt + 1})")
            self.cap.release()
            time.sleep(1.0)
            self.cap = open_usb(self.c["usb_device"], self.c["width"], self.c["height"])
            self.fix_exposure()
        raise RuntimeError("camera stopped delivering frames")


class CsiCamera:
    """Pi Camera Module 3 NoIR via picamera2 (installed with Raspberry Pi OS: python3-picamera2)."""

    def __init__(self, c):
        from picamera2 import Picamera2
        self.cam = Picamera2()
        # "RGB888" in picamera2 is BGR byte order -> directly usable by OpenCV
        self.cam.configure(self.cam.create_still_configuration(main={"size": (c["width"], c["height"]),
                                                                      "format": "RGB888"}))
        self.cam.start()
        if c.get("af_mode", "continuous") == "continuous":
            self.cam.set_controls({"AfMode": 2})     # 2 = libcamera AfModeContinuous; Camera Module 3 starts in manual focus
        time.sleep(1.0)

    def grab(self):
        return self.cam.capture_array()


# ====================================================================== model
class Classifier:
    def __init__(self, m, base_dir):
        path = Path(m["path"])
        path = path if path.is_absolute() else Path(base_dir) / path
        if not path.exists():
            raise FileNotFoundError(f"{path} not found")
        self.labels, self.size = m["labels"], m["input_size"]
        self.yolo = None
        if path.suffix == ".pt" or path.is_dir():        # YOLO classifier: .pt, or an exported *_ncnn_model folder
            from ultralytics import YOLO
            self.yolo = YOLO(str(path), task="classify")
            self.yolo.predict(np.zeros((self.size, self.size, 3), np.uint8), imgsz=self.size, device="cpu", verbose=False)
            names = [self.yolo.names[i] for i in sorted(self.yolo.names)]
            if names != list(self.labels):
                raise ValueError(f"model classes {names} != model.labels {self.labels}")
            return
        if path.suffix == ".tflite":
            try:
                from tflite_runtime.interpreter import Interpreter
            except ImportError:
                from tensorflow.lite import Interpreter
            self.it = Interpreter(model_path=str(path), num_threads=m.get("num_threads", 4))
            self.it.allocate_tensors()
            inp, out = self.it.get_input_details()[0], self.it.get_output_details()[0]
            shape, n_out = tuple(inp["shape"][1:3]), int(out["shape"][-1])
            self.predict = lambda x: (self.it.set_tensor(inp["index"], x.astype(inp["dtype"])), self.it.invoke(),
                                      self.it.get_tensor(out["index"])[0])[-1]
        else:
            import tensorflow as tf
            from tensorflow.keras.applications.mobilenet_v2 import preprocess_input
            tf.config.threading.set_intra_op_parallelism_threads(m.get("num_threads", 4))
            model = tf.keras.models.load_model(str(path), custom_objects={"preprocess_input": preprocess_input})
            shape, n_out = tuple(model.input_shape[1:3]), int(model.output_shape[-1])
            self.predict = lambda x: model(x, training=False).numpy()[0]
        if shape != (self.size, self.size):
            raise ValueError(f"model input {shape} != model.input_size {self.size}")
        if n_out != len(self.labels):
            raise ValueError(f"model has {n_out} outputs but model.labels has {len(self.labels)}")
        self.predict(np.zeros((1, self.size, self.size, 3), np.float32))      # warm-up

    def classify(self, bgr):
        # squash-resize to the square input; the Keras fallback takes RGB 0-255 (its preprocessing is inside the model)
        square = cv2.resize(bgr, (self.size, self.size), interpolation=cv2.INTER_LINEAR)
        if self.yolo is not None:                        # YOLO takes BGR uint8 and normalises inside
            probs = self.yolo.predict(square, imgsz=self.size, device="cpu", verbose=False)[0].probs.data.cpu().numpy()
            i = int(np.argmax(probs))
            return i, self.labels[i], float(probs[i]), [round(float(p), 4) for p in probs]
        x = cv2.cvtColor(square, cv2.COLOR_BGR2RGB)
        probs = np.asarray(self.predict(np.expand_dims(x.astype(np.float32), 0)), dtype=float)
        i = int(np.argmax(probs))
        return i, self.labels[i], float(probs[i]), [round(float(p), 4) for p in probs]


def image_check(frame, c):
    """Returns (stats, problem-or-None)."""
    if frame is None or not frame.size or frame.ndim != 3:
        return {}, "empty or corrupt frame"
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    mean, sharp = float(gray.mean()), float(cv2.Laplacian(gray, cv2.CV_64F).var())
    stats = {"mean": round(mean, 1), "sharpness": round(sharp, 1), "w": frame.shape[1], "h": frame.shape[0]}
    if mean < c["min_mean"]:
        return stats, f"too dark: mean {mean:.1f} < {c['min_mean']}"
    if mean > c["max_mean"]:
        return stats, f"overexposed: mean {mean:.1f} > {c['max_mean']}"
    if sharp < c["min_sharpness"]:
        return stats, f"blurred: sharpness {sharp:.1f} < {c['min_sharpness']}"
    return stats, None


def serve(cfg):
    from .anomaly_detector import AnomalyConfig, run_anomaly_check
    c, base = cfg["camera"], cfg["_base_dir"]
    save = Path(c["save_dir"]) if Path(c["save_dir"]).is_absolute() else Path(base) / c["save_dir"]
    (save / "raw").mkdir(parents=True, exist_ok=True)
    (save / "annotated").mkdir(parents=True, exist_ok=True)
    try:
        cam = UsbCamera(c) if c["backend"] == "usb" else CsiCamera(c)
    except Exception as e:
        emit({"type": "fatal", "code": "CAM-001", "detail": str(e)})
        return
    try:
        clf = Classifier({**cfg["model"]}, base)
    except Exception as e:
        emit({"type": "fatal", "code": "CNN-001", "detail": f"{type(e).__name__}: {e}"})
        return
    an = cfg["anomaly"]
    acfg = AnomalyConfig(dark_delta_from_flesh=an["dark_delta"], min_spot_area_px=an["min_area_px"],
                         edge_margin_px=an["edge_margin_px"], roi=tuple(float(v) for v in an.get("roi", (0, 0, 1, 1))),
                         bg_ab=tuple(float(v) for v in an["bg_ab"]) if an.get("bg_ab") else None)
    emit({"type": "ready"})
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        if req.get("cmd") == "stop":
            break
        if req.get("cmd") != "capture":
            continue
        cid = req["cycle"]
        try:
            frame = cam.grab()
        except Exception as e:
            emit({"type": "captured", "cycle": cid, "ok": False, "code": "CAM-002", "detail": str(e)})
            continue
        stats, problem = image_check(frame, c)
        raw = save / "raw" / f"{cid}.png"           # lossless: no JPEG step before inference
        cv2.imwrite(str(raw), frame)
        if problem:
            emit({"type": "captured", "cycle": cid, "ok": False, "code": "CAM-003", "detail": problem,
                  "path": str(raw), "stats": stats})
            continue
        emit({"type": "captured", "cycle": cid, "ok": True, "path": str(raw), "stats": stats})
        t0 = time.monotonic()
        try:
            idx, label, conf, probs = clf.classify(frame)
        except Exception as e:
            emit({"type": "result", "cycle": cid, "ok": False, "detail": f"{type(e).__name__}: {e}"})
            continue
        dur = time.monotonic() - t0
        anomaly = {"verdict": "not_run"}
        if an["enabled"] and label == "fresh":
            anomaly = run_anomaly_check(str(raw), str(save / "annotated" / f"{cid}_anomaly.jpg"), acfg)
        elif not an["enabled"]:
            anomaly = {"verdict": "clean", "note": "defect scan disabled in config"}
        emit({"type": "result", "cycle": cid, "ok": True, "index": idx, "label": label, "confidence": conf,
              "probs": probs, "duration_s": round(dur, 3), "anomaly": anomaly})


def main():
    if "--list-cameras" in sys.argv:
        for dev, label in list_camera_candidates():
            print(dev, "->", label)
        try:
            from picamera2 import Picamera2
            print("CSI cameras:", Picamera2.global_camera_info())
        except ImportError:
            print("picamera2 not installed (only needed for camera.backend = 'csi')")
        return
    first = sys.stdin.readline()
    try:
        cfg = json.loads(first)["cfg"]
    except (json.JSONDecodeError, KeyError):
        emit({"type": "fatal", "code": "CNN-002", "detail": "worker expected an init message"})
        return
    cv2.setNumThreads(1)
    serve(cfg)


if __name__ == "__main__":
    main()
