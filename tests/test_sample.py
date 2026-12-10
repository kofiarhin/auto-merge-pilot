import unittest

from sample import classify


class SampleTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(classify('one'), 'valid')
        self.assertEqual(classify('two'), 'valid')

    def test_invalid(self):
        self.assertEqual(classify('invalid'), 'invalid')
