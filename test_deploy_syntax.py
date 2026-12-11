import unittest,subprocess
from pathlib import Path
class DeploySyntaxTests(unittest.TestCase):
    def test_shell_syntax(self):
        for name in ("run_all.sh","enable_updates.sh","update_all.sh","diagnose.sh"):
            subprocess.run(["bash","-n",str(Path(__file__).with_name(name))],check=True)
