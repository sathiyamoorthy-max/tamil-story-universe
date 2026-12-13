#!/usr/bin/env bash
# Only run on a hosted runner. Never execute a repository checkout on Oracle.
set -euo pipefail
[[ "$GITHUB_REPOSITORY" == sathiyamoorthy-max/tamil-story-universe ]]
[[ "$GITHUB_REF_PROTECTED" == true && "$GITHUB_EVENT_NAME" == push ]]
[[ "$GITHUB_SHA" == "$TSU_CONTROLLER_SHA" && $GITHUB_SHA =~ ^[0-9a-f]{40}$ ]]
target=${GITHUB_REF#refs/tags/tsu-promote-}
[[ "$GITHUB_REF" == "refs/tags/tsu-promote-$target" && $target =~ ^[0-9a-f]{40}$ ]]
[[ "$target" == c7dff708f3ffa7df96d39965fe08d1bb6ea49f77 ]]
api="repos/$GITHUB_REPOSITORY"
[[ $(gh api "$api/commits/main" --jq .sha) == "$target" ]]
[[ $(gh api "$api/commits/ops%2Fsame-bot-release" --jq .sha) == "$GITHUB_SHA" ]]
url="$api/actions/workflows/ci.yml/runs?event=push&branch=main&head_sha=$target&per_page=10"
run=$(gh api "$url" | jq -er --arg sha "$target" '
  .workflow_runs[0] | select(.head_sha==$sha and .head_branch=="main" and .event=="push"
    and .status=="completed" and .conclusion=="success") | .id | numbers')
[[ "$run" =~ ^[0-9]+$ ]]
gh api "$api/actions/runs/$run/jobs?filter=latest&per_page=100" | jq -e '
  .jobs as $jobs | (.total_count == ($jobs|length)) and
  (["test","docker-smoke"] | all(. as $n | any($jobs[]; .name==$n and .conclusion=="success"))) and
  any($jobs[]; .name=="oracle-deploy" and .conclusion=="skipped")' >/dev/null
printf 'target=%s\n' "$target" >> "$GITHUB_OUTPUT"
echo "Verified successful main push CI $run and skipped legacy deploy."
