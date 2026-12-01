"""
Outside Cameras - multi-camera viewer
-------------------------------------
Shows several IP cameras (RTSP) in one window, 3 per row.

  * Drag a camera onto another to swap their places.
  * Double-click a camera for a single big view; double-click again to go back.
  * F11 = full screen, Esc = leave full screen / single view.
  * Settings (menu or right-click): add/remove/rename cameras, change IPs,
    move them up/down, set login and stream address type.

Runs on Windows, macOS and Linux.
Settings are stored in cameras.json: next to the EXE on Windows, in
~/Library/Application Support/OutsideCameras on a Mac and in
~/.config/OutsideCameras on Linux.
"""

import json
import re
import math
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox
from urllib.parse import quote

# Use TCP for RTSP (far more reliable over Wi-Fi than UDP) and time out quickly.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|timeout;5000000")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image, ImageTk  # noqa: E402

APP_NAME = "Outside Cameras"
APP_VERSION = "1.1.0"
APP_URL = "https://github.com/777BDVGP/OutsideCameras"
COLUMNS = 3
INSTANCE_PORT = 47651          # local port used so a second start just shows the running copy
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "OutsideCameras"
IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
OS_NAME = "Windows" if IS_WIN else ("macOS" if IS_MAC else "Linux")

# Stream address presets. {user} {password} {ip} {port} are filled in.
PRESETS = {
    # Recorder (NVR): each camera's IP = the NVR's IP, plus its channel number.
    # Note: on Provision NVRs set Network > Port > RTSP encryption type to Basic; their Digest login is refused.
    "Provision ISR / TVT NVR - low res": "rtsp://{user}:{password}@{ip}:{port}/chID={channel}&streamType=sub&linkType=tcp",
    "Provision ISR / TVT NVR - high res": "rtsp://{user}:{password}@{ip}:{port}/chID={channel}&streamType=main&linkType=tcp",
    "Hikvision / HiLook NVR - low res": "rtsp://{user}:{password}@{ip}:{port}/Streaming/Channels/{channel}02",
    "Hikvision / HiLook NVR - high res": "rtsp://{user}:{password}@{ip}:{port}/Streaming/Channels/{channel}01",
    "Dahua / Imou NVR - low res": "rtsp://{user}:{password}@{ip}:{port}/cam/realmonitor?channel={channel}&subtype=1",
    "Dahua / Imou NVR - high res": "rtsp://{user}:{password}@{ip}:{port}/cam/realmonitor?channel={channel}&subtype=0",
    "Hikvision / HiLook - low res (recommended)": "rtsp://{user}:{password}@{ip}:{port}/Streaming/Channels/102",
    "Hikvision / HiLook - high res": "rtsp://{user}:{password}@{ip}:{port}/Streaming/Channels/101",
    "Dahua / Imou / Provision - low res": "rtsp://{user}:{password}@{ip}:{port}/cam/realmonitor?channel=1&subtype=1",
    "Dahua / Imou / Provision - high res": "rtsp://{user}:{password}@{ip}:{port}/cam/realmonitor?channel=1&subtype=0",
    "Uniview - low res": "rtsp://{user}:{password}@{ip}:{port}/media/video2",
    "Uniview - high res": "rtsp://{user}:{password}@{ip}:{port}/media/video1",
    "Uniview (older) - low res": "rtsp://{user}:{password}@{ip}:{port}/unicast/c1/s1/live",
    "Reolink - low res": "rtsp://{user}:{password}@{ip}:{port}/h264Preview_01_sub",
    "Tapo / generic - low res": "rtsp://{user}:{password}@{ip}:{port}/stream2",
    "Tapo / generic - high res": "rtsp://{user}:{password}@{ip}:{port}/stream1",
    "Generic Chinese (XMeye etc.) - low res": "rtsp://{ip}:{port}/user={user}&password={password}&channel=1&stream=1.sdp",
    "Generic /12 - low res": "rtsp://{user}:{password}@{ip}:{port}/12",
    "Generic /11 - high res": "rtsp://{user}:{password}@{ip}:{port}/11",
    "Generic /live/ch00_1": "rtsp://{user}:{password}@{ip}:{port}/live/ch00_1",
    "Generic /onvif1": "rtsp://{user}:{password}@{ip}:{port}/onvif1",
}
CUSTOM = "Custom (type your own below)"
# Recorder types tried by "Add NVR..." (low-res streams: light enough to show many at once).
NVR_TYPES = ["Provision ISR / TVT NVR - low res", "Hikvision / HiLook NVR - low res", "Dahua / Imou NVR - low res"]

DEFAULT_CONFIG = {
    "username": "admin",
    "password": "",
    "port": 554,
    "preset": next(iter(PRESETS)),
    "custom_url": "rtsp://{user}:{password}@{ip}:{port}/",
    "tv_enabled": True,     # web page for the Smart TV browser (or a phone) on http://<pc-ip>:<tv_port>
    "tv_port": 8080,
    "cameras": [],
}


# --------------------------------------------------------------------------- config
def app_dir():
    if not getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(__file__))
    if IS_WIN:
        return os.path.dirname(sys.executable)
    # Mac app bundles and Linux programs should not write next to themselves.
    if IS_MAC:
        d = os.path.expanduser("~/Library/Application Support/OutsideCameras")
    else:
        d = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "OutsideCameras")
    os.makedirs(d, exist_ok=True)
    return d


CONFIG_PATH = os.path.join(app_dir(), "cameras.json")


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except FileNotFoundError:
        pass
    except Exception as e:  # corrupt file - keep defaults but tell the user
        messagebox.showwarning(APP_NAME, f"Could not read {CONFIG_PATH}:\n{e}\n\nStarting with empty settings.")
    return cfg


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def build_url(cfg, cam, template=None):
    """Return the RTSP URL for one camera."""
    if cam.get("url"):  # per-camera override
        template = cam["url"]
    if template is None:
        template = cfg.get("custom_url", "") if cfg.get("preset") == CUSTOM else PRESETS.get(cfg.get("preset"), "")
    user = cam.get("username") or cfg.get("username", "")
    pw = cam.get("password") or cfg.get("password", "")
    url = template.format(user=quote(user, safe=""), password=quote(pw, safe=""),
                          ip=cam.get("ip", ""), port=cfg.get("port", 554), channel=cam.get("channel", 1))
    if not user and not pw:
        url = url.replace(":@", "").replace("rtsp://@", "rtsp://")
    return url


# --------------------------------------------------------------------------- video worker
class CameraStream(threading.Thread):
    """Reads one RTSP stream in the background and keeps only the newest frame,
    already resized to the tile size so the GUI thread stays light."""

    def __init__(self, url):
        super().__init__(daemon=True)
        self.url = url
        self.target = (320, 180)
        self.frame = None          # newest RGB numpy frame (resized)
        self.raw = None            # newest full BGR frame, kept only while a TV is watching
        self.raw_time = 0.0
        self.status = "Connecting..."
        self.new = False
        self.paused = False        # True while the window is hidden: stay connected but skip the picture work
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def stop(self):
        self._stop.set()

    def run(self):
        delay = 2
        while not self._stop.is_set():
            self.status = "Connecting..."
            cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)
            if not cap.isOpened():
                self.status = f"No connection - retrying in {delay}s"
                cap.release()
                self._stop.wait(delay)
                delay = min(delay * 2, 30)
                continue
            delay = 2
            fails = 0
            while not self._stop.is_set():
                tv = tv_watching()
                if self.paused and not tv:
                    # Hidden and no TV watching: keep pulling the stream so it stays live
                    # (and up to date) for an instant pop-up, but don't decode pictures.
                    if cap.grab():
                        fails = 0
                    else:
                        fails += 1
                        if fails > 25:
                            break
                    continue
                ok, img = cap.read()
                if not ok:
                    fails += 1
                    if fails > 25:
                        break
                    continue
                fails = 0
                self.status = ""
                if tv:
                    with self._lock:
                        self.raw = img
                        self.raw_time = time.time()
                if self.paused:
                    continue
                tw, th = self.target
                if tw < 10 or th < 10:
                    continue
                h, w = img.shape[:2]
                scale = min(tw / w, th / h)
                nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
                img = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA)
                img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                with self._lock:
                    self.frame = img
                    self.new = True
                self.status = ""
            cap.release()
            if not self._stop.is_set():
                self.status = "Connection lost - reconnecting..."
                self._stop.wait(2)

    def take(self):
        with self._lock:
            if not self.new:
                return None
            self.new = False
            return self.frame

    def latest(self):
        """Newest full picture for the TV page (None if nothing recent) and the status text."""
        with self._lock:
            img = self.raw if time.time() - self.raw_time < 5 else None
        return img, self.status


# --------------------------------------------------------------------------- TV / browser view
# A small web server inside the program. The Smart TV's Internet browser (or a phone)
# opens http://<this-pc>:8080 and sees all cameras as one picture, refreshed ~10x a second.
# The PC does all the video work, so the TV only has to show a JPEG picture.
TV_LAST_REQUEST = [0.0]


def tv_watching():
    """True while a TV/browser has asked for a picture in the last few seconds."""
    return time.time() - TV_LAST_REQUEST[0] < 5


def lan_ip(towards="192.168.1.1"):
    """This PC's address on the home network (no data is sent)."""
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect((towards, 9))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "<this-PC-IP>"


def compose_picture(streams, cams, single=None, W=1920, H=1080):
    """All cameras (or one) as one 1920x1080 BGR picture, laid out like the PC window."""
    canvas = np.zeros((H, W, 3), np.uint8)
    font = cv2.FONT_HERSHEY_SIMPLEX
    n = min(len(streams), len(cams))
    if n == 0:
        cv2.putText(canvas, "No cameras set up yet - add them on the PC", (420, H // 2), font, 1.3,
                    (200, 200, 200), 2, cv2.LINE_AA)
        return canvas
    if single is not None and 0 <= single < n:
        order, cols, rows = [single], 1, 1
    else:
        order = list(range(n))
        cols = min(COLUMNS, n)
        rows = math.ceil(n / cols)
    tw, th = W // cols, H // rows
    name_scale = 1.0 if cols > 1 else 1.5
    for pos, idx in enumerate(order):
        r, c = divmod(pos, cols)
        x0, y0 = c * tw, r * th
        img, status = streams[idx].latest()
        if img is not None:
            h, w = img.shape[:2]
            sc = min(tw / w, th / h)
            nw, nh = max(1, int(w * sc)), max(1, int(h * sc))
            small = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_LINEAR)
            ox, oy = x0 + (tw - nw) // 2, y0 + (th - nh) // 2
            canvas[oy:oy + nh, ox:ox + nw] = small
        else:
            text = status or "Waiting for picture..."
            (txw, _), _ = cv2.getTextSize(text, font, 0.9, 2)
            cv2.putText(canvas, text, (x0 + max(4, (tw - txw) // 2), y0 + th // 2), font, 0.9,
                        (190, 190, 190), 2, cv2.LINE_AA)
        label = cams[idx].get("name", "")
        if label:
            (lw, lh), base = cv2.getTextSize(label, font, name_scale, 2)
            cv2.rectangle(canvas, (x0 + 6, y0 + 6), (x0 + 22 + lw, y0 + 18 + lh + base), (0, 0, 0), -1)
            cv2.putText(canvas, label, (x0 + 14, y0 + 12 + lh), font, name_scale, (255, 255, 255), 2, cv2.LINE_AA)
        if len(order) > 1:
            cv2.rectangle(canvas, (x0, y0), (x0 + tw - 1, y0 + th - 1), (60, 60, 60), 1)
    return canvas


TV_PAGE = r"""<!doctype html>
<html><head><meta charset="utf-8"><title>Outside Cameras</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
html,body{margin:0;height:100%;background:#000;overflow:hidden}
img{position:absolute;top:0;left:0;width:100%;height:100%;object-fit:contain}
#sel{position:absolute;border:5px solid #ffd400;box-sizing:border-box;display:none;pointer-events:none}
#msg{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);color:#ccc;font:30px sans-serif;text-align:center}
#hint{position:absolute;bottom:14px;right:18px;color:#bbb;font:20px sans-serif;background:rgba(0,0,0,.6);
 padding:6px 12px;border-radius:8px}
</style></head><body>
<img id="v" alt=""><div id="sel"></div>
<div id="msg">Connecting to the PC...</div>
<script>
var view='all', n=6, cols=3, rows=2, cur=0, failed=0, keys=false, tapped=false;
function $(i){return document.getElementById(i);}
function layout(){cols=Math.min(3,Math.max(1,n));rows=Math.ceil(n/cols)||1;}
function area(){var W=window.innerWidth,H=window.innerHeight,w=W,h=W*9/16;if(h>H){h=H;w=H*16/9;}
 return {x:(W-w)/2,y:(H-h)/2,w:w,h:h};}
function hideHint(){}
function drawSel(){var s=$('sel');if(!keys||view!='all'||n<2){s.style.display='none';return;}
 var r=area(),tw=r.w/cols,th=r.h/rows,c=cur%cols,ro=Math.floor(cur/cols);
 s.style.left=(r.x+c*tw)+'px';s.style.top=(r.y+ro*th)+'px';s.style.width=tw+'px';s.style.height=th+'px';
 s.style.display='block';}
function info(){var x=new XMLHttpRequest();x.open('GET','/info?t='+Date.now());
 x.onload=function(){try{n=JSON.parse(x.responseText).count;layout();if(cur>=n)cur=0;drawSel();}catch(e){}};x.send();}
function next(){var t=new Image();
 t.onload=function(){failed=0;$('msg').style.display='none';var o=$('v');t.id='v';o.parentNode.replaceChild(t,o);
  setTimeout(next,40);};
 t.onerror=function(){failed++;if(failed>2){$('msg').innerHTML='Lost contact with the PC.<br>Is the Outside Cameras program running?';
  $('msg').style.display='block';}setTimeout(next,2000);};
 t.src='/frame.jpg?view='+view+'&t='+Date.now();}
function full(){var d=document.documentElement;try{
 if(d.requestFullscreen&&!document.fullscreenElement){var p=d.requestFullscreen();
  if(p&&p.then)p.then(function(){try{screen.orientation.lock('landscape').catch(function(){});}catch(e){}}).catch(function(){});}
 else if(d.webkitRequestFullscreen&&!document.webkitFullscreenElement)d.webkitRequestFullscreen();}catch(e){}}
function show(v){view=v;drawSel();}
document.onclick=function(e){hideHint();
 if(!tapped){tapped=true;var fs=document.fullscreenElement||document.webkitFullscreenElement;
  if(!fs&&(document.documentElement.requestFullscreen||document.documentElement.webkitRequestFullscreen)){full();return;}}
 full();if(view!='all'){show('all');return;}
 var r=area(),c=Math.floor((e.clientX-r.x)/(r.w/cols)),ro=Math.floor((e.clientY-r.y)/(r.h/rows)),i=ro*cols+c;
 if(c>=0&&c<cols&&ro>=0&&i<n){cur=i;show(String(i));}};
document.onkeydown=function(e){var k=e.keyCode;hideHint();keys=true;
 if(k>=49&&k<=57){if(k-49<n){cur=k-49;show(String(cur));}}
 else if(k==13){full();show(view=='all'?String(cur):'all');}
 else if(k==27||k==8||k==10009){if(view!='all'){show('all');e.preventDefault();}}
 else if(view=='all'&&k>=37&&k<=40){
  if(k==37)cur=(cur+n-1)%n; if(k==39)cur=(cur+1)%n;
  if(k==38&&cur-cols>=0)cur-=cols; if(k==40&&cur+cols<n)cur+=cols;
  drawSel();e.preventDefault();}};
window.onresize=drawSel;
layout();info();next();setInterval(info,10000);
</script></body></html>"""


class TVServer:
    """Serves TV_PAGE, /info and /frame.jpg?view=all|<n> on all network cards."""

    def __init__(self, app, port):
        self.app = app
        self.port = port
        self.error = None
        self.httpd = None
        self._lock = threading.Lock()
        self._cache = {}

    def start(self):
        from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # windowed EXE has no console
                pass

            def do_GET(self):
                try:
                    server.handle(self)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

        try:
            self.httpd = ThreadingHTTPServer(("0.0.0.0", self.port), Handler)
        except OSError as e:
            self.error = str(e)
            return False
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return True

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None

    def handle(self, req):
        from urllib.parse import urlparse, parse_qs
        u = urlparse(req.path)
        if u.path in ("/", "/index.html"):
            body, ctype = TV_PAGE.encode(), "text/html; charset=utf-8"
        elif u.path == "/info":
            cams = self.app.cfg.get("cameras", [])
            body = json.dumps({"count": len(cams), "names": [c.get("name", "") for c in cams]}).encode()
            ctype = "application/json"
        elif u.path == "/frame.jpg":
            TV_LAST_REQUEST[0] = time.time()
            v = parse_qs(u.query).get("view", ["all"])[0]
            body, ctype = self.picture(int(v) if v.isdigit() else None), "image/jpeg"
        else:
            req.send_error(404)
            return
        req.send_response(200)
        req.send_header("Content-Type", ctype)
        req.send_header("Content-Length", str(len(body)))
        req.send_header("Cache-Control", "no-store")
        req.end_headers()
        req.wfile.write(body)

    def picture(self, single):
        with self._lock:  # several TVs/phones share one picture instead of each making their own
            t, data = self._cache.get(single, (0.0, None))
            if data is not None and time.time() - t < 0.08:
                return data
            img = compose_picture(list(self.app.streams), list(self.app.cfg.get("cameras", [])), single)
            data = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
            self._cache[single] = (time.time(), data)
            return data


# --------------------------------------------------------------------------- ONVIF
# Ask the camera itself for its RTSP address (works for any ONVIF camera).
def _onvif_post(url, body, user=None, password=None, time_offset=0.0, timeout=5):
    import base64, hashlib, datetime, urllib.request
    header = ""
    if user is not None:
        nonce = os.urandom(16)
        created = (datetime.datetime.now(datetime.timezone.utc)
                   + datetime.timedelta(seconds=time_offset)).strftime("%Y-%m-%dT%H:%M:%SZ")
        digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + password.encode()).digest()).decode()
        header = (
            '<s:Header><Security s:mustUnderstand="1" xmlns="http://docs.oasis-open.org/wss/2004/01/'
            'oasis-200401-wss-wssecurity-secext-1.0.xsd"><UsernameToken>'
            f'<Username>{user}</Username>'
            '<Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0'
            f'#PasswordDigest">{digest}</Password>'
            '<Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0'
            f'#Base64Binary">{base64.b64encode(nonce).decode()}</Nonce>'
            '<Created xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">'
            f'{created}</Created></UsernameToken></Security></s:Header>')
    env = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">'
           f'{header}<s:Body>{body}</s:Body></s:Envelope>')
    req = urllib.request.Request(url, data=env.encode(), headers={"Content-Type": "application/soap+xml; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:  # SOAP faults come back as HTTP 400/401/500
        return e.read().decode(errors="replace")


def onvif_stream_uris(ip, user, password, http_port=80):
    """Return list of RTSP URIs (one per camera profile, main stream first), or raise with a message."""
    import re, datetime
    dev = f"http://{ip}:{http_port}/onvif/device_service"
    # camera clock -> offset, so the login is accepted even if the camera's time is wrong
    offset = 0.0
    try:
        t = _onvif_post(dev, '<GetSystemDateAndTime xmlns="http://www.onvif.org/ver10/device/wsdl"/>')
        utc = t[t.find("UTCDateTime"):]
        v = {k: int(re.search(rf"<[^>]*{k}>(\d+)<", utc).group(1)) for k in
             ("Year", "Month", "Day", "Hour", "Minute", "Second")}
        cam = datetime.datetime(v["Year"], v["Month"], v["Day"], v["Hour"], v["Minute"], v["Second"],
                                tzinfo=datetime.timezone.utc)
        offset = (cam - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
    except Exception:
        pass

    def call(url, body):
        r = _onvif_post(url, body, user, password, offset)
        if "NotAuthorized" in r or "FailedAuthentication" in r or "Sender not Authorized" in r:
            raise RuntimeError("wrong username or password")
        return r

    caps = call(dev, '<GetCapabilities xmlns="http://www.onvif.org/ver10/device/wsdl"><Category>Media</Category>'
                     '</GetCapabilities>')
    m = re.search(r"<[^>]*Media>.*?<[^>]*XAddr>([^<]+)<", caps, re.S)
    media = m.group(1).strip() if m else dev
    profiles = call(media, '<GetProfiles xmlns="http://www.onvif.org/ver10/media/wsdl"/>')
    tokens = re.findall(r'<[^>]*Profiles[^>]*token="([^"]+)"', profiles)
    if not tokens:
        raise RuntimeError("camera returned no video profiles")
    uris = []
    for tok in tokens:
        r = call(media, '<GetStreamUri xmlns="http://www.onvif.org/ver10/media/wsdl"><StreamSetup>'
                        '<Stream xmlns="http://www.onvif.org/ver10/schema">RTP-Unicast</Stream>'
                        '<Transport xmlns="http://www.onvif.org/ver10/schema"><Protocol>RTSP</Protocol></Transport>'
                        f'</StreamSetup><ProfileToken>{tok}</ProfileToken></GetStreamUri>')
        u = re.search(r"<[^>]*Uri>([^<]+)<", r)
        if u:
            uris.append(u.group(1).strip().replace("&amp;", "&"))
    if not uris:
        raise RuntimeError("camera gave no stream address")
    return uris


def uri_to_template(uri, ip):
    """rtsp://192.168.1.64:554/path -> rtsp://{user}:{password}@{ip}:{port}/path"""
    import re
    m = re.match(r"rtsp://(?:[^@/]*@)?([^/:]+)(?::(\d+))?(/.*)?$", uri)
    if not m:
        return None
    return "rtsp://{user}:{password}@{ip}:{port}" + (m.group(3) or "/")


def rtsp_status(template, ip, port, channel, user, password, timeout=4):
    """Ask an RTSP server about one stream (DESCRIBE) without opening the video.
    Returns the RTSP status code: 200 = stream exists, 401 = login refused, 404 etc = no such stream,
    or None if nothing answers on that port. Uses at most one login attempt."""
    import socket, base64, hashlib
    url = template.replace("{user}:{password}@", "").format(ip=ip, port=port, channel=channel,
                                                               user="", password="")

    def ask(sock, cseq, auth=""):
        sock.sendall(f"DESCRIBE {url} RTSP/1.0\r\nCSeq: {cseq}\r\nAccept: application/sdp\r\n"
                     f"User-Agent: OutsideCameras\r\n{auth}\r\n".encode())
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = sock.recv(4096)
            if not chunk:
                break
            data += chunk
        head = data.decode(errors="replace")
        m = re.match(r"RTSP/1\.\d\s+(\d+)", head)
        return (int(m.group(1)) if m else None), head

    try:
        s = socket.create_connection((ip, port), timeout)
        s.settimeout(timeout)
        code, head = ask(s, 1)
        if code != 401:
            s.close()
            return code
        if re.search(r"WWW-Authenticate:\s*Basic", head, re.I):
            auth = "Authorization: Basic " + base64.b64encode(f"{user}:{password}".encode()).decode() + "\r\n"
        else:
            m = re.search(r"WWW-Authenticate:\s*Digest\s+([^\r\n]*)", head, re.I)
            p = dict(re.findall(r'(\w+)="?([^",]*)"?', m.group(1) if m else ""))
            md5 = lambda x: hashlib.md5(x.encode()).hexdigest()
            ha1, ha2 = md5(f"{user}:{p.get('realm', '')}:{password}"), md5(f"DESCRIBE:{url}")
            extra = ""
            if "auth" in p.get("qop", ""):
                cn = os.urandom(8).hex()
                resp = md5(f"{ha1}:{p.get('nonce', '')}:00000001:{cn}:auth:{ha2}")
                extra = f', qop=auth, nc=00000001, cnonce="{cn}"'
            else:
                resp = md5(f"{ha1}:{p.get('nonce', '')}:{ha2}")
            auth = (f'Authorization: Digest username="{user}", realm="{p.get("realm", "")}", '
                    f'nonce="{p.get("nonce", "")}", uri="{url}", response="{resp}"{extra}\r\n')
        try:
            code, _ = ask(s, 2, auth)
        except OSError:  # some servers hang up after the 401: ask again on a new connection
            s.close()
            s = socket.create_connection((ip, port), timeout)
            s.settimeout(timeout)
            code, _ = ask(s, 2, auth)
        s.close()
        return code
    except OSError:
        return None


def test_url(url, timeout=8):
    """Try to read one frame. Returns (ok, message)."""
    result = {}

    def worker():
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        ok = cap.isOpened() and cap.read()[0]
        result["ok"] = bool(ok)
        if ok:
            result["size"] = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        cap.release()

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    t.join(timeout)
    if result.get("ok"):
        w, h = result["size"]
        return True, f"OK - picture {w} x {h}"
    return False, "No picture (wrong address type, wrong login, or camera offline)"


# --------------------------------------------------------------------------- background / tray helpers
def startup_args():
    """Program + arguments the system runs at log-on (start hidden)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--hidden"]
    exe = sys.executable
    if IS_WIN:
        exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return [exe, os.path.abspath(__file__), "--hidden"]


def startup_command():
    return " ".join(f'"{a}"' if a != "--hidden" else a for a in startup_args())


MAC_AGENT = os.path.expanduser("~/Library/LaunchAgents/za.co.zanaz.outsidecameras.plist")
LINUX_AUTOSTART = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                               "autostart", "outsidecameras.desktop")


def startup_enabled():
    if IS_MAC:
        return os.path.exists(MAC_AGENT)
    if not IS_WIN:
        return os.path.exists(LINUX_AUTOSTART)
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
        return True
    except OSError:
        return False


def set_startup(on):
    if IS_MAC or not IS_WIN:
        path = MAC_AGENT if IS_MAC else LINUX_AUTOSTART
        if not on:
            if os.path.exists(path):
                os.remove(path)
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if IS_MAC:
            from xml.sax.saxutils import escape
            args = "".join(f"<string>{escape(a)}</string>" for a in startup_args())
            text = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                    '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                    '<plist version="1.0"><dict>'
                    '<key>Label</key><string>za.co.zanaz.outsidecameras</string>'
                    f'<key>ProgramArguments</key><array>{args}</array>'
                    '<key>RunAtLoad</key><true/></dict></plist>\n')
        else:
            text = ("[Desktop Entry]\nType=Application\nName=Outside Cameras\n"
                    f"Exec={startup_command()}\nX-GNOME-Autostart-enabled=true\n")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass


def tray_image():
    """Small camera picture for the tray icon."""
    from PIL import ImageDraw
    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((4, 18, 44, 50), radius=6, fill=(30, 144, 255))
    d.polygon([(44, 28), (60, 20), (60, 48), (44, 40)], fill=(30, 144, 255))
    d.ellipse((14, 24, 34, 44), fill=(255, 255, 255))
    d.ellipse((19, 29, 29, 39), fill=(20, 20, 20))
    d.ellipse((8, 21, 13, 26), fill=(255, 60, 60))
    return im


def tell_running_copy():
    """If the program is already running, ask it to show itself and return True."""
    import socket
    try:
        with socket.create_connection(("127.0.0.1", INSTANCE_PORT), timeout=1) as s:
            s.sendall(b"show")
        return True
    except OSError:
        return False


# --------------------------------------------------------------------------- main window
class Viewer(tk.Tk):
    def __init__(self, start_hidden=False):
        super().__init__()
        self.title(f"{APP_NAME} {APP_VERSION}")
        self.configure(bg="black")
        self.geometry("1280x720")
        self.minsize(480, 270)
        try:
            self._icon_photo = ImageTk.PhotoImage(tray_image())
            self.iconphoto(True, self._icon_photo)
        except Exception:
            pass

        self.cfg = load_config()
        self.streams = []        # CameraStream per camera (same order as cfg["cameras"])
        self.tiles = []          # (frame, image_label, name_label, status_label)
        self.single = None       # index of camera shown alone, or None
        self.drag_from = None
        self.fullscreen = False
        self.hidden = False
        self.tray = None
        self.told_about_tray = False
        self._requests = __import__("queue").Queue()   # "show" / "quit" from tray & other copies

        self._build_menu()
        self.grid_frame = tk.Frame(self, bg="black")
        self.grid_frame.pack(fill="both", expand=True)

        self.bind("<F11>", lambda e: self.toggle_fullscreen())
        self.bind("<Escape>", self._escape)
        self.protocol("WM_DELETE_WINDOW", self.hide_to_tray)

        self.tv = None
        self.start_streams()
        self.build_grid()
        self.start_tv()
        self._start_tray()
        self._start_instance_listener()
        self.after(50, self.refresh)
        self.after(100, self._poll_requests)

        if start_hidden and self.cfg["cameras"]:
            self.told_about_tray = True
            self.hide_to_tray()
        elif not self.cfg["cameras"]:
            self.after(300, self.open_settings)

    # ---- tray / background
    def _start_tray(self):
        if not IS_WIN:
            return  # Mac / Linux: no tray icon; the X button minimises instead
        try:
            import pystray
        except ImportError:
            return  # no tray library: the X button just closes, like before
        menu = pystray.Menu(
            pystray.MenuItem("Show cameras", lambda: self._requests.put("show"), default=True),
            pystray.MenuItem(f"Start with {OS_NAME}", lambda: self._requests.put("startup"),
                             checked=lambda item: startup_enabled()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Exit", lambda: self._requests.put("quit")),
        )
        self.tray = pystray.Icon(RUN_NAME, tray_image(), APP_NAME + " - click to show", menu)
        threading.Thread(target=self.tray.run, daemon=True).start()

    def _start_instance_listener(self):
        import socket
        try:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.bind(("127.0.0.1", INSTANCE_PORT))
            srv.listen(2)
        except OSError:
            return

        def loop():
            while True:
                try:
                    c, _ = srv.accept()
                    c.close()
                    self._requests.put("show")
                except OSError:
                    return
        threading.Thread(target=loop, daemon=True).start()

    def _poll_requests(self):
        while not self._requests.empty():
            r = self._requests.get()
            if r == "show":
                self.show_window()
            elif r == "startup":
                self.toggle_startup()
            elif r == "quit":
                self.quit_app()
                return
        self.after(100, self._poll_requests)

    def _set_paused(self, paused):
        for s in self.streams:
            s.paused = paused

    def hide_to_tray(self):
        if not self.tray:
            if IS_WIN:
                self.quit_app()   # Windows without the tray library: close, like before
            else:
                if self.fullscreen:
                    self.toggle_fullscreen()
                self.iconify()    # Mac / Linux: minimise; the picture work pauses, the TV page keeps going
            return
        if self.fullscreen:
            self.toggle_fullscreen()
        self.withdraw()
        self.hidden = True
        self._set_paused(True)
        if not self.told_about_tray:
            self.told_about_tray = True
            try:
                self.tray.notify("Still running here. Click the camera icon to see the cameras again.\n"
                                 "Right-click it to exit.", APP_NAME)
            except Exception:
                pass

    def show_window(self):
        self.hidden = False
        self._set_paused(False)
        self.deiconify()
        if self.state() == "iconic":
            self.state("normal")
        self.lift()
        self.attributes("-topmost", True)
        self.after(300, lambda: self.attributes("-topmost", False))
        self.focus_force()

    def toggle_startup(self):
        try:
            set_startup(not startup_enabled())
        except OSError as e:
            messagebox.showerror(APP_NAME, f"Could not change the {OS_NAME} start-up setting:\n{e}")
        if self.tray:
            self.tray.update_menu()
        self.startup_var.set(startup_enabled())

    # ---- menu
    def _build_menu(self):
        m = tk.Menu(self)
        m.add_command(label="Settings / Cameras...", command=self.open_settings)
        view = tk.Menu(m, tearoff=0)
        view.add_command(label="Full screen  (F11)", command=self.toggle_fullscreen)
        view.add_command(label="Show all cameras  (Esc)", command=lambda: self.show_single(None))
        view.add_separator()
        view.add_command(label="Hide to tray  (X button)" if IS_WIN else "Minimise  (X button)",
                         command=self.hide_to_tray)
        self.startup_var = tk.BooleanVar(value=startup_enabled())
        view.add_checkbutton(label="Start with Windows (hidden in tray)" if IS_WIN
                             else f"Start with {OS_NAME} (minimised)", variable=self.startup_var,
                             command=lambda: (self.startup_var.set(not self.startup_var.get()),
                                              self.toggle_startup()))
        view.add_separator()
        view.add_command(label="Exit program", command=self.quit_app)
        m.add_cascade(label="View", menu=view)
        m.add_command(label="Show on TV...", command=self.show_tv_info)
        m.add_command(label="Help", command=self.show_help)
        self.config(menu=m)
        self.menubar = m

    def show_help(self):
        messagebox.showinfo(APP_NAME,
                            "Drag a camera onto another camera to swap their places.\n\n"
                            "Double-click a camera to show it big. Double-click or Esc to go back.\n\n"
                            "F11 = full screen.\n\n"
                            + ("The X button hides the program next to the clock (tray) - the cameras stay "
                               "connected so they show immediately. Click the camera icon to open it again; "
                               "right-click the icon (or View > Exit program) to really close it.\n\n"
                               if IS_WIN else
                               "The X button minimises the program - the cameras stay connected and the TV "
                               "page keeps working. Use View > Exit program to really close it.\n\n") +
                            "Right-click a camera or use 'Settings / Cameras' to add cameras, "
                            "change IP addresses, names, login and stream type.\n\n"
                            "'Show on TV...' gives the web address to open in a Smart TV's Internet "
                            "browser (or on a phone) to see the cameras there while this program runs.\n\n"
                            f"Settings file:\n{CONFIG_PATH}\n\n"
                            f"Version {APP_VERSION}  -  newest version and guide:\n{APP_URL}")

    # ---- TV / browser view
    def tv_url(self):
        cams = self.cfg.get("cameras") or [{}]
        ip = lan_ip(cams[0].get("ip") or "192.168.1.1")
        return f"http://{ip}:{self.cfg.get('tv_port', 8080)}"

    def start_tv(self):
        if self.tv:
            self.tv.stop()
            self.tv = None
        if self.cfg.get("tv_enabled", True):
            try:
                port = int(self.cfg.get("tv_port", 8080))
            except (TypeError, ValueError):
                port = 8080
            self.tv = TVServer(self, port)
            self.tv.start()

    def show_tv_info(self):
        if not self.cfg.get("tv_enabled", True) or not self.tv:
            messagebox.showinfo(APP_NAME, "The TV view is switched off.\n\n"
                                          "Switch it on in 'Settings / Cameras' (TV view).")
            return
        if self.tv.error:
            messagebox.showerror(APP_NAME, f"The TV view could not start on port {self.tv.port}:\n"
                                           f"{self.tv.error}\n\nChoose another port in 'Settings / Cameras'.")
            return
        url = self.tv_url()
        self.clipboard_clear()
        self.clipboard_append(url)
        messagebox.showinfo(APP_NAME,
                            f"On the TV (or a phone / tablet on the same Wi-Fi), open:\n\n    {url}\n\n"
                            "Samsung TV: Home > Internet app > type the address above in the address bar, "
                            "then add it to Bookmarks so next time it is one click.\n\n"
                            "On the TV: click a camera (or press OK) for a big view, click again or press "
                            "Back for all cameras. Arrows choose a camera.\n\n"
                            "This program must keep running on the computer (hidden or minimised is fine).\n"
                            "If the computer asked about the firewall / incoming connections, Allow it.\n\n"
                            "(The address has been copied to the clipboard.)")

    # ---- streams
    def start_streams(self):
        self.stop_streams()
        for cam in self.cfg["cameras"]:
            s = CameraStream(build_url(self.cfg, cam))
            s.paused = self.hidden
            s.start()
            self.streams.append(s)

    def stop_streams(self):
        for s in self.streams:
            s.stop()
        self.streams = []

    # ---- grid
    def build_grid(self):
        for child in self.grid_frame.winfo_children():
            child.destroy()
        self.tiles = []
        gf = self.grid_frame
        for i in range(10):
            gf.grid_columnconfigure(i, weight=0, uniform="")
            gf.grid_rowconfigure(i, weight=0, uniform="")

        cams = self.cfg["cameras"]
        if not cams:
            tk.Label(gf, text="No cameras yet.\n\nClick 'Settings / Cameras...' at the top to add some.",
                     fg="white", bg="black", font=("Segoe UI", 16)).place(relx=0.5, rely=0.5, anchor="center")
            return

        if self.single is not None:
            order = [self.single]
            cols, rows = 1, 1
        else:
            order = list(range(len(cams)))
            cols = min(COLUMNS, len(cams))
            rows = math.ceil(len(cams) / cols)

        for c in range(cols):
            gf.grid_columnconfigure(c, weight=1, uniform="col")
        for r in range(rows):
            gf.grid_rowconfigure(r, weight=1, uniform="row")

        for pos, idx in enumerate(order):
            r, c = divmod(pos, cols)
            fr = tk.Frame(gf, bg="#111", highlightthickness=1, highlightbackground="#333")
            fr.grid(row=r, column=c, sticky="nsew")
            img = tk.Label(fr, bg="#111", bd=0)
            img.place(relx=0, rely=0, relwidth=1, relheight=1)
            status = tk.Label(fr, text="", fg="#bbb", bg="#111", font=("Segoe UI", 10))
            status.place(relx=0.5, rely=0.5, anchor="center")
            name = tk.Label(fr, text=f" {cams[idx].get('name', '')}  ", fg="white", bg="#000",
                            font=("Segoe UI", 10, "bold"))
            name.place(x=4, y=4)
            for w in (fr, img, status, name):
                w.bind("<ButtonPress-1>", lambda e, i=idx: self._drag_start(i))
                w.bind("<ButtonRelease-1>", self._drag_end)
                w.bind("<Double-Button-1>", lambda e, i=idx: self.show_single(None if self.single is not None else i))
                w.bind("<Button-3>", lambda e, i=idx: self._context_menu(e, i))
                if IS_MAC:  # Mac right-click / Control-click
                    w.bind("<Button-2>", lambda e, i=idx: self._context_menu(e, i))
                    w.bind("<Control-Button-1>", lambda e, i=idx: self._context_menu(e, i))
            self.tiles.append((idx, fr, img, name, status))

    # ---- drag & drop to swap
    def _drag_start(self, idx):
        if self.single is not None:
            return
        self.drag_from = idx
        self.config(cursor="fleur")

    def _drag_end(self, event):
        self.config(cursor="")
        src, self.drag_from = self.drag_from, None
        if src is None:
            return
        w = self.winfo_containing(event.x_root, event.y_root)
        dst = None
        for idx, fr, img, name, status in self.tiles:
            if w in (fr, img, name, status):
                dst = idx
                break
        if dst is None or dst == src:
            return
        cams = self.cfg["cameras"]
        cams[src], cams[dst] = cams[dst], cams[src]
        self.streams[src], self.streams[dst] = self.streams[dst], self.streams[src]
        save_config(self.cfg)
        self.build_grid()

    def _context_menu(self, event, idx):
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Show this camera big" if self.single is None else "Show all cameras",
                      command=lambda: self.show_single(idx if self.single is None else None))
        m.add_separator()
        m.add_command(label="Settings / Cameras...", command=self.open_settings)
        m.tk_popup(event.x_root, event.y_root)

    # ---- views
    def show_single(self, idx):
        self.single = idx
        self.build_grid()

    def toggle_fullscreen(self):
        self.fullscreen = not self.fullscreen
        self.attributes("-fullscreen", self.fullscreen)
        self.config(menu="" if self.fullscreen else self.menubar)

    def _escape(self, _e):
        if self.fullscreen:
            self.toggle_fullscreen()
        elif self.single is not None:
            self.show_single(None)

    # ---- frame pump
    def refresh(self):
        # Hidden in the tray or minimised to the taskbar: stay connected, skip the picture work.
        idle = self.hidden or self.state() == "iconic"
        self._set_paused(idle)
        if idle:
            self.after(200, self.refresh)
            return
        for idx, fr, img, name, status in self.tiles:
            if idx >= len(self.streams):
                continue
            s = self.streams[idx]
            s.target = (fr.winfo_width(), fr.winfo_height())
            frame = s.take()
            if frame is not None:
                photo = ImageTk.PhotoImage(Image.fromarray(frame))
                img.configure(image=photo)
                img.image = photo
            if s.status:
                status.configure(text=s.status)
                status.lift()
            else:
                status.lower(img)
            name.lift()
        self.after(40, self.refresh)

    # ---- settings
    def open_settings(self):
        SettingsDialog(self, self.cfg, self._settings_saved)

    def _settings_saved(self, cfg):
        self.cfg = cfg
        save_config(cfg)
        self.single = None
        self.start_streams()
        self.build_grid()
        self.start_tv()

    def quit_app(self):
        self.stop_streams()
        if self.tv:
            self.tv.stop()
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        self.destroy()


# --------------------------------------------------------------------------- settings dialog
class SettingsDialog(tk.Toplevel):
    def __init__(self, parent, cfg, on_save):
        super().__init__(parent)
        self.title("Settings / Cameras")
        self.transient(parent)
        self.grab_set()
        self.resizable(True, True)
        self.on_save = on_save
        self.cfg = json.loads(json.dumps(cfg))  # work on a copy
        pad = dict(padx=6, pady=4)

        # --- camera list
        lf = ttk.LabelFrame(self, text="Cameras  (shown 3 per row, in this order: left to right, top to bottom)")
        lf.pack(fill="both", expand=True, **pad)
        self.tree = ttk.Treeview(lf, columns=("pos", "name", "ip", "ch"), show="headings", height=9,
                                 selectmode="browse")
        self.tree.heading("pos", text="Place")
        self.tree.heading("name", text="Name")
        self.tree.heading("ip", text="IP address")
        self.tree.heading("ch", text="Channel")
        self.tree.column("pos", width=110, anchor="w")
        self.tree.column("name", width=200)
        self.tree.column("ip", width=140)
        self.tree.column("ch", width=70, anchor="center")
        self.tree.grid(row=0, column=0, rowspan=7, sticky="nsew", **pad)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        lf.grid_columnconfigure(0, weight=1)
        lf.grid_rowconfigure(6, weight=1)

        btns = [("Add NVR...", self._add_nvr), ("Move up", self._up), ("Move down", self._down),
                ("Add new", self._add), ("Remove", self._remove), ("Test camera", self._test_selected)]
        for i, (t, cmd) in enumerate(btns):
            ttk.Button(lf, text=t, command=cmd, width=14).grid(row=i, column=1, sticky="ew", **pad)

        ef = ttk.Frame(lf)
        ef.grid(row=7, column=0, columnspan=2, sticky="ew", **pad)
        ttk.Label(ef, text="Name:").pack(side="left")
        self.name_var = tk.StringVar()
        ttk.Entry(ef, textvariable=self.name_var, width=24).pack(side="left", padx=4)
        ttk.Label(ef, text="IP:").pack(side="left")
        self.ip_var = tk.StringVar()
        ttk.Entry(ef, textvariable=self.ip_var, width=16).pack(side="left", padx=4)
        ttk.Label(ef, text="Channel (NVR):").pack(side="left")
        self.ch_var = tk.StringVar(value="1")
        ttk.Entry(ef, textvariable=self.ch_var, width=4).pack(side="left", padx=4)
        ttk.Button(ef, text="Apply to selected", command=self._apply_edit).pack(side="left", padx=4)

        # --- login & stream
        sf = ttk.LabelFrame(self, text="Login and stream type (same for all cameras)")
        sf.pack(fill="x", **pad)
        self.user_var = tk.StringVar(value=self.cfg.get("username", ""))
        self.pw_var = tk.StringVar(value=self.cfg.get("password", ""))
        self.port_var = tk.StringVar(value=str(self.cfg.get("port", 554)))
        self.preset_var = tk.StringVar(value=self.cfg.get("preset", next(iter(PRESETS))))
        self.custom_var = tk.StringVar(value=self.cfg.get("custom_url", ""))

        ttk.Label(sf, text="Username:").grid(row=0, column=0, sticky="e", **pad)
        ttk.Entry(sf, textvariable=self.user_var, width=18).grid(row=0, column=1, sticky="w", **pad)
        ttk.Label(sf, text="Password:").grid(row=0, column=2, sticky="e", **pad)
        self.pw_entry = ttk.Entry(sf, textvariable=self.pw_var, width=18, show="*")
        self.pw_entry.grid(row=0, column=3, sticky="w", **pad)
        self.show_pw = tk.BooleanVar()
        ttk.Checkbutton(sf, text="show", variable=self.show_pw,
                        command=lambda: self.pw_entry.configure(show="" if self.show_pw.get() else "*")
                        ).grid(row=0, column=4, sticky="w")
        ttk.Label(sf, text="RTSP port:").grid(row=0, column=5, sticky="e", **pad)
        ttk.Entry(sf, textvariable=self.port_var, width=6).grid(row=0, column=6, sticky="w", **pad)

        ttk.Label(sf, text="Camera type:").grid(row=1, column=0, sticky="e", **pad)
        cb = ttk.Combobox(sf, textvariable=self.preset_var, values=list(PRESETS) + [CUSTOM],
                          state="readonly", width=48)
        cb.grid(row=1, column=1, columnspan=4, sticky="w", **pad)
        ttk.Button(sf, text="Find automatically", command=self._autodetect).grid(row=1, column=5, columnspan=2,
                                                                                sticky="ew", **pad)
        ttk.Label(sf, text="Custom address:").grid(row=2, column=0, sticky="e", **pad)
        ttk.Entry(sf, textvariable=self.custom_var, width=70).grid(row=2, column=1, columnspan=6, sticky="we", **pad)
        ttk.Label(sf, foreground="#666",
                  text="Custom address may use {user} {password} {ip} {port}, e.g. "
                       "rtsp://{user}:{password}@{ip}:{port}/stream1").grid(row=3, column=1, columnspan=6,
                                                                           sticky="w", padx=6)

        # --- TV / browser view
        tf = ttk.LabelFrame(self, text="TV view  (see the cameras in a Smart TV's Internet browser or on a phone)")
        tf.pack(fill="x", **pad)
        self.tv_var = tk.BooleanVar(value=self.cfg.get("tv_enabled", True))
        self.tv_port_var = tk.StringVar(value=str(self.cfg.get("tv_port", 8080)))
        ttk.Checkbutton(tf, text="Switched on", variable=self.tv_var).grid(row=0, column=0, sticky="w", **pad)
        ttk.Label(tf, text="Port:").grid(row=0, column=1, sticky="e", **pad)
        ttk.Entry(tf, textvariable=self.tv_port_var, width=7).grid(row=0, column=2, sticky="w", **pad)
        ttk.Label(tf, foreground="#666", text="Address: see 'Show on TV...' at the top of the main window"
                  ).grid(row=0, column=3, sticky="w", **pad)

        self.msg = ttk.Label(self, text="", foreground="#0a5")
        self.msg.pack(fill="x", **pad)

        bf = ttk.Frame(self)
        bf.pack(fill="x", **pad)
        ttk.Button(bf, text="Save", command=self._save).pack(side="right", padx=4)
        ttk.Button(bf, text="Cancel", command=self.destroy).pack(side="right", padx=4)

        self._fill_tree()

    # --- list helpers
    def _fill_tree(self, select=None):
        self.tree.delete(*self.tree.get_children())
        cams = self.cfg["cameras"]
        for i, c in enumerate(cams):
            row, col = divmod(i, COLUMNS)
            rowname = {0: "Top", 1: "Bottom"}.get(row, f"Row {row + 1}") if len(cams) <= 6 else f"Row {row + 1}"
            colname = ["left", "middle", "right"][col]
            self.tree.insert("", "end", iid=str(i), values=(f"{rowname} {colname}", c.get("name", ""), c.get("ip", ""),
                                                            c.get("channel", 1)))
        if select is not None and 0 <= select < len(cams):
            self.tree.selection_set(str(select))
            self.tree.see(str(select))

    def _sel(self):
        s = self.tree.selection()
        return int(s[0]) if s else None

    def _on_select(self, _e=None):
        i = self._sel()
        if i is not None:
            self.name_var.set(self.cfg["cameras"][i].get("name", ""))
            self.ip_var.set(self.cfg["cameras"][i].get("ip", ""))
            self.ch_var.set(str(self.cfg["cameras"][i].get("channel", 1)))

    def _up(self):
        i = self._sel()
        if i:
            c = self.cfg["cameras"]
            c[i - 1], c[i] = c[i], c[i - 1]
            self._fill_tree(i - 1)

    def _down(self):
        i = self._sel()
        c = self.cfg["cameras"]
        if i is not None and i < len(c) - 1:
            c[i + 1], c[i] = c[i], c[i + 1]
            self._fill_tree(i + 1)

    def _add(self):
        name = self.name_var.get().strip() or f"Camera {len(self.cfg['cameras']) + 1}"
        ip = self.ip_var.get().strip() or "192.168.1."
        try:
            ch = max(1, int(self.ch_var.get()))
        except ValueError:
            ch = 1
        self.cfg["cameras"].append({"name": name, "ip": ip, "channel": ch})
        self._fill_tree(len(self.cfg["cameras"]) - 1)
        self._on_select()
        self.msg.configure(text="Added. Type the name and IP below, then click 'Apply to selected'.")

    def _remove(self):
        i = self._sel()
        if i is not None and messagebox.askyesno("Remove", f"Remove '{self.cfg['cameras'][i].get('name')}'?",
                                                 parent=self):
            del self.cfg["cameras"][i]
            self._fill_tree(min(i, len(self.cfg["cameras"]) - 1))

    def _apply_edit(self):
        i = self._sel()
        if i is None:
            self.msg.configure(text="Select a camera in the list first (or click 'Add new').")
            return
        self.cfg["cameras"][i]["name"] = self.name_var.get().strip()
        self.cfg["cameras"][i]["ip"] = self.ip_var.get().strip()
        try:
            self.cfg["cameras"][i]["channel"] = max(1, int(self.ch_var.get()))
        except ValueError:
            self.cfg["cameras"][i]["channel"] = 1
        self._fill_tree(i)

    def _add_nvr(self):
        self._collect()
        NvrDialog(self, self.cfg, self._nvr_found)

    def _nvr_found(self, ip, user, password, port, preset, channels):
        """Called by NvrDialog: put the recorder's cameras in the list and set login + type."""
        self.user_var.set(user)
        self.pw_var.set(password)
        self.port_var.set(str(port))
        self.preset_var.set(preset)
        cams = self.cfg["cameras"]
        have = {(c.get("ip"), int(c.get("channel", 1))) for c in cams}
        added = 0
        for ch in channels:
            if (ip, ch) not in have:
                cams.append({"name": f"Camera {ch}", "ip": ip, "channel": ch})
                added += 1
        self._fill_tree(len(cams) - 1 if cams else None)
        self.msg.configure(text=f"Added {added} camera(s) from the recorder. Rename them below if you like, "
                                f"then click Save.", foreground="#0a5")

    # --- login/stream helpers
    def _collect(self):
        self.cfg["username"] = self.user_var.get().strip()
        self.cfg["password"] = self.pw_var.get()
        try:
            self.cfg["port"] = int(self.port_var.get())
        except ValueError:
            self.cfg["port"] = 554
        self.cfg["preset"] = self.preset_var.get()
        self.cfg["custom_url"] = self.custom_var.get().strip()
        self.cfg["tv_enabled"] = bool(self.tv_var.get())
        try:
            self.cfg["tv_port"] = int(self.tv_port_var.get())
        except ValueError:
            self.cfg["tv_port"] = 8080

    def _test_selected(self):
        i = self._sel()
        if i is None:
            self.msg.configure(text="Select a camera in the list first.")
            return
        self._collect()
        cam = self.cfg["cameras"][i]
        self.msg.configure(text=f"Testing {cam.get('name')} ...")
        self.update_idletasks()
        ok, text = test_url(build_url(self.cfg, cam))
        self.msg.configure(text=f"{cam.get('name')}: {text}", foreground="#0a5" if ok else "#c00")

    def _autodetect(self):
        i = self._sel()
        if i is None:
            i = 0
        if not self.cfg["cameras"]:
            self.msg.configure(text="Add a camera first.")
            return
        self._collect()
        cam = self.cfg["cameras"][i]

        def run():
            # 1) Ask the camera directly (ONVIF)
            self.after(0, lambda: self.msg.configure(text=f"Asking {cam['name']} for its video address (ONVIF)...",
                                                     foreground="#555"))
            try:
                uris = onvif_stream_uris(cam["ip"], self.cfg["username"], self.cfg["password"])
                # last profile is normally the low-res sub-stream: lighter for 6 at once
                for uri in reversed(uris):
                    tmpl = uri_to_template(uri, cam["ip"])
                    port = re.search(r"rtsp://[^/]*:(\d+)", uri)
                    port = int(port.group(1)) if port else 554
                    test_cfg = dict(self.cfg, port=port)
                    ok, text = test_url(build_url(test_cfg, cam, tmpl), timeout=8)
                    if ok:
                        def done(t=tmpl, p=port, txt=text):
                            self.preset_var.set(CUSTOM)
                            self.custom_var.set(t)
                            self.port_var.set(str(p))
                            self.msg.configure(text=f"Found it via ONVIF ({txt}). Click Save.", foreground="#0a5")
                        self.after(0, done)
                        return
            except RuntimeError as e:
                if "password" in str(e):
                    self.after(0, lambda: self.msg.configure(
                        text="Camera says: wrong username or password.", foreground="#c00"))
                    return
            except Exception:
                pass  # not ONVIF - try the list below
            # 2) Try the known brands one by one
            for name, tmpl in PRESETS.items():
                self.after(0, lambda n=name: self.msg.configure(text=f"Trying {cam['name']}: {n} ...",
                                                                foreground="#555"))
                ok, text = test_url(build_url(self.cfg, cam, tmpl), timeout=6)
                if ok:
                    def done(n=name, t=text):
                        self.preset_var.set(n)
                        self.msg.configure(text=f"Found it: {n}  ({t}). Click Save.", foreground="#0a5")
                    self.after(0, done)
                    return
            self.after(0, lambda: self.msg.configure(
                text="Nothing worked. Check username/password, or ask the supplier for the RTSP address "
                     "and use 'Custom'.", foreground="#c00"))

        threading.Thread(target=run, daemon=True).start()

    def _save(self):
        self._collect()
        try:
            save_config(self.cfg)
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Could not save settings:\n{e}", parent=self)
            return
        self.on_save(self.cfg)
        self.destroy()


# --------------------------------------------------------------------------- "Add NVR" dialog
class NvrDialog(tk.Toplevel):
    """Finds all cameras on a recorder (NVR): checks the login once, then tests each channel."""
    AUTO = "Find automatically"

    def __init__(self, parent, cfg, on_found):
        super().__init__(parent)
        self.title("Add NVR (camera recorder)")
        self.transient(parent)
        self.grab_set()
        self.on_found = on_found
        self.busy = False
        pad = dict(padx=6, pady=4)

        ttk.Label(self, justify="left", wraplength=520, text=(
            "Enter the recorder's IP address and its login. All cameras on it are found and added.\n\n"
            "Before you start, on the recorder itself:\n"
            "  • switch on RTSP (usually Settings > Network > Port), RTSP port normally 554.\n"
            "  • Provision / TVT recorders: on that same page set 'Encryption type' to Basic "
            "(their Digest login is refused by video programs)."
        )).grid(row=0, column=0, columnspan=4, sticky="w", **pad)

        self.ip_var = tk.StringVar(value="192.168.1.")
        self.user_var = tk.StringVar(value=cfg.get("username") or "admin")
        self.pw_var = tk.StringVar()
        self.port_var = tk.StringVar(value=str(cfg.get("port", 554)))
        self.type_var = tk.StringVar(value=self.AUTO)
        self.max_var = tk.StringVar(value="16")

        rows = [("Recorder IP address:", ttk.Entry(self, textvariable=self.ip_var, width=18)),
                ("Username:", ttk.Entry(self, textvariable=self.user_var, width=18)),
                ("Password:", ttk.Entry(self, textvariable=self.pw_var, width=18, show="*")),
                ("RTSP port:", ttk.Entry(self, textvariable=self.port_var, width=8)),
                ("Recorder type:", ttk.Combobox(self, textvariable=self.type_var, state="readonly", width=40,
                                                values=[self.AUTO] + NVR_TYPES)),
                ("Check channels 1 to:", ttk.Entry(self, textvariable=self.max_var, width=8))]
        for i, (label, widget) in enumerate(rows, start=1):
            ttk.Label(self, text=label).grid(row=i, column=0, sticky="e", **pad)
            widget.grid(row=i, column=1, columnspan=3, sticky="w", **pad)

        self.log = tk.Text(self, width=70, height=9, state="disabled", bg="#f6f6f6", relief="flat")
        self.log.grid(row=8, column=0, columnspan=4, sticky="nsew", **pad)
        bf = ttk.Frame(self)
        bf.grid(row=9, column=0, columnspan=4, sticky="e", **pad)
        self.go_btn = ttk.Button(bf, text="Search", command=self._start)
        self.go_btn.pack(side="left", padx=4)
        ttk.Button(bf, text="Close", command=self.destroy).pack(side="left", padx=4)
        self.grid_columnconfigure(3, weight=1)
        self.grid_rowconfigure(8, weight=1)

    def _say(self, text):
        def do():
            if not self.winfo_exists():
                return
            self.log.configure(state="normal")
            self.log.insert("end", text + "\n")
            self.log.see("end")
            self.log.configure(state="disabled")
        self.after(0, do)

    def _start(self):
        if self.busy:
            return
        ip, user, pw = self.ip_var.get().strip(), self.user_var.get().strip(), self.pw_var.get()
        try:
            port, maxch = int(self.port_var.get()), max(1, min(64, int(self.max_var.get())))
        except ValueError:
            messagebox.showerror("Add NVR", "RTSP port and channel count must be numbers.", parent=self)
            return
        if not re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip):
            messagebox.showerror("Add NVR", "Type the recorder's IP address, e.g. 192.168.1.56", parent=self)
            return
        types = NVR_TYPES if self.type_var.get() == self.AUTO else [self.type_var.get()]
        self.busy = True
        self.go_btn.configure(state="disabled")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        threading.Thread(target=self._search, args=(ip, user, pw, port, maxch, types), daemon=True).start()

    def _search(self, ip, user, pw, port, maxch, types):
        try:
            self._search_inner(ip, user, pw, port, maxch, types)
        finally:
            def done():
                if self.winfo_exists():
                    self.busy = False
                    self.go_btn.configure(state="normal")
            self.after(0, done)

    def _search_inner(self, ip, user, pw, port, maxch, types):
        for t in types:
            self._say(f"Trying: {t.replace(' - low res', '')} ...")
            found = []
            for ch in range(1, maxch + 1):
                code = rtsp_status(PRESETS[t], ip, port, ch, user, pw)
                if code is None:
                    self._say(f"The recorder does not answer on RTSP port {port}.\n"
                              "Check the IP address, and switch RTSP on in the recorder (Settings > Network > Port).")
                    return
                if code == 401:
                    self._say("The recorder REFUSED the username/password. Stopped, so it does not lock you out.\n"
                              "Check the login. Provision / TVT recorders: set RTSP 'Encryption type' to Basic.")
                    return
                if code == 200:
                    found.append(ch)
            if not found:
                continue
            self._say(f"Recorder answers on channel(s) {', '.join(map(str, found))}. Checking the pictures ...")
            cfg = {"username": user, "password": pw, "port": port}
            good, bad = [], []
            for ch in found:  # one at a time: some recorders refuse several new streams at once
                url = build_url(cfg, {"ip": ip, "channel": ch}, PRESETS[t])
                ok = test_url(url, timeout=10)[0] or test_url(url, timeout=10)[0]  # one retry
                (good if ok else bad).append(ch)
                self._say(f"  channel {ch}: {'picture OK' if ok else 'no picture'}")
            if bad:
                self._say(f"No picture from channel(s) {', '.join(map(str, bad))} (camera off or missing) - skipped.")
            if not good:
                self._say("None of the channels gave a picture.")
                return
            self._say(f"Found {len(good)} camera(s): channel(s) {', '.join(map(str, good))}. Added to the list.")
            self.after(0, lambda: self.on_found(ip, user, pw, port, t, good))
            return
        self._say("No cameras found. Choose the recorder type yourself, or check that RTSP is switched on.")


if __name__ == "__main__":
    hidden = "--hidden" in sys.argv
    if tell_running_copy():
        sys.exit(0)  # already running: it has been asked to pop up
    Viewer(start_hidden=hidden).mainloop()
