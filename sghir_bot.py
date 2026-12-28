#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SGHIR BOT — list every video on a page, then download the ones you pick.
Runs on your own PC. Free, no account.

Usage (Windows):  double-click SGHIR-BOT.bat
Usage (any OS):   python3 sghir_bot.py
Then open:        http://127.0.0.1:8080
"""

import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HOST = "127.0.0.1"
PORT = int(os.environ.get("SGHIR_PORT", "8080"))
DOWNLOAD_DIR = os.environ.get("SGHIR_DIR") or os.path.join(
    os.path.expanduser("~"), "Downloads", "SGHIR BOT"
)

JOBS = {}
JOBS_LOCK = threading.Lock()


# ---------------------------------------------------------------- yt-dlp glue
class BotError(Exception):
    """An error we can show to the user as-is."""


YTDLP_CMD = None
FFMPEG_OK = None


def _run_ok(cmd, timeout=25):
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return r.returncode == 0
    except Exception:
        return False


def install_ytdlp():
    """Try hard to get yt-dlp available for THIS python, without needing PATH."""
    tries = [
        [sys.executable, "-m", "ensurepip", "--upgrade"],
        [sys.executable, "-m", "pip", "install", "--upgrade", "--disable-pip-version-check", "yt-dlp"],
        [sys.executable, "-m", "pip", "install", "--upgrade", "--user", "--disable-pip-version-check", "yt-dlp"],
    ]
    for cmd in tries:
        print("  ... " + " ".join(cmd[-3:]))
        try:
            subprocess.run(cmd, timeout=600)
        except Exception as exc:
            print("      " + str(exc)[:120])
        if _run_ok([sys.executable, "-m", "yt_dlp", "--version"]):
            return True
    return False


def ytdlp_cmd():
    """Return the command that runs yt-dlp. Never returns a command that cannot run."""
    global YTDLP_CMD
    if YTDLP_CMD:
        return YTDLP_CMD
    if _run_ok([sys.executable, "-m", "yt_dlp", "--version"]):
        YTDLP_CMD = [sys.executable, "-m", "yt_dlp"]
        return YTDLP_CMD
    print("  yt-dlp is missing, installing it (one time, needs internet) ...")
    if install_ytdlp():
        YTDLP_CMD = [sys.executable, "-m", "yt_dlp"]
        return YTDLP_CMD
    for exe in ("yt-dlp", "yt-dlp.exe"):
        if _run_ok([exe, "--version"]):
            YTDLP_CMD = [exe]
            return YTDLP_CMD
    raise BotError(
        "yt-dlp ما تسطّبش. تحقق من الإنترنت و عاود حل البوت. "
        "إلا بقا نفس المشكل، سطّب Python من python.org و عيّر على Add python.exe to PATH."
    )


def has_ffmpeg():
    global FFMPEG_OK
    if FFMPEG_OK is None:
        FFMPEG_OK = _run_ok(["ffmpeg", "-version"], timeout=15)
        if not FFMPEG_OK:
            here = os.path.dirname(os.path.abspath(__file__))
            for name in ("ffmpeg.exe", "ffmpeg"):
                if os.path.exists(os.path.join(here, name)):
                    os.environ["PATH"] = here + os.pathsep + os.environ.get("PATH", "")
                    FFMPEG_OK = _run_ok(["ffmpeg", "-version"], timeout=15)
                    break
    return FFMPEG_OK


def format_args():
    """Use the best merged file when ffmpeg exists, else a single ready file."""
    if has_ffmpeg():
        return ["-f", "bv*+ba/b", "--merge-output-format", "mp4"]
    return ["-f", "b[ext=mp4]/b"]


def run_ytdlp(cmd, timeout):
    try:
        return subprocess.run(cmd, capture_output=True, timeout=timeout)
    except FileNotFoundError:
        raise BotError("ما لقيتش البرنامج اللي كيحمّل (yt-dlp). عاود حل البوت باش يتسطّب.")
    except subprocess.TimeoutExpired:
        raise BotError("الصفحة بطيئة بزاع، عاود جرّب.")


def base_args():
    return [
        "--no-warnings", "--no-color", "--ignore-config",
        "--yes-playlist",
        "--socket-timeout", "20", "--retries", "3",
        "--extractor-args", "youtube:player_client=default",
    ]


def list_page(url, limit, cookies=False):
    """Return a list of videos found on a page/profile/playlist."""
    cmd = ytdlp_cmd() + base_args() + cookie_args(cookies) + [
        "--flat-playlist", "--skip-download",
        "--playlist-end", str(limit),
        "-J", url,
    ]
    proc = run_ytdlp(cmd, 180)
    out = proc.stdout.decode("utf-8", "replace").strip()
    err = proc.stderr.decode("utf-8", "replace").strip()
    if not out:
        raise RuntimeError(clean_err(err) or "ما لقيتش شي فيديو فهاد الصفحة.")
    try:
        data = json.loads(out)
    except Exception:
        raise RuntimeError(clean_err(err) or "الصفحة ما عطاتش نتيجة مفهومة.")
    return normalize(data)


def normalize(data):
    items = []
    entries = data.get("entries") if isinstance(data, dict) else None
    if not entries:
        entries = [data]
    for e in entries:
        if not e:
            continue
        vid = e.get("id") or ""
        webpage = e.get("webpage_url") or e.get("url") or ""
        if not webpage and vid:
            webpage = vid
        thumbs = e.get("thumbnails") or []
        thumb = e.get("thumbnail") or (thumbs[-1].get("url") if thumbs else "")
        items.append({
            "id": vid,
            "title": (e.get("title") or e.get("description") or "بلا عنوان").strip()[:200],
            "duration": e.get("duration") or 0,
            "uploader": e.get("uploader") or e.get("channel") or e.get("creator") or "",
            "views": e.get("view_count") or 0,
            "thumb": thumb or "",
            "url": webpage,
        })
    return items


def clean_err(err):
    if not err:
        return ""
    lines = [l for l in err.splitlines() if l.strip()]
    keep = [l for l in lines if "ERROR" in l or "WARNING" in l]
    msg = (keep[-1] if keep else lines[-1])
    msg = re.sub(r"^ERROR:\s*", "", msg)
    msg = re.sub(r"^WARNING:\s*", "", msg)
    return msg[:300]


def cookie_args(cookies):
    """Optional: reuse the browser's logged-in session when a site demands it."""
    return ["--cookies-from-browser", "chrome"] if cookies else []


def download_job(job_id, items, cookies=False):
    job = JOBS[job_id]
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    for i, it in enumerate(items):
        job["index"] = i
        job["current"] = it.get("title", "")
        target = it.get("url") or it.get("id")
        cmd = (ytdlp_cmd() + base_args() + cookie_args(cookies) + format_args() + [
            "-o", os.path.join(DOWNLOAD_DIR, "%(title).120B [%(id)s].%(ext)s"),
            "--no-part", "--newline", "--no-progress",
            target,
        ])
        job["log"].append({"title": it.get("title", ""), "state": "running", "error": ""})
        try:
            proc = run_ytdlp(cmd, 3600)
            if proc.returncode == 0:
                job["log"][-1]["state"] = "done"
                job["ok"] += 1
            else:
                job["log"][-1]["state"] = "failed"
                job["log"][-1]["error"] = clean_err(proc.stderr.decode("utf-8", "replace"))[:200]
                job["failed"] += 1
        except Exception as exc:
            job["log"][-1]["state"] = "failed"
            job["log"][-1]["error"] = str(exc)[:200]
            job["failed"] += 1
    job["state"] = "done"
    job["finished"] = time.time()


# ---------------------------------------------------------------- HTTP server
class Handler(BaseHTTPRequestHandler):
    server_version = "SghirBot/1.0"

    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        raw = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path in ("/", "/index.html"):
            return self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        if path == "/api/health":
            info = {"ok": True, "dir": DOWNLOAD_DIR, "ffmpeg": has_ffmpeg(), "ready": True, "error": ""}
            try:
                info["ytdlp"] = ytdlp_cmd()
            except BotError as exc:
                info["ready"] = False
                info["error"] = str(exc)
            return self._json(info)
        if path.startswith("/api/job/"):
            jid = path.rsplit("/", 1)[-1]
            job = JOBS.get(jid)
            if not job:
                return self._json({"error": "ما كاينش هاد الخدمة."}, 404)
            return self._json(job)
        if path == "/api/open":
            try:
                if os.name == "nt":
                    os.startfile(DOWNLOAD_DIR)  # type: ignore[attr-defined]
                else:
                    subprocess.Popen(["xdg-open", DOWNLOAD_DIR])
                return self._json({"ok": True})
            except Exception as exc:
                return self._json({"error": str(exc)}, 500)
        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/list":
            body = self._body()
            url = (body.get("url") or "").strip()
            limit = int(body.get("limit") or 30)
            limit = max(1, min(limit, 200))
            if not re.match(r"^https?://", url):
                return self._json({"error": "حط لينك صحيح كيبدا بـ http."}, 400)
            try:
                items = list_page(url, limit, bool(body.get("cookies")))
                return self._json({"items": items, "count": len(items)})
            except BotError as exc:
                return self._json({"error": str(exc)}, 500)
            except subprocess.TimeoutExpired:
                return self._json({"error": "الصفحة بطيئة بزاف، عاود جرّب."}, 504)
            except Exception as exc:
                return self._json({"error": str(exc)[:300]}, 502)
        if parsed.path == "/api/download":
            body = self._body()
            items = body.get("items") or []
            if not items:
                return self._json({"error": "ما اخترتي حتى فيديو."}, 400)
            jid = uuid.uuid4().hex[:12]
            JOBS[jid] = {
                "id": jid, "state": "running", "total": len(items), "index": 0,
                "current": "", "ok": 0, "failed": 0, "log": [],
                "dir": DOWNLOAD_DIR, "started": time.time(), "finished": 0,
            }
            threading.Thread(target=download_job, args=(jid, items, bool(body.get("cookies"))), daemon=True).start()
            return self._json({"job": jid})
        return self._json({"error": "not found"}, 404)


PAGE = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SGHIR BOT</title>
<style>
 :root{--bg:#0a0d12;--card:#121722;--card2:#171d2a;--line:#222b3a;--txt:#eef2f8;--dim:#93a1b8;--acc:#22d3a6;--acc2:#0ea5e9}
 *{box-sizing:border-box}
 body{margin:0;padding:16px;background:radial-gradient(120% 60% at 50% 0%,#14202e 0%,var(--bg) 55%) no-repeat,var(--bg);color:var(--txt);
  font-family:-apple-system,"Segoe UI",Roboto,"SF Arabic",Arial,sans-serif;min-height:100vh}
 .wrap{max-width:820px;margin:0 auto}
 header{display:flex;align-items:center;gap:10px;margin:6px 0 16px}
 .logo{width:40px;height:40px;border-radius:12px;background:linear-gradient(135deg,var(--acc),var(--acc2));display:grid;place-items:center;color:#04140f;font-weight:900}
 h1{font-size:17px;margin:0}
 header p{font-size:12px;color:var(--dim);margin:2px 0 0}
 .card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:14px;margin-bottom:12px}
 label{display:block;font-size:12.5px;color:var(--dim);margin-bottom:8px;font-weight:600}
 .row{display:flex;gap:8px}
 input[type=text],input[type=url]{flex:1;min-width:0;background:var(--card2);border:1px solid var(--line);color:var(--txt);border-radius:12px;padding:13px 12px;font-size:15px;font-family:inherit}
 input:focus{outline:none;border-color:var(--acc)}
 button{border:0;border-radius:12px;padding:13px 16px;font-size:14px;font-weight:800;font-family:inherit;cursor:pointer}
 button.p{background:linear-gradient(135deg,var(--acc),var(--acc2));color:#04140f}
 button.g{background:var(--card2);border:1px solid var(--line);color:var(--txt);font-weight:700}
 button:disabled{opacity:.5}
 .hint{font-size:11.5px;color:var(--dim);margin-top:10px;line-height:1.7}
 .list{margin-top:4px}
 .item{display:flex;gap:10px;align-items:center;background:var(--card2);border:1px solid var(--line);border-radius:12px;padding:10px;margin-bottom:8px}
 .item img{width:64px;height:44px;object-fit:cover;border-radius:8px;background:#000;flex:0 0 auto}
 .item .meta{flex:1;min-width:0}
 .item .t{font-size:13px;font-weight:700;line-height:1.4;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
 .item .s{font-size:11px;color:var(--dim);margin-top:3px}
 .item input[type=checkbox]{width:20px;height:20px;accent-color:#22d3a6;flex:0 0 auto}
 .bar{height:8px;background:var(--card2);border-radius:6px;overflow:hidden;border:1px solid var(--line);margin-top:10px}
 .bar > div{height:100%;width:0;background:linear-gradient(90deg,var(--acc),var(--acc2));transition:width .3s}
 .status{font-size:12.5px;margin-top:10px;color:var(--dim);white-space:pre-wrap}
 .status.err{color:#ffb4b4}
 .status.ok{color:#b8ffe4}
 .top{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="logo">▶</div>
    <div>
      <h1>SGHIR BOT</h1>
      <p>حط لينك صفحة، شوف الفيديوهات، حمّل اللي بغيت</p>
    </div>
  </header>

  <section class="card">
    <label for="url">لينك الصفحة ولا البروفايل ولا البلايليست</label>
    <div class="row">
      <input id="url" type="text" placeholder="https://www.tiktok.com/@..." spellcheck="false" autocomplete="off">
      <button class="p" id="go">جيب الليستة</button>
    </div>
    <div class="row" style="margin-top:8px">
      <button class="g" id="paste" type="button">📋 لصق</button>
      <button class="g" id="open" type="button">📂 فتح مجلد التحميل</button>
    </div>
    <label style="margin-top:12px;display:flex;align-items:center;gap:8px;cursor:pointer">
      <input type="checkbox" id="ck" style="width:18px;height:18px;accent-color:#22d3a6">
      <span style="font-size:12.5px;color:var(--dim)">إلى قال ليك الموقع «سجّل الدخول»: استعمل الكوكيز ديال Chrome</span>
    </label>
    <div class="hint">كيخدم مع تيك توك، إنستغرام، فيسبوك، يوتيوب، و بزاف ديال المواقع. غير المحتوى العمومي.</div>
  </section>

  <div id="status" class="status"></div>

  <section class="card" id="listCard" style="display:none">
    <div class="top">
      <div><strong id="count"></strong></div>
      <div class="row" style="gap:6px">
        <button class="g" id="all" type="button">ختار الكل</button>
        <button class="p" id="dl" type="button">حمّل المختار</button>
      </div>
    </div>
    <div class="bar" id="barWrap" style="display:none"><div id="bar"></div></div>
    <div class="list" id="list"></div>
  </section>
</div>

<script>
const $ = (id) => document.getElementById(id);
let items = [];

function fmtDur(s){ if(!s) return ""; s=Math.round(s); const m=Math.floor(s/60), r=s%60; return m+":"+(r<10?"0":"")+r; }
function fmtViews(n){ if(!n) return ""; if(n>=1e6) return (n/1e6).toFixed(1)+"M"; if(n>=1e3) return (n/1e3).toFixed(0)+"K"; return String(n); }
function say(text, cls){ $("status").className = "status " + (cls||""); $("status").textContent = text; }

async function list(){
  const url = $("url").value.trim();
  if(!url){ say("حط لينك الأول.", "err"); return; }
  $("go").disabled = true;
  $("listCard").style.display = "none";
  say("كنقلب على الفيديوهات... هادشي يقدر ياخد شي 20 ثانية.");
  try{
    const r = await fetch("/api/list", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({url, limit:40, cookies: $("ck").checked})});
    const j = await r.json();
    if(j.error){ say(j.error, "err"); return; }
    items = j.items || [];
    if(!items.length){ say("ما لقيتش حتى فيديو فهاد الصفحة.", "err"); return; }
    render();
    say("لقيت " + items.length + " فيديو. ختار اللي بغيت و اضغط تحميل.", "ok");
  }catch(e){ say("مشكل فالاتصال بالبوت: " + e.message, "err"); }
  finally{ $("go").disabled = false; }
}

function render(){
  $("listCard").style.display = "block";
  $("count").textContent = items.length + " فيديو";
  const box = $("list"); box.innerHTML = "";
  items.forEach((it, i) => {
    const d = document.createElement("div"); d.className = "item";
    const cb = document.createElement("input"); cb.type = "checkbox"; cb.dataset.i = i;
    const img = document.createElement("img"); img.src = it.thumb || ""; img.alt = ""; img.loading = "lazy";
    img.onerror = () => { img.style.visibility = "hidden"; };
    const meta = document.createElement("div"); meta.className = "meta";
    const t = document.createElement("div"); t.className = "t"; t.textContent = it.title || "(بلا عنوان)";
    const s = document.createElement("div"); s.className = "s";
    s.textContent = [it.uploader, fmtDur(it.duration), it.views ? fmtViews(it.views) + " مشاهدة" : ""].filter(Boolean).join(" · ");
    meta.appendChild(t); meta.appendChild(s);
    d.appendChild(cb); d.appendChild(img); d.appendChild(meta);
    box.appendChild(d);
  });
}

async function download(){
  const chosen = Array.from(document.querySelectorAll("#list input[type=checkbox]:checked")).map(cb => items[+cb.dataset.i]);
  if(!chosen.length){ say("ما ختاريتي حتى فيديو.", "err"); return; }
  $("dl").disabled = true;
  const r = await fetch("/api/download", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({items: chosen, cookies: $("ck").checked})});
  const j = await r.json();
  if(j.error){ say(j.error, "err"); $("dl").disabled = false; return; }
  $("barWrap").style.display = "block";
  poll(j.job);
}

async function poll(id){
  const r = await fetch("/api/job/" + id);
  const j = await r.json();
  const done = (j.log || []).filter(x => x.state !== "running").length;
  $("bar").style.width = Math.round((done / Math.max(1, j.total)) * 100) + "%";
  say("كنحمّل: " + (j.index + 1) + "/" + j.total + "\n" + (j.current || ""), "");
  if(j.state === "done"){
    const bad = (j.log || []).filter(x => x.state === "failed");
    let msg = "سالا. تحمّل " + j.ok + " من " + j.total + ".";
    if(bad.length) msg += "\nما تحمّلش: " + bad.map(b => b.title + " (" + b.error + ")").join(" | ");
    msg += "\nالمجلد: " + j.dir;
    say(msg, bad.length ? "err" : "ok");
    $("dl").disabled = false;
    return;
  }
  setTimeout(() => poll(id), 1500);
}

$("go").onclick = list;
$("url").addEventListener("keydown", e => { if(e.key === "Enter") list(); });
$("dl").onclick = download;
$("all").onclick = () => {
  const boxes = document.querySelectorAll("#list input[type=checkbox]");
  const anyOff = Array.from(boxes).some(b => !b.checked);
  boxes.forEach(b => b.checked = anyOff);
};
$("paste").onclick = async () => {
  try{ const t = await navigator.clipboard.readText(); if(t){ $("url").value = t.trim(); list(); } }
  catch(e){ $("url").focus(); }
};
$("open").onclick = () => fetch("/api/open");
fetch("/api/health").then(r => r.json()).then(j => {
  if(!j.ready){ say(j.error || "yt-dlp ما تسطّبش.", "err"); }
});
</script>
</body>
</html>
"""


def main():
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    print("")
    print("  SGHIR BOT - checking what is installed ...")
    try:
        ytdlp_cmd()
        print("  yt-dlp    : OK")
    except BotError as exc:
        print("  yt-dlp    : PROBLEM")
        print("  " + str(exc))
    print("  ffmpeg    : " + ("OK" if has_ffmpeg() else "not found (fine, downloads still work)"))
    print("")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    url = "http://%s:%d" % (HOST, PORT)
    print("SGHIR BOT  ->  %s" % url)
    print("Downloads ->  %s" % DOWNLOAD_DIR)
    print("Press Ctrl+C to stop.")
    try:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    except Exception:
        pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBye.")


if __name__ == "__main__":
    main()
