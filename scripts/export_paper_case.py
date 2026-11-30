#!/usr/bin/env python3
"""Export one real ProFL localization with evidence for a paper case study."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/ibex_sbfl_common/src'))
from ibex_sbfl_common.artifacts import (load_blocks, parse_block_suspiciousness,
                                       find_bug_rank, parse_status)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--results', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--dataset', type=Path, default=ROOT / 'verify_dataset')
    p.add_argument('--bug', help='otherwise select first bug successful at Top-10 in all 3 repeats')
    args = p.parse_args()
    with (args.results / 'three_repeat_details.tsv').open() as f:
        candidates = [r for r in csv.DictReader(f, delimiter='\t') if r['method'] == 'ProFL'
                      and (r['bugset'] == args.bug if args.bug else r['Top-10'] == '1')]
    if not candidates:
        p.error('no matching real case; specify --bug to inspect a non-Top-10 case')
    chosen = candidates[0]
    bug = chosen['bugset']
    args.output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(args.dataset / bug, args.output / 'dataset')
    original = args.results / 'initial_input.elf'
    if original.is_file():
        shutil.copy2(original, args.output / 'original_input.elf')
    evidence = []
    for repeat in range(1, 4):
        matches = []
        for status in (args.results / 'ProFL' / f'repeat-{repeat}' / 'logs').rglob('status.txt'):
            parsed = parse_status(status)
            if parsed and parsed[0] == f"{bug}/{chosen['diff']}":
                matches.append(status.parent)
        if len(matches) != 1:
            p.error(f'repeat {repeat}: expected exactly one case log, got {matches}')
        src = matches[0]
        dst = args.output / f'repeat-{repeat}'
        # Full case log preserves original/reduced ELF, coverage, state,
        # selection distances, rank mapping, and serialized corpus.
        shutil.copytree(src, dst)
        info = json.loads((args.dataset / bug / 'bug_info.json').read_text())
        ranked = parse_block_suspiciousness(dst / 'result.log')
        rank, score = find_bug_rank(info, ranked, load_blocks(dst / 'blocks.json'))
        evidence.append(dict(repeat=repeat, rank=rank, suspiciousness=score,
                             top_blocks=ranked[:10]))
    (args.output / 'case_evidence.json').write_text(json.dumps(dict(
        bug=bug, three_repeat=chosen, evidence=evidence), indent=2))
    hashes = {str(p.relative_to(args.output)): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in args.output.rglob('*') if p.is_file()}
    (args.output / 'sha256.json').write_text(json.dumps(hashes, indent=2))
    (args.output / 'READ_CASE.txt').write_text(
        'Inspect dataset/*.diff for the injected error and bug_info.json for ground truth.\n'
        'Compare original_input.elf with reduction-stage ELF files and testcase/init_case.*.\n'
        'sbfl.log records reduction/mismatch and generation; run.log records exact CLI.\n'
        'Use the reduced failing PC suffix and head_quad weights n²,...,1 to explain MGBM.\n'
        'pass_selection_metrics.csv and testcase/rank_* record selected test distances.\n'
        'testcase/*.cover plus the failing init.cover give ef/ep/nf for Ochiai.\n'
        'result.log maps scores to the ordered blocks; blocks.json maps blocks to RTL lines.\n'
        'case_evidence.json contains the evaluated bug rank in all three independent runs.\n'
        'Do not infer unrecorded mutation attempts from only the final selected test cases.\n')
    print(args.output)


if __name__ == '__main__':
    main()
