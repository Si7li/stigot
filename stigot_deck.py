"""Steam Deck support for Stigot: detection, Game Mode check, and Deck themes.

Deck themes are CSS Loader themes from deckthemes.com. CSS Loader is a Decky Loader plugin
that themes Steam's Game Mode interface. This module only manages its files, the same way
CSS Loader itself does:
  themes:  $DECKY_HOME/themes/<folder>/theme.json      (DECKY_HOME defaults to ~/homebrew)
  state:   <folder>/config_USER.json  (written by CSS Loader, kept on update)
Turning a theme on and setting its options is left to CSS Loader, in Game Mode.
"""
import glob, io, json, os, re, shutil, subprocess, tempfile, time, zipfile

import stigot as core

API = "https://api.deckthemes.com/"
LIST_CACHE = os.path.join(core.DATA_DIR, "deckthemes.json")
LIST_TTL = 12 * 3600
MAX_MANIFEST = 9          # newest theme format the current CSS Loader understands
THEME_ID = re.compile(r"^[0-9a-fA-F-]{36}$")
SOURCE_FILE = ".stigot-source.json"   # written next to an installed theme: its deckthemes.com id
UA = {"User-Agent": "stigot"}


# ---------------------------------------------------------------- detection

def decky_home():
    return os.environ.get("DECKY_HOME") or os.path.expanduser("~/homebrew")


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def steamos():
    return bool(re.search(r'^ID="?steamos"?$', _read("/etc/os-release"), re.M))


def steam_deck():
    """True on Valve's Steam Deck hardware (LCD is Jupiter, OLED is Galileo)."""
    return _read("/sys/class/dmi/id/board_vendor").lower() == "valve" and \
        _read("/sys/class/dmi/id/product_name") in ("Jupiter", "Galileo")


def css_loader_installed():
    for p in glob.glob(os.path.join(decky_home(), "plugins", "*", "plugin.json")):
        try:
            if json.loads(_read(p)).get("name") == "CSS Loader":
                return True
        except ValueError:
            continue
    return False


def game_mode():
    """True while Steam runs in Game Mode (the gamescope session of SteamOS and similar).

    Restarting Steam there ends the session, so the panel refuses to. A gamescope started
    for a single game on a normal desktop has neither the session script nor -e/--steam.
    """
    if core.WINDOWS:
        return False
    if os.environ.get("XDG_CURRENT_DESKTOP", "").lower() == "gamescope":
        return True
    r = subprocess.run(["pgrep", "-f", r"gamescope-session|gamescope( .*)? (-e|--steam)( |$)"], capture_output=True)
    return r.returncode == 0


GAME_MODE_ERROR = ("Steam is in Game Mode, and restarting it there would end your session. "
                   "Switch to Desktop Mode (Steam button > Power > Switch to Desktop), then try again.")


def check_not_game_mode():
    if game_mode():
        raise RuntimeError(GAME_MODE_ERROR)


def removable_game_folders():
    """'Games' folders at the top of SD cards and other mounted drives."""
    if core.WINDOWS:
        return []
    found = set()
    for pattern in ("/run/media/*", "/run/media/*/*", "/media/*/*"):
        for mount in glob.glob(pattern):
            try:
                names = os.listdir(mount)
            except OSError:
                continue
            for n in names:
                p = os.path.join(mount, n)
                if n.lower() == "games" and os.path.isdir(p):
                    found.add(p)
    return sorted(found)


def info():
    decky = os.path.isdir(os.path.join(decky_home(), "plugins"))
    return {"steamos": steamos(), "steam_deck": steam_deck(), "decky": decky,
            "css_loader": decky and css_loader_installed(), "game_mode": game_mode(),
            "themes_dir": themes_dir()}


# ---------------------------------------------------------------- installed Deck themes

def themes_dir():
    return os.path.join(decky_home(), "themes")


def _load(path):
    try:
        return json.loads(_read(path) or "{}")
    except ValueError:
        return {}


def installed():
    d = themes_dir()
    out = []
    try:
        folders = sorted(os.listdir(d), key=str.lower)
    except OSError:
        return out
    for folder in folders:
        p = os.path.join(d, folder)
        if folder.startswith(".") or not os.path.isfile(os.path.join(p, "theme.json")):
            continue
        t = _load(os.path.join(p, "theme.json"))
        cfg = _load(os.path.join(p, "config_USER.json")) or _load(os.path.join(p, "config_ROOT.json"))
        src = _load(os.path.join(p, SOURCE_FILE))
        out.append({"folder": folder, "name": str(t.get("name") or folder),
                    "id": src.get("id") if THEME_ID.match(str(src.get("id") or "")) else None,
                    "author": re.sub(r"#\d{4}$", "", str(t.get("author") or "")),
                    "version": str(t.get("version") or "").lstrip("vV"), "target": str(t.get("target") or ""),
                    "enabled": bool(cfg.get("active"))})
    return out


def _folder_path(folder):
    if not isinstance(folder, str) or not folder or folder.startswith(".") or "/" in folder \
            or "\\" in folder or "\0" in folder or len(folder) > 150:
        raise ValueError("invalid theme folder")
    return os.path.join(themes_dir(), folder)


def uninstall(folder):
    p = _folder_path(folder)
    if not os.path.isfile(os.path.join(p, "theme.json")):
        raise RuntimeError("theme is not installed")
    shutil.rmtree(p)
    core.log(f"deck theme removed: {folder}")


# ---------------------------------------------------------------- deckthemes.com

def _api(path):
    import urllib.request
    req = urllib.request.Request(API + path, headers=UA)
    return json.loads(urllib.request.urlopen(req, timeout=25).read())


def _author(t):
    a = t.get("specifiedAuthor") or (t.get("author") or {}).get("username") or ""
    return re.sub(r"#\d{4}$", "", str(a))  # drop old Discord tags


def _entry(t):
    images = t.get("images") or []
    return {"id": t["id"], "name": str(t.get("displayName") or t.get("name") or ""),
            "theme_name": str(t.get("name") or ""),
            "author": _author(t), "version": str(t.get("version") or "").lstrip("vV"),
            "tags": [str(x) for x in (t.get("targets") or [t.get("target")]) if x],
            "stars": int(t.get("starCount") or 0),
            "downloads": int((t.get("download") or {}).get("downloadCount") or 0),
            "updated": str(t.get("updated") or "")[:10],
            "header_image": API + "blobs/" + images[0]["id"] if images else None,
            "url": "https://deckthemes.com/themes/view?themeId=" + t["id"],
            "supported": int(t.get("manifestVersion") or 0) <= MAX_MANIFEST}


def gallery(refresh=False):
    try:
        if not refresh and time.time() - os.path.getmtime(LIST_CACHE) < LIST_TTL:
            return json.load(open(LIST_CACHE, encoding="utf-8"))
    except (OSError, ValueError):
        pass
    try:
        data = _api("themes?page=1&perPage=1000&filters=CSS&order=Most%20Downloaded")
    except Exception as e:
        try:  # offline: an old list is better than none
            return json.load(open(LIST_CACHE, encoding="utf-8"))
        except (OSError, ValueError):
            raise RuntimeError(f"could not reach deckthemes.com ({e})")
    themes = [_entry(t) for t in data.get("items") or [] if t.get("id") and t.get("type") == "Css"]
    os.makedirs(core.DATA_DIR, exist_ok=True)
    with open(LIST_CACHE, "w", encoding="utf-8") as f:
        json.dump(themes, f)
    return themes


def install(theme_id, _depth=0):
    """Download a deckthemes.com theme into CSS Loader's folder, like CSS Loader does.

    Returns the names installed (the theme, then any themes it depends on).
    """
    if not isinstance(theme_id, str) or not THEME_ID.match(theme_id):
        raise ValueError("invalid theme id")
    t = _api("themes/" + theme_id)
    if t.get("type") != "Css":
        raise RuntimeError("not a CSS Loader theme")
    if int(t.get("manifestVersion") or 0) > MAX_MANIFEST:
        raise RuntimeError("This theme needs a newer CSS Loader. Update CSS Loader in Game Mode first.")
    data = core.get(API + "blobs/" + t["download"]["id"], 100)
    if not data:
        raise RuntimeError("download failed")
    base = themes_dir()
    os.makedirs(base, exist_ok=True)
    # work next to the themes folder, not in it, so CSS Loader never sees a half-written theme
    with tempfile.TemporaryDirectory(dir=decky_home(), prefix=".stigot-") as tmp:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            root = os.path.realpath(tmp)
            for m in z.infolist():
                target = os.path.realpath(os.path.join(tmp, m.filename))
                if not target.startswith(root + os.sep):   # zip-slip guard
                    raise RuntimeError("unsafe archive")
            z.extractall(tmp)
        tops = [x for x in os.listdir(tmp) if os.path.isdir(os.path.join(tmp, x))]
        if len(tops) != 1 or not os.path.isfile(os.path.join(tmp, tops[0], "theme.json")):
            raise RuntimeError("archive has no theme.json at its top level")
        folder = tops[0]
        dest = _folder_path(folder)
        new = os.path.join(tmp, folder)
        with open(os.path.join(new, SOURCE_FILE), "w", encoding="utf-8") as f:
            json.dump({"id": theme_id}, f)
        if os.path.isdir(dest):   # update: keep the on/off state and options CSS Loader saved
            for cfg in ("config_USER.json", "config_ROOT.json"):
                if os.path.isfile(os.path.join(dest, cfg)):
                    shutil.copy2(os.path.join(dest, cfg), os.path.join(new, cfg))
            shutil.rmtree(dest)
        shutil.move(new, dest)
    name = str(t.get("displayName") or t.get("name") or folder)
    core.log(f"deck theme installed: {name}")
    done = [name]
    if _depth < 3:
        have = {x["name"].lower() for x in installed()}
        for dep in t.get("dependencies") or []:
            if str(dep.get("name") or "").lower() not in have and dep.get("id"):
                done += install(dep["id"], _depth + 1)
    return done


# ---------------------------------------------------------------- live details of one theme

_DETAILS = {}            # theme id -> (time, store page data)
DETAILS_TTL = 3600


def _options(theme):
    """A theme's own settings (theme.json "patches"), as CSS Loader shows them."""
    out = []
    for name, p in list(((theme or {}).get("patches") or {}).items())[:40]:
        if not isinstance(p, dict):
            continue
        values = list((p.get("values") or {}).keys())[:20]
        out.append({"name": str(name)[:80], "description": str(p.get("description") or "")[:300],
                    "tab": "", "default": str(p.get("default") or "")[:80],
                    "values": [str(v)[:60] for v in values]})
    return out


def details(theme_id=None, folder=None):
    """The theme's page: its deckthemes.com entry fetched live (full description, every screenshot,
    stars, downloads, dates, dependencies, source), and for an installed theme its options, read
    from its own theme.json. Store data is kept for an hour."""
    out = {"live": False, "options": [], "installed_version": None}
    if folder:
        p = _folder_path(folder)
        local = _load(os.path.join(p, "theme.json"))
        if not local:
            raise RuntimeError("theme is not installed")
        out["options"] = _options(local)
        out["installed_version"] = str(local.get("version") or "").lstrip("vV")
        if not theme_id:
            theme_id = _load(os.path.join(p, SOURCE_FILE)).get("id")
    if theme_id:
        if not isinstance(theme_id, str) or not THEME_ID.match(theme_id):
            raise ValueError("invalid theme id")
        hit = _DETAILS.get(theme_id)
        if hit and time.time() - hit[0] < DETAILS_TTL:
            t = hit[1]
        else:
            try:
                t = _api("themes/" + theme_id)
                _DETAILS[theme_id] = (time.time(), t)
            except Exception:
                t = None
        if t:
            src = str(t.get("source") or "")
            m = re.match(r"(https://github\.com/[\w.-]+/[\w.-]+)", src)
            out.update(_entry(t), live=True, description=str(t.get("description") or "")[:20000],
                       images=[API + "blobs/" + i["id"] for i in (t.get("images") or []) if THEME_ID.match(str(i.get("id") or ""))][:20],
                       submitted=str(t.get("submitted") or "")[:10],
                       dependencies=[str(d.get("displayName") or d.get("name") or "") for d in t.get("dependencies") or []][:20],
                       source=m.group(1) if m else None)
    return out
