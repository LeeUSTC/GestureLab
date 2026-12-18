"""Hidden 10s camera + YOLO + synthetic motion benchmark. No mouse output."""
import math
import statistics
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

from gesturelab import practice
from gesturelab.control import Hand


def benchmark():
    root = practice.tk.Tk()
    root.withdraw()
    args = SimpleNamespace(photo=True, bench=0, weights=practice.HERE / "best.pt", camera=0)
    app = practice.App(root, args)
    # Withdrawn widgets would otherwise report 1x1 and skip image rendering.
    app.pad.winfo_width = lambda: 600
    app.pad.winfo_height = lambda: 480
    app.zoom.wait()
    process, draw = app.photo_frame, app.draw
    stamps, delays = [], []

    def motion(hands, image, aspect):
        # Real detections are already drawn on the preview. Replace only the
        # controller input so every run gets the same motion after warm-up.
        t = max(0., time.perf_counter() - app.first - .65)
        span = .45 + .17 * math.sin(t*3)
        x, y = .5 + .1 * math.cos(t*4), .5 + .07 * math.sin(t*4)
        pair = [Hand("palm", x + sign*span/2, y, .92, .12, .22) for sign in (-1,1)]
        return process(pair, image, aspect)

    def render():
        draw()
        if app.zoom.state == "tracking" and app.last and (not stamps or stamps[-1] != app.last):
            stamps.append(app.last)
            delays.append((time.perf_counter()-app.last)*1000)

    def stop():
        if app.error or time.perf_counter()-app.started > 70 or (stamps and stamps[-1]-stamps[0] >= 10):
            app.close()
        else:
            root.after(20, stop)

    app.photo_frame, app.draw = motion, render
    task = threading.Thread(target=practice.worker, args=(app,), daemon=True)
    task.start()
    stop()
    root.mainloop()
    task.join(2)
    if app.error:
        raise RuntimeError(app.error)
    if len(stamps) < 2 or stamps[-1]-stamps[0] < 10:
        raise RuntimeError("incomplete benchmark")
    print("Camera + YOLO + synthetic hands + 600x380 image, frames", len(stamps),
          "FPS", round((len(stamps)-1)/(stamps[-1]-stamps[0]), 2),
          "read to UI P50/P95 ms", round(statistics.median(delays), 2),
          round(sorted(delays)[math.ceil(.95*len(delays))-1], 2))


if __name__ == "__main__":
    practice.user.SetProcessDPIAware()
    with patch.object(practice, "user") as user, patch.object(practice, "foreground", return_value=True), \
            patch.object(practice, "dispatch", side_effect=AssertionError("unexpected mouse event")) as dispatch:
        user.GetAsyncKeyState.return_value = 0
        benchmark()
        dispatch.assert_not_called()
