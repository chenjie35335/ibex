#!/usr/bin/env python3
"""Plot verified three-repeat results (requires matplotlib on the server)."""
import argparse
import csv
import json
from pathlib import Path


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f, delimiter='\t'))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--results', type=Path, required=True)
    p.add_argument('--classification', type=Path, default=Path('verify_dataset/classification.tsv'))
    args = p.parse_args()
    rows = read(args.results / 'three_repeat_summary.tsv')
    if any(r['complete'] != r['bugs'] for r in rows):
        p.error('incomplete results; repair missing/failed runs before publication plots')
    plan = json.loads((args.results / 'plan.json').read_text())
    if plan['case'] is not None:
        p.error('pilot results cannot be plotted as full-dataset results')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    points = {r['method']: r for r in rows}
    baseline = points.get('ProFL')
    if baseline is None:
        p.error('ProFL reference missing; use --group all for one complete protocol')
    for group, prefix, default, xlabel in [
        ('window', 'window-', 5, 'Mutation window size w'),
        ('alpha', 'alpha-', .5, 'Coverage distance weight α'),
    ]:
        values = [(float(name[len(prefix):]), float(row['MAR@10']))
                  for name, row in points.items() if name.startswith(prefix)]
        if not values:
            continue
        values.append((default, float(baseline['MAR@10'])))
        values.sort()
        fig, ax = plt.subplots(figsize=(5, 3.2), layout='constrained')
        ax.plot([x for x, _ in values], [y for _, y in values], 'o-', linewidth=1.5)
        ax.set(xlabel=xlabel, ylabel='MAR@10 (mean of 3 repeats)')
        ax.grid(alpha=.25)
        for suffix in ['pdf', 'png']:
            fig.savefig(args.results / f'sensitivity_{group}.{suffix}', dpi=200)
        plt.close(fig)
    classification = {r['bug_id']: r for r in read(args.classification)}
    details = [r for r in read(args.results / 'three_repeat_details.tsv') if r['method'] == 'ProFL']
    if {r['bugset'] for r in details} != set(classification):
        p.error('ProFL results do not cover exactly the classified dataset')
    # Exclusive module categories; their sum equals the total Top-k count.
    groups = sorted({classification[r['bugset']]['module'] for r in details})
    fig, ax = plt.subplots(figsize=(10, 4), layout='constrained')
    for i, k in enumerate([1, 5, 10]):
        counts = [sum(int(r[f'Top-{k}']) for r in details
                      if classification[r['bugset']]['module'] == g) for g in groups]
        ax.bar([x + (i-1)*.25 for x in range(len(groups))], counts, .25, label=f'Top-{k}')
    ax.set_xticks(range(len(groups)), [g.removeprefix('ibex_') for g in groups], rotation=40, ha='right')
    ax.set(ylabel='Bugs localized in all 3 repeats', xlabel='RTL module')
    ax.yaxis.get_major_locator().set_params(integer=True)
    ax.legend()
    for suffix in ['pdf', 'png']:
        fig.savefig(args.results / f'profl_success_distribution.{suffix}', dpi=200)
    plt.close(fig)


if __name__ == '__main__':
    main()
