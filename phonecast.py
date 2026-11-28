#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PhoneCast - העברת תמונות וסרטונים מהטלפון למחשב, הקרנה על המסך ושיקוף מסך.

הפעלה:   python3 phonecast.py        (ב-Windows:  py phonecast.py)
דרישות:  Python 3.8 ומעלה בלבד. אין צורך להתקין שום דבר בטלפון.
שיקוף מסך מאנדרואיד: מתקינים scrcpy על המחשב (https://github.com/Genymobile/scrcpy).
שיקוף מסך מאייפון: AirPlay (מק) או UxPlay (Windows/Linux).
"""

import json
import mimetypes
import os
import queue
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

APP = "PhoneCast"
PORT = int(os.environ.get("PHONECAST_PORT", "8765"))
SAVE_DIR = Path(os.environ.get("PHONECAST_DIR", str(Path.home() / "PhoneCast"))).expanduser()
KEY = secrets.token_urlsafe(9)
MEDIA_EXT = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".bmp", ".avif",
    ".mp4", ".mov", ".m4v", ".webm", ".3gp", ".mkv", ".avi",
}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".3gp", ".mkv", ".avi"}
mimetypes.add_type("video/quicktime", ".mov")
mimetypes.add_type("video/mp4", ".m4v")
mimetypes.add_type("image/heic", ".heic")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/avif", ".avif")

# ---------------------------------------------------------------- QR code
# מקודד QR עצמאי (Byte mode, רמת תיקון M, גרסאות 1-10) - בלי ספריות חיצוניות.
_ECC_M = [-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26]
_BLK_M = [-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5]


def _raw_modules(v):
    r = (16 * v + 128) * v + 64
    if v >= 2:
        na = v // 7 + 2
        r -= (25 * na - 10) * na - 55
        if v >= 7:
            r -= 36
    return r


def _data_cw(v):
    return _raw_modules(v) // 8 - _ECC_M[v] * _BLK_M[v]


def _gf_mul(x, y):
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _rs_divisor(deg):
    r = [0] * (deg - 1) + [1]
    root = 1
    for _ in range(deg):
        for j in range(deg):
            r[j] = _gf_mul(r[j], root)
            if j + 1 < deg:
                r[j] ^= r[j + 1]
        root = _gf_mul(root, 2)
    return r


def _rs_rem(data, div):
    r = [0] * len(div)
    for b in data:
        f = b ^ r.pop(0)
        r.append(0)
        for i, c in enumerate(div):
            r[i] ^= _gf_mul(c, f)
    return r


def qr_matrix(text):
    data = text.encode("utf-8")
    for ver in range(1, 11):
        cap = _data_cw(ver) * 8
        ccb = 8 if ver < 10 else 16
        if 4 + ccb + len(data) * 8 <= cap:
            break
    else:
        raise ValueError("text too long for QR")
    bits = []

    def put(val, n):
        bits.extend((val >> i) & 1 for i in range(n - 1, -1, -1))

    put(4, 4)
    put(len(data), ccb)
    for b in data:
        put(b, 8)
    put(0, min(4, cap - len(bits)))
    put(0, (-len(bits)) % 8)
    pad = 0xEC
    while len(bits) < cap:
        put(pad, 8)
        pad ^= 0xEC ^ 0x11
    cw = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]

    nb, ecl = _BLK_M[ver], _ECC_M[ver]
    raw = _raw_modules(ver) // 8
    nshort = nb - raw % nb
    shortlen = raw // nb
    div = _rs_divisor(ecl)
    blocks, k = [], 0
    for i in range(nb):
        dl = shortlen - ecl + (0 if i < nshort else 1)
        d = cw[k:k + dl]
        k += dl
        e = _rs_rem(d, div)
        if i < nshort:
            d = d + [None]
        blocks.append(d + e)
    final = []
    for i in range(len(blocks[0])):
        for j, b in enumerate(blocks):
            if i != shortlen - ecl or j >= nshort:
                final.append(b[i])

    size = ver * 4 + 17
    mod = [[False] * size for _ in range(size)]
    fn = [[False] * size for _ in range(size)]

    def setf(x, y, dark):
        mod[y][x] = dark
        fn[y][x] = True

    for i in range(size):
        setf(6, i, i % 2 == 0)
        setf(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    setf(x, y, max(abs(dx), abs(dy)) not in (2, 4))
    if ver > 1:
        na = ver // 7 + 2
        step = (ver * 8 + na * 3 + 5) // (na * 4 - 4) * 2
        pos = [6]
        p = size - 7
        while len(pos) < na:
            pos.insert(1, p)
            p -= step
        last = len(pos) - 1
        for i in range(len(pos)):
            for j in range(len(pos)):
                if (i == 0 and j == 0) or (i == 0 and j == last) or (i == last and j == 0):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        setf(pos[i] + dx, pos[j] + dy, max(abs(dx), abs(dy)) != 1)

    def draw_format(mask):
        d = (0 << 3) | mask  # ECC level M = 0b00
        rem = d
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        b = ((d << 10) | rem) ^ 0x5412
        bit = lambda i: ((b >> i) & 1) != 0
        for i in range(6):
            setf(8, i, bit(i))
        setf(8, 7, bit(6))
        setf(8, 8, bit(7))
        setf(7, 8, bit(8))
        for i in range(9, 15):
            setf(14 - i, 8, bit(i))
        for i in range(8):
            setf(size - 1 - i, 8, bit(i))
        for i in range(8, 15):
            setf(8, size - 15 + i, bit(i))
        setf(8, size - 8, True)

    draw_format(0)
    if ver >= 7:
        rem = ver
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        b = (ver << 12) | rem
        for i in range(18):
            dark = ((b >> i) & 1) != 0
            a, c = size - 11 + i % 3, i // 3
            setf(a, c, dark)
            setf(c, a, dark)

    i = 0
    right = size - 1
    total = len(final) * 8
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                upward = ((right + 1) & 2) == 0
                y = size - 1 - vert if upward else vert
                if not fn[y][x] and i < total:
                    mod[y][x] = ((final[i >> 3] >> (7 - (i & 7))) & 1) != 0
                    i += 1
        right -= 2

    masks = [
        lambda x, y: (x + y) % 2 == 0,
        lambda x, y: y % 2 == 0,
        lambda x, y: x % 3 == 0,
        lambda x, y: (x + y) % 3 == 0,
        lambda x, y: (x // 3 + y // 2) % 2 == 0,
        lambda x, y: x * y % 2 + x * y % 3 == 0,
        lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
        lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0,
    ]

    def apply(m):
        f = masks[m]
        for y in range(size):
            for x in range(size):
                if not fn[y][x] and f(x, y):
                    mod[y][x] = not mod[y][x]

    def penalty():
        p = 0
        lines = [mod[y] for y in range(size)] + [[mod[y][x] for y in range(size)] for x in range(size)]
        for ln in lines:
            run = 1
            for k2 in range(1, size + 1):
                if k2 < size and ln[k2] == ln[k2 - 1]:
                    run += 1
                else:
                    if run >= 5:
                        p += run - 2
                    run = 1
            s = "".join("1" if c else "0" for c in ln)
            p += 40 * (s.count("10111010000") + s.count("00001011101"))
        for y in range(size - 1):
            for x in range(size - 1):
                c = mod[y][x]
                if c == mod[y][x + 1] == mod[y + 1][x] == mod[y + 1][x + 1]:
                    p += 3
        dark = sum(sum(r) for r in mod)
        p += abs(dark * 20 - size * size * 10) // (size * size) * 10
        return p

    best, bestp = 0, None
    for m in range(8):
        apply(m)
        draw_format(m)
        pp = penalty()
        if bestp is None or pp < bestp:
            best, bestp = m, pp
        apply(m)
    apply(best)
    draw_format(best)
    return mod


def qr_svg(text, border=4):
    m = qr_matrix(text)
    n = len(m) + border * 2
    path = "".join(
        f"M{x + border},{y + border}h1v1h-1z"
        for y, row in enumerate(m) for x, c in enumerate(row) if c
    )
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges">'
            f'<rect width="100%" height="100%" fill="#fff"/><path d="{path}" fill="#000"/></svg>')


def qr_terminal(text):
    m = qr_matrix(text)
    n = len(m)
    get = lambda x, y: 0 <= x < n and 0 <= y < n and m[y][x]
    out = []
    for y in range(-2, n + 2, 2):
        line = ""
        for x in range(-2, n + 2):
            top, bot = get(x, y), get(x, y + 1)
            line += {(False, False): "\u2588", (True, False): "\u2584",
                     (False, True): "\u2580", (True, True): " "}[(bool(top), bool(bot))]
        out.append("  " + line)
    return "\n".join(out)


# ---------------------------------------------------------------- state
class Hub:
    def __init__(self):
        self.clients = []
        self.lock = threading.Lock()
        self.current = None  # path of the file shown on screen

    def subscribe(self):
        q = queue.Queue()
        with self.lock:
            self.clients.append(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            if q in self.clients:
                self.clients.remove(q)

    def publish(self, event, data):
        msg = f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        with self.lock:
            for q in list(self.clients):
                q.put(msg)


HUB = Hub()


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        s.close()


def list_media():
    items = []
    if SAVE_DIR.exists():
        for p in SAVE_DIR.rglob("*"):
            if p.is_file() and p.suffix.lower() in MEDIA_EXT and not p.name.startswith("."):
                st = p.stat()
                items.append({
                    "path": p.relative_to(SAVE_DIR).as_posix(),
                    "name": p.name,
                    "size": st.st_size,
                    "mtime": st.st_mtime,
                    "video": p.suffix.lower() in VIDEO_EXT,
                })
    items.sort(key=lambda i: i["mtime"])
    return items


def media_item(rel):
    p = SAVE_DIR / rel
    st = p.stat()
    return {"path": rel, "name": p.name, "size": st.st_size, "mtime": st.st_mtime,
            "video": p.suffix.lower() in VIDEO_EXT}


def safe_name(name):
    name = os.path.basename(name.replace("\\", "/")).strip() or "file"
    bad = '<>:"/\\|?*\0'
    name = "".join("_" if c in bad or ord(c) < 32 else c for c in name)
    return name[:150]


def resolve(rel):
    p = (SAVE_DIR / unquote(rel)).resolve()
    root = SAVE_DIR.resolve()
    if p != root and root not in p.parents:
        return None
    return p


def open_folder(path):
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # noqa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
        return True
    except Exception:
        return False


MIRROR = {"proc": None}
SERVER = {"httpd": None}
NO_WINDOW = 0x08000000 if sys.platform.startswith("win") else 0


def open_app_window(url):
    """Open PhoneCast in its own app-style window (Edge/Chrome --app), else the default browser."""
    cands = []
    if sys.platform.startswith("win"):
        for base in (os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES"), os.environ.get("LOCALAPPDATA")):
            if base:
                cands += [Path(base) / "Microsoft/Edge/Application/msedge.exe",
                          Path(base) / "Google/Chrome/Application/chrome.exe"]
    elif sys.platform == "darwin":
        cands += [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                  Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
                  Path("/Applications/Chromium.app/Contents/MacOS/Chromium")]
    else:
        for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            w = shutil.which(n)
            if w:
                cands.append(Path(w))
    for c in cands:
        if c.exists():
            try:
                subprocess.Popen([str(c), f"--app={url}", "--window-size=1200,820"], creationflags=NO_WINDOW)
                return
            except Exception:
                pass
    webbrowser.open(url)


def start_mirror():
    exe = shutil.which("scrcpy")
    if not exe:
        for c in [Path.home() / "scrcpy" / "scrcpy.exe", Path("C:/scrcpy/scrcpy.exe"),
                  Path(__file__).resolve().parent / "scrcpy" / "scrcpy.exe",
                  Path(__file__).resolve().parent / "scrcpy" / "scrcpy"]:
            if c.exists():
                exe = str(c)
                break
    if not exe:
        return {"ok": False, "reason": "missing"}
    p = MIRROR["proc"]
    if p and p.poll() is None:
        return {"ok": True, "already": True}
    try:
        proc = subprocess.Popen(
            [exe, "--window-title", "PhoneCast - שיקוף מסך", "--stay-awake"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
    except Exception as e:
        return {"ok": False, "reason": "error", "detail": str(e)}
    try:
        out, _ = proc.communicate(timeout=4)
        text = out.decode("utf-8", "replace")[-600:]
        return {"ok": False, "reason": "no_device" if "device" in text.lower() else "error", "detail": text}
    except subprocess.TimeoutExpired:
        MIRROR["proc"] = proc
        threading.Thread(target=lambda: proc.stdout.read(), daemon=True).start()
        return {"ok": True}


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = APP
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    # helpers
    def is_local(self):
        return self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def authed(self, qs):
        if self.is_local():
            return True
        k = self.headers.get("X-Key") or (qs.get("k") or [""])[0]
        return secrets.compare_digest(k, KEY)

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_html(self, html):
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > 100_000:
            return {}
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return {}

    def phone_url(self):
        return f"http://{lan_ip()}:{self.server.server_port}/?k={KEY}"

    # routes
    def do_GET(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        path = u.path
        if path == "/":
            if self.is_local() and "phone" not in qs:
                return self.send_html(SCREEN_HTML)
            return self.send_html(PHONE_HTML)
        if path == "/screen":
            return self.send_html(SCREEN_HTML)
        if path == "/api/ping":
            return self.send_json({"app": APP})
        if path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if not self.authed(qs):
            return self.send_json({"error": "unauthorized"}, 401)
        if path == "/api/info":
            url = self.phone_url()
            return self.send_json({
                "url": url, "qr": qr_svg(url), "folder": str(SAVE_DIR),
                "scrcpy": bool(shutil.which("scrcpy")), "platform": sys.platform,
                "current": HUB.current,
            })
        if path == "/api/list":
            return self.send_json({"items": list_media(), "current": HUB.current})
        if path == "/api/events":
            return self.sse()
        if path.startswith("/files/"):
            return self.serve_file(path[len("/files/"):])
        self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        if not self.authed(qs):
            return self.send_json({"error": "unauthorized"}, 401)
        path = u.path
        if path == "/api/upload":
            return self.upload()
        if path == "/api/cast":
            body = self.read_json()
            rel = body.get("path")
            if rel and resolve(rel) and resolve(rel).is_file():
                HUB.current = rel
                HUB.publish("cast", media_item(rel))
                return self.send_json({"ok": True})
            return self.send_json({"ok": False}, 400)
        if path == "/api/control":
            body = self.read_json()
            cmd = body.get("cmd")
            if cmd in ("next", "prev"):
                items = list_media()
                if not items:
                    return self.send_json({"ok": False})
                paths = [i["path"] for i in items]
                idx = paths.index(HUB.current) if HUB.current in paths else len(paths) - 1
                idx = (idx + (1 if cmd == "next" else -1)) % len(paths)
                HUB.current = paths[idx]
                HUB.publish("cast", items[idx])
            elif cmd == "close":
                HUB.current = None
                HUB.publish("control", {"cmd": "close"})
            elif cmd in ("toggle", "rewind", "forward", "mute"):
                HUB.publish("control", {"cmd": cmd})
            return self.send_json({"ok": True, "current": HUB.current})
        if path == "/api/mirror":
            res = start_mirror()
            HUB.publish("mirror", res)
            return self.send_json(res)
        if path == "/api/quit":
            if not self.is_local():
                return self.send_json({"ok": False}, 403)
            self.send_json({"ok": True})
            threading.Thread(target=SERVER["httpd"].shutdown, daemon=True).start()
            return
        if path == "/api/open-folder":
            if not self.is_local():
                return self.send_json({"ok": False}, 403)
            SAVE_DIR.mkdir(parents=True, exist_ok=True)
            return self.send_json({"ok": open_folder(SAVE_DIR)})
        if path == "/api/delete":
            body = self.read_json()
            p = resolve(body.get("path", ""))
            if p and p.is_file():
                p.unlink()
                if HUB.current == body.get("path"):
                    HUB.current = None
                    HUB.publish("control", {"cmd": "close"})
                HUB.publish("deleted", {"path": body.get("path")})
                return self.send_json({"ok": True})
            return self.send_json({"ok": False}, 400)
        self.send_json({"error": "not found"}, 404)

    def upload(self):
        length = int(self.headers.get("Content-Length") or 0)
        name = safe_name(unquote(self.headers.get("X-Filename") or "file"))
        if Path(name).suffix.lower() not in MEDIA_EXT:
            ctype = self.headers.get("Content-Type", "")
            ext = mimetypes.guess_extension(ctype.split(";")[0].strip()) or ""
            if ext.lower() in MEDIA_EXT:
                name += ext
        day = SAVE_DIR / datetime.now().strftime("%Y-%m-%d")
        day.mkdir(parents=True, exist_ok=True)
        target = day / name
        stem, suf = target.stem, target.suffix
        n = 1
        while target.exists():
            target = day / f"{stem} ({n}){suf}"
            n += 1
        tmp = target.with_name("." + target.name + ".part")
        remaining = length
        try:
            with open(tmp, "wb") as f:
                while remaining > 0:
                    chunk = self.rfile.read(min(1 << 20, remaining))
                    if not chunk:
                        break
                    f.write(chunk)
                    remaining -= len(chunk)
            if remaining:
                raise IOError("incomplete upload")
            os.replace(tmp, target)
        except Exception as e:
            try:
                tmp.unlink()
            except OSError:
                pass
            self.close_connection = True
            return self.send_json({"ok": False, "error": str(e)}, 500)
        item = media_item(target.relative_to(SAVE_DIR).as_posix())
        HUB.publish("new", item)
        if self.headers.get("X-Cast") == "1":
            HUB.current = item["path"]
            HUB.publish("cast", item)
        print(f"  + {item['path']}  ({item['size'] / 1e6:.1f} MB)")
        self.send_json({"ok": True, "item": item})

    def serve_file(self, rel):
        p = resolve(rel)
        if not p or not p.is_file():
            return self.send_json({"error": "not found"}, 404)
        size = p.stat().st_size
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        status = 200
        if rng and rng.startswith("bytes="):
            try:
                a, b = rng[6:].split(",")[0].split("-")
                if a:
                    start = int(a)
                    end = int(b) if b else size - 1
                else:
                    start = max(0, size - int(b))
                end = min(end, size - 1)
                if start > end or start >= size:
                    raise ValueError
                status = 206
            except ValueError:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "private, max-age=3600")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with open(p, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        self.close_connection = True
        q = HUB.subscribe()
        try:
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
            while True:
                try:
                    msg = q.get(timeout=15)
                    self.wfile.write(msg.encode("utf-8"))
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            HUB.unsubscribe(q)


# ---------------------------------------------------------------- shared CSS
BASE_CSS = r"""
:root{--bg:#0e1116;--card:#171b22;--line:#262c36;--text:#eef1f5;--mute:#8b94a3;--acc:#3b82f6;--acc2:#22c55e;--warn:#f59e0b;--bad:#ef4444;--r:16px}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{margin:0;background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,"Segoe UI",Rubik,Arial,sans-serif}
button{font:inherit;color:inherit;border:0;cursor:pointer}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:18px}
.btn{background:#232a35;border-radius:12px;padding:12px 16px;font-weight:600;display:inline-flex;align-items:center;gap:8px;justify-content:center}
.btn:active{transform:scale(.97)}
.btn.primary{background:var(--acc);color:#fff}
.btn.green{background:var(--acc2);color:#04220f}
.mute{color:var(--mute)}
h1,h2,h3{margin:0}
.grid{display:grid;gap:8px;grid-template-columns:repeat(auto-fill,minmax(110px,1fr))}
.tile{position:relative;aspect-ratio:1;border-radius:12px;overflow:hidden;background:#000;cursor:pointer;border:2px solid transparent}
.tile img,.tile video{width:100%;height:100%;object-fit:cover;display:block;pointer-events:none}
.tile .badge{position:absolute;bottom:6px;inset-inline-start:6px;background:rgba(0,0,0,.65);border-radius:8px;padding:2px 7px;font-size:12px}
.tile.on{border-color:var(--acc)}
.toast{position:fixed;bottom:22px;left:50%;transform:translateX(-50%) translateY(30px);opacity:0;background:#1f2937;border:1px solid var(--line);padding:12px 18px;border-radius:12px;transition:.25s;z-index:99;pointer-events:none;max-width:90vw}
.toast.show{opacity:1;transform:translateX(-50%) translateY(0)}
.dot{width:9px;height:9px;border-radius:50%;background:var(--bad);display:inline-block}
.dot.ok{background:var(--acc2)}
ol{padding-inline-start:20px;margin:8px 0;line-height:1.7}
code{background:#0b0e13;border:1px solid var(--line);padding:1px 6px;border-radius:6px;direction:ltr;unicode-bidi:embed}
"""

# ---------------------------------------------------------------- screen page (computer)
SCREEN_HTML = r"""<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>PhoneCast – מסך</title>
<style>""" + BASE_CSS + r"""
body{min-height:100vh}
header{display:flex;align-items:center;gap:12px;padding:18px 28px;border-bottom:1px solid var(--line)}
header h1{font-size:22px}
header .sp{flex:1}
main{display:grid;grid-template-columns:340px 1fr;gap:24px;padding:24px 28px;align-items:start}
.qr{background:#fff;border-radius:14px;padding:10px;width:100%;aspect-ratio:1}
.qr svg{width:100%;height:100%;display:block}
.url{direction:ltr;text-align:center;font-family:ui-monospace,Consolas,monospace;font-size:13px;word-break:break-all;margin-top:10px;color:var(--mute)}
.steps{margin-top:14px;font-size:14px}
.grid{grid-template-columns:repeat(auto-fill,minmax(150px,1fr))}
.empty{padding:60px 20px;text-align:center}
#stage{position:fixed;inset:0;background:#000;display:none;z-index:50;align-items:center;justify-content:center}
#stage.on{display:flex}
#stage img,#stage video{max-width:100vw;max-height:100vh;width:100%;height:100%;object-fit:contain}
#stage .bar{position:absolute;top:0;left:0;right:0;display:flex;gap:8px;padding:14px;opacity:0;transition:.3s;background:linear-gradient(#000a,#0000)}
#stage:hover .bar{opacity:1}
#stage .name{flex:1;align-self:center;color:#ddd;font-size:14px}
#soundHint{position:absolute;bottom:24px;background:#000c;border:1px solid #444;padding:10px 16px;border-radius:12px;display:none}
dialog{background:var(--card);color:var(--text);border:1px solid var(--line);border-radius:18px;max-width:560px;padding:24px}
dialog::backdrop{background:#000a}
pre{background:#0b0e13;border:1px solid var(--line);border-radius:10px;padding:10px;white-space:pre-wrap;direction:ltr;font-size:12px;max-height:160px;overflow:auto}
@media(max-width:820px){main{grid-template-columns:1fr}}
</style></head><body>
<header>
  <h1>📲 PhoneCast</h1><span class="dot" id="live"></span><span class="mute" id="liveTxt">מתחבר…</span>
  <div class="sp"></div>
  <button class="btn" id="btnMirror">🪞 שיקוף מסך</button>
  <button class="btn" id="btnFolder">📁 פתח תיקייה</button>
  <button class="btn primary" id="btnFull">⛶ מצב הקרנה</button>
  <button class="btn" id="btnQuit" title="סגירת האפליקציה">⏻</button>
</header>
<main>
  <section class="card">
    <h2 style="font-size:18px;margin-bottom:12px">חברו את הטלפון</h2>
    <div class="qr" id="qr"></div>
    <div class="url" id="url"></div>
    <ol class="steps mute">
      <li>ודאו שהטלפון והמחשב על <b>אותה רשת Wi-Fi</b>.</li>
      <li>סרקו את הקוד עם מצלמת הטלפון.</li>
      <li>בחרו תמונות או סרטונים, והם יופיעו כאן ויישמרו במחשב.</li>
    </ol>
    <div class="mute" style="font-size:12px">נשמר בתיקייה: <span id="folder" style="direction:ltr;unicode-bidi:embed"></span></div>
  </section>
  <section>
    <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px">
      <h2 style="font-size:18px">התקבלו במחשב</h2><span class="mute" id="count"></span>
    </div>
    <div class="grid" id="grid"></div>
    <div class="card empty mute" id="empty">עוד לא התקבלו קבצים. שלחו משהו מהטלפון ✨</div>
  </section>
</main>

<div id="stage">
  <div class="bar"><span class="name" id="stName"></span>
    <button class="btn" onclick="ctl('prev')">→ הקודם</button>
    <button class="btn" onclick="ctl('next')">הבא ←</button>
    <button class="btn" onclick="ctl('close')">✕ סגור</button></div>
  <div id="media" style="width:100%;height:100%;display:flex;align-items:center;justify-content:center"></div>
  <div id="soundHint">🔇 לחצו כאן כדי להפעיל קול</div>
</div>

<dialog id="dlg">
  <h2 style="margin-bottom:6px">🪞 שיקוף מסך הטלפון</h2>
  <div id="dlgStatus" style="margin:10px 0"></div>
  <h3 style="font-size:16px;margin-top:14px">אנדרואיד</h3>
  <ol class="mute">
    <li>מתקינים במחשב את <b>scrcpy</b> (חינמי): <code>github.com/Genymobile/scrcpy</code><br>
      Windows: מורידים ZIP ופורסים · Mac: <code>brew install scrcpy</code> · Linux: <code>sudo apt install scrcpy</code></li>
    <li>בטלפון: הגדרות ← אודות ← לוחצים 7 פעמים על "מספר Build", ואז מפעילים "ניפוי באגים ב-USB" (או "ניפוי באגים אלחוטי").</li>
    <li>מחברים בכבל (בפעם הראשונה) ולוחצים "התחל שיקוף".</li>
  </ol>
  <h3 style="font-size:16px;margin-top:14px">אייפון</h3>
  <ol class="mute">
    <li><b>Mac</b>: מרכז הבקרה באייפון ← "שיקוף מסך" ← בוחרים את המק (macOS 12 ומעלה).</li>
    <li><b>Windows / Linux</b>: מתקינים את <b>UxPlay</b> (חינמי, <code>github.com/FDH2/UxPlay</code>) ואז מרכז הבקרה ← "שיקוף מסך".</li>
  </ol>
  <div style="display:flex;gap:8px;margin-top:16px">
    <button class="btn green" id="dlgStart">▶ התחל שיקוף (אנדרואיד)</button>
    <button class="btn" onclick="dlg.close()">סגור</button>
  </div>
</dialog>
<div class="toast" id="toast"></div>

<script>
const $=s=>document.querySelector(s);
let items=[], current=null, interacted=false;
const fileUrl=p=>'/files/'+p.split('/').map(encodeURIComponent).join('/');
function toast(t){const e=$('#toast');e.textContent=t;e.classList.add('show');clearTimeout(e._t);e._t=setTimeout(()=>e.classList.remove('show'),2600)}
async function api(path,body){const r=await fetch(path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});return r.json()}
function ctl(cmd){api('/api/control',{cmd})}
document.addEventListener('pointerdown',()=>{interacted=true;const v=$('#media video');if(v&&v.muted&&v._wantSound){v.muted=false;$('#soundHint').style.display='none'}},true);

function render(){
  const g=$('#grid');g.innerHTML='';
  $('#empty').style.display=items.length?'none':'block';
  $('#count').textContent=items.length?`(${items.length})`:'';
  [...items].reverse().forEach(it=>{
    const d=document.createElement('div');d.className='tile'+(it.path===current?' on':'');
    d.innerHTML=it.video?`<video preload="metadata" muted src="${fileUrl(it.path)}#t=0.5"></video><span class="badge">▶ וידאו</span>`:`<img loading="lazy" src="${fileUrl(it.path)}">`;
    d.onclick=()=>api('/api/cast',{path:it.path});
    g.appendChild(d);
  });
}
function show(it){
  current=it.path;const m=$('#media');m.innerHTML='';$('#soundHint').style.display='none';
  $('#stName').textContent=it.name;
  if(it.video){
    const v=document.createElement('video');v.src=fileUrl(it.path);v.controls=true;v.autoplay=true;v.playsInline=true;v._wantSound=true;
    m.appendChild(v);
    v.play().catch(()=>{v.muted=true;v.play();$('#soundHint').style.display='block'});
  }else{const i=document.createElement('img');i.src=fileUrl(it.path);m.appendChild(i)}
  $('#stage').classList.add('on');render();
}
function hide(){current=null;$('#media').innerHTML='';$('#stage').classList.remove('on');render()}
function control(cmd){
  const v=$('#media video');
  if(cmd==='close')return hide();
  if(!v)return;
  if(cmd==='toggle'){v.paused?v.play():v.pause()}
  if(cmd==='rewind')v.currentTime=Math.max(0,v.currentTime-10);
  if(cmd==='forward')v.currentTime+=10;
  if(cmd==='mute'){v.muted=!v.muted;if(!v.muted)$('#soundHint').style.display='none'}
}
document.addEventListener('keydown',e=>{
  if(!$('#stage').classList.contains('on'))return;
  if(e.key==='Escape')ctl('close');
  if(e.key==='ArrowLeft')ctl('next');
  if(e.key==='ArrowRight')ctl('prev');
  if(e.key===' '){e.preventDefault();control('toggle')}
});
$('#btnFull').onclick=()=>{document.fullscreenElement?document.exitFullscreen():document.documentElement.requestFullscreen().catch(()=>{})};
$('#btnFolder').onclick=()=>api('/api/open-folder',{});
$('#btnQuit').onclick=async()=>{if(!confirm('לסגור את PhoneCast?'))return;try{await api('/api/quit',{})}catch(e){}
  document.body.innerHTML='<div style="display:grid;place-items:center;height:100vh;font-size:22px">PhoneCast נסגרה. אפשר לסגור את החלון 👋</div>';setTimeout(()=>window.close(),800)};
const dlg=$('#dlg');
$('#btnMirror').onclick=()=>{$('#dlgStatus').innerHTML='';dlg.showModal()};
$('#dlgStart').onclick=async()=>{$('#dlgStatus').innerHTML='<span class="mute">מפעיל…</span>';mirrorResult(await api('/api/mirror',{}))};
function mirrorResult(r){
  const s=$('#dlgStatus');
  if(r.ok){s.innerHTML='<b style="color:var(--acc2)">✓ השיקוף פועל, נפתח חלון חדש עם מסך הטלפון.</b>';return}
  if(r.reason==='missing')s.innerHTML='<b style="color:var(--warn)">scrcpy לא מותקן במחשב.</b> התקינו אותו לפי ההוראות למטה ונסו שוב.';
  else if(r.reason==='no_device')s.innerHTML='<b style="color:var(--warn)">לא נמצא טלפון מחובר.</b> חברו בכבל USB, הפעילו ניפוי באגים ואשרו את ההודעה בטלפון.<pre></pre>';
  else s.innerHTML='<b style="color:var(--bad)">שגיאה בהפעלה:</b><pre></pre>';
  const pre=s.querySelector('pre');if(pre)pre.textContent=r.detail||'';
}

async function init(){
  const info=await api('/api/info');
  $('#qr').innerHTML=info.qr;$('#url').textContent=info.url;$('#folder').textContent=info.folder;
  const l=await api('/api/list');items=l.items;render();
  if(l.current){const it=items.find(i=>i.path===l.current);if(it)show(it)}
  const es=new EventSource('/api/events');
  es.onopen=()=>{$('#live').classList.add('ok');$('#liveTxt').textContent='מוכן לקבלת קבצים'};
  es.onerror=()=>{$('#live').classList.remove('ok');$('#liveTxt').textContent='החיבור לשרת נותק…'};
  es.addEventListener('new',e=>{const it=JSON.parse(e.data);items.push(it);render();toast('📥 התקבל: '+it.name)});
  es.addEventListener('cast',e=>show(JSON.parse(e.data)));
  es.addEventListener('control',e=>control(JSON.parse(e.data).cmd));
  es.addEventListener('deleted',e=>{const p=JSON.parse(e.data).path;items=items.filter(i=>i.path!==p);render()});
  es.addEventListener('mirror',e=>{const r=JSON.parse(e.data);if(r.ok)toast('🪞 שיקוף המסך הופעל');else if(dlg.open)mirrorResult(r)});
}
init();
</script></body></html>"""

# ---------------------------------------------------------------- phone page
PHONE_HTML = r"""<!doctype html><html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0e1116"><meta name="apple-mobile-web-app-capable" content="yes">
<title>PhoneCast</title>
<style>""" + BASE_CSS + r"""
body{padding:16px 14px calc(110px + env(safe-area-inset-bottom))}
header{display:flex;align-items:center;gap:8px;margin-bottom:14px}
header h1{font-size:20px;flex:1}
.card{margin-bottom:14px}
.big{width:100%;padding:20px;font-size:18px;border-radius:14px}
.row{display:flex;gap:8px}
.row>*{flex:1}
label.sw{display:flex;align-items:center;gap:10px;margin-top:12px;font-size:15px}
label.sw input{width:20px;height:20px;accent-color:var(--acc)}
.q{display:flex;flex-direction:column;gap:8px;margin-top:12px}
.qi{font-size:13px}
.qi .nm{display:flex;justify-content:space-between;gap:8px}
.qi .nm span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;direction:ltr}
.pb{height:6px;background:#0b0e13;border-radius:6px;overflow:hidden;margin-top:4px}
.pb i{display:block;height:100%;width:0;background:var(--acc);transition:width .15s}
.qi.done .pb i{background:var(--acc2)}
.qi.err .pb i{background:var(--bad)}
#remote{position:fixed;bottom:0;left:0;right:0;background:#121720ee;backdrop-filter:blur(10px);border-top:1px solid var(--line);padding:10px 12px calc(10px + env(safe-area-inset-bottom));display:none;z-index:20}
#remote.on{display:block}
#remote .now{font-size:12px;margin-bottom:8px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#remote .btn{padding:14px 0;font-size:18px}
.tabs{display:flex;gap:6px;margin:10px 0}
.tabs button{flex:1;padding:10px;border-radius:10px;background:#0b0e13}
.tabs button.on{background:var(--acc);color:#fff}
.lock{text-align:center;padding:40px 10px}
</style></head><body>
<header><h1>📲 PhoneCast</h1><span class="dot" id="live"></span><span class="mute" id="liveTxt" style="font-size:13px">מתחבר…</span></header>

<div id="locked" class="card lock" style="display:none">
  <div style="font-size:48px">🔒</div>
  <h2 style="margin:10px 0">צריך לסרוק את הקוד</h2>
  <p class="mute">פתחו את PhoneCast במחשב וסרקו את קוד ה-QR שמופיע שם.</p>
</div>

<div id="app" style="display:none">
  <section class="card">
    <input type="file" id="pick" accept="image/*,video/*" multiple hidden>
    <input type="file" id="cam" accept="image/*,video/*" capture="environment" hidden>
    <button class="btn primary big" onclick="pick.click()">🖼️ שליחת תמונות וסרטונים</button>
    <div class="row" style="margin-top:8px"><button class="btn" onclick="cam.click()">📷 צלם ושלח</button></div>
    <label class="sw"><input type="checkbox" id="autoCast" checked> להציג מיד על מסך המחשב</label>
    <div class="q" id="queue"></div>
  </section>

  <section class="card">
    <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:10px">
      <h2 style="font-size:17px">במחשב</h2><span class="mute" style="font-size:13px">לחיצה = הצגה על המסך</span></div>
    <div class="grid" id="grid"></div>
    <div class="mute" id="empty" style="text-align:center;padding:16px">אין עדיין קבצים</div>
  </section>

  <section class="card">
    <h2 style="font-size:17px">🪞 שיקוף מסך</h2>
    <div class="tabs"><button id="tA" class="on">אנדרואיד</button><button id="tI">אייפון</button></div>
    <div id="pA">
      <ol class="mute" style="font-size:14px">
        <li>במחשב צריך להיות מותקן <b>scrcpy</b> (הוראות בכפתור "שיקוף מסך" במחשב).</li>
        <li>הגדרות ← אודות הטלפון ← 7 לחיצות על "מספר Build" ← אפשרויות מפתח ← "ניפוי באגים ב-USB".</li>
        <li>חברו את הטלפון למחשב בכבל ואשרו את ההודעה שקופצת.</li>
      </ol>
      <button class="btn green big" id="mirrorBtn">▶ התחל שיקוף</button>
      <div id="mirrorMsg" class="mute" style="margin-top:10px;font-size:14px"></div>
    </div>
    <div id="pI" style="display:none">
      <ol class="mute" style="font-size:14px">
        <li>החליקו מטה מהפינה הימנית העליונה כדי לפתוח את מרכז הבקרה.</li>
        <li>לחצו על <b>"שיקוף מסך"</b> (שני מלבנים).</li>
        <li>בחרו את המחשב מהרשימה.<br>במק זה עובד מובנה. ב-Windows צריך להפעיל במחשב את <b>UxPlay</b>.</li>
      </ol>
    </div>
  </section>
</div>

<div id="remote">
  <div class="now mute" id="nowName"></div>
  <div class="row">
    <button class="btn" onclick="ctl('prev')">⏮</button>
    <button class="btn" id="vbtn1" onclick="ctl('rewind')">⏪</button>
    <button class="btn primary" id="vbtn2" onclick="ctl('toggle')">⏯</button>
    <button class="btn" id="vbtn3" onclick="ctl('forward')">⏩</button>
    <button class="btn" onclick="ctl('next')">⏭</button>
    <button class="btn" style="background:#3a1d1d" onclick="ctl('close')">✕</button>
  </div>
</div>
<div class="toast" id="toast"></div>

<script>
const $=s=>document.querySelector(s);
const sp=new URLSearchParams(location.search);
let K=sp.get('k');
try{if(K)localStorage.setItem('pc_k',K);else K=localStorage.getItem('pc_k')}catch(e){}
if(sp.get('k')){history.replaceState(null,'','/')}
let items=[],current=null;
const fileUrl=p=>'/files/'+p.split('/').map(encodeURIComponent).join('/')+'?k='+encodeURIComponent(K||'');
function toast(t){const e=$('#toast');e.textContent=t;e.classList.add('show');clearTimeout(e._t);e._t=setTimeout(()=>e.classList.remove('show'),2400)}
async function api(path,body){
  const r=await fetch(path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-Key':K||''},body:body?JSON.stringify(body):undefined});
  if(r.status===401){lock();throw new Error('auth')}
  return r.json();
}
function lock(){$('#app').style.display='none';$('#locked').style.display='block'}
function vibrate(){try{navigator.vibrate&&navigator.vibrate(15)}catch(e){}}
function ctl(cmd){vibrate();api('/api/control',{cmd}).then(r=>{if(cmd==='close')setCurrent(null)})}
function fmt(b){return b>1e9?(b/1e9).toFixed(2)+' GB':b>1e6?(b/1e6).toFixed(1)+' MB':Math.max(1,Math.round(b/1e3))+' KB'}

function render(){
  const g=$('#grid');g.innerHTML='';$('#empty').style.display=items.length?'none':'block';
  [...items].reverse().slice(0,120).forEach(it=>{
    const d=document.createElement('div');d.className='tile'+(it.path===current?' on':'');
    d.innerHTML=it.video?`<video preload="metadata" muted playsinline src="${fileUrl(it.path)}#t=0.5"></video><span class="badge">▶</span>`:`<img loading="lazy" src="${fileUrl(it.path)}">`;
    d.onclick=()=>{vibrate();api('/api/cast',{path:it.path});setCurrent(it.path)};
    g.appendChild(d);
  });
}
function setCurrent(p){
  current=p;const it=items.find(i=>i.path===p);
  $('#remote').classList.toggle('on',!!p);
  $('#nowName').textContent=it?('מוצג עכשיו: '+it.name):'';
  ['#vbtn1','#vbtn2','#vbtn3'].forEach(s=>$(s).style.display=it&&it.video?'':'none');
  render();
}

// ---- uploads (one by one, with progress)
const jobs=[];let busy=false;
function enqueue(files){
  for(const f of files){
    const el=document.createElement('div');el.className='qi';
    el.innerHTML=`<div class="nm"><span></span><span class="mute st">ממתין</span></div><div class="pb"><i></i></div>`;
    el.querySelector('span').textContent=f.name||'קובץ';
    $('#queue').prepend(el);jobs.push({f,el});
  }
  run();
}
function run(){
  if(busy||!jobs.length)return;busy=true;
  const {f,el}=jobs.shift();const st=el.querySelector('.st'),bar=el.querySelector('i');
  const xhr=new XMLHttpRequest();const t0=Date.now();
  xhr.open('POST','/api/upload');
  xhr.setRequestHeader('X-Key',K||'');
  xhr.setRequestHeader('X-Filename',encodeURIComponent(f.name||('phone_'+Date.now())));
  xhr.setRequestHeader('X-Cast',$('#autoCast').checked&&!jobs.length?'1':'0');
  if(f.type)xhr.setRequestHeader('Content-Type',f.type);
  xhr.upload.onprogress=e=>{if(e.lengthComputable){const p=e.loaded/e.total;bar.style.width=(p*100)+'%';
    const sp=e.loaded/Math.max(.2,(Date.now()-t0)/1000);st.textContent=Math.round(p*100)+'% · '+fmt(sp)+'/s'}};
  xhr.onload=()=>{busy=false;
    if(xhr.status===200){el.classList.add('done');bar.style.width='100%';st.textContent='✓ '+fmt(f.size);
      try{const it=JSON.parse(xhr.responseText).item;if($('#autoCast').checked&&!jobs.length)setCurrent(it.path)}catch(e){}
      setTimeout(()=>el.remove(),6000)}
    else{el.classList.add('err');st.textContent='נכשל'}
    run();};
  xhr.onerror=()=>{busy=false;el.classList.add('err');st.textContent='נכשל – בדקו חיבור';run()};
  xhr.send(f);
}
$('#pick').onchange=e=>{enqueue([...e.target.files]);e.target.value=''};
$('#cam').onchange=e=>{enqueue([...e.target.files]);e.target.value=''};

// ---- mirror
$('#tA').onclick=()=>{$('#tA').classList.add('on');$('#tI').classList.remove('on');$('#pA').style.display='';$('#pI').style.display='none'};
$('#tI').onclick=()=>{$('#tI').classList.add('on');$('#tA').classList.remove('on');$('#pI').style.display='';$('#pA').style.display='none'};
if(/iPhone|iPad|iPod/.test(navigator.userAgent))$('#tI').click();
$('#mirrorBtn').onclick=async()=>{
  const m=$('#mirrorMsg');m.textContent='מפעיל…';
  const r=await api('/api/mirror',{});
  m.textContent=r.ok?'✓ השיקוף פועל, המסך שלך מוצג עכשיו במחשב.'
    :r.reason==='missing'?'⚠️ scrcpy לא מותקן במחשב. לחצו במחשב על "שיקוף מסך" כדי לראות הוראות התקנה.'
    :r.reason==='no_device'?'⚠️ המחשב לא מזהה את הטלפון. חברו כבל USB, הפעילו "ניפוי באגים ב-USB" ואשרו את ההודעה.'
    :'⚠️ שגיאה בהפעלת השיקוף.';
};

async function init(){
  if(!K)return lock();
  try{const l=await api('/api/list');items=l.items;$('#app').style.display='block';setCurrent(l.current)}catch(e){return}
  const es=new EventSource('/api/events?k='+encodeURIComponent(K));
  es.onopen=()=>{$('#live').classList.add('ok');$('#liveTxt').textContent='מחובר למחשב'};
  es.onerror=()=>{$('#live').classList.remove('ok');$('#liveTxt').textContent='מנותק…'};
  es.addEventListener('new',e=>{const it=JSON.parse(e.data);if(!items.find(i=>i.path===it.path)){items.push(it);render()}});
  es.addEventListener('cast',e=>{const it=JSON.parse(e.data);if(!items.find(i=>i.path===it.path))items.push(it);setCurrent(it.path)});
  es.addEventListener('control',e=>{if(JSON.parse(e.data).cmd==='close')setCurrent(null)});
  es.addEventListener('deleted',e=>{const p=JSON.parse(e.data).path;items=items.filter(i=>i.path!==p);if(current===p)setCurrent(null);else render()});
}
init();
</script></body></html>"""


# ---------------------------------------------------------------- main
def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    SAVE_DIR.mkdir(parents=True, exist_ok=True)
    # already running? just bring up the window
    try:
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/ping", timeout=1) as r:
            if json.loads(r.read()).get("app") == APP:
                open_app_window(f"http://localhost:{PORT}/")
                return
    except Exception:
        pass
    httpd = None
    port = PORT
    for port in range(PORT, PORT + 20):
        try:
            httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
            break
        except OSError:
            continue
    if not httpd:
        print("Could not open a port. Close other programs and try again.")
        sys.exit(1)
    httpd.daemon_threads = True
    SERVER["httpd"] = httpd
    url = f"http://{lan_ip()}:{port}/?k={KEY}"
    print()
    print("  PhoneCast is running")
    print("  ====================")
    print(f"  Computer screen : http://localhost:{port}/")
    print(f"  Phone (same Wi-Fi): {url}")
    print(f"  Files saved to  : {SAVE_DIR}")
    print()
    try:
        print(qr_terminal(url))
    except Exception:
        pass
    print()
    print("  Scan the QR code with your phone camera.  Press Ctrl+C to stop.")
    print()
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: open_app_window(f"http://localhost:{port}/")).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n  Bye!")
    finally:
        httpd.server_close()
        p = MIRROR["proc"]
        if p and p.poll() is None:
            p.terminate()


if __name__ == "__main__":
    main()
