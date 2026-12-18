# Contributing to Stigot

Thanks for helping. Changes are made through pull requests on this repository, so they
reach everyone who uses Stigot.

## Sending a change

1. Fork the repository and create a branch for your change.
2. Make the change and test it on your own Steam install (Linux, Windows or Steam Deck).
   Say in the pull request what you tested and where.
3. Open a pull request with a short description of what it does and why.

Small, focused pull requests are easier to review than large ones. For a big change, open
an issue first so we can agree on the approach.

## Translations

All control panel texts live in `web/i18n.js`, one row per text:
`[English, French, Arabic, Spanish, German]`.

- To fix a translation, edit its cell and keep any `{placeholders}` exactly as they are.
- To add a language, add a column to every row, then add the language to `LANGS` (and
  to `STEAM_TO_PANEL` if Steam has it) in `web/app.js` and to the allowed list in
  `stigot_ui.py`.

## Code style

- Python uses only the standard library: no new dependencies.
- The control panel is plain HTML, CSS and JavaScript with no build step.
- Anything that edits Steam's files must make a backup first and must not restart Steam
  in Game Mode on a Steam Deck.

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

**Adding games:** Steam rewrites `shortcuts.vdf` and `config.vdf` when it exits, so the
panel downloads the artwork first, then closes Steam, adds the games to `shortcuts.vdf`
(keeping every existing entry byte for byte; a backup is saved as
`shortcuts.vdf.stigot.bak`), adds the Proton choice to `CompatToolMapping` in
`config.vdf`, and starts Steam again. Renaming, removing games and changing Proton work
the same way. In Game Mode on a Steam Deck the panel refuses, because restarting Steam
there would end the session.

**Themes:** the library is the official
[Millennium ThemeDatabase](https://github.com/SteamClientHomebrew/ThemeDatabase). Installing
a theme downloads its GitHub repository into `<Steam>/millennium/themes/`. Applying one sets
`themes.activeTheme` in Millennium's config and restarts Steam, because Millennium reads
its config at startup.

**Community themes:** Millennium themes found on GitHub (by topic and keyword search, plus a
short built-in list of known themes that are not tagged), sorted by stars and marked **Not
reviewed**. Empty templates, forks and archived repositories are left out. The list is
cached for 12 hours. Without a GitHub login the search is limited to 10 requests a minute;
set `GITHUB_TOKEN` to raise that.

**Decky on Windows:** the install button downloads Decky's official Windows build into
`%USERPROFILE%\homebrew\services`, checks it against its published checksum, starts it at
login, and creates the empty `.cef-enable-remote-debugging` file in the Steam folder.
CSS Loader also needs Windows **Developer Mode** to link its themes into Steam; the Themes
tab says when it is off.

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

The zip also installs on Windows if you already have Python: `windows\install.bat`
(uninstall with `windows\uninstall.bat`). On Linux, uninstall with `bash linux/uninstall.sh`.

## Project layout

```
stigot.py          artwork: Steam paths, shortcut parsing, matching, downloading, watcher
stigot_themes.py   Millennium themes and Steam restart
stigot_games.py    add, remove and manage games (shortcuts.vdf, Proton, start page)
stigot_deck.py     Steam Deck and Decky: Game Mode check, SD card folders, CSS Loader themes
stigot_setup.py    one-click installs of Millennium and Decky Loader, with their official installers
stigot_ui.py       local web server for the control panel
web/               control panel (plain HTML, CSS and JavaScript, no build step)
linux/  windows/   installers for the zip
packaging/         AUR package and Windows setup (Stigot-Setup.exe)
assets/            logos (logos/: the originals) and screenshots shown in the README
```

## Releases (maintainers)

1. Set the new number in `stigot.py` (`VERSION = "1.1.0"`), commit and push.
2. Tag that commit and push the tag:

   ```sh
   git tag v1.1.0
   git push origin v1.1.0
   ```

   GitHub then checks that the tag matches `VERSION`, publishes the release with
   `stigot.zip`, and adds `Stigot-Setup.exe` built on Windows. Only committed files go in
   (`git archive`). Files marked `export-ignore` in `.gitattributes` are left out.

   To try `Stigot-Setup.exe` before a release: Actions tab > **Windows setup** > **Run
   workflow**. The exe is then under *Artifacts* at the bottom of the run's page.

3. Update the AUR package, from a clone of `ssh://aur@aur.archlinux.org/stigot.git` with
   the files of `packaging/aur/` copied in:

   ```sh
   # set pkgver=1.1.0 and pkgrel=1 in PKGBUILD, then:
   updpkgsums                          # checksum of the new release
   makepkg --printsrcinfo > .SRCINFO
   makepkg -si                         # test it
   git commit -am "Update to 1.1.0" && git push
   ```

   Copy the updated `PKGBUILD` and `.SRCINFO` back to `packaging/aur/` too.

## License

By sending a pull request, you agree that your contribution is licensed under the
[GNU General Public License v3.0 or later](LICENSE), like the rest of Stigot.
