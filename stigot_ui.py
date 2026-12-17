#!/usr/bin/env python3
"""Stigot control panel: a local web UI that opens in your browser.

  python3 stigot_ui.py            start (or reopen) the UI
  python3 stigot_ui.py --no-browser

Security: listens on 127.0.0.1 only, checks the Host header (blocks DNS rebinding) and
requires a random per-run token on every API call (blocks other websites from using it).
"""
import json, os, re, secrets, shutil, subprocess, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stigot as core  # noqa: E402
import stigot_themes as themes  # noqa: E402
import stigot_games as games  # noqa: E402
import stigot_deck as deck  # noqa: E402
import stigot_setup as setup  # noqa: E402

WEB = os.path.join(HERE, "web")
PORT = 27420
TOKEN = secrets.token_urlsafe(24)
IDLE_EXIT = 600            # seconds without any request (the open page polls every 30 s)
LAST_SEEN = [time.time()]
# fixed types: on Windows, Python reads file types from the registry, where .js is often
# "text/plain", which the browser then refuses to run (we send X-Content-Type-Options: nosniff)
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
        ".jpg": "image/jpeg", ".webp": "image/webp", ".ico": "image/x-icon"}
mime = lambda p: MIME.get(os.path.splitext(p)[1].lower(), "application/octet-stream")
ART_NAME = re.compile(r"^\d+(p|_hero|_logo|_icon)?\.(jpg|png|webp|ico)$")
STARTUP_LNK = "Stigot.lnk"


# ---------------------------------------------------------------- automation (watcher) control

def _startup_dir():
    return os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")


def watcher_status():
    if core.WINDOWS:
        enabled = os.path.exists(os.path.join(_startup_dir(), STARTUP_LNK))
        ps = ("Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
              "Where-Object { $_.CommandLine -like '*stigot.py*--watch*' } | Measure-Object | "
              "Select-Object -ExpandProperty Count")
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                             creationflags=0x08000000).stdout.strip()
        return {"mode": "background process at login", "enabled": enabled, "active": out not in ("", "0")}
    if not shutil.which("systemctl"):
        return {"mode": "unavailable (no systemd)", "enabled": False, "active": False}
    def q(cmd):
        return subprocess.run(["systemctl", "--user", cmd, "stigot.path"],
                              capture_output=True, text=True).stdout.strip()
    return {"mode": "systemd path trigger", "enabled": q("is-enabled") == "enabled", "active": q("is-active") == "active"}


def set_watcher(enabled):
    if core.WINDOWS:
        script = os.path.join(HERE, "stigot.py")
        pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        if not os.path.exists(pythonw):
            pythonw = sys.executable
        lnk = os.path.join(_startup_dir(), STARTUP_LNK)
        if enabled:
            ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:STIGOT_LNK);"
                  "$s.TargetPath=$env:STIGOT_PY;$s.Arguments='-I \"'+$env:STIGOT_SCRIPT+'\" --watch';"
                  "$s.WindowStyle=7;$s.Save()")
            env = dict(os.environ, STIGOT_LNK=lnk, STIGOT_PY=pythonw, STIGOT_SCRIPT=script)
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env, creationflags=0x08000000)
            subprocess.Popen([pythonw, "-I", script, "--watch"], creationflags=0x00000008 | 0x00000200)
        else:
            if os.path.exists(lnk):
                os.remove(lnk)
            ps = ("Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
                  "Where-Object { $_.CommandLine -like '*stigot.py*--watch*' } | "
                  "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=0x08000000)
        return watcher_status()
    if enabled:
        core.sync_units()   # writes the units if they are missing (AUR package, or removed by hand)
    subprocess.run(["systemctl", "--user", "enable" if enabled else "disable", "--now", "stigot.path"],
                   capture_output=True)
    return watcher_status()


def first_run_setup():
    """A system package (AUR) cannot set up a user's systemd units, so the panel does it the first
    time it runs, as linux/install.sh does. Turning it off later in Settings keeps it off."""
    if core.WINDOWS or install_kind() != "aur" or not shutil.which("systemctl"):
        return
    if os.path.exists(os.path.join(core.UNIT_DIR, "stigot.path")):
        return
    try:
        set_watcher(True)
        core.log("automatic artwork set up for this user")
    except Exception as e:
        core.log(f"could not set up automatic artwork: {e!r}")


# ---------------------------------------------------------------- API

def api_status():
    m = themes.millennium()
    return {
        "platform": "windows" if core.WINDOWS else "linux",
        "steam_root": core.steam_root(),
        "accounts": [os.path.basename(os.path.dirname(c)) for c in core.user_configs()],
        "steam_running": themes.steam_running(),
        "millennium": m,
        "deck": deck.info(),
        "steam_language": games.steam_language()["language"],
        "watcher": watcher_status(),
        "data_dir": core.DATA_DIR,
    }


def api_fetch(body):
    grid = core.grid_dir(body.get("account"))
    sid = int(body.get("sid"))
    if not grid:
        raise ValueError("unknown account")
    if body.get("appid"):
        appid, name = int(body["appid"]), body.get("name", "")
    else:
        sc = next((s for s in core.all_shortcuts() if s["sid"] == sid and s["account"] == body["account"]), None)
        if not sc:
            raise ValueError("unknown shortcut")
        score, appid, name = core.lookup(core.candidates({"appname": sc["name"], "exe": sc["exe"]}))
        if not appid:
            return {"ok": False, "message": "No confident match found. Use 'Pick a different game'."}
    core.remove_art(grid, sid)
    got = core.fetch(grid, sid, appid)
    skipped = core.load_skipped()
    if skipped.pop(str(sid), None) is not None:
        core.save_skipped(skipped)
    core.log(f"[ui] shortcut {sid} -> {name} ({appid}): {', '.join(got) or 'nothing downloaded'}")
    return {"ok": bool(got), "matched": name, "appid": appid, "downloaded": got}


def api_remove_art(body):
    grid = core.grid_dir(body.get("account"))
    if not grid:
        raise ValueError("unknown account")
    core.remove_art(grid, int(body["sid"]))
    return {"ok": True}


def api_log():
    try:
        with open(core.LOG, encoding="utf-8", errors="replace") as f:
            return {"lines": f.readlines()[-300:]}
    except OSError:
        return {"lines": []}


def api_settings_save(body):
    s = core.load_settings()
    art = body.get("art") or {}
    for k in s["art"]:
        if k in art:
            s["art"][k] = bool(art[k])
    for k in ("notifications", "skip_installers", "check_updates"):
        if k in body:
            s[k] = bool(body[k])
    if "match_threshold" in body:
        s["match_threshold"] = min(0.95, max(0.3, float(body["match_threshold"])))
    if "ignore_folders" in body:
        s["ignore_folders"] = [str(x).strip() for x in body["ignore_folders"] if str(x).strip()][:200]
    if "game_folders" in body:
        folders = [os.path.abspath(os.path.expanduser(str(x).strip())) for x in body["game_folders"] if str(x).strip()]
        missing = [f for f in folders if not os.path.isdir(f)]
        if missing:
            raise ValueError("Folder not found: " + missing[0])
        s["game_folders"] = folders[:50]
    if "ui_language" in body:
        lang = str(body["ui_language"] or "")
        if lang not in ("", "en", "fr", "ar", "es", "de"):
            raise ValueError("unknown language: " + lang)
        s["ui_language"] = lang
    if "default_proton" in body:
        tool = str(body["default_proton"] or "")
        if tool and tool != s.get("default_proton") and tool not in {t["id"] for t in games.compat_tools()[0]}:
            raise ValueError("unknown Proton version: " + tool)
        s["default_proton"] = tool
    core.save_settings(s)
    return s


def install_kind():
    """How this copy was installed: "aur" (pacman package), "setup" (Windows Stigot-Setup.exe) or
    "zip" (the installer scripts). Packages write install-kind.txt next to the scripts."""
    try:
        kind = open(os.path.join(HERE, "install-kind.txt"), encoding="utf-8").read().strip()
    except OSError:
        kind = ""
    return kind if kind in ("aur", "setup") else "zip"


def _version(s):
    return tuple(int(x) for x in re.findall(r"\d+", str(s or ""))[:3])


UPDATE_CACHE = os.path.join(core.DATA_DIR, "update.json")
_UPDATE_FAILED = [0.0]


def api_update(refresh=False):
    """The latest release on GitHub, asked at most once a day (the answer is cached)."""
    out = {"current": core.VERSION, "latest": None, "newer": False, "install": install_kind(),
           "url": f"https://github.com/{core.REPO}/releases/latest",
           "enabled": bool(core.load_settings().get("check_updates", True))}
    if not out["enabled"]:
        return out
    try:
        cache = json.load(open(UPDATE_CACHE, encoding="utf-8"))
        if refresh or time.time() - cache.get("checked", 0) > 86400:
            cache = None
    except Exception:
        cache = None
    if cache is None and not refresh and time.time() - _UPDATE_FAILED[0] < 3600:
        return out   # GitHub did not answer a moment ago; do not ask on every page load
    if cache is None:
        try:
            rel = json.loads(core.get(f"https://api.github.com/repos/{core.REPO}/releases/latest", 1) or b"{}")
        except ValueError:
            rel = {}
        cache = {"checked": time.time(), "tag": rel.get("tag_name"), "url": rel.get("html_url")}
        if cache["tag"]:
            os.makedirs(core.DATA_DIR, exist_ok=True)
            json.dump(cache, open(UPDATE_CACHE, "w", encoding="utf-8"))
        else:
            _UPDATE_FAILED[0] = time.time()
    if cache.get("tag"):
        out["latest"] = cache["tag"].lstrip("v")
        out["newer"] = _version(cache["tag"]) > _version(core.VERSION)
        if str(cache.get("url") or "").startswith("https://github.com/"):
            out["url"] = cache["url"]
    return out


def api_run_now():
    done = core.process_all()
    return {"added": done}


ROUTES_GET = {
    "/api/status": lambda q: api_status(),
    "/api/update": lambda q: api_update(q.get("refresh", ["0"])[0] == "1"),
    "/api/shortcuts": lambda q: core.all_shortcuts(),
    "/api/search": lambda q: core.store_search(q.get("q", [""])[0])[:10],
    "/api/settings": lambda q: core.load_settings(),
    "/api/log": lambda q: api_log(),
    "/api/themes/installed": lambda q: themes.installed_themes(),
    "/api/themes/gallery": lambda q: themes.gallery(refresh=q.get("refresh", ["0"])[0] == "1"),
    "/api/themes/community": lambda q: themes.community(refresh=q.get("refresh", ["0"])[0] == "1"),
    "/api/themes/inspect": lambda q: themes.inspect(q.get("repo", [""])[0]),
    "/api/themes/details": lambda q: themes.details(q.get("owner", [""])[0], q.get("repo", [""])[0]),
    "/api/theme-colors": lambda q: themes.theme_colors(),
    "/api/games/scan": lambda q: games.scan(),
    "/api/proton": lambda q: games.proton_info(),
    "/api/steam/start-page": lambda q: games.start_page(),
    "/api/steam/language": lambda q: games.steam_language(),
    "/api/deck/themes": lambda q: deck.gallery(refresh=q.get("refresh", ["0"])[0] == "1"),
    "/api/deck/installed": lambda q: deck.installed(),
    "/api/setup": lambda q: setup.status(),
    "/api/deck/details": lambda q: deck.details(q.get("id", [""])[0] or None, q.get("folder", [""])[0] or None),
}
ROUTES_POST = {
    "/api/shortcuts/fetch": api_fetch,
    "/api/shortcuts/remove-art": api_remove_art,
    "/api/run-now": lambda b: api_run_now(),
    "/api/settings": api_settings_save,
    "/api/watcher": lambda b: set_watcher(bool(b.get("enabled"))),
    "/api/themes/install": lambda b: {"folder": themes.install(b.get("owner"), b.get("repo"))},
    "/api/themes/uninstall": lambda b: themes.uninstall(b.get("folder")) or {"ok": True},
    "/api/themes/apply": lambda b: themes.apply_theme(b.get("folder") or "default"),
    "/api/steam/restart": lambda b: {"started": themes.restart_steam()},
    "/api/games/add": lambda b: games.add_games(list(b.get("games") or [])[:200]),
    "/api/games/remove": lambda b: games.remove_games(list(b.get("games") or [])[:500]),
    "/api/games/proton": lambda b: games.set_proton(list(b.get("games") or [])[:500]),
    "/api/games/rename": lambda b: games.rename_games(list(b.get("games") or [])[:500]),
    "/api/games/suggest-names": lambda b: games.suggest_names(list(b.get("games") or [])[:500]),
    "/api/steam/start-page": lambda b: games.set_start_page(b.get("page")),
    "/api/steam/language": lambda b: games.set_steam_language(b.get("language")),
    "/api/deck/install": lambda b: {"installed": deck.install(b.get("id"))},
    "/api/deck/uninstall": lambda b: deck.uninstall(b.get("folder")) or {"ok": True},
    "/api/setup/millennium": lambda b: setup.install_millennium(),
    "/api/setup/decky": lambda b: setup.install_decky(),
}


class Handler(BaseHTTPRequestHandler):
    server_version = "Stigot"

    def log_message(self, *a):
        pass

    def _host_ok(self):
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

    def _send(self, code, body, ctype="application/json", extra=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _authed(self, q):
        return secrets.compare_digest(self.headers.get("X-Token") or q.get("t", [""])[0], TOKEN)

    def do_GET(self):
        LAST_SEEN[0] = time.time()
        if not self._host_ok():
            return self._send(403, {"error": "forbidden"})
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/ping":
            return self._send(200, b"stigot", "text/plain")
        if u.path.startswith("/api/"):
            if not self._authed(q):
                return self._send(401, {"error": "bad token"})
            m = re.fullmatch(r"/api/art/(\d+)/([^/]+)", u.path)
            if m:
                grid = core.grid_dir(m.group(1))
                if not grid or not ART_NAME.match(m.group(2)):
                    return self._send(404, {"error": "not found"})
                p = os.path.join(grid, m.group(2))
                if not os.path.isfile(p):
                    return self._send(404, {"error": "not found"})
                return self._send(200, open(p, "rb").read(), mime(p),
                                  {"Cache-Control": "no-cache"})
            fn = ROUTES_GET.get(u.path)
            if not fn:
                return self._send(404, {"error": "not found"})
            try:
                return self._send(200, fn(q))
            except Exception as e:
                return self._send(500, {"error": str(e)})
        # static files
        name = "index.html" if u.path in ("/", "") else u.path.lstrip("/")
        if not re.fullmatch(r"[\w.\-]+", name):
            return self._send(404, b"not found", "text/plain")
        p = os.path.join(WEB, name)
        if not os.path.isfile(p):
            return self._send(404, b"not found", "text/plain")
        data = open(p, "rb").read()
        if name == "index.html":
            data = data.replace(b"__TOKEN__", TOKEN.encode())
        csp = ("default-src 'self'; img-src 'self' https: data:; style-src 'self'; script-src 'self'; "
               "connect-src 'self'; frame-ancestors 'none'")
        self._send(200, data, mime(p),
                   {"Content-Security-Policy": csp, "Cache-Control": "no-cache"})

    def do_POST(self):
        LAST_SEEN[0] = time.time()
        if not self._host_ok():
            return self._send(403, {"error": "forbidden"})
        u = urlparse(self.path)
        if not self._authed({}) or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self._send(401, {"error": "bad token"})
        fn = ROUTES_POST.get(u.path)
        if not fn:
            return self._send(404, {"error": "not found"})
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 1_000_000)
            body = json.loads(self.rfile.read(n) or b"{}")
            return self._send(200, fn(body) or {"ok": True})
        except Exception as e:
            return self._send(400, {"error": str(e)})


def already_running(port):
    try:
        return urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=2).read() == b"stigot"
    except Exception:
        return False


def main():
    open_browser = "--no-browser" not in sys.argv
    first_run_setup()
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        if already_running(PORT):
            if open_browser:
                webbrowser.open(f"http://127.0.0.1:{PORT}/")
            return
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    url = f"http://127.0.0.1:{srv.server_port}/"
    print(f"Stigot is running at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()

    def idle_watch():
        while True:
            time.sleep(30)
            if time.time() - LAST_SEEN[0] > IDLE_EXIT:
                srv.shutdown()
                return
    threading.Thread(target=idle_watch, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
