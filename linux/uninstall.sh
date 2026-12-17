#!/usr/bin/env bash
# Stigot uninstaller for Linux. Artwork and themes already installed stay in Steam.
set -uo pipefail

units="$HOME/.config/systemd/user"
systemctl --user disable --now stigot.path 2>/dev/null
pkill -f 'stigot/stigot_ui.py' 2>/dev/null
rm -f "$units/stigot.path" "$units/stigot.service" \
      "$HOME/.local/bin/stigot" "$HOME/.local/bin/stigot-ui" \
      "$HOME/.local/share/applications/stigot.desktop"
rm -rf "$HOME/.local/share/stigot" "$HOME/.cache/stigot"
systemctl --user daemon-reload
echo "Stigot has been removed. Artwork and themes already installed stay in Steam."
