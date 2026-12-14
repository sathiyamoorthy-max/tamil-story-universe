#!/usr/bin/env bash
# Invoked from the exact reviewed Git object. Do not source the production .env.
set -euo pipefail
umask 077
unset CDPATH PYTHONPATH PYTHONHOME
export GIT_NO_REPLACE_OBJECTS=1 GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND='ssh -o BatchMode=yes -o StrictHostKeyChecking=yes'
app=$(cd -- "$1" && pwd -P)
ctl=$2
[[ $ctl =~ ^[0-9a-f]{40}$ && $(git -C "$app" rev-parse "$ctl^{commit}") == "$ctl" ]]
[[ $(git -C "$app" rev-parse --show-toplevel) == "$app" ]]
origin=$(git -C "$app" remote get-url origin)
case "${origin%.git}" in
  https://github.com/sathiyamoorthy-max/tamil-story-universe|git@github.com:sathiyamoorthy-max/tamil-story-universe) ;;
  *) echo 'தவறான GitHub repository. நிறுத்தப்பட்டது.' >&2; exit 1 ;;
esac
state="$HOME/.local/state/tsu-same-bot"
for dir in "$state" "$state/tools" "$state/tools/$ctl" "$state/tools/$ctl/ops"; do
  [[ ! -L "$dir" ]]
  mkdir -p -m 700 "$dir"
  [[ -O "$dir" && $(stat -c %a "$dir") == 700 ]]
done
base="$state/tools/$ctl/ops"
for file in release.py window.py oracle.sh history-setup.sh history_report.py history_recount.py reader-deps.sh compose_history.py compose_probe.py; do
  hash=$(git -C "$app" rev-parse "$ctl:ops/$file")
  path="$base/$file"
  [[ ! -L "$path" ]]
  if [[ ! -e "$path" ]]; then
    tmp=$(mktemp "$base/.install-XXXXXXXX")
    git -C "$app" cat-file blob "$hash" > "$tmp"
    [[ $(git -C "$app" hash-object --no-filters "$tmp") == "$hash" ]]
    mv -nT "$tmp" "$path"
  fi
  [[ -O "$path" && -f "$path" && $(git -C "$app" hash-object --no-filters "$path") == "$hash" ]]
done
profile=${4:-web}
case "$profile" in
  bot-only|web) ;;
  *) echo 'Unknown release profile' >&2; exit 1 ;;
esac
mode=${3:-}
if [[ -z "$mode" ]]; then
  echo 'Enter அல்லது check = முன்சோதனை மட்டும். window = அனுமதிக்கப்பட்ட பராமரிப்புச் சோதனை.'
  echo 'status = சேவை நிலை. recover = இடைநிறுத்த மீட்பு. approve / rollback = தனி அனுமதி பெற்ற பின் மட்டும்.'
  read -r -p 'தேர்வு [check] > ' mode
  mode=${mode:-check}
fi
case "$mode" in
  compose-history)
    [[ $profile == bot-only && $5 =~ ^-100[1-9][0-9]{0,12}$ ]]
    ulimit -c 0
    exec /usr/bin/python3 -I -B "$base/compose_history.py" setup "$app" "$5" ;;
  next|check|prepare|diagnose|window|approve|recover|rollback|status) ;;
  promote) [[ $GITHUB_SHA == "$ctl" && $GITHUB_ACTIONS == true ]] ;;
  *) echo 'அறியப்படாத கட்டளை.' >&2; exit 1 ;;
esac
echo "Controller $ctl · $profile"
echo "Offline recovery: bash '$base/oracle.sh' '$app' '$ctl' recover '$profile'"
exec /usr/bin/python3 -I -B "$base/release.py" "$mode" "$app" --profile "$profile"
