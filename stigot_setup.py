import hashlib, json, os, platform, shlex, shutil, subprocess

import stigot as core
import stigot_deck as deck
import stigot_themes as themes

MILLENNIUM_SCRIPT = "https://steambrew.app/install.sh"
MILLENNIUM_WIN = ("SteamClientHomebrew/Installer", "MillenniumInstaller-Windows.exe")
DECKY = ("SteamDeckHomebrew/decky-installer", "user_install_script.sh")
DECKY_WIN = "SteamDeckHomebrew/decky-loader"
DECKY_LNK = "Decky Loader.lnk"
INSTALLERS = os.path.join(core.DATA_DIR, "installers")

TERMINALS = [("xdg-terminal-exec", []), ("kitty", []), ("alacritty", ["-e"]), ("foot", []), ("ghostty", ["-e"]),
             ("wezterm", ["start", "--"]), ("konsole", ["-e"]), ("kgx", ["--"]), ("ptyxis", ["--"]),
             ("gnome-terminal", ["--"]), ("xfce4-terminal", ["-x"]), ("mate-terminal", ["-x"]),
             ("terminator", ["-x"]), ("xterm", ["-e"])]


def _release_asset(repo, name):
    rel = json.loads(core.get(f"https://api.github.com/repos/{repo}/releases/latest", 1) or b"{}")
    for a in rel.get("assets") or []:
        if a.get("name") == name:
            digest = str(a.get("digest") or "")
            return a.get("browser_download_url"), digest[7:] if digest.startswith("sha256:") else None
    raise RuntimeError(f"could not find {name} in the latest release of {repo}")


def _download_verified(repo, name, dest=None):
    url, sha = _release_asset(repo, name)
    if not url or not url.startswith("https://github.com/"):
        raise RuntimeError(f"unexpected download address for {name}")
    if not sha:
        raise RuntimeError(f"GitHub published no checksum for {name}, so it was not run")
    data = core.get(url, 100)
    if not data:
        raise RuntimeError(f"could not download {name}")
    # we never run anything we can't check
    if hashlib.sha256(data).hexdigest() != sha:
        raise RuntimeError(f"{name} does not match its published checksum, so it was not run")
    path = dest or os.path.join(INSTALLERS, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


def terminal():
    pref = os.path.basename(os.environ.get("TERMINAL", "").split()[0]) if os.environ.get("TERMINAL") else ""
    for name, args in sorted(TERMINALS, key=lambda t: t[0] != pref):
        path = shutil.which(name)
        if path:
            return [path] + args
    return None


def _run_in_terminal(title, command, done_message):
    term = terminal()
    if not term:
        raise RuntimeError("no terminal app found. Run this in a terminal yourself: " + command)
    os.makedirs(INSTALLERS, exist_ok=True)
    script = os.path.join(INSTALLERS, "run.sh")
    with open(script, "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\n"
                f"printf '\\033]0;%s\\007' {shlex.quote(title)}\n"
                f"echo {shlex.quote('Stigot: ' + title)}\n"
                f"echo {shlex.quote('Running: ' + command)}\n"
                "echo\n"
                f"{command}\n"
                "code=$?\n"
                "echo\n"
                f"if [ $code -eq 0 ]; then echo {shlex.quote(done_message)}; "
                "else echo \"The installer stopped (code $code).\"; fi\n"
                "read -r -p 'Press Enter to close this window. ' _\n")
    os.chmod(script, 0o700)
    subprocess.Popen(term + ["bash", script], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def millennium_status():
    if themes.millennium()["installed"]:
        return {"possible": False, "reason": "installed"}
    if core.WINDOWS:
        return {"possible": True, "how": "window"}
    if deck.steamos():
        return {"possible": False, "reason": "steamos"}
    root = core.steam_root() or ""
    if "/.var/app/" in root or "/snap/" in root:
        return {"possible": False, "reason": "flatpak"}
    if os.uname().machine != "x86_64":
        return {"possible": False, "reason": "arch"}
    if not terminal():
        return {"possible": False, "reason": "terminal", "command": _millennium_command()}
    return {"possible": True, "how": "terminal", "command": _millennium_command()}


def _millennium_command():
    if os.path.exists("/etc/arch-release"):
        for helper in ("yay", "paru"):
            if shutil.which(helper):
                return f"{helper} -S --needed millennium"
    return f"curl -fsSL {MILLENNIUM_SCRIPT} | bash -s -- --yes"


def decky_status():
    if deck.info()["decky"]:
        return {"possible": False, "reason": "installed"}
    if core.WINDOWS:
        if not core.steam_root():
            return {"possible": False, "reason": "steam"}
        return {"possible": True, "how": "windows"}
    missing = [x for x in ("zenity", "curl", "jq") if not shutil.which(x)]
    if missing:
        return {"possible": False, "reason": "missing", "missing": missing}
    return {"possible": True}


def status():
    return {"millennium": millennium_status(), "decky": decky_status()}


def install_millennium():
    st = millennium_status()
    if not st["possible"]:
        raise RuntimeError({"installed": "Millennium is already installed.",
                            "steamos": "Millennium does not support SteamOS. Use the Game Mode themes instead.",
                            "flatpak": "Millennium does not support the Flatpak or Snap version of Steam.",
                            "arch": "Millennium only runs on x86_64 PCs.",
                            "terminal": "No terminal app found. Run this in a terminal: " + st.get("command", "")
                            }.get(st["reason"], "Millennium cannot be installed here."))
    if core.WINDOWS:
        path = _download_verified(*MILLENNIUM_WIN)
        os.startfile(path)
        core.log("opened the Millennium installer")
    else:
        _run_in_terminal("Installing Millennium", st["command"],
                         "Millennium is installed. Restart Steam to load it.")
        core.log("Millennium install started in a terminal: " + st["command"])
    return {"started": True, "how": st["how"]}


def install_decky():
    st = decky_status()
    if not st["possible"]:
        if st["reason"] == "missing":
            raise RuntimeError("Decky's installer needs these programs: " + ", ".join(st["missing"]))
        raise RuntimeError("Decky Loader is already installed." if st["reason"] == "installed"
                           else "Steam was not found on this PC.")
    if core.WINDOWS:
        return _install_decky_windows()
    deck.check_not_game_mode()
    path = _download_verified(*DECKY)
    subprocess.Popen(["bash", path], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    core.log("Decky Loader installer started")
    return {"started": True}


def _decky_windows_build():
    arm = platform.machine().upper() in ("ARM64", "AARCH64")
    return "PluginLoader-win-arm64-noconsole.exe" if arm else "PluginLoader-win-noconsole.exe"


def add_cef_flag():
    # decky talks to steam over its debug port, and steam only opens it when this empty file exists
    root = core.steam_root()
    if not root:
        raise RuntimeError("Steam was not found on this PC.")
    try:
        open(os.path.join(root, deck.CEF_FLAG), "a").close()
    except OSError:
        raise RuntimeError("Could not write to the Steam folder. Create an empty file named "
                           f"{deck.CEF_FLAG} in {root} yourself, then restart Steam.")
    core.log("added " + deck.CEF_FLAG + " to the Steam folder")
    return {"ok": True}


def _start_decky(exe):
    services = os.path.dirname(exe)
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:STIGOT_LNK);"
          "$s.TargetPath=$env:STIGOT_EXE;$s.WorkingDirectory=$env:STIGOT_DIR;$s.Save()")
    env = dict(os.environ, STIGOT_LNK=os.path.join(core.startup_dir(), DECKY_LNK), STIGOT_EXE=exe, STIGOT_DIR=services)
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env, creationflags=0x08000000)
    subprocess.Popen([exe], cwd=services, creationflags=0x00000008 | 0x00000200)


def _install_decky_windows():
    # same steps people follow by hand: the official build in ~/homebrew/services, the steam flag,
    # and a startup shortcut, since nothing else starts decky on windows
    add_cef_flag()
    exe = os.path.join(deck.decky_home(), "services", deck.LOADER_EXES[0])
    _download_verified(DECKY_WIN, _decky_windows_build(), exe)
    _start_decky(exe)
    core.log("Decky Loader installed and started")
    return {"started": True, "how": "windows"}


def open_developer_settings():
    if not core.WINDOWS:
        raise RuntimeError("Developer Mode is a Windows setting.")
    os.startfile("ms-settings:developers")
    return {"ok": True}
