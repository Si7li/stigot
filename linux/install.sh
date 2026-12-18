#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
app="$HOME/.local/share/stigot"
bin="$HOME/.local/bin"
units="$HOME/.config/systemd/user"

command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
command -v systemctl >/dev/null || { echo "systemd is required" >&2; exit 1; }

mkdir -p "$app/web" "$bin" "$units" "$HOME/.local/share/applications"
install -m644 "$repo"/stigot.py "$repo"/stigot_themes.py "$repo"/stigot_games.py "$repo"/stigot_deck.py "$repo"/stigot_setup.py "$repo"/stigot_ui.py "$app/"
install -m644 "$repo"/web/* "$app/web/"

cat > "$bin/stigot" <<EOF
#!/bin/sh
exec python3 -I "$app/stigot.py" "\$@"
EOF
cat > "$bin/stigot-ui" <<EOF
#!/bin/sh
exec python3 -I "$app/stigot_ui.py" "\$@"
EOF
chmod 755 "$bin/stigot" "$bin/stigot-ui"

cat > "$HOME/.local/share/applications/stigot.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Stigot
Comment=Artwork for non-Steam games and Steam themes
Exec=python3 -I "$app/stigot_ui.py"
Icon=$app/web/icon.svg
Terminal=false
Categories=Game;
EOF

python3 -I "$app/stigot.py" --sync-units
# systemd only starts stigot when steam saves its shortcuts, nothing sits in the background
systemctl --user daemon-reload
systemctl --user enable stigot.path >/dev/null 2>&1
systemctl --user restart stigot.path
echo "Automatic artwork is on. Watching:"
python3 -I "$app/stigot.py" --list-files | sed 's/^/  /'

echo
echo "Stigot is installed."
echo "Open the control panel from your app menu (Stigot) or run: stigot-ui"
