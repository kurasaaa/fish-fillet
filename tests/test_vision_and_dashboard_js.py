"""Real-model checks (skipped without TensorFlow) and a headless run of the dashboard's render() in Node
against real simulator snapshots (skipped without node)."""
import json
import shutil
import subprocess
import time
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
CFG = ROOT / "config" / "machine_config.example.toml"


def test_image_check_rejects_bad_frames():
    from fishline.vision.worker import image_check
    c = {"min_mean": 30, "max_mean": 225, "min_sharpness": 20.0}
    assert "too dark" in image_check(np.zeros((480, 640, 3), np.uint8), c)[1]
    assert "overexposed" in image_check(np.full((480, 640, 3), 250, np.uint8), c)[1]
    assert "blurred" in image_check(np.full((480, 640, 3), 120, np.uint8), c)[1]
    assert image_check(None, c)[1] == "empty or corrupt frame"
    rng = np.random.default_rng(0)
    assert image_check(rng.integers(40, 200, (480, 640, 3), dtype=np.uint8), c)[1] is None


@pytest.mark.parametrize("path", ["models/fillet_yolo11n_cls_withspoiled.pt", "models/fillet_yolo11n_cls_withspoiled_ncnn_model"])
def test_yolo_model_sees_no_fillet_and_checks_class_order(path):
    pytest.importorskip("ultralytics")
    if path.endswith("_model"):
        pytest.importorskip("ncnn")
    import tomllib
    from fishline.vision.worker import Classifier
    m = {**tomllib.load(open(CFG, "rb"))["model"], "path": path}
    i, label, conf, probs = Classifier(m, ROOT).classify(np.full((480, 640, 3), 128, np.uint8))
    assert label == "no_fish" and m["labels"][i] == label and abs(sum(probs) - 1) < 1e-3
    with pytest.raises(ValueError, match="model classes"):      # a swapped order must never load
        Classifier({**m, "labels": ["no_fish", "fresh", "spoiled"]}, ROOT)


def test_real_model_loads_and_checks_shape():
    pytest.importorskip("tensorflow")
    import tomllib
    from fishline.vision.worker import Classifier
    m = {**tomllib.load(open(CFG, "rb"))["model"], "path": "models/final_model.keras", "labels": ["fresh", "spoiled"]}
    clf = Classifier(m, ROOT)
    i, label, conf, probs = clf.classify(np.full((480, 640, 3), 128, np.uint8))
    assert label in m["labels"] and abs(sum(probs) - 1) < 1e-3 and abs(conf - max(probs)) < 1e-3
    with pytest.raises(ValueError, match="outputs"):
        Classifier({**m, "labels": ["fresh", "spoiled", "other"]}, ROOT)
    with pytest.raises(ValueError, match="input"):
        Classifier({**m, "input_size": 160}, ROOT)


def test_vision_worker_reports_missing_camera_as_cam001(tmp_path):
    """Real subprocess plumbing: no camera on this machine -> fatal CAM-001, never a fake 'ready'."""
    from fishline import config as C
    from fishline.vision.client import VisionClient
    cfg, _ = C.load(CFG, extra={"camera.usb_device": "/dev/v4l/by-id/does-not-exist-video-index0",
                                     "camera.save_dir": str(tmp_path)})
    vc = VisionClient(cfg)
    vc.start()
    for _ in range(600):
        if vc.status()[0] != "starting":
            break
        time.sleep(0.05)
    vc.stop()
    assert vc.status()[0] == "failed" and vc.status()[2] == "CAM-001", vc.status()


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_dashboard_render_runs_on_real_snapshots(tmp_path):
    from fishline.sim.runner import run
    from fishline.sim.scenarios import BY_ID
    snaps = []
    for sid in ("N02", "F15", "F24", "N12"):
        r = run(BY_ID[sid], CFG)
        snaps.append(r["machine"].snapshot())
    html = (ROOT / "fishline" / "dashboard" / "index.html").read_text(encoding="utf-8")
    script = html.split("<script>")[1].split("</script>")[0].replace("connect();", "")
    ids = set(__import__("re").findall(r'id="([^"]+)"', html))
    harness = """
const els = {};
const mk = id => ({id, textContent:'', innerHTML:'', className:'', disabled:false, style:{}, dataset:{},
  classList:{toggle(){}, add(){}, remove(){}}, set onclick(f){}});
global.document = {getElementById: id => { if (!KNOWN.has(id)) throw new Error('missing element #' + id); return els[id] ??= mk(id); },
                   querySelectorAll: () => [], body: {style:{}}};
global.setInterval = () => 0; global.EventSource = function(){}; global.location = {search: ''};
""" + f"const KNOWN = new Set({json.dumps(sorted(ids))});\n" + script + f"""
for (const s of {json.dumps(snaps, default=str)}) {{ S = s; render(); }}
console.log('rendered', els['state'].textContent, '|', els['pillText'].textContent);
"""
    f = tmp_path / "h.js"
    f.write_text(harness, encoding="utf-8")
    out = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert "rendered" in out.stdout
