"""Millennium theme management and Steam process control for Stigot.

Millennium (https://steambrew.app) is the mod loader that actually injects themes into
Steam. This module only manages its files:
  themes:  <Steam>/millennium/themes/<folder>/skin.json
  config:  Linux   $XDG_CONFIG_HOME/millennium/config.json
           Windows <Steam>/millennium/config/config.json
  active theme = config["themes"]["activeTheme"] (folder name, or "default")
Millennium reads its config when Steam starts, so changing the theme restarts Steam.
"""
import concurrent.futures, io, json, os, re, shutil, subprocess, tempfile, time, urllib.error, urllib.parse, urllib.request, zipfile
from collections import Counter

import stigot as core
import stigot_deck as deck

THEME_DB = "https://raw.githubusercontent.com/SteamClientHomebrew/ThemeDatabase/HEAD/metadata.json"
GALLERY_CACHE = os.path.join(core.DATA_DIR, "gallery.json")
GALLERY_TTL = 12 * 3600
SAFE_NAME = re.compile(r"^[A-Za-z0-9_.\-]{1,100}$")


# ---------------------------------------------------------------- paths

def millennium():
    root = core.steam_root()
    themes = os.path.join(root, "millennium", "themes") if root else None
    if core.WINDOWS:
        config = os.path.join(root, "millennium", "config", "config.json") if root else None
        installed = bool(root) and (os.path.exists(os.path.join(root, "wsock32.dll"))
                                    or os.path.isdir(os.path.join(root, "millennium", "lib")))
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        config = os.path.join(base, "millennium", "config.json")
        installed = os.path.isdir("/usr/lib/millennium") or os.path.isdir(os.path.dirname(config))
    return {"installed": installed, "themes_dir": themes, "config_path": config}


def _read_config():
    p = millennium()["config_path"]
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}


def _write_config(cfg):
    p = millennium()["config_path"]
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.exists(p):
        shutil.copy2(p, p + ".stigot.bak")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=4)
    os.replace(tmp, p)


def active_theme():
    return (_read_config().get("themes") or {}).get("activeTheme") or "default"


# ---------------------------------------------------------------- skin.json helpers

def _load_json(text):
    text = text.lstrip("\ufeff")  # byte-order mark from Windows editors
    try:
        return json.loads(text)
    except Exception:
        # some skin.json files carry // comments or trailing commas
        text = re.sub(r"^\s*//.*$", "", text, flags=re.M)
        text = re.sub(r",(\s*[}\]])", r"\1", text)
        return json.loads(text)


def _has_scripts(skin):
    """True if the theme ships JavaScript that runs inside Steam."""
    blob = json.dumps(skin)
    return '"TargetJs"' in blob or bool(re.search(r'\.js"', blob))


def _summary(skin):
    gh = skin.get("github") or {}
    return {
        "name": skin.get("name") or gh.get("repo_name") or "?",
        "author": skin.get("author", ""),
        "description": skin.get("description", ""),
        "version": skin.get("version", ""),
        "tags": skin.get("tags") or [],
        "header_image": skin.get("header_image", ""),
        "splash_image": skin.get("splash_image", ""),
        "has_scripts": _has_scripts(skin),
        "has_options": bool(skin.get("Conditions") or skin.get("Configuration")),
    }


# ---------------------------------------------------------------- installed themes

SOURCE_FILE = ".stigot-source.json"   # written next to an installed theme: its GitHub repository


def installed_themes():
    d = millennium()["themes_dir"]
    out = []
    if d and os.path.isdir(d):
        for folder in sorted(os.listdir(d), key=str.lower):
            p = os.path.join(d, folder, "skin.json")
            if not os.path.isfile(p):
                continue
            try:
                skin = _load_json(open(p, encoding="utf-8").read())
            except Exception:
                skin = {"name": folder}
            s = _summary(skin)
            gh = skin.get("github") or {}
            try:
                src = json.load(open(os.path.join(d, folder, SOURCE_FILE), encoding="utf-8"))
            except Exception:
                src = {}
            s.update(folder=folder, owner=src.get("owner") or gh.get("owner", ""),
                     repo=src.get("repo") or gh.get("repo_name", ""))
            out.append(s)
    return {"active": active_theme(), "themes": out}


def _theme_path(folder):
    d = millennium()["themes_dir"]
    if not d or not SAFE_NAME.match(folder or "") or folder in (".", ".."):
        raise ValueError("invalid theme name")
    return os.path.join(d, folder)


def install(owner, repo):
    if not (SAFE_NAME.match(owner or "") and SAFE_NAME.match(repo or "")):
        raise ValueError("invalid repository")
    d = millennium()["themes_dir"]
    if not d:
        raise RuntimeError("Steam folder not found")
    data = core.get(f"https://codeload.github.com/{owner}/{repo}/zip/HEAD", 1000)
    if not data:
        raise RuntimeError("download failed")
    os.makedirs(d, exist_ok=True)
    folder = repo
    try:  # a different theme with the same repo name is already installed: keep both
        old = _load_json(open(os.path.join(d, repo, "skin.json"), encoding="utf-8").read())
        old_owner = (old.get("github") or {}).get("owner")
        if old_owner and old_owner.lower() != owner.lower():
            folder = f"{repo}-{owner}"[:100]
    except Exception:
        pass
    dest = _theme_path(folder)
    with tempfile.TemporaryDirectory(dir=d) as tmp:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            root = os.path.realpath(tmp)
            for m in z.infolist():
                target = os.path.realpath(os.path.join(tmp, m.filename))
                if not target.startswith(root + os.sep):   # zip-slip guard
                    raise RuntimeError("unsafe archive")
            z.extractall(tmp)
        tops = [x for x in os.listdir(tmp) if os.path.isdir(os.path.join(tmp, x))]
        if len(tops) != 1 or not os.path.isfile(os.path.join(tmp, tops[0], "skin.json")):
            raise RuntimeError("archive has no skin.json at its top level")
        if os.path.exists(dest):
            shutil.rmtree(dest)
        shutil.move(os.path.join(tmp, tops[0]), dest)
    with open(os.path.join(dest, SOURCE_FILE), "w", encoding="utf-8") as f:
        json.dump({"owner": owner, "repo": repo}, f)
    core.log(f"theme installed: {owner}/{repo}")
    return folder


def uninstall(folder):
    if folder == active_theme():
        raise RuntimeError("This theme is active. Switch to another theme first.")
    p = _theme_path(folder)
    if os.path.isdir(p):
        shutil.rmtree(p)
        core.log(f"theme removed: {folder}")


# ---------------------------------------------------------------- gallery (ThemeDatabase)

def gallery(refresh=False):
    if not refresh:
        try:
            c = json.load(open(GALLERY_CACHE, encoding="utf-8"))
            if time.time() - c["time"] < GALLERY_TTL:
                return c["themes"]
        except Exception:
            pass
    meta = json.loads(core.get(THEME_DB, 1) or b'{"themes": []}')["themes"]

    def one(entry):
        owner, repo = entry.get("owner", ""), entry.get("repo", "")
        if not (SAFE_NAME.match(owner) and SAFE_NAME.match(repo)):
            return None
        raw = core.get(f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/skin.json", 1)
        if not raw:
            return None
        try:
            skin = _load_json(raw.decode("utf-8", "replace"))
        except Exception:
            return None
        s = _summary(skin)
        s.update(owner=owner, repo=repo, url=f"https://github.com/{owner}/{repo}")
        return s

    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        themes = [t for t in ex.map(one, meta) if t]
    themes.sort(key=lambda t: t["name"].lower())
    os.makedirs(core.DATA_DIR, exist_ok=True)
    json.dump({"time": time.time(), "themes": themes}, open(GALLERY_CACHE, "w", encoding="utf-8"))
    return themes


# ---------------------------------------------------------------- live details of one theme

_DETAILS = {}            # (owner, repo) -> (time, details)
DETAILS_TTL = 3600
README_NAMES = ("README.md", "readme.md", "Readme.md", "README.MD", "README.markdown", "README")


def _options(skin):
    """The theme's own settings (skin.json "Conditions"), as the user sees them in Millennium."""
    out = []
    for name, c in list((skin or {}).get("Conditions", {}).items())[:40]:
        if not isinstance(c, dict):
            continue
        values = list((c.get("values") or {}).keys())[:20]
        out.append({"name": str(name)[:80], "description": str(c.get("description") or "")[:300],
                    "tab": str(c.get("tab") or "")[:40], "default": str(c.get("default") or "")[:80],
                    "values": [str(v)[:60] for v in values]})
    return out


def details(owner, repo):
    """Everything the theme page shows, fetched live from the theme's GitHub repository: its stars,
    last update and license (GitHub API), its README and its current skin.json (raw files, which
    have no rate limit). Kept for an hour."""
    if not (SAFE_NAME.match(owner or "") and SAFE_NAME.match(repo or "")):
        raise ValueError("invalid repository")
    key = (owner.lower(), repo.lower())
    hit = _DETAILS.get(key)
    if hit and time.time() - hit[0] < DETAILS_TTL:
        return hit[1]
    base = f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/"

    def readme():
        for n in README_NAMES:
            raw = core.get(base + n, 1)
            if raw:
                return raw[:100_000].decode("utf-8", "replace")
        return ""

    def skin():
        raw = core.get(base + "skin.json", 1)
        try:
            return _load_json(raw.decode("utf-8", "replace")) if raw else None
        except Exception:
            return None

    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        f_info = ex.submit(_gh_api, f"/repos/{owner}/{repo}", False)
        f_readme, f_skin = ex.submit(readme), ex.submit(skin)
        info, text, sk = f_info.result() or {}, f_readme.result(), f_skin.result()
    lic = (info.get("license") or {}).get("spdx_id")
    home = info.get("homepage") or ""
    out = {
        "owner": owner, "repo": repo, "url": f"https://github.com/{owner}/{repo}", "raw_base": base,
        "live": bool(info),   # False: GitHub's API did not answer (rate limit), stats are missing
        "stars": info.get("stargazers_count"), "forks": info.get("forks_count"),
        "issues": info.get("open_issues_count"), "updated": (info.get("pushed_at") or "")[:10],
        "created": (info.get("created_at") or "")[:10],
        "license": lic if lic and lic != "NOASSERTION" else None,
        "homepage": home if home.startswith("https://") else None,
        "topics": (info.get("topics") or [])[:12], "archived": bool(info.get("archived")),
        "about": info.get("description") or "",
        "theme": _summary(sk) if sk else None, "options": _options(sk), "readme": text,
    }
    _DETAILS[key] = (time.time(), out)
    return out


# ---------------------------------------------------------------- community themes (GitHub, not reviewed)

COMMUNITY_CACHE = os.path.join(core.DATA_DIR, "community.json")
# GitHub searches that turn up Millennium themes. Unauthenticated search allows 10 requests a minute,
# so keep this list short. Set GITHUB_TOKEN to raise the limit.
COMMUNITY_QUERIES = ["topic:millennium-theme", "topic:steam-theme", "topic:millennium", "topic:steam-skin",
                     "millennium steam theme"]
# Good themes that are not tagged on GitHub, so search alone would miss them.
COMMUNITY_SEED = ["Jonius7/SteamUI-OldGlory", "ejalxndr/simply-dark", "Hexality/Fluenty", "YCZ01111/steam-GBC",
                  "midiidev/steam-lefthand-window-buttons", "tthuna/SSmoothie", "piasek231/bl0b",
                  "BitTheCat/bitthecat-steam-theme", "keiko233/elaina-steam-theme", "Say1ddd/kei-theme-source",
                  "nathanc7845/frutiger_aero_steam", "lynlx/ss1", "anopem/Steam-Menu-Calender",
                  "BLACKSHARKPLAYBT/SteamManagerTheme"]
_THEME_KEYS = ("Patches", "Steam-WebKit", "UseDefaultPatches", "RootColors")


def _gh_api(path, wait=True):
    """GET a GitHub API path. Waits once (up to a minute) if the rate limit is hit, unless wait
    is False (someone is looking at the screen): then it gives up at once."""
    headers = dict(core.UA, Accept="application/vnd.github+json")
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        headers["Authorization"] = "Bearer " + tok
    for attempt in range(2):
        try:
            return json.loads(urllib.request.urlopen(
                urllib.request.Request("https://api.github.com" + path, headers=headers), timeout=20).read())
        except urllib.error.HTTPError as e:
            if e.code not in (403, 429) or attempt or not wait:
                return None
            try:
                wait = int(e.headers.get("Retry-After") or int(e.headers.get("X-RateLimit-Reset")) - time.time() + 1)
            except Exception:
                wait = 30
            time.sleep(max(1, min(wait, 65)))
        except Exception:
            return None
    return None


def _gh_search(q, pages=2):
    """Repositories matching q. None if GitHub did not answer."""
    out = []
    for page in range(1, pages + 1):
        d = _gh_api("/search/repositories?" + urllib.parse.urlencode({"q": q, "per_page": 100, "page": page}))
        if d is None:
            return out or None
        items = d.get("items") or []
        out += items
        if len(items) < 100:
            break
    return out


def _is_theme(skin):
    """A real Millennium theme, not an empty template or some other app's skin file."""
    if not isinstance(skin, dict) or not any(k in skin for k in _THEME_KEYS):
        return False
    return not (skin.get("name") == "Theme-Template" or skin.get("description") == "An example template theme.")


def _fetch_skin(owner, repo):
    raw = core.get(f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/skin.json", 1)
    if not raw:
        return None
    try:
        skin = _load_json(raw.decode("utf-8", "replace"))
    except Exception:
        return None
    return skin if _is_theme(skin) else None


def parse_repo(text):
    """'https://github.com/owner/repo/...' or 'owner/repo' -> (owner, repo)."""
    text = (text or "").strip()
    if re.fullmatch(r"[^/:\s]+/[^/:\s]+", text):
        parts = text.split("/")
    else:
        u = urllib.parse.urlparse(text if "://" in text else "https://" + text)
        if u.scheme not in ("http", "https") or (u.hostname or "").lower() not in ("github.com", "www.github.com"):
            raise ValueError("Paste a GitHub link like https://github.com/owner/repo")
        parts = [x for x in u.path.split("/") if x][:2]
    if len(parts) == 2 and parts[1].endswith(".git"):
        parts[1] = parts[1][:-4]
    if len(parts) != 2 or not all(SAFE_NAME.match(x) and not x.startswith(".") for x in parts):
        raise ValueError("Paste a GitHub link like https://github.com/owner/repo")
    return parts[0], parts[1]


def _official_repos():
    try:
        return {(t["owner"].lower(), t["repo"].lower()) for t in gallery()}
    except Exception:
        return set()


def inspect(text):
    """Look at a theme repo before installing it."""
    owner, repo = parse_repo(text)
    skin = _fetch_skin(owner, repo)
    if not skin:
        raise RuntimeError(f"{owner}/{repo} has no Millennium theme (no usable skin.json at its top level)")
    s = _summary(skin)
    s.update(owner=owner, repo=repo, url=f"https://github.com/{owner}/{repo}",
             official=(owner.lower(), repo.lower()) in _official_repos())
    return s


def community(refresh=False):
    """Millennium themes on GitHub that are not in the official store. Cached for 12 hours."""
    cached = None
    try:
        cached = json.load(open(COMMUNITY_CACHE, encoding="utf-8"))
        if not refresh and time.time() - cached["time"] < GALLERY_TTL:
            return cached["themes"]
    except Exception:
        pass

    repos, complete = {}, True
    seed_q = " ".join("repo:" + r for r in COMMUNITY_SEED)
    for q in [seed_q] + COMMUNITY_QUERIES:
        res = _gh_search(q, pages=1 if q == seed_q else 2)
        if res is None:
            complete = False
        for r in res or []:
            repos.setdefault(r["full_name"].lower(), r)
    if not repos:
        if cached:  # offline or rate limited: keep showing the last list
            return cached["themes"]
        raise RuntimeError("GitHub did not answer. Try again in a minute.")

    official = _official_repos()
    cands = [r for r in repos.values()
             if not r.get("fork") and not r.get("archived")
             and (r["owner"]["login"].lower(), r["name"].lower()) not in official
             and SAFE_NAME.match(r["owner"]["login"]) and SAFE_NAME.match(r["name"])]

    def one(r):
        owner, repo = r["owner"]["login"], r["name"]
        skin = _fetch_skin(owner, repo)
        if not skin:
            return None
        s = _summary(skin)
        if s["name"] == "?":
            s["name"] = repo
        s.update(owner=owner, repo=repo, url=r.get("html_url") or f"https://github.com/{owner}/{repo}",
                 stars=r.get("stargazers_count", 0), updated=(r.get("pushed_at") or "")[:10])
        return s

    with concurrent.futures.ThreadPoolExecutor(12) as ex:
        found = [t for t in ex.map(one, cands) if t]
    found.sort(key=lambda t: (-t["stars"], -int(t["updated"].replace("-", "") or 0)))
    os.makedirs(core.DATA_DIR, exist_ok=True)
    if not complete and cached and len(cached["themes"]) > len(found):
        return cached["themes"]  # partial answer: keep the fuller list we already had
    # a partial list is cached for 10 minutes only, so the next visit tries again
    stamp = time.time() if complete else time.time() - GALLERY_TTL + 600
    json.dump({"time": stamp, "themes": found}, open(COMMUNITY_CACHE, "w", encoding="utf-8"))
    return found


# ---------------------------------------------------------------- theme colors (for the UI)

_COLOR = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)")


def _parse_color(v):
    v = v.strip()
    m = re.fullmatch(r"#([0-9a-fA-F]{3,8})", v)
    if m:
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h[:3])
        elif len(h) in (6, 8):
            h = h[:6]
        else:
            return None
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    m = re.fullmatch(r"rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+).*\)", v)
    if m:
        return tuple(min(255, int(float(x))) for x in m.groups())
    return None


def _lum(c):
    return (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) / 255


def _sat(c):
    mx, mn = max(c), min(c)
    return 0 if mx == 0 else (mx - mn) / mx


def _hex(c):
    return "#%02x%02x%02x" % c


def theme_colors():
    """Best-effort palette {bg, panel, text, accent} of the active Millennium theme, or None."""
    folder = active_theme()
    if folder == "default":
        return None
    try:
        path = _theme_path(folder)
        skin = _load_json(open(os.path.join(path, "skin.json"), encoding="utf-8").read())
    except Exception:
        return None

    variables = {}
    rc = skin.get("RootColors")
    if isinstance(rc, str) and os.path.isfile(os.path.join(path, rc)):
        css = open(os.path.join(path, rc), encoding="utf-8", errors="replace").read()
        for name, val in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", css):
            variables[name] = val.strip()
    # user colour overrides saved by Millennium
    overrides = ((_read_config().get("themes") or {}).get("themeColors") or {}).get(folder) or {}
    for k, v in overrides.items():
        if isinstance(v, str):
            variables[k if k.startswith("--") else "--" + k] = v

    def resolve(v, depth=0):
        m = re.fullmatch(r"var\((--[\w-]+)\)", v.strip())
        if m and depth < 4 and m.group(1) in variables:
            return resolve(variables[m.group(1)], depth + 1)
        return _parse_color(v)

    named = {k: c for k, v in variables.items() if (c := resolve(v))}
    pal = {}

    def pick(pattern, key, prefer):
        cands = [c for k, c in named.items() if re.search(pattern, k, re.I)]
        if cands:
            pal[key] = _hex(prefer(cands))

    pick(r"(^|-)(bg|background|base|body|main|primary-bg)", "bg", lambda cs: min(cs, key=_lum))
    pick(r"(panel|surface|card|secondary|sidebar|elevated)", "panel", lambda cs: sorted(cs, key=_lum)[len(cs) // 2])
    pick(r"(text|fg|foreground|font)", "text", lambda cs: max(cs, key=_lum))
    pick(r"(accent|primary|highlight|brand|focus|link|active)", "accent", lambda cs: max(cs, key=_sat))

    if len(pal) < 4:
        # fall back to colour statistics over the theme's CSS files
        counts = Counter()
        n = 0
        for dirpath, _, files in os.walk(path):
            for f in files:
                if f.endswith(".css") and n < 40:
                    n += 1
                    css = open(os.path.join(dirpath, f), encoding="utf-8", errors="replace").read(400000)
                    for m in _COLOR.findall(css):
                        c = _parse_color(m)
                        if c:
                            counts[c] += 1
        common = [c for c, _ in counts.most_common(60)]
        dark = [c for c in common if _lum(c) < 0.25]
        light = [c for c in common if _lum(c) > 0.7]
        vivid = [c for c in common if _sat(c) > 0.45 and 0.2 < _lum(c) < 0.85]
        if dark:
            pal.setdefault("bg", _hex(min(dark[:5], key=_lum)))
            pal.setdefault("panel", _hex(sorted(dark[:8], key=_lum)[len(dark[:8]) // 2]))
        if light:
            pal.setdefault("text", _hex(light[0]))
        if vivid:
            pal.setdefault("accent", _hex(vivid[0]))
    return pal or None


# ---------------------------------------------------------------- Steam process control

def _steam_exe():
    root = core.steam_root()
    if core.WINDOWS:
        return os.path.join(root, "steam.exe") if root else "steam.exe"
    return shutil.which("steam") or "steam"


def steam_running():
    if core.WINDOWS:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq steam.exe", "/NH"], capture_output=True,
                             text=True, creationflags=0x08000000).stdout
        return "steam.exe" in out.lower()
    r = subprocess.run(["pgrep", "-f", r"steamwebhelper|steamrt64/steam|ubuntu12_32/steam"], capture_output=True)
    return r.returncode == 0


def _popen_detached(args):
    if core.WINDOWS:
        return subprocess.Popen(args, creationflags=0x00000008 | 0x00000200)  # DETACHED | NEW_GROUP
    return subprocess.Popen(args, start_new_session=True, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def stop_steam(timeout=40):
    if not steam_running():
        return True
    _popen_detached([_steam_exe(), "-shutdown"])
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(1)
        if not steam_running():
            time.sleep(2)  # let it finish writing files
            return True
    return False


def start_steam(attempts=3, wait=30):
    for _ in range(attempts):
        _popen_detached([_steam_exe()])
        end = time.time() + wait
        while time.time() < end:
            time.sleep(2)
            if steam_running():
                return True
    return False


def apply_theme(folder):
    """Switch Millennium's active theme ("default" for none) and restart Steam."""
    if folder != "default":
        if not os.path.isfile(os.path.join(_theme_path(folder), "skin.json")):
            raise RuntimeError("theme is not installed")
    was_running = steam_running()
    if was_running:
        deck.check_not_game_mode()
    if was_running and not stop_steam():
        raise RuntimeError("Steam did not close. Close it yourself and try again.")
    cfg = _read_config()
    cfg.setdefault("themes", {})["activeTheme"] = folder
    _write_config(cfg)
    core.log(f"active theme set to {folder}")
    started = start_steam() if was_running else None
    return {"restarted": started, "was_running": was_running}


def restart_steam():
    deck.check_not_game_mode()
    if not stop_steam():
        raise RuntimeError("Steam did not close")
    return start_steam()
