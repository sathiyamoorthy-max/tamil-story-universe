#!/usr/bin/env bash
# Called under the controller's exclusive lock after active deployment verification.
set -euo pipefail
umask 077
unset CDPATH PYTHONHOME PYTHONPATH VIRTUAL_ENV
export PIP_CONFIG_FILE=/dev/null
app=$1
target=$2
[[ $target == a524946ad2b55a680a96bb6d2abeba2cabfef8a7 ]]
[[ $(git -C "$app" rev-parse "$target^{commit}") == "$target" ]]
dest="$HOME/.local/state/tsu-history"
unit=tsu-history.service
unitdir="$HOME/.config/systemd/user"
venv="$dest/telethon-1.42.0"
py="$venv/bin/python"
reader="$dest/reader-$target.py"
die() { echo "HOLD $1" >&2; exit 1; }
# No overwrite of another unit. Do not change host, Docker or user login policies.
[[ -t 0 && -t 1 && $EUID -ne 0 && $(uname -m) == aarch64 ]] || die 'Interactive Oracle user required'
[[ $(loginctl show-user "$(id -un)" --property=Linger --value) == yes ]] || die 'User service requires authorized systemd linger'
systemctl --user show-environment >/dev/null || die 'User systemd unavailable'
[[ ! -L $dest ]] || die 'Check history directory'
mkdir -pm 700 "$dest"
[[ -O $dest && $(stat -c %a "$dest") == 700 && $(realpath "$dest") == "$dest" ]] || die 'Check history owner and permissions'
mkdir -p "$unitdir"
[[ -O $unitdir && ! -L $unitdir && $(realpath "$unitdir") == "$unitdir" ]]
file="$unitdir/$unit"
[[ ! -L $file && ! -L $reader && ! -L $venv ]] || die 'Unexpected symlink'
if [[ -e $file ]]; then
  [[ -O $file && -f $file ]] || die 'Unrecognized unit'
else
  if systemctl --user cat "$unit" >/dev/null 2>&1; then die 'Another history unit exists'; fi
fi
blob=$(git -C "$app" rev-parse "$target:history_reader.py")
if [[ ! -e $reader ]]; then
  tmp=$(mktemp "$dest/.reader-XXXXXXXX")
  git -C "$app" cat-file blob "$blob" > "$tmp"
  mv -nT "$tmp" "$reader"
fi
[[ -f $reader && -O $reader && $(git -C "$app" hash-object --no-filters "$reader") == "$blob" ]] || die 'Reader source mismatch'
tmp=$(mktemp "$dest/.unit-XXXXXXXX")
trap 'unlink "$tmp" 2>/dev/null || true' EXIT
cat > "$tmp" <<UNIT
[Unit]
Description=TSU authorized history metadata
StartLimitIntervalSec=0

[Service]
Type=simple
UMask=0077
WorkingDirectory=%h/.local/state/tsu-history
ExecStart="%h/.local/state/tsu-history/telethon-1.42.0/bin/python" -I -B "%h/.local/state/tsu-history/reader-$target.py" --run
Restart=on-failure
RestartSec=60
MemoryMax=256M
CPUQuota=20%
NoNewPrivileges=true
LimitCORE=0
StandardInput=null
StandardOutput=null
StandardError=journal

[Install]
WantedBy=default.target
UNIT
if [[ $3 == RECOUNT ]]; then
  [[ -f $file && -x $py && $4 =~ ^[a-f0-9]{64}$ ]] && cmp -s "$tmp" "$file" || die 'Install the authorized reader first'
  [[ $(systemctl --user show -p FragmentPath --value "$unit") == "$file" &&
     -z $(systemctl --user show -p DropInPaths --value "$unit") ]] || die 'Review systemd overrides'
  systemctl --user is-active --quiet "$unit" || die 'History reader must be active'
  ulimit -c 0
  "$py" -I -B "$(dirname "$0")/history_recount.py" "$reader" "$4"
  exit 0
fi
[[ $3 == HISTORY ]]
if [[ -e $file ]]; then
  cmp -s "$tmp" "$file" || die 'History unit differs. Review existing configuration.'
  if systemctl --user is-active --quiet "$unit"; then
    echo 'History reader already running. Inspect channel checkpoints in /channels.'
    exit 0
  fi
fi
[[ $(df -Pm "$dest" | awk 'END{print $4}') -ge 2304 ]] || die 'Reserve at least 2304 MiB'
[[ ! -e "$venv" || ( -d "$venv" && -O "$venv" && $(stat -c %a "$venv") == 700 ) ]]
/usr/bin/python3 -I -m venv "$venv" || die 'Ubuntu python3-venv required'
bash "$(dirname "$0")/reader-deps.sh" "$py"
# Reader prompts through getpass on this SSH terminal only. Never log in via chat.
ulimit -c 0
"$py" -I -B "$reader" --login
if [[ ! -e $file ]]; then
  staged=$(mktemp "$unitdir/.tsu-history-XXXXXXXX")
  cat "$tmp" > "$staged"
  mv -nT "$staged" "$file"
fi
cmp -s "$tmp" "$file"
systemctl --user daemon-reload
[[ $(systemctl --user show -p FragmentPath --value "$unit") == "$file" &&
   -z $(systemctl --user show -p DropInPaths --value "$unit") ]] || die 'Review systemd overrides'
systemctl --user enable --now "$unit"
sleep 5
systemctl --user is-active --quiet "$unit" || die 'Check reader service and authorization'
echo 'Reader started. Check progress in /channels. A running process alone does not verify the inventory.'
