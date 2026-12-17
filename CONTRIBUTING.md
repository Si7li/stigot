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
