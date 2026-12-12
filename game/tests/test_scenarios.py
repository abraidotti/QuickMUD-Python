"""The differential harness's goldens, replayed in pure Python: no Docker, no C build (#35, decision 4).

Each game/tests/data/scenarios/NAME.scn has a NAME.golden: what the C game printed for it, through
tools/oracle/scenario.c at the c-final tag. Here the Python game plays the same file, and every line must match.
A golden's first line says where it came from: "c-final", or "python" once a deliberate change (a bug fix) has saved
it again from the Python game (quickmud_tools port scenarios --save).

Part of QuickMUD-Python, derived from DikuMUD (c) 1990-91 Sebastian Hammer, Michael Seifert, Hans Henrik Staerfeldt,
Tom Madsen and Katja Nyboe; Merc (c) 1992-93 Michael Chastain, Michael Quan and Mitchell Tse; and ROM 2.4
(c) 1993-98 Russ Taylor. Written for QuickMUD-Python; no single C source.
Licence terms: README.md#licence-terms and doc/.
"""

import unittest
from pathlib import Path

from quickmud.testing import watchdog
from quickmud.testing.scenario import EXPECT_STOP, GOLDEN_SOURCES, difference, esc, kept_form, play_fresh

REPO = Path(__file__).resolve().parents[2]
SCENARIOS = Path(__file__).parent / "data" / "scenarios"


class Goldens(unittest.TestCase):
    def test_every_scenario_has_a_golden_that_says_where_it_came_from(self):
        files = sorted(SCENARIOS.glob("*.scn"))
        self.assertTrue(files)
        for scn in files:
            with self.subTest(scenario=scn.stem):
                golden = scn.with_suffix(".golden")
                self.assertTrue(golden.exists(), "no golden: quickmud_tools port scenarios --save --only NAME")
                lines = golden.read_text(encoding="latin-1").splitlines()
                self.assertIn(lines[0], GOLDEN_SOURCES)
                if lines[0] == "python":  # saved from the game: its kept differences are written set aside
                    self.assertEqual([x for x in lines if kept_form(x) != x], [])

    def test_python_matches_the_c(self):
        for scn in sorted(SCENARIOS.glob("*.scn")):
            golden = scn.with_suffix(".golden")
            if not golden.exists():
                continue
            watchdog.arm()  # the limit is per scenario: this test plays them all
            with self.subTest(scenario=scn.stem):
                text = scn.read_text(encoding="latin-1")
                c = golden.read_text(encoding="latin-1").splitlines()[1:]
                self.assertIsNone(difference(c, play_fresh(text, REPO), text))


class Difference(unittest.TestCase):
    C = ['step 1 "look"', 'out a "Welcome to QuickMUD-Python."', "rng 1 0", 'step 2 "sc"', 'out a "scan"', "rng 1 0"]

    def test_lines_must_match(self):
        self.assertIsNone(difference(self.C, list(self.C), ""))
        py = self.C[:1] + ['out a "Welcome to ROM 2.4."'] + self.C[2:]
        self.assertIn("line 2", difference(self.C, py, ""))

    def test_a_stop_is_a_difference_unless_expected(self):
        py = self.C[:1] + ['out a "Welcome to QuickMUD-Python."', "rng 1 0", 'step 2 "sc"', "stopped NotPorted: do_scan"]
        self.assertIn("line 5", difference(self.C, py, ""))
        self.assertIsNone(difference(self.C, py, EXPECT_STOP + "\n"))
        self.assertIn("didn't", difference(self.C, self.C, EXPECT_STOP))


class Format(unittest.TestCase):
    def test_esc(self):
        self.assertEqual(esc(b'a"\\\n\r\xff\x01~'), '"a\\"\\\\\\n\\r\\xff\\x01~"')
