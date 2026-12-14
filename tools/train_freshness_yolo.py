"""Train the 3-class fillet classifier (fresh / no_fish / spoiled) with YOLO classification.

  python tools/train_freshness_yolo.py build --out DATA [--test-days 3,7]
  python tools/train_freshness_yolo.py train --data DATA --name run
  python tools/train_freshness_yolo.py eval  --data DATA --model best.pt --out results.json

Labels (measured, not from this system): days 1-3 fresh (TVC 4.16-5.48 log CFU/g),
days 6-7 spoiled (TVC 7.75-7.86). Days 4-5 are excluded by project decision.
The same fillets were photographed every day, so every split is BY FILLET.
--test-days also holds whole days out, so a score cannot come from the photo session.
"""
import argparse, collections, json, math, random, re, shutil, sys
from pathlib import Path
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
TROUT = ROOT / "trout dataset"
DAYS = {"day1": "fresh", "day2": "fresh", "day3": "fresh", "day6": "spoiled", "day7": "spoiled"}
V1_RAW = Path(r"C:\Users\victo\OneDrive\Documents\PROJECT FISH FILLET\SD_RECOVERY_2026-10-17\home\kurasa"
              r"\Project_Fillet\fish-fillet-qc-line\raspberry_pi\captures\raw")
NAME = re.compile(r"(\d{8})F(\d+)F(\d+)([MS])\.jpg$", re.I)
SIZE = 256


def fillet_images():
    out = []
    for day, label in DAYS.items():
        for f in sorted((TROUT / day / "jpg").glob("*.jpg")):
            m = NAME.match(f.name)
            if not m:
                raise SystemExit(f"unexpected file name {f}")
            out.append(dict(path=f, day=day, label=label, fid=f"{int(m[2])}-{int(m[3])}", view=m[4].upper()))
    return out


def split_fillets(ids, seed=13):
    ids = sorted(ids); random.Random(seed).shuffle(ids)
    n_test, n_val = round(len(ids) * .2), round(len(ids) * .15)
    return {"test": set(ids[:n_test]), "val": set(ids[n_test:n_test + n_val]), "train": set(ids[n_test + n_val:])}


def load_landscape(path):
    im = cv2.imread(str(path), cv2.IMREAD_REDUCED_COLOR_4)
    return cv2.rotate(im, cv2.ROTATE_90_CLOCKWISE) if im.shape[0] > im.shape[1] else im


def fillet_mask(im):
    """Largest blob that differs from the board colour, measured from the image border."""
    lab = cv2.cvtColor(cv2.GaussianBlur(im, (9, 9), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    h, w = lab.shape[:2]; b = max(h, w) // 25
    border = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3), lab[:, :b].reshape(-1, 3), lab[:, -b:].reshape(-1, 3)])
    d = np.abs(lab - np.median(border, axis=0)) * np.array([.45, 1.0, 1.0], np.float32)
    raw = (d.sum(axis=2) > 16).astype(np.uint8) * 255
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    raw = cv2.morphologyEx(cv2.morphologyEx(raw, cv2.MORPH_OPEN, k), cv2.MORPH_CLOSE, k, iterations=2)
    cs, _ = cv2.findContours(raw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cs:
        return None
    c = max(cs, key=cv2.contourArea)
    m = np.zeros((h, w), np.uint8); cv2.drawContours(m, [c], -1, 255, -1)
    frac = cv2.contourArea(c) / (h * w)
    return m if .05 < frac < .75 else None


def composite(im, mask, bg, rng, jitter=True):
    """Paste the fillet on a belt frame, 640x480, so the belt alone never means no_fish."""
    bg = cv2.resize(bg, (640, 480)).copy()
    x, y, w, h = cv2.boundingRect(mask)
    cut, cm = im[y:y + h, x:x + w].astype(np.float32), mask[y:y + h, x:x + w]
    s = rng.uniform(.45, .75) * 640 / max(w, h)
    cut = cv2.resize(cut, None, fx=s, fy=s, interpolation=cv2.INTER_AREA); cm = cv2.resize(cm, None, fx=s, fy=s)
    if cut.shape[0] > 440:
        s = 440 / cut.shape[0]; cut = cv2.resize(cut, None, fx=s, fy=s); cm = cv2.resize(cm, None, fx=s, fy=s)
    if jitter:
        cut = cut * np.array([rng.uniform(.88, 1.12) for _ in range(3)], np.float32)
    a = cv2.GaussianBlur(cm, (5, 5), 0)[..., None].astype(np.float32) / 255
    ch, cw = cut.shape[:2]
    y0, x0 = rng.randint(10, 470 - ch), rng.randint(10, 630 - cw)
    roi = bg[y0:y0 + ch, x0:x0 + cw].astype(np.float32)
    bg[y0:y0 + ch, x0:x0 + cw] = np.clip(cut * a + roi * (1 - a), 0, 255).astype(np.uint8)
    return bg


def empty_board(im, mask):
    fill = np.median(im[mask == 0], axis=0)
    out = im.copy(); big = cv2.dilate(mask, np.ones((25, 25), np.uint8)); out[big > 0] = fill
    return cv2.GaussianBlur(out, (21, 21), 0)


def jitter_frame(im, rng):
    im = cv2.flip(im, rng.choice([-1, 0, 1])) if rng.random() < .7 else im
    h, w = im.shape[:2]; f = rng.uniform(.8, 1)
    ch, cw = int(h * f), int(w * f); y, x = rng.randint(0, h - ch), rng.randint(0, w - cw)
    g = rng.uniform(.7, 1.3)
    return np.clip(im[y:y + ch, x:x + cw].astype(np.float32) * g, 0, 255).astype(np.uint8)


def save(data, split, label, name, im):
    p = data / split / label; p.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(p / (name + ".jpg")), cv2.resize(im, (SIZE, SIZE), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 93])


def add_build_photos(data, d, label, belts):
    """Split the camera's own photos BY BURST (fish: shots <=10 s apart show the same fillet setup) or by photo (no_fish);
    edited copies (<dir>_brightness, <dir>_aug) go to train only, with their source."""
    photos = sorted(d.glob("*.png")) + sorted(d.glob("*.jpg"))
    groups = []
    for p in photos:
        t = re.search(r"(\d{8})_(\d{2})(\d{2})(\d{2})$", p.stem)
        sec = int(t[2]) * 3600 + int(t[3]) * 60 + int(t[4]) if t else None
        if label != "no_fish" and groups and sec is not None and groups[-1][0] is not None and sec - groups[-1][0] <= 10:
            groups[-1][0] = sec; groups[-1][1].append(p)
        else:
            groups.append([sec, [p]])
    order = [g[1] for g in groups]; random.Random(13).shuffle(order); n = len(photos); split_of = {}; done = 0
    for g in order:
        s = "test" if done < round(n * .15) else "val" if done < round(n * .3) else "train"
        split_of.update({p.stem: s for p in g}); done += len(g)
    for p in photos:
        s, im = split_of[p.stem], cv2.imread(str(p))
        if label == "no_fish":
            belts[s].append(im)             # also a background for pasted fillets: this board with a fillet is still fish
        save(data, s, label, f"build_{p.stem}", im)
        if s == "train":
            for suffix in ("_brightness", "_aug"):
                for c in sorted((d.parent / f"{d.name}{suffix}").glob(f"{p.stem}_*")):
                    save(data, s, label, f"build_{c.stem}", cv2.imread(str(c)))


def build(a):
    data = Path(a.out); shutil.rmtree(data, ignore_errors=True)
    rng = random.Random(13)
    imgs = fillet_images()
    sp = split_fillets({i["fid"] for i in imgs})
    assert not (sp["train"] & sp["test"] or sp["train"] & sp["val"] or sp["val"] & sp["test"]), "fillet leakage"
    test_days = {f"day{d}" for d in a.test_days.split(",")} if a.test_days else None

    noth = [l.split() for l in (ROOT / "tools/no_fish_captures.txt").read_text().splitlines() if l.strip() and l[0] != "#"]
    belts = {"train": [], "val": [], "test": []}
    for name, s, kind in noth:
        im = cv2.imread(str(V1_RAW / name))
        if kind == "belt":
            belts[s].append(im)
        save(data, s, "no_fish", f"real_{Path(name).stem}", im)
        if s == "train":
            for k in range(8):
                save(data, s, "no_fish", f"real_{Path(name).stem}_a{k}", jitter_frame(im, rng))
    for label, dirs in (("no_fish", a.extra_nofish), ("fresh", a.extra_fresh), ("spoiled", a.extra_spoiled)):
        for d in map(Path, dirs):           # current-build photos (python3 ~/snap.py <label> N on the Pi)
            add_build_photos(data, d, label, belts)
    counts = collections.Counter(); bad = 0
    for i in imgs:
        s = next(k for k, v in sp.items() if i["fid"] in v)
        if test_days:   # a run with held-out days: test = unseen fillets on unseen days; train never sees those days
            if s == "test" and i["day"] not in test_days:
                continue
            if s != "test" and i["day"] in test_days:
                continue
        im = load_landscape(i["path"]); mask = fillet_mask(im)
        stem = f"{i['day']}_{i['fid']}_{i['view']}"
        save(data, s, i["label"], f"orig_{stem}", im); counts[s, i["label"]] += 1
        if mask is None:
            bad += 1; continue
        save(data, s, i["label"], f"belt_{stem}", composite(im, mask, rng.choice(belts[s]), rng, s == "train"))
        if i["view"] == "M":
            save(data, s, "no_fish", f"board_{stem}", empty_board(im, mask))
    json.dump({"fillets": {k: sorted(v) for k, v in sp.items()}, "test_days": a.test_days, "no_mask": bad},
              open(data / "split.json", "w"), indent=1)
    print("originals", dict(counts), "| no segmentation:", bad)


def train(a):
    from ultralytics import YOLO
    m = YOLO(a.weights)
    m.train(data=str(Path(a.data).resolve()), epochs=a.epochs, patience=10, imgsz=224, batch=32, device="cpu", workers=4,
            seed=13, deterministic=True, project=str(Path(a.project).resolve()), name=a.name, exist_ok=True, plots=False,
            hsv_h=.01, hsv_s=.25, hsv_v=.3, fliplr=.5, flipud=.5, erasing=0, auto_augment=None, degrees=10, scale=.2, verbose=False)


def clopper(k, n):
    """Exact 95 % CI for a proportion (bisection on the binomial tail, no scipy needed)."""
    def tail(p, lo, hi):
        return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(lo, hi + 1))

    def solve(f, a=0., b=1.):
        for _ in range(60):
            m = (a + b) / 2
            a, b = (m, b) if f(m) else (a, m)
        return a
    lower = 0. if k == 0 else solve(lambda p: tail(p, k, n) < .025)
    upper = 1. if k == n else solve(lambda p: tail(p, 0, k) > .025)
    return round(lower, 4), round(upper, 4)


def evaluate(a):
    from ultralytics import YOLO
    m = YOLO(a.model); names = m.names
    rows = []
    for f in sorted(Path(a.data, "test").glob("*/*.jpg")):
        r = m.predict(cv2.imread(str(f)), imgsz=224, device="cpu", verbose=False)[0]
        p = r.probs.data.cpu().numpy()
        rows.append(dict(file=f.name, true=f.parent.name, pred=names[int(p.argmax())], conf=float(p.max()), src=f.name.split("_")[0]))
    out = {"n": len(rows)}
    for src in ("orig", "belt", "real", "board", "build", "all"):
        R = [r for r in rows if src == "all" or r["src"] == src]
        if not R:
            continue
        k = sum(r["true"] == r["pred"] for r in R)
        conf = [r for r in R if r["conf"] >= a.tau]
        out[src] = dict(n=len(R), acc=round(k / len(R), 4), ci95=clopper(k, len(R)),
                        confusion={f"{t}>{p}": n for (t, p), n in sorted(collections.Counter((r["true"], r["pred"]) for r in R).items())},
                        answered_at_tau=len(conf), acc_answered=round(sum(r["true"] == r["pred"] for r in conf) / max(1, len(conf)), 4))
    fresh_as_spoiled = sum(r["true"] == "spoiled" and r["pred"] == "fresh" and r["conf"] >= a.tau for r in rows)
    out["spoiled_passed_as_fresh_at_tau"] = fresh_as_spoiled
    json.dump(out, open(a.out, "w"), indent=1)
    json.dump(rows, open(str(a.out) + ".rows.json", "w"))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); s = ap.add_subparsers(dest="cmd", required=True)
    b = s.add_parser("build"); b.add_argument("--out", required=True); b.add_argument("--test-days", default=""); b.add_argument("--extra-nofish", nargs="*", default=[]); b.add_argument("--extra-fresh", nargs="*", default=[]); b.add_argument("--extra-spoiled", nargs="*", default=[]); b.set_defaults(fn=build)
    t = s.add_parser("train"); t.add_argument("--data", required=True); t.add_argument("--project", default="runs"); t.add_argument("--name", default="fillet")
    t.add_argument("--epochs", type=int, default=30); t.add_argument("--weights", default="yolo11n-cls.pt"); t.set_defaults(fn=train)
    e = s.add_parser("eval"); e.add_argument("--data", required=True); e.add_argument("--model", required=True); e.add_argument("--out", required=True)
    e.add_argument("--tau", type=float, default=.8); e.set_defaults(fn=evaluate)
    a = ap.parse_args(); a.fn(a)
