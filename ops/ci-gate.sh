#!/usr/bin/env bash
# Only run on a hosted runner. Never execute a repository checkout on Oracle.
set -euo pipefail
[[ "$GITHUB_REPOSITORY" == sathiyamoorthy-max/tamil-story-universe ]]
[[ "$GITHUB_REF_PROTECTED" == true && "$GITHUB_EVENT_NAME" == push ]]
[[ "$GITHUB_SHA" == "$TSU_CONTROLLER_SHA" && $GITHUB_SHA =~ ^[0-9a-f]{40}$ ]]
target=${GITHUB_REF#refs/tags/tsu-promote-}
[[ "$GITHUB_REF" == "refs/tags/tsu-promote-$target" && $target =~ ^[0-9a-f]{40}$ ]]
[[ "$target" == 357db3b2550a9834987d034855a5f6c84e690359 ]]
api="repos/$GITHUB_REPOSITORY"
[[ $(gh api "$api/branches/main" --jq 'select(.protected==true) | .commit.sha') == "$target" ]]
[[ $(gh api "$api/branches/ops%2Fsame-bot-release" --jq 'select(.protected==true) | .commit.sha') == "$GITHUB_SHA" ]]
# A same-named environment without mandatory independent review is not sufficient.
gh api "$api/environments/approved-production" | jq -e '
  .name=="approved-production" and .deployment_branch_policy.custom_branch_policies==true and
  any(.protection_rules[]; .type=="required_reviewers" and .prevent_self_review==true and
      (.reviewers|length)>0)' >/dev/null
gh api "$api/environments/approved-production/deployment-branch-policies?per_page=100" | jq -e '
  .total_count==1 and (.branch_policies|length)==1 and .branch_policies[0].type=="tag"
  and .branch_policies[0].name=="tsu-promote-*"' >/dev/null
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
