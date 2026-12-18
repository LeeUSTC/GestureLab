"""Recalculate published summary values and independent synthetic controls."""
import csv
import json
from math import isclose
from pathlib import Path
from statistics import median
from evaluation.evaluate_swipe import trial
from evaluation.pan_ablation import measure, synthetic
from math import pi

ROOT = Path(__file__).resolve().parents[1] / "results"


def read(name):
    return json.loads((ROOT / (name + ".json")).read_text(encoding="utf8"))


def check(ok, label):
    if not ok:
        raise ValueError(label)


def main():
    with (ROOT / "training_metrics.csv").open(encoding="utf8") as file:
        train = list(csv.DictReader(file))
    key = "metrics/mAP50-95(B)"
    best = max(train, key=lambda row: float(row[key]))
    check(len(train) == 20 and best["epoch"] == "20", "validation history")
    test = read("test_metrics")
    classes = test["classes"].values()
    check(test["images"] == 2000 and sum(test["negative_frames"].values()) == 500, "split")
    for c in classes:
        check(c["tp"] + c["fn"] == 500, "positives per class")
        check(isclose(c["precision"], c["tp"] / (c["tp"] + c["fp"])), "precision")
        check(isclose(c["recall"], c["tp"] / 500), "recall")
    for field, key_name in [("ap50", "map50"), ("ap5095", "map5095")]:
        check(isclose(sum(c[field] for c in classes)/3, test[key_name]), key_name)
    print(f"Validation epoch {best['epoch']}: {float(best[key]):.2%}")
    print(f"Test mAP50={test['map50']:.2%}, mAP50-95={test['map5095']:.2%}")
    robust = read("robustness")
    pairs = read("pair_metrics")
    check(test["sha256"] == robust["weights_sha256"] == pairs["weights_sha256"], "weights")
    base = robust["results"]["clean"]["tp"]
    for name, row in robust["results"].items():
        check(row["tp"] + row["fn"] == 1500 and row["tp"] == base-row["lost"]+row["gained"], name)
        check(row["fn"] == sum(row["misses"].values()), name)
        print(f"{name}: {row['tp']}/1500")
    clicks = read("click_metrics")
    for kind in ("raw", "edge", "state"):
        row = clicks[kind]
        check(row["total"] == sum(row["counts"]) + row["outside"], kind)
        check(len(row["counts"]) == len(clicks["start_frames"]), kind)
        check(row["misses"] == row["counts"].count(0), kind)
        check(row["additional"] == row["total"] - len(row["counts"]) + row["misses"], kind)
        check(row["median_ms"] == median(v for v in row["first_ms"] if v is not None), kind)
        print(f"{kind}: {row['total']} events, median {row['median_ms']} ms")
    pan = read("pan_metrics")
    for task in ("pan", "zoom", "combined"):
        runs = [measure(synthetic(fps, angle, task)) for fps in (15,20,25,30)
                for angle in ([i*pi/10 for i in range(20)] if task == "pan" else [0])]
        check(len(runs) == pan[task]["trials"], task)
        for mode in ("unlocked","locked"):
            for metric, expected in pan[task][mode].items():
                check(round(median(r[mode][metric] for r in runs), 6) == expected, task)
    n = sum(trial(seed, fps, direction) == "correct" for fps in (15,20,25,30)
            for direction in (-1,1) for seed in range(50))
    check(n == 400, "swipe")
    print("Passed: 88 synthetic two-hand trials, 400 synthetic swipes.")


if __name__ == "__main__":
    main()
