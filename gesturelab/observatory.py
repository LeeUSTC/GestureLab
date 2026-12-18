"""Private loopback camera preview for the WebGL view. No disk recording."""
import argparse
import base64
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import secrets
import threading
from time import perf_counter as clock
import webbrowser

from gesturelab.practice import worker, HERE
from gesturelab.orbit import Orbit
from gesturelab import calibration as cal


class Session:
    picture = presenting = False
    latest = None
    error = ''
    last = 0.
    preview = ''

    def __init__(self, args):
        self.args = args
        self.closed = threading.Event()
        self.orbit = Orbit(cal.profile(args.camera))
        self.ctl = self.orbit.ctl
        self.touch = clock()
        self.times = deque(maxlen=40)
        self.lock = threading.Lock()

    @property
    def guide(self):
        return self.orbit.guide

    def step(self, cmd):
        item = self.latest
        self.touch = now = clock()
        if cmd == 'exit':
            self.closed.set()
        if cmd:
            self.orbit.command(cmd)
        err = self.error
        if not item:
            err = err or '正在加载 YOLO26m…'
        elif now-item[0] > .18:
            err = err or '相机延迟 · 画面已冻结'
        if err:
            self.orbit.detach()
            if self.guide and not self.guide.result:
                self.guide.clear('请等待新画面')
        elif item[0] != self.last:
            self.last,hands,img,aspect = item
            self.orbit.tick(self.last,hands,aspect)
            buf = io.BytesIO()
            img.save(buf,format='JPEG',quality=84)
            self.preview = base64.b64encode(buf.getvalue()).decode('ascii')
            self.times.append(now)
        fps = (len(self.times)-1)/max(.001,now-self.times[0]) if self.times and not err else 0
        return dict(self.orbit.data(),fps=round(fps,1),image=self.preview,error=err,stamp=self.last)


def server(session):
    token = '/' + secrets.token_urlsafe(24) + '/'
    page = (HERE/'gesturelab'/'assets'/'saturn.html').read_bytes()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self,*args):
            pass

        def reply(self,data,mime):
            self.send_response(200)
            self.send_header('Content-Type',mime)
            self.send_header('Content-Length',str(len(data)))
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Frame-Options','DENY')
            self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'self'")
            self.end_headers()
            try:
                self.wfile.write(data)
            except (ConnectionError, OSError):
                self.close_connection = True

        def do_GET(self):
            if self.path != token or self.headers.get('Host') != host:
                return self.send_error(404)
            self.reply(page,'text/html; charset=utf-8')

        def do_POST(self):
            if (self.headers.get('Host') != host or self.headers.get('Origin') != 'http://'+host
                    or not self.path.startswith(token) or self.headers.get('Content-Length') != '0'):
                return self.send_error(403)
            cmd = self.path[len(token):]
            if cmd not in ('frame','guide','save','default','toggle','reset','pause','exit'):
                return self.send_error(400)
            with session.lock:
                try:
                    body = session.step(cmd if cmd!='frame' else '')
                except OSError:
                    body = dict(session.orbit.data(),error='保存失败，请检查本地写入权限')
            self.reply(json.dumps(body).encode(),'application/json')

    http = ThreadingHTTPServer(('127.0.0.1',0),Handler)
    host = '127.0.0.1:'+str(http.server_port)
    return http, 'http://'+host+token


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--weights',type=Path,default=HERE/'best.pt')
    p.add_argument('--camera',type=int,default=0)
    args = p.parse_args()
    s = Session(args)
    http,url = server(s)
    http.timeout = .25
    print('Local observatory:',url,flush=True)
    task = threading.Thread(target=worker,args=(s,),daemon=True)
    task.start()
    try:
        webbrowser.open(url)
        while not s.closed.is_set() and clock()-s.touch < 45:
            http.handle_request()
            if clock()-s.touch > 3:
                with s.lock:
                    if clock()-s.touch > 3:
                        s.orbit.command('pause')
    finally:
        s.closed.set()
        http.server_close()
        task.join(3)
    if s.error:
        raise SystemExit(s.error)


if __name__ == '__main__':
    main()
