#!/usr/bin/env python3
"""Audit injected RTL edits and generate corpus tables; no simulator needed."""
from __future__ import annotations
import argparse
from collections import Counter
import csv
import difflib
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
TOKEN = re.compile(r"(?:\d+)?'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+|\d+|[a-zA-Z_$][\w$]*|===|!==|==|!=|<=|>=|&&|\|\||<<|>>|\S")
OPS = {'+': '-', '-': '+', '*': '/', '/': '*', '&': '|', '|': '&',
       '&&': '||', '||': '&&', '==': '!=', '!=': '==', '<': '>', '>': '<', '<=': '>=', '>=': '<='}


def audit(path):
    lines = path.read_text().splitlines()
    old = '\n'.join(l[1:] for l in lines if l.startswith('-') and not l.startswith('---'))
    new = '\n'.join(l[1:] for l in lines if l.startswith('+') and not l.startswith('+++'))
    a, b = TOKEN.findall(old), TOKEN.findall(new)
    edits = [(a[i:j], b[k:l]) for tag, i, j, k, l in difflib.SequenceMatcher(None, a, b).get_opcodes() if tag != 'equal']
    if len(edits) == 1 and len(edits[0][0]) == len(edits[0][1]) == 1:
        before, after = edits[0][0][0], edits[0][1][0]
        if OPS.get(before) == after:
            kind = 'operator'
        elif re.match(r"^(\d|'[bBoOdDhH])", before) and re.match(r"^(\d|'[bBoOdDhH])", after):
            kind = 'constant'
        elif re.fullmatch(r'[a-zA-Z_$][\w$]*', before) and re.fullmatch(r'[a-zA-Z_$][\w$]*', after):
            kind = 'identifier'
        else:
            kind = 'expression_or_manual'
    elif edits and all(len(x) == len(y) == 1 and re.fullmatch(r'[a-zA-Z_$][\w$]*', x[0]) and re.fullmatch(r'[a-zA-Z_$][\w$]*', y[0]) for x, y in edits):
        kind = 'identifier'
    else:
        kind = 'expression_or_manual'
    return kind, old, new, edits


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dataset', type=Path, default=ROOT / 'verify_dataset')
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--mutator', type=Path, help='optional BluesFL src/bin/mutator.rs provenance')
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.dataset / 'classification.tsv').open() as f:
        classification = {r['bug_id']: r for r in csv.DictReader(f, delimiter='\t')}
    rows = []
    for diff in sorted(args.dataset.glob('[0-9]*/*.sv.diff'), key=lambda p: int(p.parent.name)):
        kind, old, new, edits = audit(diff)
        info = classification[diff.parent.name]
        rows.append(dict(bug_id=diff.parent.name, module=info['module'],
                         pipeline_stage=('ID/EX' if info['pipeline_stage'].startswith('ID/EX') else
                                         'IF' if info['pipeline_stage'].startswith('IF') else
                                         info['pipeline_stage'].split('（')[0]),
                         instruction_type=info['instruction_type'], template=kind,
                         removed=old, added=new, token_edits=json.dumps(edits, ensure_ascii=False)))
    if set(classification) != {r['bug_id'] for r in rows}:
        raise ValueError('classification and diff IDs differ')
    with (args.output / 'mutation_audit.tsv').open('w') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter='\t')
        writer.writeheader()
        writer.writerows(rows)
    counts = {key: dict(Counter(r[key] for r in rows)) for key in
              ['template', 'module', 'pipeline_stage', 'instruction_type']}
    counts['total'] = len(rows)
    if args.mutator:
        counts['source'] = dict(path=str(args.mutator.resolve()),
                                sha256=hashlib.sha256(args.mutator.read_bytes()).hexdigest())
    (args.output / 'dataset_counts.json').write_text(json.dumps(counts, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(counts, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
