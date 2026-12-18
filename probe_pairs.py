"""Validation-only two-target probe. Never persist source images or composites."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
os.environ.setdefault("YOLO_OFFLINE", "true")
os.environ.setdefault("YOLO_AUTOINSTALL", "false")
os.environ.setdefault("YOLO_CONFIG_DIR", str(HERE / ".local"))
os.environ.setdefault("MPLCONFIGDIR", str(HERE / ".local" / "mpl"))


def pairs(root, seed):
    groups = {name: [] for name in ("palm", "peace", "fist")}
    with (root / "full.jsonl").open(encoding="utf-8") as manifest:
        for line in manifest:
            row = json.loads(line)
            if row["split"] == "val" and row["source"] in groups:
                groups[row["source"]].append(row)
    rng = random.Random(seed)
    for group in groups.values():
        group.sort(key=lambda row: row["id"])
        rng.shuffle(group)
    for kind, count in (("palm", 100), ("peace", 50), ("fist", 50)):
        for i in range(count):
            a = groups["palm"].pop()
            pool = groups[kind]
            index = next(j for j, b in enumerate(pool) if a["user"] != b["user"])
            b = pool.pop(index)
            yield kind, (a, b) if i % 2 else (b, a)


def composite(root, rows):
    canvas = np.full((720, 1280, 3), 114, np.uint8)
    truth = []
    for side, row in enumerate(rows):
        image = cv2.imread(str(root / "full/images/val" / (row["id"] + ".jpg")))
        h, w = image.shape[:2]
        ratio = min(640 / w, 720 / h)
        w, h = round(w * ratio), round(h * ratio)
        l, t = 640 * side + (640 - w) // 2, (720 - h) // 2
        canvas[t:t+h, l:l+w] = cv2.resize(image, (w, h), interpolation=cv2.INTER_AREA)
        k, x, y, bw, bh = map(float, row["boxes"].split())
        truth.append((l + (x-bw/2)*w, t + (y-bh/2)*h,
                      l + (x+bw/2)*w, t + (y+bh/2)*h, int(k)))
    return canvas, truth


def iou(a, b):
    def area(box):
        return (box[2]-box[0]) * (box[3]-box[1])
    overlap = max(0, min(a[2], b[2])-max(a[0], b[0])) * max(0, min(a[3], b[3])-max(a[1], b[1]))
    return overlap / (area(a) + area(b) - overlap)


def main():
    from ultralytics import YOLO
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=Path("D:/Codex/GestureLabData"))
    p.add_argument("--weights", type=Path, default=HERE / "best.pt")
    p.add_argument("--report", type=Path, default=HERE / "pair_metrics.json")
    args = p.parse_args()
    model = YOLO(str(args.weights))
    assert model.names == {0: "palm", 1: "peace", 2: "fist"}
    seed = 20261215
    summary = {}
    for kind, rows in pairs(args.root, seed):
        frame, truth = composite(args.root, rows)
        pred = model.predict(frame, device=0, conf=.45, quantize=16, imgsz=640, verbose=False)[0]
        boxes = sorted(pred.boxes.data.cpu().tolist(), key=lambda b: b[0]+b[2])
        stats = summary.setdefault("palm+" + kind, dict(total=0, both_matched=0, two_strong_palms=0))
        stats["total"] += 1
        if len(boxes) == 2 and min(b[4] for b in boxes) >= .65:
            stats["two_strong_palms"] += int(all(b[5] == 0 for b in boxes))
            stats["both_matched"] += int(all(b[5] == gt[4] and iou(b, gt) >= .5
                                             for b, gt in zip(boxes, truth)))
    report = dict(data="HaGRIDv2 val synthetic pairs, distinct people per pair", seed=seed,
                  weights_sha256=hashlib.sha256(args.weights.read_bytes()).hexdigest(),
                  canvas=[1280, 720], imgsz=640, fp16=True, predict_conf=.45,
                  required_count=2, min_conf=.65, match_iou=.5, counts=summary)
    result = json.dumps(report, indent=2)
    print(result)
    args.report.write_text(result + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
