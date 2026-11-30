"""Protocol tests using synthetic evidence; no simulation or external services."""
import argparse
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

import paper_experiments as paper


class ProtocolTests(unittest.TestCase):
    def test_default_and_ablation(self):
        points = {p['name']: p for p in paper.variants()}
        self.assertEqual(len(points), 30)
        self.assertIn('head_quad', points['ProFL']['args'])
        self.assertNotIn('--reduce-insts', points['ProFL-FTCR']['args'])
        self.assertEqual(points['ProFL-MGBM']['mode'], 'random')
        self.assertEqual(points['P-Wit']['mode'], 'withw')
        self.assertIn('random', points['ProFL-PTCS']['args'])
        self.assertEqual([p['name'] for p in points.values() if p['group'] == 'timing'],
                         ['ProFL', 'ProFL-FTCR'])

    def test_three_repeat_intersection_and_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = dict(cases=[['0', 'a.sv.diff'], ['1', 'b.sv.diff']],
                        points=[dict(name='ProFL')])
            (root / 'plan.json').write_text(json.dumps(plan))
            for repeat, ranks in enumerate([['top-1', 'top-2'], ['top-5', 'top-2'],
                                            ['top-10', 'top-10.5']], 1):
                run = root / 'ProFL' / f'repeat-{repeat}'
                run.mkdir(parents=True)
                (run / 'completed.json').write_text('{}')
                paper.write_tsv(run / 'summary.tsv', [dict(bugset=str(i), diff=d, status='OK',
                    **{'top-k': ranks[i]}) for i, d in enumerate(['a.sv.diff', 'b.sv.diff'])],
                    ['bugset', 'diff', 'status', 'top-k'])
            args = argparse.Namespace(output=root)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(paper.aggregate(args), 0)
            rows = paper.read_tsv(root / 'three_repeat_summary.tsv')
            self.assertEqual([rows[0][f'Top-{k}'] for k in [1, 5, 10]], ['0', '0', '1'])
            detail = paper.read_tsv(root / 'three_repeat_details.tsv')
            self.assertAlmostEqual(float(detail[1]['MAR@10']), 5.0)
            (root / 'ProFL/repeat-3/completed.json').unlink()
            with redirect_stdout(io.StringIO()):
                self.assertEqual(paper.aggregate(args), 1)
            rows = paper.read_tsv(root / 'three_repeat_summary.tsv')
            self.assertEqual(rows[0]['Top-10'], '0')
            self.assertEqual(rows[0]['complete'], '0')

    def test_bug_workdir_is_outside_repository(self):
        args = argparse.Namespace(output=paper.ROOT / 'logs/test',
                                  dataset=paper.ROOT / 'verify_dataset', case='0', jobs=1)
        _, cmd = paper.command(paper.variants()[0], 1, args)
        temporary = Path(cmd[cmd.index('-t') + 1])
        self.assertFalse(temporary.is_relative_to(paper.ROOT))
        self.assertIn('ProFL', temporary.parts)

    def test_dataset_audit(self):
        from collections import Counter
        from paper_dataset import audit
        counts = Counter(audit(p)[0] for p in (paper.ROOT / 'verify_dataset').glob('[0-9]*/*.sv.diff'))
        self.assertEqual(counts, dict(constant=54, operator=39, identifier=27, expression_or_manual=6))
        self.assertEqual(len(paper.cases(paper.ROOT / 'verify_dataset')), 126)

    def test_duplicate_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'plan.json').write_text(json.dumps(dict(cases=[['0', 'a.sv.diff']],
                                                           points=[dict(name='ProFL')])))
            run = root / 'ProFL/repeat-1'
            run.mkdir(parents=True)
            row = dict(bugset='0', diff='a.sv.diff', status='OK', **{'top-k': 'top-1'})
            paper.write_tsv(run / 'summary.tsv', [row, row], list(row))
            with self.assertRaises(ValueError):
                paper.aggregate(argparse.Namespace(output=root))


if __name__ == '__main__':
    unittest.main()
