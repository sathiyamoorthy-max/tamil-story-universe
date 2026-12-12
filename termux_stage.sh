#!/usr/bin/env bash
# Paste this whole block in Termux Bash. Use your existing SSH key or SSH alias.
(
  set -euo pipefail
  read -r -p 'Oracle staging SSH destination (ubuntu@HOST or alias) > ' target </dev/tty
  [[ "$target" =~ ^[a-zA-Z0-9_][a-zA-Z0-9_@.-]*$ ]] || exit 2
  tsu_lite_remote_install() {
    set -euo pipefail
    umask 077
    base="$HOME/tsu-lite-stage"
    repo=git@github.com:sathiyamoorthy-max/tamil-story-universe.git
    branch=owner-auto-route-intake
    for bin in git docker python3; do command -v "$bin" >/dev/null; done
    [[ $(id -u) != 0 && $(uname -m) == aarch64 ]]
    python3 -c "import sys; sys.exit(sys.version_info < (3,11))"
    docker --host=unix:///var/run/docker.sock compose version
    if [[ -e $base || -L $base ]]; then
      echo "Existing staging path preserved. Use the health or recovery commands in ORACLE_STAGING.md."
      exit 1
    fi
    read -rp "Reviewed 40-character PR 2 commit SHA > " sha
    [[ $sha =~ ^[0-9a-f]{40}$ ]]
    head=$(git ls-remote --exit-code "$repo" "refs/heads/$branch" | cut -f1)
    [[ $head == $sha ]] || { echo "PR head changed. Recheck before installing."; exit 1; }
    mkdir -m 700 "$base" "$base/releases"
    release="$base/releases/$sha"
    git clone --single-branch --depth 1 --branch "$branch" "$repo" "$release"
    [[ $(git -C "$release" rev-parse HEAD) == $sha ]]
    ln -s "releases/$sha/staging.py" "$base/control.py"
    cd "$base"
    python3 control.py install "$sha"
    python3 control.py nginx > nginx-location.txt
    echo "Review nginx-location.txt separately. Existing NGINX is unchanged."
    read -rp "Confirm only the new private bot and staging channels are configured. Type STAGE to start > " ok
    if [[ $ok == STAGE ]]; then python3 control.py start; else echo "Prepared and stopped."; fi
  }
  ssh -t -o ForwardAgent=no -o ClearAllForwardings=yes "$target" \
    "$(declare -f tsu_lite_remote_install); tsu_lite_remote_install"
)
