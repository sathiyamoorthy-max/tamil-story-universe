"""Contract tests with an isolated stub of the read-only GitHub CLI queries."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

from ops.release import REPO, TARGET


class GateTests(unittest.TestCase):
    def gate(self, **changes):
        with tempfile.TemporaryDirectory() as tmp:
            gh=Path(tmp)/"gh"
            gh.write_text("""#!/bin/bash
set -euo pipefail
case "$2" in
  */branches/main) [[ "$PROTECTED" == true ]] && echo "$MAIN";;
  */branches/ops*) [[ "$PROTECTED" == true ]] && echo "$GITHUB_SHA";;
  */environments/approved-production)
    echo '{"name":"approved-production","deployment_branch_policy":{"custom_branch_policies":true},"protection_rules":[{"type":"required_reviewers","prevent_self_review":'"$REVIEW"',"reviewers":[{}]}]}' ;;
  */deployment-branch-policies*)
    echo '{"total_count":1,"branch_policies":[{"type":"'"$TYPE"'","name":"tsu-promote-*"}]}' ;;
  */workflows/ci.yml/runs*)
    echo '{"workflow_runs":[{"head_sha":"'"$MAIN"'","head_branch":"main","event":"push","conclusion":"success","status":"'"$STATUS"'","id":123}]}' ;;
  */runs/123/jobs*)
    echo '{"total_count":3,"jobs":[{"name":"test","conclusion":"success"},{"name":"docker-smoke","conclusion":"'"$SMOKE"'"},{"name":"oracle-deploy","conclusion":"'"$LEGACY"'"}]}' ;;
  *) exit 1;;
esac
""")
            gh.chmod(0o700)
            out=Path(tmp)/"output"
            env=dict(PATH=tmp+":"+os.environ["PATH"],GITHUB_OUTPUT=str(out),GITHUB_REF_PROTECTED="true",
                     GITHUB_EVENT_NAME="push",GITHUB_REPOSITORY=REPO,GITHUB_SHA="c"*40,TSU_CONTROLLER_SHA="c"*40,
                     GITHUB_REF="refs/tags/tsu-promote-"+TARGET,STATUS="completed",MAIN=TARGET,
                     SMOKE="success",LEGACY="skipped",PROTECTED="true",REVIEW="true",TYPE="tag")
            code=subprocess.run(["bash","ops/ci-gate.sh"],env=dict(env,**changes),capture_output=True).returncode
            if code==0:
                self.assertEqual(out.read_text(),"target="+TARGET+"\n")
            else:
                self.assertFalse(out.exists())
            return code

    def test_exact_main_successful_ci(self):
        self.assertEqual(self.gate(),0)

    def test_fail_closed(self):
        for key,bad in [("GITHUB_REF_PROTECTED","false"),("MAIN","e"*40),("GITHUB_EVENT_NAME","pull_request"),
                        ("TSU_CONTROLLER_SHA",""),("SMOKE","failure"),("LEGACY","success"),("STATUS","in_progress"),
                        ("GITHUB_REF","refs/heads/main"),("PROTECTED","false"),("REVIEW","false"),("TYPE","branch")]:
            with self.subTest(key=key):self.assertNotEqual(self.gate(**{key:bad}),0)
