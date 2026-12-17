#!/usr/bin/env python3
"""Stigot: download library artwork for non-Steam games automatically.

When you add a non-Steam game in Steam, this fetches its cover, wide banner,
hero, logo and icon from the official Steam store images. No account or API key.

Usage:
  stigot.py            check once, fetch art for shortcuts that have none
  stigot.py --watch    keep running and check whenever Steam saves its list
  stigot.py --dry-run --all   show what each shortcut would match, change nothing
  stigot.py --list-files      print what the Linux path unit watches
  stigot.py --sync-units      Linux: write the systemd units for the current Steam accounts
                              (run by linux/install.sh, and again whenever they change)

Settings live in settings.json next to the log (see DEFAULT_SETTINGS); the web UI edits them.
"""
import difflib, json, os, re, struct, subprocess, sys, time
import urllib.error, urllib.parse, urllib.request

VERSION = "1.1.0"          # must match the release tag (v1.1.0); the release workflow checks
REPO = "Si7li/stigot"      # GitHub repository, for the update notice

WINDOWS = os.name == "nt"
DRY = "--dry-run" in sys.argv
ALL = "--all" in sys.argv
WATCH = "--watch" in sys.argv

if WINDOWS:
    DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "stigot")
else:
    DATA_DIR = os.path.expanduser("~/.cache/stigot")
LOG = os.path.join(DATA_DIR, "log.txt")
STATE = os.path.join(DATA_DIR, "skipped.json")
SETTINGS = os.path.join(DATA_DIR, "settings.json")

DEFAULT_SETTINGS = {
    "art": {"cover": True, "wide": True, "hero": True, "logo": True, "icon": True},
    "notifications": True,
    "skip_installers": True,
    "match_threshold": 0.6,       # 0..1, how close a store name must be to accept it
    "ignore_folders": [],         # extra folder names never used as a game name
    "game_folders": [],           # where "Add games" looks (empty: ~/Games, or C:\\Games and D:\\Games)
    "default_proton": "",         # Proton for new games (empty: the one most of your games use)
    "ui_language": "",            # control panel language: en, fr, ar, es, de (empty: same as Steam)
    "check_updates": True,        # once a day, ask GitHub for the latest release
}

UA = {"User-Agent": "Mozilla/5.0"}
CDN = ["https://shared.steamstatic.com/store_item_assets/steam/apps/{a}/{f}",
       "https://cdn.cloudflare.steamstatic.com/steam/apps/{a}/{f}"]
GENERIC_DIRS = {"bin", "bin64", "binaries", "win64", "win32", "x64", "x86", "game", "games",
                "retail", "shipping", "release", "build", "common", "downloads", "documents",
                "desktop", "users", "home", "program files", "program files x86", "programdata",
                "steamlibrary", "steamapps", "appdata", "local", "roaming"}
INSTALLER = re.compile(r"^(setup|install|installer|unins\d*|uninstall|vc_?redist.*|dxsetup)\.exe$", re.I)
TAGS = re.compile(r"(-?steamrip(\.com)?|\[.*?\]|\(.*?\)|\b(fitgirl|dodi|elamigos|gog|repack|"
                  r"goldberg|portable|v\d[\d.]*|build \d+)\b)", re.I)
# grid file name pattern per art kind ({sid} = shortcut id)
ART_FILES = {"cover": "{sid}p", "wide": "{sid}", "hero": "{sid}_hero", "logo": "{sid}_logo", "icon": "{sid}_icon"}


# ---------------------------------------------------------------- utilities

def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    try:
        print(line)
    except Exception:
        pass  # no console under pythonw
    if not DRY:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def load_settings():
    s = json.loads(json.dumps(DEFAULT_SETTINGS))
    try:
        user = json.load(open(SETTINGS, encoding="utf-8"))
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(s.get(k), dict):
                s[k].update(v)
            elif k in s:
                s[k] = v
    except Exception:
        pass
    return s


def save_settings(s):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = SETTINGS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=2)
    os.replace(tmp, SETTINGS)


def load_skipped():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {}


def save_skipped(d):
    os.makedirs(DATA_DIR, exist_ok=True)
    json.dump(d, open(STATE, "w", encoding="utf-8"))


def steam_root():
    if WINDOWS:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                p = winreg.QueryValueEx(k, "SteamPath")[0]
                if os.path.isdir(p):
                    return os.path.normpath(p)
        except OSError:
            pass
        for p in (r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"):
            if os.path.isdir(p):
                return p
        return None
    for p in ("~/.local/share/Steam", "~/.steam/steam",
              "~/.var/app/com.valvesoftware.Steam/.local/share/Steam"):
        p = os.path.expanduser(p)
        if os.path.isdir(os.path.join(p, "userdata")):
            return os.path.realpath(p)
    return None


def user_configs():
    """Config folders of every Steam account on this PC that has non-Steam games."""
    root = steam_root()
    if not root:
        return []
    ud = os.path.join(root, "userdata")
    out = []
    for uid in sorted(os.listdir(ud)) if os.path.isdir(ud) else []:
        cfg = os.path.join(ud, uid, "config")
        if uid != "0" and os.path.isfile(os.path.join(cfg, "shortcuts.vdf")):
            out.append(cfg)
    return out


def read_shortcuts(vdf):
    d = open(vdf, "rb").read()
    pos = 0
    def rs():
        nonlocal pos
        j = d.index(b"\0", pos); s = d[pos:j].decode("utf8", "replace"); pos = j + 1; return s
    def rm():
        nonlocal pos
        o = {}
        while True:
            t = d[pos]; pos += 1
            if t == 8: return o
            k = rs().lower()
            if t == 0: o[k] = rm()
            elif t == 1: o[k] = rs()
            elif t == 2: o[k] = struct.unpack("<I", d[pos:pos + 4])[0]; pos += 4
    pos = 1; rs()
    return list(rm().values())


def get(url, min_size=500):
    for attempt in range(3):
        try:
            b = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20).read()
            return b if len(b) >= min_size else None
        except urllib.error.HTTPError as e:
            if e.code != 429:
                return None
            time.sleep(5 * (attempt + 1))  # rate limited, back off
        except Exception:
            return None
    return None


def notify(title, body):
    if DRY or not load_settings()["notifications"]:
        return
    if WINDOWS:
        ps = (
            "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
            "$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
            "$x = $t.GetElementsByTagName('text');"
            "$x.Item(0).AppendChild($t.CreateTextNode($env:STIGOT_TITLE)) > $null;"
            "$x.Item(1).AppendChild($t.CreateTextNode($env:STIGOT_BODY)) > $null;"
            "$id = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
            "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show("
            "[Windows.UI.Notifications.ToastNotification]::new($t))"
        )
        env = dict(os.environ, STIGOT_TITLE=title, STIGOT_BODY=body)  # text passed via env, never spliced into code
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                       env=env, check=False, creationflags=0x08000000)  # CREATE_NO_WINDOW
    else:
        subprocess.run(["notify-send", "-a", "Steam", title, body], check=False)


# ---------------------------------------------------------------- matching

def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def candidates(sc, settings=None):
    settings = settings or load_settings()
    ignore = GENERIC_DIRS | {norm(x) for x in settings.get("ignore_folders", [])}
    name = sc.get("appname", "")
    out = []
    if name and not name.lower().endswith(".exe"):
        out.append(name)
    exe = sc.get("exe", "").strip('"')
    user = norm(os.path.basename(os.path.expanduser("~")))
    parts = re.split(r"[\\/]+", exe)[:-1]
    # drop drive letters and the account folder right after Users/ or home/
    parts = [p for i, p in enumerate(parts)
             if not re.fullmatch(r"[A-Za-z]:", p) and norm(p) != user
             and not (i > 0 and norm(parts[i - 1]) in ("users", "home"))]
    for p in reversed(parts):
        clean = TAGS.sub(" ", p).replace("-", " ").replace("_", " ").replace(".", " ")
        clean = re.sub(r"\s+", " ", clean).strip()
        if clean and norm(clean) not in ignore and clean not in out:
            out.append(clean)
        if len(out) >= 3:
            break
    stem = os.path.splitext(re.split(r"[\\/]+", exe)[-1])[0]
    if stem and norm(stem) not in ignore:
        out.append(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", stem))
    return out


def store_search(term):
    """Steam store search: list of {id, name, tiny_image}."""
    u = "https://store.steampowered.com/api/storesearch/?cc=us&l=en&term=" + urllib.parse.quote(term)
    try:
        return json.loads(get(u, 1) or b"{}").get("items", [])
    except Exception:
        return []


def lookup(cands, threshold=None):
    if threshold is None:
        threshold = load_settings()["match_threshold"]
    best = (0.0, None, None)
    for c in cands:
        for it in store_search(c)[:5]:
            a, b = norm(c), norm(it["name"])
            score = difflib.SequenceMatcher(None, a, b).ratio()
            if a and (a in b or b in a):
                score = max(score, 0.85)
            if score > best[0]:
                best = (score, it["id"], it["name"])
        if best[0] >= 0.9:
            break
    return best if best[0] >= threshold else (best[0], None, None)


# ---------------------------------------------------------------- downloading

_info = {}
def info(a):
    if a not in _info:
        try:
            _info[a] = json.loads(get(f"https://api.steamcmd.net/v1/info/{a}", 1))["data"][str(a)]["common"]
        except Exception:
            _info[a] = {}
    return _info[a]


def asset(a, plain, key):
    for c in CDN:
        b = get(c.format(a=a, f=plain))
        if b: return b
    la = info(a).get("library_assets_full", {}).get(key or "", {})
    for kind in ("image2x", "image"):
        p = la.get(kind, {}).get("english")
        if p:
            for c in CDN:
                b = get(c.format(a=a, f=p))
                if b: return b
    return None


def fetch(grid, sid, a, settings=None):
    """Download the enabled art kinds for store app `a` into grid as shortcut `sid`."""
    art = (settings or load_settings())["art"]
    os.makedirs(grid, exist_ok=True)
    got = []
    for kind, fname, plain, key in [("cover", f"{sid}p.jpg", "library_600x900_2x.jpg", "library_capsule"),
                                    ("wide", f"{sid}.jpg", "header.jpg", None),
                                    ("hero", f"{sid}_hero.jpg", "library_hero.jpg", "library_hero"),
                                    ("logo", f"{sid}_logo.png", "logo.png", "library_logo")]:
        if not art.get(kind, True):
            continue
        b = asset(a, plain, key)
        if b:
            open(os.path.join(grid, fname), "wb").write(b); got.append(kind)
    h = info(a).get("icon") if art.get("icon", True) else None
    if h:
        b = get(f"https://cdn.cloudflare.steamstatic.com/steamcommunity/public/images/apps/{a}/{h}.jpg")
        if b:
            open(os.path.join(grid, f"{sid}_icon.jpg"), "wb").write(b); got.append("icon")
    return got


def art_files(grid, sid):
    """Existing grid files for a shortcut, by kind."""
    out = {}
    for kind, stem in ART_FILES.items():
        for ext in ("jpg", "png", "webp", "ico"):
            f = stem.format(sid=sid) + "." + ext
            if os.path.exists(os.path.join(grid, f)):
                out[kind] = f
                break
    return out


def remove_art(grid, sid):
    for f in art_files(grid, sid).values():
        os.remove(os.path.join(grid, f))


def has_art(grid, sid):
    return "cover" in art_files(grid, sid)


def all_shortcuts():
    """Every non-Steam shortcut of every account: list of dicts for the UI."""
    skipped = load_skipped()
    out = []
    for cfg in user_configs():
        grid = os.path.join(cfg, "grid")
        account = os.path.basename(os.path.dirname(cfg))
        try:
            shortcuts = read_shortcuts(os.path.join(cfg, "shortcuts.vdf"))
        except Exception:
            continue
        for sc in shortcuts:
            sid = sc.get("appid")
            if sid is None:
                continue
            exe = sc.get("exe", "").strip('"')
            out.append({
                "account": account, "sid": sid, "name": sc.get("appname", ""), "exe": exe,
                "installer": bool(INSTALLER.match(re.split(r"[\\/]+", exe)[-1])),
                "art": art_files(grid, sid), "skipped": str(sid) in skipped,
                "missing": bool(exe) and not os.path.exists(exe),
            })
    return out


def grid_dir(account):
    root = steam_root()
    if not root or not re.fullmatch(r"\d+", str(account)):
        return None
    return os.path.join(root, "userdata", str(account), "config", "grid")


# ---------------------------------------------------------------- main logic

def process_all():
    settings = load_settings()
    skipped = load_skipped()
    done = []
    for cfg in user_configs():
        grid = os.path.join(cfg, "grid")
        try:
            shortcuts = read_shortcuts(os.path.join(cfg, "shortcuts.vdf"))
        except Exception as e:
            log(f"could not read {cfg}/shortcuts.vdf: {e}")
            continue
        for sc in shortcuts:
            sid = sc.get("appid")
            exe = re.split(r"[\\/]+", sc.get("exe", "").strip('"'))[-1]
            if sid is None or (settings["skip_installers"] and INSTALLER.match(exe)):
                continue
            if not ALL and (has_art(grid, sid) or str(sid) in skipped):
                continue
            cands = candidates(sc, settings)
            score, a, name = lookup(cands, settings["match_threshold"])
            if not a:
                log(f"no match for {sc.get('appname')} (tried {cands})")
                skipped[str(sid)] = sc.get("exe")
                continue
            if DRY:
                log(f"[dry] {sc.get('appname')!r} -> {name} ({a}, score {score:.2f})")
                continue
            got = fetch(grid, sid, a, settings)
            log(f"{sc.get('appname')!r} -> {name} ({a}): {', '.join(got) or 'nothing downloaded'}")
            if got:
                done.append(name)
    if not DRY:
        save_skipped(skipped)
        if done:
            notify("Steam artwork added", ", ".join(done) + "\nRestart Steam to see it.")
    return done


def single_instance():
    """Return False if another watcher is already running."""
    if WINDOWS:
        import ctypes
        k32 = ctypes.windll.kernel32
        single_instance.handle = k32.CreateMutexW(None, False, "Local\\stigot-watcher")
        return k32.GetLastError() != 183  # ERROR_ALREADY_EXISTS
    import fcntl
    os.makedirs(DATA_DIR, exist_ok=True)
    single_instance.handle = open(os.path.join(DATA_DIR, "watch.lock"), "w")
    try:
        fcntl.flock(single_instance.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def watch():
    if not single_instance():
        return
    log("watcher started")
    def snapshot():
        out = {}
        for cfg in user_configs():
            try:
                out[cfg] = os.stat(os.path.join(cfg, "shortcuts.vdf")).st_mtime
            except OSError:
                pass
        return out
    process_all()  # catch games added while the watcher was not running
    last = snapshot()
    while True:
        time.sleep(3)  # a stat() of one small file every 3 s: effectively zero CPU
        now = snapshot()
        if now != last:
            time.sleep(2)  # let Steam finish writing
            try:
                process_all()
            except Exception as e:
                log(f"error: {e!r}")
            last = snapshot()


UNIT_DIR = os.path.expanduser("~/.config/systemd/user")


def watch_paths():
    """What the Linux path unit watches. Each account's shortcuts.vdf, even before it exists
    (systemd fires when Steam first writes it), plus the userdata folder itself, so a new
    account, or Steam installed after Stigot, is noticed and the unit is rewritten."""
    root = steam_root()
    roots = [root] if root else [os.path.expanduser(p) for p in (
        "~/.local/share/Steam", "~/.var/app/com.valvesoftware.Steam/.local/share/Steam")]
    out = []
    for r in roots:
        ud = os.path.join(r, "userdata")
        out.append(ud)
        for uid in sorted(os.listdir(ud)) if os.path.isdir(ud) else []:
            if uid != "0" and os.path.isdir(os.path.join(ud, uid)):
                out.append(os.path.join(ud, uid, "config", "shortcuts.vdf"))
    return out


def sync_units():
    """Write stigot.path and stigot.service; reload systemd only if they changed."""
    esc = lambda p: p.replace("%", "%%")
    script = esc(os.path.abspath(__file__))
    units = {
        "stigot.path": "\n".join(
            ["[Unit]", "Description=Fetch artwork when a non-Steam game is added to Steam", "",
             "[Path]"] + ["PathChanged=" + esc(p) for p in watch_paths()] +
            ["", "[Install]", "WantedBy=default.target", ""]),
        "stigot.service": "\n".join(
            ["[Unit]", "Description=Download Steam artwork for new non-Steam shortcuts", "",
             "[Service]", "Type=oneshot",
             f'ExecStart=/usr/bin/env python3 -I "{script}" --sync-units',
             f'ExecStart=/usr/bin/env python3 -I "{script}"', ""]),
    }
    os.makedirs(UNIT_DIR, exist_ok=True)
    changed = False
    for name, text in units.items():
        f = os.path.join(UNIT_DIR, name)
        try:
            old = open(f, encoding="utf-8").read()
        except OSError:
            old = None
        if old != text:
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(text)
            changed = True
    if changed:
        log("watch list updated: " + ", ".join(watch_paths()))
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
        # --no-block: this also runs inside stigot.service, which stigot.path started
        subprocess.run(["systemctl", "--user", "--no-block", "try-restart", "stigot.path"], check=False)
    return changed


if __name__ == "__main__":
    if "--list-files" in sys.argv:
        for p in [] if WINDOWS else watch_paths():
            print(p)
    elif "--sync-units" in sys.argv:
        if not WINDOWS:
            sync_units()
    elif WATCH:
        watch()
    else:
        time.sleep(0 if DRY else 2)
        process_all()
