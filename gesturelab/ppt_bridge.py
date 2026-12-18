"""Only control a single, already running PowerPoint slide show. No key injection."""
import importlib.util
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import time


def fullscreen_handle():
    """Allow focus transfer only to one visible PowerPoint slideshow surface."""
    import win32api
    import win32gui
    import win32process
    windows = []
    def inspect(hwnd, _):
        if win32gui.GetClassName(hwnd) != "screenClass" or not win32gui.IsWindowVisible(hwnd):
            return
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
        try:
            process = win32api.OpenProcess(0x1000, False, pid)
            try:
                exe = win32process.GetModuleFileNameEx(process, 0)
                if Path(exe).name.lower() == "powerpnt.exe":
                    windows.append(hwnd)
            finally:
                process.Close()
        except win32api.error:
            pass
    win32gui.EnumWindows(inspect, None)
    return windows[0] if len(windows) == 1 else 0


class Show:
    def __init__(self, app):
        self.app = app
        if app.SlideShowWindows.Count != 1:
            raise ValueError("count")
        self.window = app.SlideShowWindows.Item(1)
        self.hwnd = fullscreen_handle() if self.window.IsFullScreen else 0

    def position(self):
        if (self.app.SlideShowWindows.Count != 1 or
                self.app.SlideShowWindows.Item(1)._oleobj_ != self.window._oleobj_):
            raise ValueError("closed")
        return (int(self.window.View.Slide.SlideIndex),
                int(self.window.Presentation.Slides.Count))

    def turn(self, step, allowed):
        index, count = self.position()
        if step not in (-1, 1):
            raise ValueError("command")
        target = index + step
        slides = self.window.Presentation.Slides
        while 1 <= target <= count and slides.Item(target).SlideShowTransition.Hidden:
            target += step
        if not 1 <= target <= count:
            return index, count, False
        if not allowed():
            raise ValueError("focus")
        self.window.View.GotoSlide(target)
        current, count = self.position()
        if current != target:
            raise ValueError("closed")
        return current, count, True


def serve(parent):
    def reply(**fields):
        print(json.dumps(fields), flush=True)

    try:
        import win32com.client
        import win32gui
    except ImportError:
        reply(error="dependency")
        return
    try:
        app = win32com.client.GetActiveObject("PowerPoint.Application")
    except Exception:
        reply(error="count")
        return
    try:
        show = Show(app)
        index, count = show.position()
        reply(hwnd=show.hwnd, index=index, count=count)
        for line in sys.stdin:
            step, deadline = json.loads(line)
            def allowed():
                active = win32gui.GetForegroundWindow()
                return (time.perf_counter() <= deadline and active and
                        (active == parent or (active == show.hwnd and show.window.Active)))
            index, count, moved = show.turn(step, allowed)
            reply(index=index, count=count, moved=moved)
    except ValueError as exc:
        reply(error=str(exc))
    except Exception:
        reply(error="closed")


class Bridge:
    """Keep blocking Office calls outside the Tk thread. Never queue a second turn."""
    def __init__(self, parent):
        executable = sys.executable
        if importlib.util.find_spec("win32com") is None:
            executable = os.environ.get("GESTURELAB_PPT_PYTHON") or shutil.which("python") or executable
        self.proc = subprocess.Popen(
            [executable, "-I", "-u", str(Path(__file__).resolve()), str(parent)],
            creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.inbox = queue.Queue()
        self.hwnd = None
        self.pending = time.perf_counter()+6
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        try:
            for line in self.proc.stdout:
                self.inbox.put(json.loads(line))
        finally:
            self.inbox.put(dict(error="closed"))

    def poll(self):
        try:
            msg = self.inbox.get_nowait()
        except queue.Empty:
            if self.pending and time.perf_counter() > self.pending:
                return dict(error="timeout")
            return None
        self.pending = None
        if "hwnd" in msg:
            self.hwnd = msg["hwnd"]
        return msg

    def send(self, step):
        if self.hwnd is None or self.pending:
            return False
        now = time.perf_counter()
        self.proc.stdin.write(json.dumps([step, now+.35])+"\n")
        self.proc.stdin.flush()
        self.pending = now+2
        return True

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
        self.proc.stdin.close()


if __name__ == "__main__":
    serve(int(sys.argv[1]))
