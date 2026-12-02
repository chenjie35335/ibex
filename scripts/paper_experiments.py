#!/usr/bin/env python3
"""Server experiment protocol for ASP_DAC27_csj, without LLM. Standard library only."""
from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/ibex_sbfl_common/src'))
from ibex_sbfl_common.artifacts import parse_rank, parse_time  # noqa: E402


def variants():
    # All non-LLM defaults from Table II and IV-B; explicit to avoid CLI drift.
    base = ['--max-iters', '20', '--top-pass', '120', '--top-sus', '50',
            '--max-run-timeout', '180', '--tracker-window-size', '20',
            '--cover-distance-weight', '0.5', '--selection', 'sort',
            '--metric', 'ochiai', '--no-reduce-cover']
    def point(name, group, mode='psbfl', reduce=True, window=5,
              weight='head_quad', alpha=None, selection=None):
        args = list(base)
        if reduce:
            args += ['--reduce-insts', '--save-reduce']
        if mode == 'psbfl':
            args += ['--mutator-window-size', str(window), '--mutator-weight-strategy', weight]
        if alpha is not None:
            args[args.index('--cover-distance-weight') + 1] = str(alpha)
        if selection is not None:
            args[args.index('--selection') + 1] = selection
        return dict(name=name, group=group, mode=mode, args=args)
    result = [point('ProFL', 'timing'), point('ProFL-FTCR', 'timing', reduce=False),
              point('P-Wit', 'baseline', mode='withw', reduce=False),
              point('ProFL-MGBM', 'ablation', mode='random'),
              point('ProFL-PTCS', 'ablation', selection='random')]
    # Figure 3 axes; integer window grid and 0.1 alpha grid, documented in protocol.
    result += [point(f'window-{w}', 'window', window=w) for w in range(1, 13) if w != 5]
    result += [point(f'alpha-{a / 10:g}', 'alpha', alpha=a / 10)
               for a in range(11) if a != 5]
    result += [point(f'strategy-{s}', 'strategy', weight=s)
               for s in ['tail_quad', 'tail_linear', 'uniform', 'head_linear']]
    return result


def read_tsv(path):
    with path.open(newline='') as f:
        return list(csv.DictReader(f, delimiter='\t'))


def write_tsv(path, rows, fields):
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields, delimiter='\t', lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def cases(dataset, case=None):
    paths = sorted(dataset.glob('[0-9]*/*.sv.diff'))
    if case is not None:
        paths = [p for p in paths if p.parent.name == case]
    if not paths:
        raise ValueError('no dataset cases selected')
    if case is None and len(paths) != 126:
        raise ValueError(f'full protocol requires 126 cases, found {len(paths)}')
    return [(p.parent.name, p.name) for p in paths]


def command(point, repeat, args):
    run = args.output / point['name'] / f'repeat-{repeat}'
    target = ['--case', str(args.dataset / args.case)] if args.case else ['--all', str(args.dataset)]
    temporary = (Path(tempfile.gettempdir()) / 'ibex-paper-work' /
                 hashlib.sha256(str(args.output).encode()).hexdigest()[:12] /
                 point['name'] / f'repeat-{repeat}')
    cmd = ['uv', 'run', '--project', str(ROOT / 'tools/ibex_sbfl_batch'), '--frozen',
           'ibex-sbfl-batch', 'generation', point['mode'], *target,
           '-w', str(ROOT), '-j', str(args.jobs), '-l', str(run / 'logs'),
           '-t', str(temporary), '--save-corpus', '--save-intermediate', *point['args']]
    return run, cmd


def run_suite(args):
    args.output.mkdir(parents=True, exist_ok=True)
    selected = [p for p in variants() if args.group == 'all' or p['group'] == args.group]
    sources = [*Path(ROOT / 'scripts').glob('*.py'),
               *Path(ROOT / 'tools/ibex_sbfl_batch/src').rglob('*.py'),
               *Path(ROOT / 'tools/ibex_sbfl_common/src').rglob('*.py'),
               *Path(ROOT / 'dv/verilator/simple_system_sbfl').rglob('*.rs'),
               *args.dataset.glob('[0-9]*/*.sv.diff'),
               *args.dataset.glob('[0-9]*/bug_info.json')]
    sources += [*Path(ROOT / 'scripts').glob('*.sh'),
                *(p for p in Path(ROOT / 'docker/paper').glob('*')
                  if p.is_file() and (p.name == 'Dockerfile' or p.suffix == '.sh'))]
    initial_input = ROOT / 'examples/sw/benchmarks/coremark/coremark.elf'
    if initial_input.is_file():
        sources.append(initial_input)
    source_hashes = {str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p):
                     hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(sources)}
    runtime = dict(image_id=os.environ.get('IBEX_PAPER_IMAGE_ID', ''),
                   verilator=subprocess.check_output(['verilator', '--version'], text=True).strip()
                   if shutil.which('verilator') else '')
    plan = dict(protocol=2, runtime=runtime, repeats=3, source_hashes=source_hashes,
                dataset=str(args.dataset),
                cases=[list(case) for case in cases(args.dataset, args.case)],
                points=selected, jobs=args.jobs, cpus=args.cpus, case=args.case)
    fingerprint = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    plan['fingerprint'] = fingerprint
    path = args.output / 'plan.json'
    if path.exists():
        previous = json.loads(path.read_text())
        if previous != plan:
            changed = sorted(key for key in previous.keys() | plan.keys()
                             if previous.get(key) != plan.get(key))
            reason = ', '.join(changed)
            # A failed plan->run validation can leave only plan.json. Replacing
            # that unstarted plan cannot mix results from different protocols.
            if set(args.output.iterdir()) == {path}:
                print(f'[PLAN] Refreshing unstarted plan (changed: {reason})', flush=True)
            else:
                raise ValueError(
                    f'output already has a different plan (changed: {reason}); '
                    'existing run artifacts were preserved; use a fresh output directory'
                )
    path.write_text(json.dumps(plan, indent=2) + '\n')
    for point in selected:
        for repeat in range(1, 4):
            _, cmd = command(point, repeat, args)
            print(shlex.join(cmd), flush=True)
    if not args.execute:
        return 0
    if not (ROOT / 'examples/sw/benchmarks/coremark/coremark.elf').is_file():
        raise ValueError('build examples/sw/benchmarks/coremark/coremark.elf first')
    # Every suite invocation cooperates on the same lock, including pilot runs.
    with (ROOT / '.paper-experiments.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        shutil.copy2(initial_input, args.output / 'initial_input.elf')
        affinity = sorted(os.sched_getaffinity(0))[:args.cpus]
        os.sched_setaffinity(0, affinity)
        env = dict(os.environ, CARGO_BUILD_JOBS='1',
                   RAYON_NUM_THREADS='1', OMP_NUM_THREADS='1', MAKEFLAGS='-j1',
                   VERILATOR_NUM_THREADS='1')
        (args.output / 'environment.json').write_text(json.dumps(dict(
            affinity=affinity, environment={k: env[k] for k in [
                'CARGO_BUILD_JOBS', 'RAYON_NUM_THREADS', 'OMP_NUM_THREADS', 'MAKEFLAGS']},
            git_head=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
            git_diff=subprocess.check_output(['git', 'diff'], cwd=ROOT, text=True)), indent=2))
        failed = False
        for point in selected:
            for repeat in range(1, 4):
                run, cmd = command(point, repeat, args)
                done = run / 'completed.json'
                if done.exists():
                    if json.loads(done.read_text())['fingerprint'] != fingerprint:
                        raise ValueError(f'protocol mismatch in {run}')
                    continue
                if run.exists():
                    raise ValueError(f'incomplete attempt in {run}; move it aside before retrying')
                run.mkdir(parents=True)
                (run / 'command.json').write_text(json.dumps(cmd, indent=2))
                with (run / 'driver.log').open('w') as log:
                    proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log,
                                            stderr=subprocess.STDOUT, start_new_session=True)
                    try:
                        rc = proc.wait()
                    except BaseException:
                        os.killpg(proc.pid, signal.SIGTERM)
                        proc.wait()
                        raise
                summary = [sys.executable, str(ROOT / 'scripts/summarize_sbfl_blocks.py'),
                           str(args.dataset), str(run / 'logs'), '-o', str(run / 'summary.tsv')]
                with (run / 'summary.log').open('w') as log:
                    src = subprocess.run(summary, cwd=ROOT, env=env, stdout=log,
                                         stderr=subprocess.STDOUT).returncode
                (run / 'attempt.json').write_text(json.dumps(dict(run_rc=rc, summary_rc=src)))
                if rc == 0 and src == 0:
                    done.write_text(json.dumps(dict(fingerprint=fingerprint)))
                else:
                    failed = True
        return int(failed)


def aggregate(args):
    plan = json.loads((args.output / 'plan.json').read_text())
    expected = [tuple(c) for c in plan['cases']]
    detail, totals, cpu = [], [], []
    for point in plan['points']:
        by_repeat = []
        for repeat in range(1, 4):
            run = args.output / point['name'] / f'repeat-{repeat}'
            data = read_tsv(run / 'summary.tsv') if (run / 'summary.tsv').exists() else []
            indexed = {}
            for row in data:
                key = (row['bugset'], row['diff'])
                if key not in expected or key in indexed:
                    raise ValueError(f'unexpected/duplicate summary row in {run}: {key}')
                indexed[key] = row
            by_repeat.append(indexed if (run / 'completed.json').exists() else {})
            for status in (run / 'logs').rglob('status.txt'):
                logdir = status.parent
                from ibex_sbfl_common.artifacts import parse_status
                parsed = parse_status(status)
                if not parsed:
                    continue
                times = {}
                for name in ['gen_time', 'sbfl_time', 'reducing_time']:
                    file = logdir / 'elapsed' / f'{name}.txt'
                    times[name] = parse_time(file.read_text()) if file.exists() else ''
                cpu.append(dict(method=point['name'], repeat=repeat, bug=parsed[0],
                                status=parsed[2], **times,
                                localization_cpu_seconds=(times['gen_time'] + times['sbfl_time'])
                                if times['gen_time'] != '' and times['sbfl_time'] != '' else ''))
        method_rows = []
        for bugset, diff in expected:
            rows = [r.get((bugset, diff)) for r in by_repeat]
            ranks = [parse_rank(r['top-k']) if r and r['status'] == 'OK' else None for r in rows]
            valid = [r for r in ranks if r is not None and math.isfinite(r) and r > 0]
            row = dict(method=point['name'], bugset=bugset, diff=diff,
                       status='OK' if all(r and r['status'] == 'OK' for r in rows) else 'INCOMPLETE',
                       **{f'rank_{i+1}': r if r is not None else '' for i, r in enumerate(ranks)},
                       **{f'Top-{k}': int(len(valid) == 3 and all(r <= k for r in valid)) for k in [1, 5, 10]},
                       **{'MAR@10': sum(r if r is not None and math.isfinite(r) and 0 < r <= 10
                                        else 11 for r in ranks) / 3})
            detail.append(row)
            method_rows.append(row)
        totals.append(dict(method=point['name'], bugs=len(expected),
                           complete=sum(r['status'] == 'OK' for r in method_rows),
                           **{f'Top-{k}': sum(r[f'Top-{k}'] for r in method_rows) for k in [1, 5, 10]},
                           **{'MAR@10': sum(r['MAR@10'] for r in method_rows) / len(expected)}))
    write_tsv(args.output / 'three_repeat_details.tsv', detail, list(detail[0]))
    write_tsv(args.output / 'three_repeat_summary.tsv', totals, list(totals[0]))
    write_tsv(args.output / 'cpu_times.tsv', cpu, ['method', 'repeat', 'bug', 'status',
              'gen_time', 'sbfl_time', 'reducing_time', 'localization_cpu_seconds'])
    for name, members in {
        'baseline': ['ProFL', 'P-Wit'],
        'ablation': ['ProFL', 'ProFL-MGBM', 'ProFL-FTCR', 'ProFL-PTCS'],
        'sampling_strategy': ['ProFL', 'strategy-tail_quad', 'strategy-tail_linear',
                              'strategy-uniform', 'strategy-head_linear'],
    }.items():
        write_tsv(args.output / f'{name}_comparison.tsv',
                  [r for r in totals if r['method'] in members], list(totals[0]))
    incomplete = any(r['complete'] != r['bugs'] for r in totals)
    print(json.dumps(totals, indent=2))
    return int(incomplete)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan', 'run', 'aggregate'])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--dataset', type=Path, default=ROOT / 'verify_dataset')
    parser.add_argument('--case', help='single bug ID for a pilot; never mixed with full suite')
    parser.add_argument('--group', choices=['all', 'timing', 'baseline', 'ablation', 'window', 'alpha', 'strategy'], default='all')
    parser.add_argument('--cpus', type=int, default=min(4, max(1, len(os.sched_getaffinity(0)) // 4)))
    parser.add_argument('--jobs', type=int, default=1)
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.dataset = args.dataset.resolve()
    args.execute = args.action == 'run'
    if args.jobs < 1 or args.cpus < args.jobs or args.cpus > len(os.sched_getaffinity(0)):
        parser.error('require 1 <= jobs <= cpus <= available CPUs')
    try:
        return aggregate(args) if args.action == 'aggregate' else run_suite(args)
    except (ValueError, OSError) as exc:
        parser.exit(2, f'error: {exc}\n')


if __name__ == '__main__':
    raise SystemExit(main())
