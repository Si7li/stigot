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

Push a version tag and GitHub builds `stigot.zip` and publishes the release:

```sh
git tag v1.0.0
git push origin v1.0.0
```

The zip is made with `git archive`, so only committed files go in it. Files marked
`export-ignore` in `.gitattributes` are left out.

## License

By sending a pull request, you agree that your contribution is licensed under the
[GNU General Public License v3.0 or later](LICENSE), like the rest of Stigot.
