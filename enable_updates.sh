#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
repo="$PWD"
[[ "$repo" =~ ^/[a-zA-Z0-9_./-]+$ ]] || { echo "Unsupported repository path"; exit 1; }
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/tamil-story-update.service" <<EOF
[Unit]
Description=Tamil Story Universe update
[Service]
Type=oneshot
WorkingDirectory=$repo
ExecStart=/bin/bash $repo/update_all.sh
EOF
cat > "$HOME/.config/systemd/user/tamil-story-update.timer" <<'EOF'
[Unit]
Description=Check Tamil Story Universe updates every five minutes
[Timer]
OnCalendar=*:0/5
AccuracySec=10s
Persistent=true
[Install]
WantedBy=timers.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now tamil-story-update.timer
systemctl --user restart tamil-story-update.timer
echo "For updates while logged out, configure loginctl enable-linger for this deployment user."
