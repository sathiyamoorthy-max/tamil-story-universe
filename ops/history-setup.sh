#!/usr/bin/env bash
# Run only after verifying the active controller or an independent Compose deployment.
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
# Never overwrite another unit. Linger requires explicit interactive consent.
[[ -t 0 && -t 1 && $EUID -ne 0 && $(uname -m) == aarch64 ]] || die 'Interactive Oracle user required'
user=$(id -un)
if [[ $(loginctl show-user "$user" --property=Linger --value) != yes ]]; then
  [[ $3 == COMPOSE ]] || die 'User service requires authorized systemd linger'
  echo 'SSH துண்டிக்கப்பட்ட பிறகும் இந்த Linux பயனரின் systemd சேவைகள் தொடர அனுமதி தேவை.'
  read -r -p 'இந்த பயனருக்கு அனுமதித்தால் மட்டும் LINGER என உள்ளிடவும் > ' permission
  [[ $permission == LINGER ]] || die 'No login policy changed'
  loginctl enable-linger "$user" || sudo loginctl enable-linger "$user"
  [[ $(loginctl show-user "$user" --property=Linger --value) == yes ]] || die 'Check user systemd linger'
fi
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
launcher="$reader"
entry="%h/.local/state/tsu-history/reader-$target.py"
if [[ $3 == COMPOSE ]]; then
  tools=$(cd -P -- "$(dirname "$0")" && pwd)
  ctl=$(basename "$(dirname "$tools")")
  [[ $ctl =~ ^[a-f0-9]{40}$ && $tools == "$HOME/.local/state/tsu-same-bot/tools/$ctl/ops" ]]
  launcher="$tools/compose_history.py"
  entry="%h/.local/state/tsu-same-bot/tools/$ctl/ops/compose_history.py"
fi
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
ExecStart="%h/.local/state/tsu-history/telethon-1.42.0/bin/python" -I -B "$entry" --run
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
[[ $3 == HISTORY || $3 == COMPOSE ]]
if [[ -e $file ]]; then
  cmp -s "$tmp" "$file" || die 'History unit differs. Review existing configuration.'
  if systemctl --user is-active --quiet "$unit"; then
    [[ $(systemctl --user show -p FragmentPath --value "$unit") == "$file" &&
       -z $(systemctl --user show -p DropInPaths --value "$unit") ]] || die 'Review systemd overrides'
    echo 'History reader already running. Inspect channel checkpoints in /channels.'
    exit 0
  fi
fi
[[ $(df -Pm "$dest" | awk 'END{print $4}') -ge 2304 ]] || die 'Reserve at least 2304 MiB'
[[ ! -e "$venv" || ( -d "$venv" && -O "$venv" && $(stat -c %a "$venv") == 700 ) ]]
if /usr/bin/python3 -I -B -c 'import ensurepip' 2>/dev/null; then
  /usr/bin/python3 -I -m venv "$venv"
else
  # Ubuntu minimal often omits ensurepip. No system package upgrade or native build.
  /usr/bin/python3 -I -m venv --without-pip "$venv" || die 'Ubuntu python3-venv required'
  "$py" -I -B - <<'PYBOOT'
import hashlib, pathlib, sys, importlib.util, urllib.request, zipfile, io
if sys.prefix==sys.base_prefix:raise RuntimeError()
if not importlib.util.find_spec("pip"):
    url="https://files.pythonhosted.org/packages/44/3c/d717024885424591d5376220b5e836c2d5293ce2011523c9de23ff7bf068/pip-25.3-py3-none-any.whl"
    with urllib.request.urlopen(url,timeout=45) as response:data=response.read(3*1024*1024)
    if hashlib.sha256(data).hexdigest()!="9655943313a94722b7774661c21049070f6bbb0a1516bf02f7c8d5d9201514cd":
        raise RuntimeError("pip wheel integrity")
    import sysconfig
    base=pathlib.Path(sysconfig.get_path("purelib")).resolve()
    if not base.is_relative_to(pathlib.Path(sys.prefix).resolve()):raise RuntimeError()
    with zipfile.ZipFile(io.BytesIO(data)) as wheel:wheel.extractall(base)
PYBOOT
fi
bash "$(dirname "$0")/reader-deps.sh" "$py"
# Reader prompts through getpass on this SSH terminal only. Never log in via chat.
ulimit -c 0
"$py" -I -B "$launcher" --login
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
