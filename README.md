<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img src="assets/logo-light.svg" alt="Stigot" width="480">
  </picture>
</p>

# Stigot

Artwork for your **non-Steam games** and a **theme manager** for Steam, with a
Steam-style control panel that runs in your browser. Works on **Linux** and **Windows**.

- **Automatic artwork:** when you use *Games > Add a Non-Steam Game to My Library*, Steam
  gives the game a blank grey tile. Stigot notices the new shortcut, works out
  which game it is, and downloads its **cover, wide banner, hero image, logo and icon**
  from the official Steam store images. No SteamGridDB account or API key needed.
- **Add games in bulk:** the control panel looks through your game folders (`~/Games` by
  default), finds the right executable in each one, names it after its Steam store page and
  adds the ones you tick to Steam with their artwork. On Linux it also sets the Proton
  version (it preselects the one most of your games use; native Linux apps get none).
- **Control panel:** browse your non-Steam games, fix wrong matches by picking the right
  game, remove artwork, and change settings.
- **Manage games:** rename games (games added by hand show up as `Game.exe`: *Fix names*
  gives them their Steam store names in one go), remove a game from Steam (its files stay
  on disk), clean up every shortcut whose game is gone in one go (*Missing files*), and
  change the Proton version of any game. Select several games (Ctrl+click, Shift+click,
  Ctrl+A or the *Select* button) to rename or remove them or change their Proton together,
  with a single Steam restart. Settings also set the default Proton version for new games,
  the page Steam opens on (Store, Library, News...) and Steam's own language.
- **Steam themes:** browse the [Millennium](https://steambrew.app) theme library and
  community themes from GitHub, install themes and switch between them in one click. The
  control panel takes on the colours of the theme you apply. For Big Picture and the Steam
  Deck's Game Mode there are [deckthemes.com](https://deckthemes.com) themes through
  Decky Loader and CSS Loader, on Linux and Windows.
- **Languages:** the control panel is in English, French, Arabic (right to left), Spanish
  and German, and follows Steam's language unless you pick one in Settings. Translations
  live in `web/i18n.js`, one row per text: corrections from native speakers are welcome.
- **Steam Deck:** Game Mode themes from [deckthemes.com](https://deckthemes.com) for CSS
  Loader, games on the SD card, and a guard that never restarts Steam in Game Mode.

## Screenshots

![Library of non-Steam games with their artwork](assets/screenshots/library-2.webp)

| Game page: artwork, name, Proton | Add games from your folders |
|---|---|
| ![Game page](assets/screenshots/game-2.webp) | ![Add games](assets/screenshots/add-2.webp) |
| **Fix names: Steam store names in one go** | **Steam themes** |
| ![Rename games](assets/screenshots/rename-2.webp) | ![Themes](assets/screenshots/themes-2.webp) |

## Install

The panel tells you when a new version is out (Settings > Stigot, where you can also turn
that off). Updating keeps your settings.

### Windows

**[Download Stigot-Setup.exe](../../releases/latest/download/Stigot-Setup.exe)** and run it.
It brings its own Python, so there is nothing else to install, and it needs no administrator
rights. Then open **Stigot** from the Start menu. Uninstall it from *Settings > Apps*.

Windows may say *"Windows protected your PC"*, because the installer is not code-signed
(signing certificates cost money). Click **More info > Run anyway**.

To update, run the new `Stigot-Setup.exe`.

### Arch Linux

Stigot is not on the AUR yet (new AUR accounts are paused for now). Until then, build the
same package from this repository:

```sh
git clone https://github.com/Si7li/stigot.git
cd stigot/packaging/aur
makepkg -si
```

Then open **Stigot** from your app menu, or run `stigot-ui`. The first time it opens, it
turns on automatic artwork for your user. To update, `git pull` in the `stigot` folder and
run `makepkg -si` again in `packaging/aur`.

### Other Linux distributions

Needs Python 3 and systemd (almost every distribution has both).
**[Download stigot.zip](../../releases/latest/download/stigot.zip)**, extract it, open a
terminal in the extracted `stigot` folder and run:

```sh
bash linux/install.sh
```

Then open **Stigot** from your app menu, or run `stigot-ui`. You only install once: new
Steam accounts, and Steam itself if you install it later, are picked up automatically.
To update, download the new zip and run the installer again. Uninstall with
`bash linux/uninstall.sh`.

The zip also works on Windows if you already have Python: double-click
`windows\install.bat` (uninstall with `windows\uninstall.bat`).

### Themes need Millennium

Themes are injected into Steam by [Millennium](https://docs.steambrew.app/users/getting-started/installation),
a free open-source mod loader. Install it once (Arch: `yay -S millennium`, Windows:
the Millennium installer), start Steam, and the Themes tab becomes active.
Flatpak and Snap versions of Steam are not supported by Millennium.

### Big Picture themes on Windows

Decky Loader has Windows builds now, so CSS Loader themes work in Big Picture there too.
Pick *Both* or *Decky Loader* under Settings > Themes, then click **Install Decky Loader**
on the Themes tab. Stigot downloads Decky's official Windows build into
`%USERPROFILE%\homebrew\services`, checks it against its published checksum, starts it at
login, and creates the empty `.cef-enable-remote-debugging` file in the Steam folder that
Decky needs to reach Steam. Then restart Steam, open Big Picture, press Ctrl+2 and get
CSS Loader from Decky's store.

CSS Loader also needs Windows **Developer Mode** (Windows Settings, *For developers* page) to
link its themes into Steam, otherwise themes with their own pictures or fonts look broken.
The Themes tab tells you when it is off. Decky on Windows is new, so expect a rough edge
or two.

### Steam Deck

Not tested on real Deck hardware yet: it should work, and reports are welcome. SteamOS is
Linux, so use the Linux install from **Desktop Mode** (it only writes to your home folder,
so it survives SteamOS updates).

- **Artwork and Add games** work as on any Linux PC. Use the panel in Desktop Mode: adding
  games restarts Steam, and in Game Mode that would end your session, so the panel refuses
  to while Game Mode is running. The games then show up in Game Mode under *Non-Steam*.
- **SD card:** a `Games` folder at the top of an SD card or another drive is found
  automatically (`/run/media/...`).
- **Game Mode themes:** Millennium themes only change Steam in Desktop Mode. For Game Mode,
  install [Decky Loader](https://decky.xyz) and its **CSS Loader** plugin. The Themes tab
  then shows the [deckthemes.com](https://deckthemes.com) library: install themes there,
  then switch them on in Game Mode (*... button > CSS Loader*), where their options are too.

## How it works

| | Linux | Windows |
|---|---|---|
| Artwork trigger | systemd path unit: the script only runs when Steam saves `shortcuts.vdf` (or a new Steam account appears), nothing stays in the background | small background process started at login, checks the file every 3 seconds |
| Notification | `notify-send` | Windows toast |
| Settings and log | `~/.cache/stigot/` | `%LOCALAPPDATA%\stigot\` |
| Millennium config | `~/.config/millennium/config.json` | `<Steam>\millennium\config\config.json` |

**Matching:** the game name comes from the shortcut name or its folder (tags such as
`-SteamRIP` or `[Repack]` are stripped and folders like `bin` or `x64` are skipped), then
it is looked up with the Steam store search.

**Themes:** the library is the official
[Millennium ThemeDatabase](https://github.com/SteamClientHomebrew/ThemeDatabase). Installing
a theme downloads its GitHub repository into `<Steam>/millennium/themes/`. Applying one sets
`themes.activeTheme` in Millennium's config and restarts Steam, because Millennium reads
its config at startup. Themes marked **Runs scripts** execute JavaScript inside Steam,
where you are logged in: only install those from authors you trust.

**Adding games:** Steam rewrites `shortcuts.vdf` and `config.vdf` when it exits, so the
panel downloads the artwork first, then closes Steam, adds the games to `shortcuts.vdf`
(keeping every existing entry byte for byte; a backup is saved as
`shortcuts.vdf.stigot.bak`), adds the Proton choice to `CompatToolMapping` in
`config.vdf`, and starts Steam again. Games whose executable is already in Steam are not
offered again. Renaming, removing games and changing Proton work the same way: Steam closes, the
files are edited (with the same backups) and Steam starts again.

**Community themes:** below the official library, the Themes tab can also list Millennium
themes found on GitHub (by topic and keyword search, plus a short built-in list of known
themes that are not tagged). They load only when you click **Show community themes**, are
sorted by stars, and are marked **Not reviewed**: nobody has checked them, so the panel asks
before installing one. Empty templates, forks and archived repositories are left out. You can
also paste any GitHub link into **Install from link**. The list is cached for 12 hours.
Without a GitHub login the search is limited to 10 requests a minute; set `GITHUB_TOKEN` to
raise that.

**Control panel security:** the server listens on `127.0.0.1` only, rejects requests with a
foreign `Host` header, and requires a random per-session token on every API call, so other
websites cannot use it. It stops by itself 10 minutes after you close the tab.

## Command line

```sh
python3 stigot.py                  # fetch art for shortcuts that have none, once
python3 stigot.py --watch          # keep running and react to changes
python3 stigot.py --dry-run --all  # show what every shortcut would match, change nothing
python3 stigot_ui.py               # open the control panel
```

## Project layout

```
stigot.py          artwork: Steam paths, shortcut parsing, matching, downloading, watcher
stigot_themes.py   Millennium themes and Steam restart
stigot_games.py    add, remove and manage games (shortcuts.vdf, Proton, start page)
stigot_deck.py     Steam Deck: Game Mode check, SD card folders, CSS Loader themes
stigot_setup.py    one-click installs of Millennium and Decky Loader, with their official installers
stigot_ui.py       local web server for the control panel
web/               control panel (plain HTML, CSS and JavaScript, no build step)
linux/  windows/   installers for the zip
packaging/         AUR package and Windows setup (Stigot-Setup.exe)
assets/            logos (logos/: the originals) and screenshots shown in this README
```

## Contributing

Fixes, new features and translations are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Credits

Logo by [@eyachouaieb](https://www.instagram.com/eyachouaieb/).

## License

Copyright (C) 2026 Stigot contributors.

Stigot is free software under the [GNU General Public License v3.0 or later](LICENSE). You
can use, change and share it. If you share a changed version, you must publish its source
code under the same license.

Themes and artwork that Stigot downloads (from the Steam store, the Millennium theme
library, GitHub and deckthemes.com) are not part of Stigot and keep their authors' own
licenses.

Stigot is not affiliated with Valve or the Millennium project. Steam is a trademark of Valve
Corporation.
