"""One-click installs of the tools Stigot's themes need, each with its project's own official
installer, so nobody has to find and download them by hand:

- Millennium (Steam themes on a PC). Windows: its signed installer, MillenniumInstaller-Windows.exe,
  downloaded from its latest GitHub release and opened (the user clicks Install in it). Linux: its
  official install script (https://steambrew.app/install.sh), or the AUR package on Arch, run in a
  terminal window, because it asks for the user's password with sudo.
- Decky Loader (Game Mode themes on a Steam Deck): its official installer script, which asks for the
  password in its own windows (zenity) and handles a Deck that has no password yet.

Installers are only taken from the latest release of the project's own GitHub repository and must
match the SHA-256 that GitHub publishes for them, or they are not run.
"""
import hashlib, json, os, shlex, shutil, subprocess

import stigot as core
import stigot_deck as deck
import stigot_themes as themes

MILLENNIUM_SCRIPT = "https://steambrew.app/install.sh"   # redirects to Millennium's scripts/install.sh
MILLENNIUM_WIN = ("SteamClientHomebrew/Installer", "MillenniumInstaller-Windows.exe")
DECKY = ("SteamDeckHomebrew/decky-installer", "user_install_script.sh")
INSTALLERS = os.path.join(core.DATA_DIR, "installers")

# Terminal apps and how each one runs a command (the command follows these arguments).
TERMINALS = [("xdg-terminal-exec", []), ("kitty", []), ("alacritty", ["-e"]), ("foot", []), ("ghostty", ["-e"]),
             ("wezterm", ["start", "--"]), ("konsole", ["-e"]), ("kgx", ["--"]), ("ptyxis", ["--"]),
             ("gnome-terminal", ["--"]), ("xfce4-terminal", ["-x"]), ("mate-terminal", ["-x"]),
             ("terminator", ["-x"]), ("xterm", ["-e"])]
# real terminal apps come before gnome-terminal, which some desktops (HyDE) replace with a script


# ---------------------------------------------------------------- helpers

def _release_asset(repo, name):
    """(download URL, SHA-256) of a file in the latest release of a GitHub repository."""
    rel = json.loads(core.get(f"https://api.github.com/repos/{repo}/releases/latest", 1) or b"{}")
    for a in rel.get("assets") or []:
        if a.get("name") == name:
            digest = str(a.get("digest") or "")
            return a.get("browser_download_url"), digest[7:] if digest.startswith("sha256:") else None
    raise RuntimeError(f"could not find {name} in the latest release of {repo}")


def _download_verified(repo, name):
    """Download a release file, check it against GitHub's checksum, and save it. Returns its path."""
    url, sha = _release_asset(repo, name)
    if not url or not url.startswith("https://github.com/"):
        raise RuntimeError(f"unexpected download address for {name}")
    if not sha:
        raise RuntimeError(f"GitHub published no checksum for {name}, so it was not run")
    data = core.get(url, 100)
    if not data:
        raise RuntimeError(f"could not download {name}")
    if hashlib.sha256(data).hexdigest() != sha:
        raise RuntimeError(f"{name} does not match its published checksum, so it was not run")
    os.makedirs(INSTALLERS, exist_ok=True)
    path = os.path.join(INSTALLERS, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


def terminal():
    """A terminal app to run a command in, as [program, arguments...], or None."""
    pref = os.path.basename(os.environ.get("TERMINAL", "").split()[0]) if os.environ.get("TERMINAL") else ""
    for name, args in sorted(TERMINALS, key=lambda t: t[0] != pref):
        path = shutil.which(name)
        if path:
            return [path] + args
    return None


def _run_in_terminal(title, command, done_message):
    """Open a terminal window that shows and runs `command`, then waits for Enter."""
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


# ---------------------------------------------------------------- what can be installed here

def millennium_status():
    """Whether the Install Millennium button can work on this PC, and if not, why."""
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
    # Arch: the AUR package, which Millennium supports officially; elsewhere its install script
    if os.path.exists("/etc/arch-release"):
        for helper in ("yay", "paru"):
            if shutil.which(helper):
                return f"{helper} -S --needed millennium"
    return f"curl -fsSL {MILLENNIUM_SCRIPT} | bash -s -- --yes"


def decky_status():
    if core.WINDOWS:
        return {"possible": False, "reason": "windows"}
    if deck.info()["decky"]:
        return {"possible": False, "reason": "installed"}
    missing = [x for x in ("zenity", "curl", "jq") if not shutil.which(x)]
    if missing:
        return {"possible": False, "reason": "missing", "missing": missing}
    return {"possible": True}


def status():
    return {"millennium": millennium_status(), "decky": decky_status()}


# ---------------------------------------------------------------- installing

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
        os.startfile(path)   # its window opens; Windows may ask for permission first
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
                           else "Decky Loader is for Linux and the Steam Deck.")
    deck.check_not_game_mode()   # its windows would not show in Game Mode
    path = _download_verified(*DECKY)
    subprocess.Popen(["bash", path], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    core.log("Decky Loader installer started")
    return {"started": True}
