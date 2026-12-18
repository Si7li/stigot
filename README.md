<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img src="assets/logo-light.svg" alt="Stigot" width="480">
  </picture>
</p>

# Stigot

Artwork for your **non-Steam games** and a **theme manager** for Steam, in a Steam-style
panel that opens in your browser. Works on **Linux**, **Windows** and the **Steam Deck**.

- **Automatic artwork:** add a non-Steam game and Stigot gives it its cover, banner, hero,
  logo and icon from the Steam store. No account or API key needed.
- **Add games in bulk:** point it at your games folder, tick the games, done. Proton is set
  for you on Linux.
- **Manage games:** rename, remove, fix wrong matches and change Proton, one game or many
  at once.
- **Themes:** install and switch [Millennium](https://steambrew.app) themes in one click,
  and [deckthemes.com](https://deckthemes.com) themes for Big Picture and the Deck.
- **5 languages:** English, French, Arabic, Spanish and German.

## Screenshots

![Library of non-Steam games with their artwork](assets/screenshots/library-2.webp)

| Game page: artwork, name, Proton | Add games from your folders |
|---|---|
| ![Game page](assets/screenshots/game-2.webp) | ![Add games](assets/screenshots/add-2.webp) |
| **Fix names: Steam store names in one go** | **Steam themes** |
| ![Rename games](assets/screenshots/rename-2.webp) | ![Themes](assets/screenshots/themes-2.webp) |

## Install

### Windows

**[Download Stigot-Setup.exe](../../releases/latest/download/Stigot-Setup.exe)** and run it,
then open **Stigot** from the Start menu. Nothing else to install.

If Windows says *"Windows protected your PC"*, click **More info > Run anyway** (the
installer isn't code-signed, certificates cost money).

### Arch Linux

```sh
git clone https://github.com/Si7li/stigot.git
cd stigot/packaging/aur
makepkg -si
```

### Other Linux (and Steam Deck)

**[Download stigot.zip](../../releases/latest/download/stigot.zip)**, extract it, and in
the `stigot` folder run:

```sh
bash linux/install.sh
```

On the Deck, do this from Desktop Mode.

Then open **Stigot** from your app menu. It tells you when an update is out.

## Themes

- **Desktop Steam:** needs [Millennium](https://docs.steambrew.app/users/getting-started/installation).
  The Themes tab can install it for you (on Arch: `yay -S millennium`). Flatpak and Snap
  Steam are not supported.
- **Big Picture and Steam Deck Game Mode:** needs Decky Loader with CSS Loader. The Themes
  tab can install Decky too. On Windows, choose *Decky Loader* or *Both* in
  Settings > Themes first.

Themes marked **Runs scripts** run code inside Steam, so only install those from authors
you trust.

## Contributing

Fixes, features and translations are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md),
which also explains how Stigot works under the hood.

## Credits

Logo by [@eyachouaieb](https://www.instagram.com/eyachouaieb/).

## License

[GPL-3.0-or-later](LICENSE). Copyright (C) 2026 Stigot contributors.

Themes and artwork that Stigot downloads keep their authors' own licenses. Stigot is not
affiliated with Valve or the Millennium project.
