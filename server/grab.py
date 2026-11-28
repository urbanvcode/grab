"""Grab: a small local download server for videos and photos.

Runs on 127.0.0.1 only. Uses yt-dlp (videos) and gallery-dl (photos, carousels).
Only the Python standard library is used here, to keep memory low; the download
tools run as separate processes only while something is downloading.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / "runtime"
TMP = RUNTIME / "tmp"
SETTINGS_FILE = ROOT / "settings.json"
HISTORY_FILE = RUNTIME / "history.jsonl"
ARCHIVE_YTDLP = RUNTIME / "archive-ytdlp.txt"
ARCHIVE_GDL = RUNTIME / "archive-gallerydl.sqlite3"
PAGE = Path(__file__).resolve().parent / "page.html"
PORT = int(os.environ.get("GRAB_PORT", "47391"))
VERSION = "0.2.0"
PY = sys.executable.replace("pythonw.exe", "python.exe")
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

DEFAULTS = {
    "main_folder": str(Path.home() / "Downloads" / "Grab"),
    "site_folders": {},          # {"instagram.com": "D:\\Videos\\Instagram"}
    "audio_folder": "",          # empty = main folder
    "quality": "best",           # best | 1080 | 720 | 480 | audio
    "max_parallel": 2,
    "organize": True,            # Site/Account/ subfolders
    "skip_duplicates": True,
    "use_site_login": True,      # cookies sent by the extension
    "polite": True,              # pause between requests (Instagram etc.)
    "open_page_on_start": True,
    "private_sites": [],         # ["example.com", ...]: own folder, no history, no duplicate list
    "private_folder": "",        # empty = the normal folder
    "idle_quit_minutes": 15,     # 0 = never
}

# Sites where photos/carousels are better handled by gallery-dl.
GALLERY_SITES = ("instagram.com", "pinterest.", "deviantart.com", "pixiv.net", "tumblr.com",
                 "flickr.com", "artstation.com", "imgur.com", "erome.com", "rule34", "gelbooru",
                 "danbooru", "e621", "kemono", "redgifs.com", "bsky.app", "threads.net")
POLITE_SITES = ("instagram.com", "threads.net", "tiktok.com", "x.com", "twitter.com", "facebook.com")


# ---------- settings ----------
_lock = threading.Lock()

def load_settings():
    s = dict(DEFAULTS)
    try:
        s.update(json.loads(SETTINGS_FILE.read_text("utf-8")))
    except Exception:
        pass
    return s

def save_settings(s):
    clean = {k: s.get(k, v) for k, v in DEFAULTS.items()}
    clean["max_parallel"] = max(1, min(6, int(clean["max_parallel"] or 2)))
    SETTINGS_FILE.write_text(json.dumps(clean, indent=2), "utf-8")
    return clean

SETTINGS = load_settings()


# ---------- helpers ----------
def host_of(url):
    h = (urlparse(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h

def site_match(host, keys):
    return any(k in host for k in keys)

def is_private(*urls):
    sites = [s.lower().strip().removeprefix("www.") for s in SETTINGS.get("private_sites", []) if s.strip()]
    for u in urls:
        h = host_of(u or "")
        if h and any(h == s or h.endswith("." + s) for s in sites):
            return True
    return False

def folder_for(url, quality, override=None, referer=None):
    if override:
        return override
    if is_private(url, referer) and SETTINGS.get("private_folder"):
        return SETTINGS["private_folder"]
    host = host_of(url)
    for site, folder in SETTINGS["site_folders"].items():
        site = site.lower().strip()
        if site and folder and (host == site or host.endswith("." + site) or site in host):
            return folder
    if quality == "audio" and SETTINGS["audio_folder"]:
        return SETTINGS["audio_folder"]
    return SETTINGS["main_folder"]

def pick_tool(url, kind):
    if kind == "direct":
        return "direct"
    if kind in ("video", "audio"):
        return "yt-dlp"
    if kind == "photos":
        return "gallery-dl"
    host, path = host_of(url), urlparse(url).path
    if "instagram.com" in host:
        return "yt-dlp" if re.search(r"/(reels?|tv)/", path) else "gallery-dl"
    if site_match(host, GALLERY_SITES):
        return "gallery-dl"
    return "yt-dlp"

def write_cookies(cookies):
    if not cookies:
        return None
    TMP.mkdir(parents=True, exist_ok=True)
    p = TMP / f"c-{uuid.uuid4().hex}.txt"
    lines = ["# Netscape HTTP Cookie File"]
    for c in cookies:
        dom = c.get("domain", "")
        sub = "TRUE" if dom.startswith(".") else "FALSE"
        exp = int(c.get("expirationDate") or 0)
        lines.append("\t".join([dom, sub, c.get("path", "/"), "TRUE" if c.get("secure") else "FALSE",
                                str(exp), c.get("name", ""), c.get("value", "")]))
    p.write_text("\n".join(lines) + "\n", "utf-8")
    return p

def ffmpeg_dir():
    d = RUNTIME / "ffmpeg"
    return str(d) if (d / "ffmpeg.exe").exists() or (d / "ffmpeg").exists() else None

def tool_version(mod):
    try:
        out = subprocess.run([PY, "-m", mod, "--version"], capture_output=True, text=True,
                             timeout=30, creationflags=NO_WINDOW)
        return (out.stdout or out.stderr).strip().splitlines()[0]
    except Exception:
        return "not installed"


# ---------- jobs ----------
class Job:
    def __init__(self, url, quality, folder, kind, cookies, title, alts=None, referer=None, item=None):
        self.item = int(item) if str(item or '').isdigit() else None
        self.alts, self.referer = [a for a in (alts or []) if a != url][:6], referer
        self.id = uuid.uuid4().hex[:10]
        self.url, self.quality, self.folder, self.kind = url, quality, folder, kind
        self.cookies, self.title = cookies, title or url
        self.tool = pick_tool(url, "audio" if quality == "audio" else kind)
        self.state = "queued"     # queued | running | done | failed | stopped | paused
        self.progress, self.speed, self.eta = 0.0, "", ""
        self.files, self.log = [], []
        self.error, self.proc, self.added = "", None, time.time()
        self.private = is_private(url, referer)
        self.page_title = title if title and not re.match(r"https?://", title) else ""

    def public(self):
        return {k: getattr(self, k) for k in ("id", "url", "quality", "folder", "tool", "state", "progress",
                                               "speed", "eta", "title", "error", "added", "private")} | {
            "files": self.files[-50:], "count": len(self.files), "log": self.log[-8:]}

JOBS: dict[str, Job] = {}
ORDER: list[str] = []
_cv = threading.Condition()

def add_job(**kw):
    j = Job(**kw)
    with _cv:
        JOBS[j.id] = j
        ORDER.append(j.id)
        _cv.notify()
    return j

def running_count():
    return sum(1 for j in JOBS.values() if j.state == "running")

def next_job():
    for jid in ORDER:
        j = JOBS.get(jid)
        if j and j.state == "queued":
            return j
    return None

def scheduler():
    while True:
        with _cv:
            while not (next_job() and running_count() < SETTINGS["max_parallel"]):
                _cv.wait(2)
            j = next_job()
            j.state = "running"
        threading.Thread(target=run_job, args=(j,), daemon=True).start()

def build_cmd(j, cookie_file):
    polite = SETTINGS["polite"] and site_match(host_of(j.url), POLITE_SITES)
    Path(j.folder).mkdir(parents=True, exist_ok=True)
    if j.tool == "yt-dlp":
        cmd = [PY, "-m", "yt_dlp", "--newline", "--no-colors", "--no-playlist" if j.kind != "all" else "--yes-playlist",
               "-P", j.folder, "--progress-template",
               "download:@@P %(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s"
               "|%(progress.fragment_index|)s|%(progress.fragment_count|)s",
               # Streams come in hundreds of small pieces: fetch 8 at a time instead of one by one.
               "--concurrent-fragments", "8",
               "--print", "after_move:@@F %(filepath)s", "--no-simulate", "--windows-filenames",
               "--embed-metadata", "--embed-thumbnail", "--no-mtime"]
        lit = lambda t: re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", t).strip(" .").replace("%", "%%")
        is_file = re.search(r"\.(m3u8|mpd|mp4|webm|m4v|mov)$", urlparse(j.url).path, re.I)
        if is_file and j.referer and j.page_title:
            # A video found on the page: name it after the page, not the stream's file code.
            tmpl = lit(j.page_title)[:120] + " [%(id)s].%(ext)s"
        else:
            tmpl = "%(title).120B [%(id)s].%(ext)s"
        if SETTINGS["organize"]:
            site = lit(host_of(j.referer)) if (j.referer and is_file) else "%(webpage_url_domain)s"
            tmpl = site + "/%(uploader,channel,uploader_id&{}/|)s" + tmpl
        cmd += ["-o", tmpl]
        if j.item:
            cmd += ["--playlist-items", str(j.item)]
        if j.page_title and not j.referer:
            # Sites yt-dlp only knows "generically" give poor titles (often a number): use the page's title then.
            # Only matches when the extractor is Generic; for known sites the pattern fails and nothing changes.
            t = j.page_title[:150].replace("%", "%%").replace(":", "\\:")
            cmd += ["--parse-metadata", "%(extractor_key)s§§" + t + r":^Generic§§(?P<title>.+)$"]
        q = j.quality
        if q == "audio":
            cmd += ["-x", "--audio-format", "mp3", "--audio-quality", "0"]
        elif q in ("1080", "720", "480"):
            cmd += ["-f", f"bv*[height<={q}]+ba/b[height<={q}]/b", "--merge-output-format", "mp4"]
        else:
            cmd += ["-f", "bv*+ba/b", "--merge-output-format", "mp4"]
        if SETTINGS["skip_duplicates"] and not j.private:
            cmd += ["--download-archive", str(ARCHIVE_YTDLP)]
        if polite:
            cmd += ["--sleep-requests", "1", "--sleep-interval", "2", "--max-sleep-interval", "5"]
        if ffmpeg_dir():
            cmd += ["--ffmpeg-location", ffmpeg_dir()]
        js = shutil.which("deno") and "deno" or shutil.which("node") and "node"
        if js:
            cmd += ["--js-runtimes", js]  # YouTube needs one for full quality
        if cookie_file:
            cmd += ["--cookies", str(cookie_file)]
        if j.referer:
            o = urlparse(j.referer)
            cmd += ["--referer", j.referer, "--add-headers", f"Origin:{o.scheme}://{o.netloc}"]
    else:
        cmd = [PY, "-m", "gallery_dl", "-d", j.folder]
        if j.item:
            cmd += ["--range", str(j.item)]  # one item of a carousel
        if not SETTINGS["organize"]:
            cmd += ["-o", "directory=[]"]
        if SETTINGS["skip_duplicates"] and not j.private:
            cmd += ["--download-archive", str(ARCHIVE_GDL)]
        if polite:
            cmd += ["--sleep", "1-3", "--sleep-request", "1-2"]
        if cookie_file:
            cmd += ["-C", str(cookie_file)]
    return cmd + ["--", j.url] if j.tool == "yt-dlp" else cmd + [j.url]

def run_job(j):
    cookie_file = write_cookies(j.cookies) if SETTINGS["use_site_login"] else None
    tried = set()
    try:
        while True:
            tried.add(j.tool)
            if j.tool == "direct":
                ok = run_direct(j)
                break
            ok = run_tool(j, cookie_file)
            if ok or j.state in ("stopped", "paused"):
                break
            # Nothing downloaded with one tool: try the other once.
            other = "gallery-dl" if j.tool == "yt-dlp" else "yt-dlp"
            if j.files or other in tried:
                # Site not supported: try the videos the extension saw the page play.
                if not j.files and j.alts:
                    alt = j.alts.pop(0)
                    j.log.append("Trying the video found on the page…")
                    j.referer = j.referer or j.url
                    j.url, j.tool, j.error = alt, "yt-dlp", ""
                    tried = {"gallery-dl"}
                    continue
                break
            j.log.append(f"Trying {other} instead…")
            if j.error and "does not know this site" not in j.error:
                j.first_error = j.error
            j.tool = other
        if j.state == "running":
            j.state = "done" if (j.files or ok) else "failed"
            if j.state == "failed" and getattr(j, "first_error", "") and "does not know this site" in j.error:
                j.error = j.first_error
            if j.state == "done":
                j.progress = 100.0
                if not j.files:
                    j.error = "Nothing new (already downloaded)."
    finally:
        if cookie_file:
            try: cookie_file.unlink()
            except OSError: pass
        j.cookies = None
        if j.private and j.state in ("done", "failed"):
            # Private: no history, and gone from the lists a little after it finishes.
            def forget(jid=j.id):
                time.sleep(20)
                JOBS.pop(jid, None)
                if jid in ORDER: ORDER.remove(jid)
            threading.Thread(target=forget, daemon=True).start()
        elif j.state in ("done", "failed"):
            try:
                with open(HISTORY_FILE, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"t": time.time(), "url": j.url, "title": j.title, "state": j.state,
                                        "folder": j.folder, "files": j.files}) + "\n")
            except OSError:
                pass
        with _cv:
            _cv.notify()

def run_tool(j, cookie_file):
    cmd = build_cmd(j, cookie_file)
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    try:
        j.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                  encoding="utf-8", errors="replace", creationflags=NO_WINDOW, env=env)
    except Exception as e:
        j.error = f"Could not start {j.tool}: {e}"
        return False
    last_err = ""
    for line in j.proc.stdout:
        line = line.rstrip()
        if not line:
            continue
        if line.startswith("@@P "):
            parts = line[4:].split("|")
            try: j.progress = float(parts[0].strip().rstrip("%"))
            except ValueError: pass
            # Piece-by-piece streams: count the pieces (the byte percent barely moves until the end).
            try:
                idx, cnt = int(parts[3]), int(parts[4])
                if cnt > 1:
                    j.progress = min(99.9, idx * 100 / cnt)
            except (IndexError, ValueError):
                pass
            j.speed = parts[1].strip() if len(parts) > 1 else ""
            j.eta = parts[2].strip() if len(parts) > 2 else ""
        elif line.startswith("@@F "):
            j.files.append(line[4:].strip())
        elif j.tool == "gallery-dl" and (os.path.isabs(line.lstrip("# ")) ):
            p = line.lstrip("# ").strip()
            if not line.startswith("#"):
                j.files.append(p)
            else:
                j.log.append("Already have: " + os.path.basename(p))
        else:
            j.log.append(line[:300])
            if "ERROR" in line or "error" in line.lower():
                last_err = line
            m = re.match(r"\[download\] Destination: (.+)", line)
            if m and j.title == j.url:
                j.title = os.path.basename(m.group(1))
        if len(j.log) > 200:
            del j.log[:100]
    code = j.proc.wait()
    j.proc = None
    if code != 0 and j.state == "running":
        j.error = friendly_error(last_err)
    return code == 0

MIME_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif",
            "image/avif": ".avif", "video/mp4": ".mp4", "video/webm": ".webm", "audio/mpeg": ".mp3"}

def run_direct(j):
    """Save one file as it is (a photo or video file), with the page as referer and the site login."""
    import urllib.request
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                 "(KHTML, like Gecko) Chrome/131 Safari/537.36"}
        if j.referer:
            headers["Referer"] = j.referer
        host = host_of(j.url)
        if j.cookies:
            jar = [f"{c['name']}={c['value']}" for c in j.cookies
                   if host.endswith(c.get("domain", "").lstrip(".")) or c.get("domain", "").lstrip(".").endswith(host)]
            if jar:
                headers["Cookie"] = "; ".join(jar)
        req = urllib.request.Request(j.url, headers=headers)
        with urllib.request.urlopen(req, timeout=60) as r:
            folder = Path(j.folder)
            if SETTINGS["organize"]:
                folder = folder / (host_of(j.referer or j.url) or "Other")
            folder.mkdir(parents=True, exist_ok=True)
            name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", os.path.basename(urlparse(j.url).path) or "file")[:150]
            ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if not os.path.splitext(name)[1] and ctype in MIME_EXT:
                name += MIME_EXT[ctype]
            target = folder / name
            stem, ext, n = target.stem, target.suffix, 1
            total = int(r.headers.get("Content-Length") or 0)
            while target.exists():
                if SETTINGS["skip_duplicates"] and total and target.stat().st_size == total:
                    j.error = "Already downloaded."
                    j.files.append(str(target))
                    return True
                n += 1
                target = folder / f"{stem} ({n}){ext}"
            got, t0 = 0, time.time()
            part = target.with_name(target.name + ".part")
            with open(part, "wb") as f:
                while True:
                    if j.state != "running":
                        break
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if total:
                        j.progress = got * 100 / total
                    j.speed = f"{got / max(time.time() - t0, 0.1) / 1e6:.1f}MB/s"
            if j.state != "running":
                part.unlink(missing_ok=True)
                return False
            part.replace(target)
            j.files.append(str(target))
            j.title = target.name
            return True
    except Exception as e:
        j.error = f"Could not save the file: {e}"[:300]
        return False

ERRORS = [
    # (words in the tool's message, what the user is told)
    (("unsupported url", "no suitable extractor"),
     "Grab does not know this site. Play the video on the page, then use 'Videos playing on this page' in the Grab button."),
    (("drm",), "This video is DRM protected (like Netflix) and cannot be downloaded."),
    (("rate-limit reached or login required",),
     "Instagram wants you signed in, or is slowing you down. Check you are signed in in Brave with 'Use my login' on; if you are, wait 10-30 minutes and press Retry."),
    (("429", "too many requests", "rate-limit", "rate limit", "please wait a few minutes"),
     "The site is limiting downloads. Wait 10-30 minutes, then press Retry."),
    (("login required", "login_required", "redirect to login", "checkpoint_required", "sign in to confirm"),
     "This needs you to be signed in. Sign in to the site in Brave, keep 'Use my login' on, and try again."),
    (("cookies are no longer valid", "session expired", "login has expired", "invalid cookies"),
     "Your login for this site has expired. Sign in again in Brave, then press Retry."),
    (("private account", "this account is private", "is private", "private video"),
     "This is private. You can only save it if your account can see it: sign in and keep 'Use my login' on."),
    (("age-restricted", "age restricted", "confirm your age", "inappropriate for some users"),
     "This is age-restricted. Sign in to the site in Brave (with an adult account) and press Retry."),
    (("not available in your country", "geo restricted", "geo-restricted", "not available in your region"),
     "This is blocked in your country."),
    (("has been removed", "no longer available", "does not exist", "page not found", "404", "deleted",
      "video unavailable", "this post is unavailable"),
     "This was deleted or the link is wrong."),
    (("premieres in", "live event will begin", "is upcoming"), "This has not started yet. Try again when it is live or finished."),
    (("no video formats found", "no media found", "nothing to download", "no results"),
     "There was nothing to download on that link. For photos try 'Photos'; for videos, play it and use the Grab button again."),
    (("403", "forbidden"), "The site refused the download. Sign in to it in Brave and keep 'Use my login' on, or press Retry later."),
    (("timed out", "timeout", "connection reset", "getaddrinfo", "network is unreachable", "temporary failure"),
     "The connection dropped. Check your internet and press Retry."),
    (("no space left", "disk full"), "The disk is full. Free some space or choose another folder."),
    (("permission denied", "access is denied"), "Grab cannot write to that folder. Choose another one."),
    (("ffmpeg",), "A part of Grab (ffmpeg) is missing. Run 'Install Grab.bat' again."),
]

def friendly_error(line):
    l = line.lower()
    for words, text in ERRORS:
        if any(w in l for w in words):
            return text
    return line.replace("ERROR:", "").replace("[gallery-dl][error]", "").strip()[:300] or "It did not work. Press Retry, or open the Grab page to see more."

def stop_job(j, new_state="stopped"):
    if j.state == "queued":
        j.state = new_state
    elif j.state == "running":
        j.state = new_state
        if j.proc:
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(j.proc.pid)],
                                   capture_output=True, creationflags=NO_WINDOW)
                else:
                    j.proc.kill()
            except Exception:
                pass

def requeue(j):
    if j.state in ("failed", "stopped", "paused"):
        j.state, j.error, j.progress = "queued", "", 0.0
        with _cv:
            _cv.notify()


# ---------- Windows helpers ----------
def choose_folder(start):
    code = ("import tkinter as t,tkinter.filedialog as f,sys;r=t.Tk();r.withdraw();r.attributes('-topmost',1);"
            "print(f.askdirectory(initialdir=sys.argv[1],title='Choose a folder for Grab') or '')")
    out = subprocess.run([PY, "-c", code, start or str(Path.home())], capture_output=True, text=True,
                         creationflags=NO_WINDOW)
    return os.path.normpath(out.stdout.strip()) if out.stdout.strip() else ""

def open_path(p, select=False):
    if os.name != "nt":
        return
    if select and os.path.exists(p):
        subprocess.Popen(["explorer", "/select,", os.path.normpath(p)])
    elif os.path.exists(p):
        os.startfile(p)

STARTUP = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup/Grab.vbs"

def set_autostart(on):
    if on:
        pyw = PY.replace("python.exe", "pythonw.exe")
        STARTUP.write_text(f'CreateObject("WScript.Shell").Run """{pyw}"" ""{Path(__file__)}"" --quiet", 0\n', "utf-8")
    elif STARTUP.exists():
        STARTUP.unlink()

UPDATE = {"state": "idle", "log": ""}
LAST_SEEN = [time.time()]

def idle_watch():
    """Close Grab when nothing is downloading and nobody has used it for a while."""
    while True:
        time.sleep(30)
        mins = SETTINGS.get("idle_quit_minutes") or 0
        busy = any(j.state in ("running", "queued") for j in JOBS.values()) or UPDATE["state"] == "running"
        if busy:
            LAST_SEEN[0] = time.time()
        elif mins and time.time() - LAST_SEEN[0] > mins * 60:
            quit_all()

def update_tools():
    UPDATE.update(state="running", log="Updating yt-dlp and gallery-dl…")
    out = subprocess.run([PY, "-m", "pip", "install", "-U", "--disable-pip-version-check", "yt-dlp[default]", "gallery-dl"],
                         capture_output=True, text=True, creationflags=NO_WINDOW)
    UPDATE.update(state="done" if out.returncode == 0 else "failed",
                  log=f"yt-dlp {tool_version('yt_dlp')}, gallery-dl {tool_version('gallery_dl')}"
                  if out.returncode == 0 else (out.stderr or out.stdout)[-500:])


# ---------- HTTP ----------
class H(BaseHTTPRequestHandler):
    server_version = "Grab"

    def log_message(self, *a):
        pass

    def allowed(self):
        origin = self.headers.get("Origin", "")
        if self.headers.get("Host", "") not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            return False  # blocks DNS-rebinding pages
        return (not origin or origin.startswith(("chrome-extension://", "moz-extension://"))
                or origin == f"http://127.0.0.1:{PORT}" or origin == f"http://localhost:{PORT}")

    def cors(self):
        o = self.headers.get("Origin", "")
        if o.startswith(("chrome-extension://", "moz-extension://")):
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Grab")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.cors()
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        if not self.allowed():
            return self.send(403, {"error": "forbidden"})
        self.send_response(204)
        self.cors()
        self.end_headers()

    def do_GET(self):
        p = urlparse(self.path).path
        if p != "/api/ping":
            LAST_SEEN[0] = time.time()
        if p in ("/", "/index.html"):
            return self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if not self.allowed() or (p.startswith("/api/") and self.headers.get("X-Grab") != "1"):
            return self.send(403, {"error": "forbidden"})
        if p == "/api/ping":
            return self.send(200, {"ok": True, "version": VERSION})
        if p == "/api/jobs":
            return self.send(200, {"jobs": [JOBS[i].public() for i in reversed(ORDER) if i in JOBS]})
        if p == "/api/settings":
            return self.send(200, SETTINGS | {"autostart": STARTUP.exists()})
        if p == "/api/history":
            rows = []
            if HISTORY_FILE.exists():
                rows = [json.loads(l) for l in HISTORY_FILE.read_text("utf-8").splitlines()[-300:] if l.strip()]
            return self.send(200, {"rows": rows[::-1]})
        if p == "/api/tools":
            return self.send(200, {"yt-dlp": tool_version("yt_dlp"), "gallery-dl": tool_version("gallery_dl"),
                                   "ffmpeg": bool(ffmpeg_dir()), "update": UPDATE})
        if p == "/api/update":
            return self.send(200, UPDATE)
        self.send(404, {"error": "not found"})

    def do_POST(self):
        global SETTINGS
        LAST_SEEN[0] = time.time()
        if not self.allowed() or self.headers.get("X-Grab") != "1":
            return self.send(403, {"error": "forbidden"})
        n = int(self.headers.get("Content-Length") or 0)
        try:
            b = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self.send(400, {"error": "bad json"})
        p = urlparse(self.path).path
        if p == "/api/add":
            urls = b.get("urls") or [b.get("url", "")]
            made = []
            for u in urls:
                u = (u or "").strip()
                if not re.match(r"https?://", u):
                    continue
                q = b.get("quality") or SETTINGS["quality"]
                made.append(add_job(url=u, quality=q, folder=folder_for(u, q, b.get("folder"), b.get("referer")),
                                    kind=b.get("kind", "auto"), cookies=b.get("cookies"),
                                    title=b.get("title") if len(urls) == 1 else None,
                                    alts=b.get("alts") if len(urls) == 1 else None,
                                    referer=b.get("referer"), item=b.get("item")).public())
            return self.send(200, {"jobs": made}) if made else self.send(400, {"error": "No valid link."})
        if p == "/api/clear-history":
            HISTORY_FILE.unlink(missing_ok=True)
            return self.send(200, {"ok": True})
        if p == "/api/quit":
            # Stop every download (they can be retried after the next start), then close.
            for j in list(JOBS.values()):
                stop_job(j)
            self.send(200, {"ok": True})
            threading.Thread(target=lambda: (time.sleep(0.5), quit_all()), daemon=True).start()
            return
        if p == "/api/folder-for":
            u, q = b.get("url", ""), b.get("quality") or SETTINGS["quality"]
            return self.send(200, {"folder": folder_for(u, q), "tool": pick_tool(u, "audio" if q == "audio" else "auto")})
        if p == "/api/job":
            j = JOBS.get(b.get("id", ""))
            if not j:
                return self.send(404, {"error": "no such job"})
            a = b.get("action")
            if a == "stop": stop_job(j)
            elif a == "pause": stop_job(j, "paused")
            elif a in ("retry", "resume"): requeue(j)
            elif a == "remove":
                stop_job(j)
                JOBS.pop(j.id, None)
                if j.id in ORDER: ORDER.remove(j.id)
            elif a == "open": open_path(j.files[-1] if j.files else j.folder, select=bool(j.files))
            elif a == "folder": open_path(j.folder)
            return self.send(200, {"ok": True})
        if p == "/api/clear":
            for jid in list(ORDER):
                if JOBS[jid].state in ("done", "failed", "stopped"):
                    JOBS.pop(jid); ORDER.remove(jid)
            return self.send(200, {"ok": True})
        if p == "/api/settings":
            if "autostart" in b:
                set_autostart(bool(b.pop("autostart")))
            with _lock:
                SETTINGS = save_settings(SETTINGS | b)
            with _cv:
                _cv.notify()
            return self.send(200, SETTINGS | {"autostart": STARTUP.exists()})
        if p == "/api/choose-folder":
            return self.send(200, {"folder": choose_folder(b.get("start", ""))})
        if p == "/api/open":
            open_path(b.get("path", ""))
            return self.send(200, {"ok": True})
        if p == "/api/update":
            if UPDATE["state"] != "running":
                threading.Thread(target=update_tools, daemon=True).start()
            return self.send(200, UPDATE)
        self.send(404, {"error": "not found"})


def trim_history(keep=2000):
    try:
        lines = HISTORY_FILE.read_text("utf-8").splitlines()
        if len(lines) > keep:
            HISTORY_FILE.write_text("\n".join(lines[-keep:]) + "\n", "utf-8")
    except OSError:
        pass

def main():
    RUNTIME.mkdir(exist_ok=True)
    trim_history()
    for f in TMP.glob("c-*.txt") if TMP.exists() else []:
        f.unlink(missing_ok=True)
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    except OSError:
        # Already running: just open the page.
        webbrowser.open(f"http://127.0.0.1:{PORT}/")
        return
    srv.daemon_threads = True
    threading.Thread(target=scheduler, daemon=True).start()
    threading.Thread(target=idle_watch, daemon=True).start()
    if SETTINGS["open_page_on_start"] and "--quiet" not in sys.argv:
        webbrowser.open(f"http://127.0.0.1:{PORT}/")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    run_tray()


TRAY = [None]

def quit_all():
    for j in list(JOBS.values()):
        stop_job(j)
    if TRAY[0]:
        try: TRAY[0].stop()   # removes the tray icon cleanly
        except Exception: pass
    os._exit(0)


def run_tray():
    """A tray icon while Grab runs: Open and Quit. Without the tray library, Grab just runs."""
    try:
        import pystray
        from PIL import Image
    except ImportError:
        threading.Event().wait()
        return
    def status(_item=None):
        n = sum(1 for j in JOBS.values() if j.state in ("running", "queued"))
        return f"Grab: {n} downloading" if n else "Grab: ready"
    def ask_quit(icon, _item):
        quit_all()
    icon = pystray.Icon("Grab", Image.open(ROOT / "extension" / "icons" / "icon48.png"), "Grab", menu=pystray.Menu(
        pystray.MenuItem(lambda _i: status(), None, enabled=False),
        pystray.MenuItem("Open Grab", lambda: webbrowser.open(f"http://127.0.0.1:{PORT}/"), default=True),
        pystray.MenuItem("Open downloads folder", lambda: open_path(SETTINGS["main_folder"])),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit Grab", ask_quit),
    ))
    def keep_title():
        while True:
            time.sleep(3)
            icon.title = status()
    threading.Thread(target=keep_title, daemon=True).start()
    TRAY[0] = icon
    icon.run()


if __name__ == "__main__":
    main()
