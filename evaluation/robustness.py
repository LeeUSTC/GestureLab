"""Matched validation images under controlled camera degradations."""
import argparse
import hashlib
import json
import os
from pathlib import Path

import cv2
import numpy as np

os.environ.setdefault("YOLO_OFFLINE", "true")
os.environ.setdefault("YOLO_CONFIG_DIR", str(Path.cwd() / ".local"))
from ultralytics import YOLO


def variants(frame, seed):
    lut = np.rint(255 * (np.arange(256) / 255) ** 1.55).astype(np.uint8)
    noise = np.random.default_rng(seed).normal(0, 255 * .032, frame.shape)
    return [frame, cv2.LUT(frame, lut),
            np.clip(np.rint(frame + noise), 0, 255).astype(np.uint8),
            cv2.blur(frame, (7, 1))]


def score(boxes, truth, shape):
    # The selected validation subset contains zero or one reference per image.
    if not truth:
        return [0, len(boxes), 0]
    k, x, y, width, height = map(float, truth.split())
    h, w = shape[:2]
    a, b, c, d = (x-width/2)*w, (y-height/2)*h, (x+width/2)*w, (y+height/2)*h
    for l, t, r, bot, _, label in boxes:
        common = max(0, min(c, r)-max(a, l)) * max(0, min(d, bot)-max(b, t))
        union = (r-l)*(bot-t)+(c-a)*(d-b)-common
        if label == k and common >= .5 * union:
            return [1, len(boxes)-1, 0]
    return [0, len(boxes), 1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--weights", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    args = p.parse_args()
    model = YOLO(str(args.weights))
    assert list(model.names.values()) == ["palm", "peace", "fist"]
    cv2.setNumThreads(1)
    rows = [r for r in map(json.loads, (args.root/"full.jsonl").read_text().splitlines())
            if r["split"] == "val"]
    assert len(rows) == 2000 and sum(bool(r["boxes"].strip()) for r in rows) == 1500
    labels = ("clean", "gamma_1.55", "noise_0.032", "horizontal_blur_7")
    totals = {s: dict(tp=0, fp=0, fn=0, lost=0, gained=0, negative_errors=0,
                      misses=dict.fromkeys(("palm", "peace", "fist"), 0)) for s in labels}
    for i, row in enumerate(rows):
        frame = cv2.imread(str(args.root/"full/images/val"/(row["id"]+".jpg")))
        seed = int(hashlib.sha256(row["id"].encode()).hexdigest()[:8], 16)
        preds = model.predict(variants(frame, seed), imgsz=640, rect=False, device=0,
                              conf=.65, quantize=16, verbose=False)
        assert len(preds) == 4
        for name, pred in zip(labels, preds):
            s = totals[name]
            truth = row["boxes"].strip()
            tp, fp, fn = score(pred.boxes.data.cpu().tolist(), truth, frame.shape)
            if name == "clean":
                reference = tp
            s["lost"] += int(reference > tp)
            s["gained"] += int(reference < tp)
            s["tp"] += tp
            s["fp"] += fp
            s["fn"] += fn
            s["negative_errors"] += int(not truth and fp > 0)
            if fn:
                s["misses"][row["source"]] += 1
        if (i+1) % 250 == 0:
            print(i+1, flush=True)
    for s in totals.values():
        assert s["tp"] + s["fn"] == 1500
        s["precision"] = s["tp"] / max(1, s["tp"] + s["fp"])
        s["recall"] = s["tp"] / 1500
    report = dict(split="val", images=len(rows), conf=.65, iou=.5,
                  weights_sha256=hashlib.sha256(args.weights.read_bytes()).hexdigest(),
                  results=totals)
    args.report.write_text(json.dumps(report, indent=2)+"\n", encoding="utf8")


if __name__ == "__main__":
    main()
