"""Local checks for the opt-in Mac workflow commands. No CI jobs are launched."""
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / '.github/workflows'
SCRIPT = WORKFLOWS / 'apple-install.sh'


class WorkflowTests(unittest.TestCase):
    def test_mac_builds_are_opt_in_and_isolated(self):
        hosted = (WORKFLOWS / 'hosted-install.yml').read_text()
        device = (WORKFLOWS / 'migration-check.yml').read_text()
        self.assertEqual(device.split('on:\n', 1)[1].split('permissions:', 1)[0].strip(),
                         'workflow_dispatch:')
        self.assertEqual(hosted.split('on:\n', 1)[1].split('permissions:', 1)[0].strip(),
                         'workflow_dispatch:\n  pull_request:\n    types: [labeled]\n    branches: [main]')
        self.assertIn("github.event_name == 'workflow_dispatch' ||", hosted)
        self.assertIn("github.event.label.name == 'test-mac-install' &&", hosted)
        self.assertIn("github.event.pull_request.head.repo.full_name == github.repository", hosted)
        self.assertNotIn("pull_request_target:", hosted)
        for workflow in (hosted, device):
            self.assertIn('if: always()', workflow)
            self.assertIn('evidence/', workflow)
            self.assertIn('manager/attempts/*/*.json', workflow)
            self.assertIn('suite/releases/*/release.json', workflow)
        self.assertIn('os: [macos-15, macos-26]', hosted)
        self.assertIn('apple-install.sh hosted', hosted)
        self.assertIn('brew install gcc open-mpi openblas fftw cmake', hosted)
        self.assertIn('[self-hosted, macOS, ARM64]', device)
        self.assertIn('apple-install.sh device', device)
        self.assertNotIn('brew install', device + SCRIPT.read_text())

    def test_stage_commands_match_shipped_cli(self):
        subprocess.run(['bash', '-n', str(SCRIPT)], check=True)
        text = SCRIPT.read_text().replace('\\\n', ' ')
        self.assertNotIn('--activate', text)
        self.assertIn('export HOME="$work/home"', text)
        self.assertIn('doctor --deep', text)
        self.assertLess(text.index('install --fetch-only'), text.index('install --offline'))
        self.assertIn('smoke --qe-bin "$suite" --ranks 2', text)
        hosted, device = text.rsplit('if [[ "$mode" == device ]]; then', 1)
        self.assertNotIn('--rank-sweep', hosted)
        self.assertIn('--rank-sweep 1,2,4', device)

        commands = re.findall(r'^\s*"\$manager" (\w+) (.*)$', text, flags=re.M)
        self.assertEqual({'doctor', 'install', 'smoke', 'check', 'status'}, {cmd for cmd, _ in commands})
        for cmd in sorted({cmd for cmd, _ in commands}):
            help_text = subprocess.check_output(
                ['bash', str(ROOT / 'bin/qe-apple-silicon-build'), cmd, '--help'],
                env=dict(os.environ, QE_PYTHON=sys.executable), text=True, timeout=30)
            used = set(re.findall(r'--[\w-]+', ' '.join(args for name, args in commands if name == cmd)))
            supported = set(re.findall(r'--[\w-]+', help_text))
            self.assertFalse(used - supported, (cmd, used - supported))


if __name__ == '__main__':
    unittest.main()
