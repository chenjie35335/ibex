"""Exercise the host Docker launcher with a fake daemon; never build/run images."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DockerLauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'docker/paper').mkdir(parents=True)
        (self.root / 'scripts').mkdir()
        for name in ['Dockerfile', 'run.sh']:
            shutil.copy2(ROOT / 'docker/paper' / name, self.root / 'docker/paper' / name)
        shutil.copy2(ROOT / 'scripts/run_paper_experiments.sh', self.root / 'scripts')
        crate = self.root / 'dv/verilator/simple_system_sbfl/sbfl'
        crate.mkdir(parents=True)
        (crate / 'Cargo.toml').touch()
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        docker = self.bin / 'docker'
        docker.write_text('''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
root = Path(os.environ['MOCK_DOCKER_ROOT'])
args = sys.argv[1:]
with (root / 'calls.jsonl').open('a') as f:
    f.write(json.dumps(args) + '\\n')
if args[:2] == ['image', 'inspect']:
    if '--format' in args:
        print('sha256:test-image')
    elif not (root / 'image.exists').exists():
        sys.exit(1)
if args[0] == 'build':
    if os.getenv('FAIL_BUILD'):
        sys.exit(9)
    (root / 'image.exists').touch()
''')
        docker.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ['PATH'],
                        MOCK_DOCKER_ROOT=str(self.root))
        self.env.pop('IBEX_PAPER_IN_DOCKER', None)
        self.env.pop('IBEX_PAPER_IMAGE', None)

    def run_launcher(self, *args, **env):
        return subprocess.run(['bash', str(self.root / 'scripts/run_paper_experiments.sh'),
                               '--cpus', '1', '--jobs', '1', '--build-jobs', '1', *args],
                              env=dict(self.env, **env), capture_output=True, text=True)

    def calls(self):
        return [json.loads(line) for line in (self.root / 'calls.jsonl').read_text().splitlines()]

    def test_build_and_launch_resources_paths_and_forwarding(self):
        out = self.root / 'result with spaces'
        result = self.run_launcher('--output', str(out), '--pilot-only')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = self.calls()
        self.assertEqual(sum(c[0] == 'build' for c in calls), 1)
        run = next(c for c in calls if c[0] == 'run')
        self.assertIn('--init', run)
        self.assertEqual(run[run.index('--user')+1], f'{os.getuid()}:{os.getgid()}')
        self.assertEqual(run[run.index('--cpuset-cpus')+1], str(min(os.sched_getaffinity(0))))
        self.assertIn('IBEX_PAPER_IMAGE_ID=sha256:test-image', run)
        self.assertIn('IBEX_PAPER_IN_DOCKER=1', run)
        self.assertEqual(run[run.index('--output')+1], '/paper-output/result with spaces')
        self.assertIn(f'type=bind,src={self.root},dst=/paper-output', run)
        self.assertEqual(run[-1], '--pilot-only')
        self.assertNotIn('--privileged', run)
        # Existing image is reused on the next invocation.
        result = self.run_launcher('--plan-only')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sum(c[0] == 'build' for c in self.calls()), 1)

    def test_build_failure_prevents_run(self):
        result = self.run_launcher(FAIL_BUILD='1')
        self.assertEqual(result.returncode, 9)
        self.assertFalse(any(c[0] == 'run' for c in self.calls()))

    def test_build_only_does_not_start_protocol(self):
        result = self.run_launcher('--build-only')
        self.assertEqual(result.returncode, 0, result.stderr)
        run = next(c for c in self.calls() if c[0] == 'run')
        self.assertIn('5.038', ' '.join(run))
        self.assertNotIn('scripts/run_paper_experiments.sh', run)

    def test_wrong_verilator_stops_container_pipeline(self):
        for name in ['uv', 'cargo', 'verilator', 'srec_cat']:
            tool = self.bin / name
            tool.write_text('#!/bin/sh\necho Verilator 5.040\n')
            tool.chmod(0o755)
        result = subprocess.run(
            ['bash', str(self.root / 'scripts/run_paper_experiments.sh'),
             '--cpus', '1', '--jobs', '1', '--pilot-only',
             '--output', str(self.root / 'wrong-version')],
            env=dict(self.env, IBEX_PAPER_IN_DOCKER='1'), capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('Paper requires Verilator 5.038; found 5.040', result.stdout)
        self.assertFalse((self.root / 'wrong-version-pilot/plan.json').exists())

    def test_conflicting_pilot_flags_fail_before_docker(self):
        result = self.run_launcher('--pilot-only', '--skip-pilot')
        self.assertEqual(result.returncode, 2)
        self.assertFalse((self.root / 'calls.jsonl').exists())


if __name__ == '__main__':
    unittest.main()
