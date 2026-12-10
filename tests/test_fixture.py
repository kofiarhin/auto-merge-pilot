import unittest
from pathlib import Path

class FixtureTest(unittest.TestCase):
    def test_value(self):
        self.assertIn(Path('fixture.txt').read_text().strip(), ('one', 'two'))
