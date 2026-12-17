"""Add non-Steam games to Steam from game folders.

Steam keeps non-Steam games in userdata/<account>/config/shortcuts.vdf (binary VDF) and the
Proton version of each one in config/config.vdf (text VDF, "CompatToolMapping"). Steam
rewrites both files when it exits, so they are only edited while Steam is closed.
"""
import concurrent.futures, difflib, json, math, os, re, shutil, struct, time, zlib

import stigot as core
import stigot_deck as deck
import stigot_themes

# executables that are never the game itself
JUNK_EXE = re.compile(
    r"^(unins\d*|uninstall.*|setup.*|install.*|.*redist.*|dxsetup|dxwebsetup|dotnet.*|ndp\d.*|"
    r".*crash.*|.*report.*|.*bugsplat.*|quicksfv|7z.*|unrar|winrar|python\w*|cefprocess|"
    r"zfgamebrowser|easyanticheat_(setup|eos_setup)|battleye_?installer|ue\d?prereqsetup.*|"
    r"vc_?redist.*|oalinst|physx.*|directx.*|handler|notification_helper|steam_?api.*|"
    r"steamworks.*|.*helper|.*updater|.*_setup)$", re.I)
# executables that might be the game but usually are not the best pick
WEAK_EXE = re.compile(r"(launcher|config|settings|editor|server|benchmark|tool|eac|^start)", re.I)
SKIP_DIRS = {"_commonredist", "commonredist", "redist", "redistributables", "_redist", "directx",
             "vcredist", "dotnetfx", "support", "__installer", "installer", "easyanticheat", "battleye",
             "physx", "crashreportclient", "engine", "prereqs", "_prereqs", "dxsetup", "mono",
             "monobleedingedge", "__pycache__", ".git", "pfx", "compatdata", "shadercache"}
NATIVE_EXT = (".x86_64", ".appimage", ".sh", ".x86")
MAX_DEPTH = 5


# ---------------------------------------------------------------- binary VDF (full fidelity)
# A map is a list of (type, key, value) so that unknown fields and their order survive a rewrite.

_FIXED = {2: "<I", 3: "<f", 4: "<I", 6: "<I", 7: "<Q", 10: "<q"}


def vdf_load(data):
    pos = 0

    def cstr():
        nonlocal pos
        j = data.index(b"\0", pos)
        s = data[pos:j].decode("utf-8", "surrogateescape")
        pos = j + 1
        return s

    def mapping():
        nonlocal pos
        out = []
        while True:
            t = data[pos]
            pos += 1
            if t in (8, 11):
                return out
            k = cstr()
            if t == 0:
                out.append((t, k, mapping()))
            elif t == 1:
                out.append((t, k, cstr()))
            elif t in _FIXED:
                fmt = _FIXED[t]
                n = struct.calcsize(fmt)
                out.append((t, k, struct.unpack(fmt, data[pos:pos + n])[0]))
                pos += n
            else:
                raise ValueError(f"unknown VDF field type {t}")

    root = mapping()
    return root


def vdf_dump(items):
    out = bytearray()

    def mapping(lst):
        for t, k, v in lst:
            out.append(t)
            out.extend(k.encode("utf-8", "surrogateescape") + b"\0")
            if t == 0:
                mapping(v)
            elif t == 1:
                out.extend(v.encode("utf-8", "surrogateescape") + b"\0")
            else:
                out.extend(struct.pack(_FIXED[t], v))
        out.append(8)

    mapping(items)
    return bytes(out)


def _get(entry, key, default=None):
    for t, k, v in entry:
        if k.lower() == key.lower():
            return v
    return default


# ---------------------------------------------------------------- accounts, tools, folders

def current_account():
    """Config folder of the Steam account that logged in last."""
    root = core.steam_root()
    if not root:
        return None
    ud = os.path.join(root, "userdata")
    try:
        text = open(os.path.join(root, "config", "loginusers.vdf"), encoding="utf-8", errors="replace").read()
        for sid64, body in re.findall(r'"(\d{17})"\s*\{([^}]*)\}', text):
            if re.search(r'"MostRecent"\s*"1"', body):
                cfg = os.path.join(ud, str(int(sid64) - 76561197960265728), "config")
                if os.path.isdir(cfg):
                    return cfg
    except OSError:
        pass
    best = None
    for uid in os.listdir(ud) if os.path.isdir(ud) else []:
        cfg = os.path.join(ud, uid, "config")
        if uid != "0" and os.path.isdir(cfg):
            m = os.path.getmtime(cfg)
            if not best or m > best[0]:
                best = (m, cfg)
    return best[1] if best else None


def default_folders():
    if core.WINDOWS:
        return [p for p in (r"C:\Games", r"D:\Games") if os.path.isdir(p)]
    p = os.path.expanduser("~/Games")
    # plus a "Games" folder on an SD card or another drive (Steam Deck: /run/media/...)
    return ([p] if os.path.isdir(p) else []) + deck.removable_game_folders()


def game_folders():
    s = core.load_settings()
    return s.get("game_folders") or default_folders()


_OFFICIAL = {"proton_experimental": "Proton Experimental", "proton_hotfix": "Proton Hotfix"}


def _tool_label(name):
    if name in _OFFICIAL:
        return _OFFICIAL[name]
    m = re.fullmatch(r"proton_(\d+)", name)
    if m:
        v = m.group(1)
        return f"Proton {v}.0" if len(v) <= 2 else f"Proton {v[0]}.{v[1:]}"
    return name


def _config_vdf():
    root = core.steam_root()
    return os.path.join(root, "config", "config.vdf") if root else None


def _compat_block(text):
    """(start, end) of the inside of the CompatToolMapping { } block, or None."""
    m = re.search(r'"CompatToolMapping"\s*\{', text)
    if not m:
        return None
    i, depth, quoted = m.end(), 1, False
    while i < len(text):
        c = text[i]
        if c == "\\" and quoted:
            i += 2
            continue
        if c == '"':
            quoted = not quoted
        elif not quoted:
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return m.end(), i
        i += 1
    return None


def compat_mappings():
    """{app id: tool name} from config.vdf."""
    p = _config_vdf()
    try:
        text = open(p, encoding="utf-8", errors="replace").read()
    except (OSError, TypeError):
        return {}
    blk = _compat_block(text)
    if not blk:
        return {}
    body = text[blk[0]:blk[1]]
    return dict(re.findall(r'"(\d+)"\s*\{\s*"name"\s*"([^"]*)"', body))


def compat_tools():
    """Proton versions that can be picked, and the default one for new games. Linux only.

    The default is the "default_proton" setting, or else the one most of your shortcuts use.
    """
    tools, auto = _compat_tools_auto()
    chosen = core.load_settings().get("default_proton") or ""
    return tools, chosen if any(t["id"] == chosen for t in tools) else auto


def proton_info():
    """Everything the panel needs to show and change Proton versions."""
    tools, auto = _compat_tools_auto()
    chosen = core.load_settings().get("default_proton") or ""
    return {"windows": core.WINDOWS, "tools": tools, "auto": auto, "setting": chosen,
            "default": chosen if any(t["id"] == chosen for t in tools) else auto,
            "mappings": {k: v for k, v in compat_mappings().items() if k != "0"}}


def _compat_tools_auto():
    if core.WINDOWS:
        return [], ""
    root = core.steam_root() or ""
    tools = {"proton_experimental": "Proton Experimental"}
    # custom tools (GE-Proton and friends) declare their internal name in compatibilitytool.vdf
    dirs = [os.path.join(root, "compatibilitytools.d"), os.path.expanduser("~/.steam/root/compatibilitytools.d"),
            "/usr/share/steam/compatibilitytools.d", "/usr/local/share/steam/compatibilitytools.d"]
    for d in dirs:
        for sub in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            f = os.path.join(d, sub, "compatibilitytool.vdf")
            try:
                text = open(f, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            m = re.search(r'"compat_tools"\s*\{\s*"([^"]+)"', text)
            if m:
                disp = re.search(r'"display_name"\s*"([^"]+)"', text)
                tools.setdefault(m.group(1), disp.group(1) if disp else m.group(1))
    used = compat_mappings()
    shortcut_ids = set()
    cfg = current_account()
    if cfg:
        try:
            for e in _shortcut_entries(os.path.join(cfg, "shortcuts.vdf")):
                shortcut_ids.add(str(_get(e[2], "appid")))
        except Exception:
            pass
    counts = {}
    for app, name in used.items():
        if not name or name.startswith("External"):
            continue
        tools.setdefault(name, _tool_label(name))
        if app in shortcut_ids:
            counts[name] = counts.get(name, 0) + 1
    default = max(counts, key=counts.get) if counts else (used.get("0") or "proton_experimental")
    if default not in tools:
        default = "proton_experimental"
    order = sorted(tools, key=lambda k: (k != "proton_experimental", k != "proton_hotfix", tools[k].lower()))
    return [{"id": k, "name": tools[k]} for k in order], default


# ---------------------------------------------------------------- scanning

_NOISE = re.compile(r"\b(linux|windows|win(32|64)?|x(86_)?64|x86|amd64|qt\d|portable|setup|"
                    r"\d+(\.\d+)+[a-z]?)\b", re.I)


def _clean(name):
    """Folder name -> readable game name ('PrismLauncher-Linux-Qt6-Portable-9.4' -> 'Prism Launcher')."""
    scene = " " not in name.strip()
    name = core.TAGS.sub(" ", name)
    name = _NOISE.sub(" ", name)
    if scene:
        # scene style 'Far-Cry-5' or 'Hitman.Contracts': separators are spaces. Keep acronyms like R.E.P.O
        name = re.sub(r"(?<!\b[A-Za-z])\.|[-_]", " ", name)
    name = re.sub(r"(?<=[a-z])(?=[A-Z][a-z])", " ", name)  # CamelCase
    name = re.sub(r"(\s*-\s*){2,}", " ", name)
    return re.sub(r"\s+", " ", name).strip(" -_.")


def _tidy_store_name(n):
    return re.sub(r"\s+", " ", re.sub(r"[™®©]", "", n)).strip()


def _is_native(path):
    low = path.lower()
    if low.endswith(NATIVE_EXT):
        return True
    if core.WINDOWS or "." in os.path.basename(path) or not os.access(path, os.X_OK):
        return False
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def _executables(folder):
    """(path, depth) of every launchable file under folder."""
    out = []
    base = folder.rstrip(os.sep).count(os.sep)
    for dirpath, dirnames, filenames in os.walk(folder):
        depth = dirpath.rstrip(os.sep).count(os.sep) - base
        dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith(".")]
        if depth >= MAX_DEPTH:
            dirnames[:] = []
        for f in filenames:
            p = os.path.join(dirpath, f)
            stem = os.path.splitext(f)[0]
            if JUNK_EXE.match(stem):
                continue
            if f.lower().endswith(".exe") or (not core.WINDOWS and _is_native(p)):
                out.append((p, depth))
        if len(out) > 400:
            break
    return out


def _rank(exes, game_name):
    target = core.norm(game_name)

    def score(item):
        p, depth = item
        stem = os.path.splitext(os.path.basename(p))[0]
        s = difflib.SequenceMatcher(None, core.norm(stem), target).ratio() * 4
        try:
            s += math.log10(max(os.path.getsize(p), 1)) / 2
        except OSError:
            pass
        s -= depth * 0.4
        if WEAK_EXE.search(stem):
            s -= 1.5
        if stem.lower().endswith("-shipping"):
            s -= 0.5  # Unreal games: the small exe at the top starts this one with the right arguments
        return s

    return [p for p, _ in sorted(exes, key=score, reverse=True)]


def _existing():
    """Exe paths (normalised) already in Steam, for the current account."""
    cfg = current_account()
    out = set()
    if cfg:
        try:
            for e in _shortcut_entries(os.path.join(cfg, "shortcuts.vdf")):
                out.add(_norm_path(str(_get(e[2], "exe", "")).strip('"')))
        except Exception:
            pass
    return out


def _norm_path(p):
    p = os.path.normpath(p)
    return p.lower() if core.WINDOWS else p


def scan():
    folders = game_folders()
    existing = _existing()
    settings = core.load_settings()
    found = []
    for root in folders:
        if not os.path.isdir(root):
            continue
        entries = sorted(os.listdir(root), key=str.lower)
        # the folder itself may be a single game
        groups = [(root, os.path.basename(root.rstrip(os.sep)))] if any(
            x.lower().endswith(".exe") for x in entries) else []
        groups += [(os.path.join(root, d), d) for d in entries
                   if os.path.isdir(os.path.join(root, d)) and not d.startswith(".")]
        for path, raw in groups:
            name = _clean(raw) or raw
            exes = _executables(path)
            if not exes:
                continue
            ranked = _rank(exes, name)
            prefix = _norm_path(path) + os.sep
            in_steam = ([p for p in ranked if _norm_path(p) in existing]
                        or (sorted(e for e in existing if e.startswith(prefix)) if path != root else []))
            found.append({"folder": path, "name": name, "exes": ranked[:12], "exe": ranked[0],
                          "added": bool(in_steam), "added_exe": in_steam[0] if in_steam else None,
                          "native": _is_native(ranked[0])})

    def match(g):
        score, appid, store_name = core.lookup(core.candidates({"appname": g["name"], "exe": g["exe"]}, settings),
                                               settings["match_threshold"])
        if appid:
            store_name = _tidy_store_name(store_name)
            g["match"] = {"appid": appid, "name": store_name,
                          "image": core.CDN[0].format(a=appid, f="header.jpg")}
            g["name"] = store_name
        else:
            g["match"] = None
        return g

    with concurrent.futures.ThreadPoolExecutor(6) as ex:
        found = list(ex.map(match, found))
    tools, default_tool = compat_tools()
    cfg = current_account()
    return {"folders": folders, "account": os.path.basename(os.path.dirname(cfg)) if cfg else None,
            "tools": tools, "default_tool": default_tool, "windows": core.WINDOWS,
            "steam_running": stigot_themes.steam_running(), "game_mode": deck.game_mode(),
            "suggested": [f for f in default_folders() if f not in folders], "games": found}


# ---------------------------------------------------------------- adding

def _shortcut_entries(vdf_path):
    root = vdf_load(open(vdf_path, "rb").read())
    for t, k, v in root:
        if t == 0 and k.lower() == "shortcuts":
            return v
    return []


def shortcut_id(exe_field, name):
    """Id for a new shortcut. Steam keeps whatever id shortcuts.vdf holds and names artwork after it;
    this is the formula other shortcut tools (BoilR, Steam ROM Manager) use."""
    return zlib.crc32((exe_field + name).encode("utf-8")) | 0x80000000


def _clean_text(s, limit):
    s = str(s or "")
    if "\0" in s or len(s) > limit:
        raise ValueError("invalid text")
    return s.strip()


def _validate(games, tool_ids):
    out = []
    for g in games:
        exe = os.path.abspath(_clean_text(g.get("exe"), 1000))
        if not os.path.isfile(exe):
            raise ValueError(f"file not found: {exe}")
        name = _clean_text(g.get("name"), 200) or os.path.splitext(os.path.basename(exe))[0]
        tool = _clean_text(g.get("tool"), 100)
        if tool and tool not in tool_ids:
            raise ValueError(f"unknown Proton version: {tool}")
        appid = g.get("appid")
        out.append({"exe": exe, "name": name, "tool": tool if not core.WINDOWS else "",
                    "launch_options": _clean_text(g.get("launch_options"), 1000),
                    "appid": int(appid) if str(appid or "").isdigit() else None})
    return out


def _set_compat(changes):
    """Apply {shortcut id: tool, or None to remove} to CompatToolMapping in config.vdf.
    Steam must be closed (it rewrites config.vdf when it exits)."""
    p = _config_vdf()
    if not changes or not p or not os.path.isfile(p):
        return False
    text = open(p, encoding="utf-8", errors="surrogateescape").read()
    blk = _compat_block(text)
    if not blk:
        core.log("config.vdf has no CompatToolMapping; set the Proton version in Steam instead")
        return False
    start, end = blk
    body = text[start:end]
    line_start = text.rfind("\n", 0, end) + 1
    ind = text[line_start:end] + "\t"  # one tab deeper than the closing brace
    add = ""
    for sid, tool in changes.items():
        m = re.search(r'\n[ \t]*"%d"\s*\{[^{}]*\}' % int(sid), body)
        if m and tool is None:
            body = body[:m.start()] + body[m.end():]
        elif m:
            entry = re.sub(r'("name"\s*")[^"]*"', lambda x: x.group(1) + tool + '"', m.group(0), count=1)
            body = body[:m.start()] + entry + body[m.end():]
        elif tool:
            add += (f'{ind}"{int(sid)}"\n{ind}{{\n{ind}\t"name"\t\t"{tool}"\n{ind}\t"config"\t\t""\n'
                    f'{ind}\t"priority"\t\t"250"\n{ind}}}\n')
    new = text[:start] + body + text[end:]
    if add:
        close = start + len(body)                      # the closing brace, after the edits
        at = new.rfind("\n", 0, close) + 1
        new = new[:at] + add + new[at:]
    if new == text:
        return True
    shutil.copy2(p, p + ".stigot.bak")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(new)
    os.replace(tmp, p)
    return True


STEAM_STUCK = "Steam did not close. Quit it from its menu (Steam > Exit), wait until it is gone, then try again."


def _steam_closed(work):
    """Run work() with Steam closed, since Steam rewrites shortcuts.vdf and config.vdf when it
    exits, then start Steam again if it was running. Returns (result, was_running, restarted)."""
    was_running = stigot_themes.steam_running()
    if was_running:
        deck.check_not_game_mode()   # restarting Steam in Game Mode would end the session
        if not stigot_themes.stop_steam():
            raise RuntimeError(STEAM_STUCK)
    try:
        result = work()
    finally:
        started = stigot_themes.start_steam() if was_running else None
    return result, was_running, started


def _load_vdf(vdf):
    """shortcuts.vdf as a tree, only if this tool can write it back byte for byte."""
    data = open(vdf, "rb").read()
    tree = vdf_load(data)
    if vdf_dump(tree) != data:
        raise RuntimeError("shortcuts.vdf has a layout this tool does not understand; nothing was changed")
    return tree


def _save_vdf(vdf, tree):
    if os.path.isfile(vdf):
        shutil.copy2(vdf, vdf + ".stigot.bak")
    tmp = vdf + ".tmp"
    with open(tmp, "wb") as f:
        f.write(vdf_dump(tree))
    os.replace(tmp, vdf)


def _shortcut_list(tree):
    return next(v for t, k, v in tree if t == 0 and k.lower() == "shortcuts")


def add_games(games):
    tools, _ = compat_tools()
    games = _validate(games, {t["id"] for t in tools})
    if not games:
        raise ValueError("no games selected")
    if stigot_themes.steam_running():
        deck.check_not_game_mode()   # before any work: restarting Steam would end the session
    cfg = current_account()
    if not cfg:
        raise RuntimeError("No Steam account found. Start Steam and log in once first.")
    vdf = os.path.join(cfg, "shortcuts.vdf")
    grid = os.path.join(cfg, "grid")
    settings = core.load_settings()
    existing = _existing()

    # 1. build the entries and fetch artwork while Steam is still open
    new, report = [], []
    for g in games:
        if _norm_path(g["exe"]) in existing:
            report.append({"name": g["name"], "skipped": "already in Steam"})
            continue
        exe_field = f'"{g["exe"]}"'
        start = os.path.dirname(g["exe"]) + os.sep
        sid = shortcut_id(exe_field, g["name"])
        art = []
        appid = g["appid"]
        if not appid:
            _, appid, _ = core.lookup(core.candidates({"appname": g["name"], "exe": g["exe"]}, settings),
                                      settings["match_threshold"])
        if appid:
            os.makedirs(grid, exist_ok=True)
            art = core.fetch(grid, sid, appid, settings)
        icon = core.art_files(grid, sid).get("icon")
        entry = [(2, "appid", sid), (1, "AppName", g["name"]), (1, "exe", exe_field),
                 (1, "StartDir", f'"{start}"' if core.WINDOWS else start),
                 (1, "icon", os.path.join(grid, icon) if icon else ""), (1, "ShortcutPath", ""),
                 (1, "LaunchOptions", g["launch_options"]), (2, "IsHidden", 0), (2, "AllowDesktopConfig", 1),
                 (2, "AllowOverlay", 1), (2, "OpenVR", 0), (2, "Devkit", 0), (1, "DevkitGameID", ""),
                 (2, "DevkitOverrideAppID", 0), (2, "LastPlayTime", 0), (1, "FlatpakAppID", ""),
                 (1, "sortas", ""), (0, "tags", [])]
        new.append((sid, g, entry))
        report.append({"name": g["name"], "sid": sid, "art": art})
        core.log(f"adding to Steam: {g['name']!r} ({g['exe']})" + (f" with {g['tool']}" if g["tool"] else ""))
    if not new:
        return {"games": report, "was_running": stigot_themes.steam_running(), "restarted": None}

    # 2. close Steam, write both files, open Steam again
    def work():
        root = _load_vdf(vdf) if os.path.isfile(vdf) else [(0, "shortcuts", [])]
        shortcuts = _shortcut_list(root)
        used_ids = {_get(e, "appid") for _, _, e in shortcuts}
        next_key = max([int(k) for _, k, _ in shortcuts if k.isdigit()] + [-1]) + 1
        compat = {}
        for sid, g, entry in new:
            if sid in used_ids:
                continue
            shortcuts.append((0, str(next_key), entry))
            next_key += 1
            if g["tool"]:
                compat[sid] = g["tool"]
        _save_vdf(vdf, root)
        _set_compat(compat)

    _, was_running, started = _steam_closed(work)
    return {"games": report, "was_running": was_running, "restarted": started}


# ---------------------------------------------------------------- removing, changing Proton

def _account_vdf(account):
    root = core.steam_root()
    if not root or not re.fullmatch(r"\d+", str(account or "")):
        raise ValueError("unknown account")
    vdf = os.path.join(root, "userdata", str(account), "config", "shortcuts.vdf")
    if not os.path.isfile(vdf):
        raise ValueError("unknown account")
    return vdf


def remove_games(items):
    """Remove shortcuts [{account, sid}] from Steam, with their artwork and Proton setting.
    The game's own files are not touched."""
    wanted = {}
    for it in items:
        wanted.setdefault(str(it.get("account")), set()).add(int(it.get("sid")))
    if not wanted:
        raise ValueError("no games selected")
    vdfs = {acc: _account_vdf(acc) for acc in wanted}
    for acc, vdf in vdfs.items():   # check before closing Steam for nothing
        present = {_get(e, "appid") for _, _, e in _shortcut_entries(vdf)}
        if wanted[acc] - present:
            raise ValueError("not in Steam: " + ", ".join(map(str, sorted(wanted[acc] - present))))

    def work():
        removed, remaining = [], set()
        for acc, vdf in vdfs.items():
            tree = _load_vdf(vdf)
            shortcuts = _shortcut_list(tree)
            keep = []
            for t, k, e in shortcuts:
                if _get(e, "appid") in wanted[acc]:
                    removed.append({"account": acc, "sid": _get(e, "appid"), "name": _get(e, "AppName", "")})
                else:
                    keep.append((t, k, e))
            if len(keep) != len(shortcuts):
                shortcuts[:] = [(t, str(i), e) for i, (t, k, e) in enumerate(keep)]   # keys stay 0, 1, 2...
                _save_vdf(vdf, tree)
        for cfg in core.user_configs():   # another account may still use the same id
            try:
                remaining |= {_get(e, "appid") for _, _, e in _shortcut_list(vdf_load(open(os.path.join(cfg, "shortcuts.vdf"), "rb").read()))}
            except Exception:
                pass
        _set_compat({r["sid"]: None for r in removed if r["sid"] not in remaining})
        return removed

    removed, was_running, started = _steam_closed(work)
    skipped = core.load_skipped()
    for r in removed:
        grid = core.grid_dir(r["account"])
        if grid and os.path.isdir(grid):
            core.remove_art(grid, r["sid"])
        skipped.pop(str(r["sid"]), None)
        core.log(f"removed from Steam: {r['name']!r} ({r['sid']})")
    core.save_skipped(skipped)
    return {"removed": removed, "was_running": was_running, "restarted": started}


def set_proton(items):
    """Set the Proton version of shortcuts [{sid, tool}]; tool "" means no Proton (native)."""
    if core.WINDOWS:
        raise RuntimeError("Proton is only used on Linux")
    tools, _ = compat_tools()
    ids = {t["id"] for t in tools}
    changes = {}
    for it in items:
        tool = _clean_text(it.get("tool"), 100)
        if tool and tool not in ids:
            raise ValueError(f"unknown Proton version: {tool}")
        changes[int(it.get("sid"))] = tool or None
    if not changes:
        raise ValueError("nothing to change")
    ok, was_running, started = _steam_closed(lambda: _set_compat(changes))
    if not ok:
        raise RuntimeError("Steam's config.vdf has no Proton list yet. Set one game's Proton in Steam once, then try again.")
    for sid, tool in changes.items():
        core.log(f"Proton for {sid}: {tool or 'none'}")
    return {"was_running": was_running, "restarted": started}


# ---------------------------------------------------------------- renaming

def suggest_names(items):
    """Store names for shortcuts [{account, sid}]: [{account, sid, name, suggestion}], where
    suggestion is None when the Steam store has no good match. Steam is not touched."""
    by_key = {(str(s["account"]), s["sid"]): s for s in core.all_shortcuts()}
    todo = [by_key[k] for k in dict.fromkeys((str(it.get("account")), int(it.get("sid"))) for it in items) if k in by_key]
    settings = core.load_settings()

    def one(s):
        _, appid, name = core.lookup(core.candidates({"appname": s["name"], "exe": s["exe"]}, settings),
                                     settings["match_threshold"])
        return {"account": s["account"], "sid": s["sid"], "name": s["name"],
                "suggestion": _tidy_store_name(name) if appid and name else None}

    with concurrent.futures.ThreadPoolExecutor(6) as ex:
        return list(ex.map(one, todo))


def rename_games(items):
    """Rename shortcuts [{account, sid, name}] in Steam. Only the name changes: Steam keeps the id
    stored in shortcuts.vdf, so artwork and Proton stay attached."""
    wanted = {}
    for it in items:
        name = _clean_text(it.get("name"), 200)
        if not name or any(ord(c) < 32 for c in name):
            raise ValueError("a game name cannot be empty")
        wanted.setdefault(str(it.get("account")), {})[int(it.get("sid"))] = name
    if not wanted:
        raise ValueError("no games selected")
    vdfs = {acc: _account_vdf(acc) for acc in wanted}
    for acc, vdf in vdfs.items():   # check before closing Steam for nothing
        current = {_get(e, "appid"): _get(e, "AppName", "") for _, _, e in _shortcut_entries(vdf)}
        missing = set(wanted[acc]) - set(current)
        if missing:
            raise ValueError("not in Steam: " + ", ".join(map(str, sorted(missing))))
        wanted[acc] = {sid: n for sid, n in wanted[acc].items() if current[sid] != n}
    if not any(wanted.values()):
        return {"renamed": [], "was_running": stigot_themes.steam_running(), "restarted": None}

    def work():
        renamed = []
        for acc, vdf in vdfs.items():
            if not wanted[acc]:
                continue
            tree = _load_vdf(vdf)
            for _, _, e in _shortcut_list(tree):
                sid = _get(e, "appid")
                if sid not in wanted[acc]:
                    continue
                for i, (t, k, v) in enumerate(e):
                    if t == 1 and k.lower() == "appname":
                        e[i] = (t, k, wanted[acc][sid])
                        renamed.append({"account": acc, "sid": sid, "old": v, "name": wanted[acc][sid]})
                        break
            _save_vdf(vdf, tree)
        return renamed

    renamed, was_running, started = _steam_closed(work)
    for r in renamed:
        core.log(f"renamed in Steam: {r['old']!r} -> {r['name']!r} ({r['sid']})")
    return {"renamed": renamed, "was_running": was_running, "restarted": started}


# ---------------------------------------------------------------- Steam start page

# Steam > Settings > Interface > start page. Steam keeps it per account in
# userdata/<id>/7/remote/sharedconfig.vdf as Software/Valve/Steam/SteamDefaultDialog
# (no key means Steam's default, the Store).
START_PAGES = {"store": "#app_store", "library": "#app_games", "news": "#app_news",
               "friendactivity": "#steam_menu_friend_activity", "community": "#steam_menu_community"}


def _sharedconfig():
    cfg = current_account()
    return os.path.join(os.path.dirname(cfg), "7", "remote", "sharedconfig.vdf") if cfg else None


def _inner_block(text, lo, hi, key):
    """(start, end) of the inside of the first "key" { } block between lo and hi, or None."""
    m = re.compile(r'"%s"\s*\{' % re.escape(key), re.I).search(text, lo, hi)
    if not m:
        return None
    i, depth, quoted = m.end(), 1, False
    while i < hi:
        c = text[i]
        if c == "\\" and quoted:
            i += 2
            continue
        if c == '"':
            quoted = not quoted
        elif not quoted and c in "{}":
            depth += 1 if c == "{" else -1
            if depth == 0:
                return m.end(), i
        i += 1
    return None


def _steam_block(text):
    lo, hi = 0, len(text)
    for key in ("UserRoamingConfigStore", "Software", "Valve", "Steam"):
        blk = _inner_block(text, lo, hi, key)
        if not blk:
            return None
        lo, hi = blk
    return lo, hi


def start_page():
    p = _sharedconfig()
    try:
        text = open(p, encoding="utf-8", errors="replace").read()
    except (OSError, TypeError):
        return {"page": None, "options": list(START_PAGES)}
    blk = _steam_block(text)
    m = blk and re.compile(r'"SteamDefaultDialog"\s*"([^"]*)"', re.I).search(text, *blk)
    value = m.group(1) if m else ""
    page = next((k for k, v in START_PAGES.items() if v == value), "store" if not value else value)
    return {"page": page, "options": list(START_PAGES)}


def set_start_page(page):
    if page not in START_PAGES:
        raise ValueError("unknown page")
    p = _sharedconfig()
    if not p or not os.path.isfile(p):
        raise RuntimeError("Steam's sharedconfig.vdf was not found. Start Steam and log in once first.")

    def work():
        text = open(p, encoding="utf-8", errors="surrogateescape").read()
        blk = _steam_block(text)
        if not blk:
            raise RuntimeError("sharedconfig.vdf has a layout this tool does not understand; nothing was changed")
        value = START_PAGES[page]
        rx = re.compile(r'("SteamDefaultDialog"\s*")[^"]*(")', re.I)
        m = rx.search(text, *blk)
        if m:
            new = text[:m.start()] + m.group(1) + value + m.group(2) + text[m.end():]
        else:   # add it as the last line of the Steam block, indented like its closing brace + 1
            line_start = text.rfind("\n", 0, blk[1]) + 1
            ind = text[line_start:blk[1]] + "\t"
            new = text[:line_start] + f'{ind}"SteamDefaultDialog"\t\t"{value}"\n' + text[line_start:]
        if new != text:
            shutil.copy2(p, p + ".stigot.bak")
            tmp = p + ".tmp"
            with open(tmp, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
                f.write(new)
            os.replace(tmp, p)

    _, was_running, started = _steam_closed(work)
    core.log(f"Steam start page set to {page}")
    return {"page": page, "was_running": was_running, "restarted": started}


# ---------------------------------------------------------------- Steam language

# Steam's own language (Steam > Settings > Interface > Language), by its internal name.
# Linux: ~/.steam/registry.vdf (HKCU/Software/Valve/Steam: "language", also in "steamglobal"
# blocks) plus ~/.steam/exportedsettings.json. Windows: registry HKCU\Software\Valve\Steam\Language.
STEAM_LANGUAGES = {
    "english": "English", "french": "Français", "german": "Deutsch", "spanish": "Español (España)",
    "latam": "Español (Latinoamérica)", "italian": "Italiano", "portuguese": "Português",
    "brazilian": "Português (Brasil)", "dutch": "Nederlands", "danish": "Dansk", "swedish": "Svenska",
    "norwegian": "Norsk", "finnish": "Suomi", "polish": "Polski", "czech": "Čeština",
    "hungarian": "Magyar", "romanian": "Română", "bulgarian": "Български", "greek": "Ελληνικά",
    "russian": "Русский", "ukrainian": "Українська", "turkish": "Türkçe", "arabic": "العربية",
    "thai": "ไทย", "vietnamese": "Tiếng Việt", "indonesian": "Bahasa Indonesia", "japanese": "日本語",
    "koreana": "한국어", "schinese": "简体中文", "tchinese": "繁體中文",
}


def _registry_vdf():
    for p in ("~/.steam/registry.vdf", "~/.var/app/com.valvesoftware.Steam/.steam/registry.vdf"):
        p = os.path.expanduser(p)
        if os.path.isfile(p):
            return p
    return None


def steam_language():
    """Steam's language and the ones this Steam install has files for."""
    lang = None
    if core.WINDOWS:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                lang = winreg.QueryValueEx(k, "Language")[0]
        except OSError:
            pass
    else:
        p = _registry_vdf()
        try:
            m = re.search(r'"language"\s*"([^"]*)"', open(p, encoding="utf-8", errors="replace").read(), re.I)
            lang = m.group(1) if m else None
        except (OSError, TypeError):
            pass
    root = core.steam_root() or ""
    have = {f[len("steamui_"):-4] for f in (os.listdir(os.path.join(root, "public"))
                                            if os.path.isdir(os.path.join(root, "public")) else [])
            if f.startswith("steamui_") and f.endswith(".txt")}
    names = [k for k in STEAM_LANGUAGES if k in have] or list(STEAM_LANGUAGES)
    return {"language": lang or "english",
            "options": [{"id": k, "name": STEAM_LANGUAGES[k]} for k in names]}


def set_steam_language(lang):
    if lang not in STEAM_LANGUAGES:
        raise ValueError("unknown language")

    def work():
        if core.WINDOWS:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, "Language", 0, winreg.REG_SZ, lang)
            return
        p = _registry_vdf()
        if not p:
            raise RuntimeError("Steam's registry.vdf was not found. Start Steam once first.")
        text = open(p, encoding="utf-8", errors="surrogateescape").read()
        new, n = re.subn(r'("language"\s*")[^"]*(")', lambda m: m.group(1) + lang + m.group(2), text, flags=re.I)
        if not n:   # never set: add it to HKCU/Software/Valve/Steam
            blk = None
            lo, hi = 0, len(text)
            for key in ("Registry", "HKCU", "Software", "Valve", "Steam"):
                blk = _inner_block(text, lo, hi, key)
                if not blk:
                    raise RuntimeError("registry.vdf has a layout this tool does not understand; nothing was changed")
                lo, hi = blk
            line_start = text.rfind("\n", 0, blk[1]) + 1
            ind = text[line_start:blk[1]] + "\t"
            new = text[:line_start] + f'{ind}"language"\t\t"{lang}"\n' + text[line_start:]
        if new != text:
            shutil.copy2(p, p + ".stigot.bak")
            tmp = p + ".tmp"
            with open(tmp, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
                f.write(new)
            os.replace(tmp, p)
        exported = os.path.join(os.path.dirname(p), "exportedsettings.json")
        if os.path.isfile(exported):   # Steam writes this on exit; keep it in step
            try:
                data = json.load(open(exported, encoding="utf-8"))
                if isinstance(data, dict):
                    data["language"] = lang
                    with open(exported + ".tmp", "w", encoding="utf-8") as f:
                        json.dump(data, f, indent="\t", ensure_ascii=False)
                        f.write("\n")
                    os.replace(exported + ".tmp", exported)
            except (OSError, ValueError):
                pass

    _, was_running, started = _steam_closed(work)
    core.log(f"Steam language set to {lang}")
    return {"language": lang, "was_running": was_running, "restarted": started}
