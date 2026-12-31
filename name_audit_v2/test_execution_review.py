"""Exercises alias changes without model data or a working database."""
import unittest
from unittest.mock import patch

import execution_review as audit


class TraceTest(unittest.TestCase):
    def setUp(self):
        self.records = {
            'example_bridge24.jsonl.gz': [{'id': 'p', 'primary2': True}],
            'example_factorial.jsonl.gz': [],
            'factorial_changes.jsonl.gz': [
                ('p', 'RT', (1,), ('stem',), 'shared', 'alt', 'new'),
                ('p', 'TR', (2,), ('opts',), 'other', 'shared', 'old'),
                ('p', 'TT', (3,), (), 'same', 'same', 'old'),
            ],
        }
        self.trace = self.records['example_factorial.jsonl.gz']
        # RT leaves the old RR slot, while TR joins it.
        for tag,slots in [('v1', (0,1,1,2,3)), ('v2', (0,1,4,1,3))]:
            for arm,n in zip(('O','RR','RT','TR','TT'), slots, strict=True):
                b,s = divmod(n,4)
                canonical = ('O','RR','TR','TT','RT')[n]
                text = ('original','shared','other','same','alt')[n]
                self.trace.append([tag,'p',arm,'main',canonical,b,s,'group'+str(b),text])

    def check_trace(self):
        with patch.object(audit,'lines',lambda path: iter(self.records[path.name])):
            return audit.factorial_changes('example')

    def test_changed_cells_share_a_direction(self):
        self.assertEqual(self.check_trace(), (1,1,2))

    def test_different_text_in_old_slot(self):
        self.trace[7][5:8] = self.trace[1][5:8]
        with self.assertRaises(AssertionError):
            self.check_trace()

    def test_unreported_change(self):
        del self.records['factorial_changes.jsonl.gz'][0]
        with self.assertRaises(AssertionError):
            self.check_trace()

    def test_omitted_arm(self):
        self.trace.pop()
        with self.assertRaises(AssertionError):
            self.check_trace()

    def test_duplicate_reply(self):
        self.trace.append(self.trace[0])
        with self.assertRaises(AssertionError):
            self.check_trace()

    def test_inconsistent_batch_hash(self):
        self.trace[0][7] = 'wrong'
        with self.assertRaises(AssertionError):
            self.check_trace()


if __name__ == '__main__':
    unittest.main()
