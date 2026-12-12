"""Mob program fixes no scenario can reach (#89, #131).

The mob scenarios play programs from the fixture areas, but these need what a fixture can't hold, a fight can't
reach or the scenario output can't show: a program line past MAX_STRING_LENGTH (the boot's string space has no room
for one), an hpcnt trigger on a mob with max_hit 0 (fight.c's dam_message divides by it first), a forced command that
frees the next character in char_list, and the stats mob remove takes away. So these build the mobs by hand in a
world booted from tools/fixtures/files/oldformat.are.

Part of QuickMUD-Python, derived from DikuMUD (c) 1990-91 Sebastian Hammer, Michael Seifert, Hans Henrik Staerfeldt,
Tom Madsen and Katja Nyboe; Merc (c) 1992-93 Michael Chastain, Michael Quan and Mitchell Tse; and ROM 2.4
(c) 1993-98 Russ Taylor. Written for QuickMUD-Python; no single C source.
Licence terms: README.md#licence-terms and doc/.
"""

from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from quickmud.core import log
from quickmud.data import constants as C
from quickmud.entities import game as game_module
from quickmud.entities.boot import boot_db
from quickmud.entities.create import create_mobile, create_object
from quickmud.entities.handler import char_to_room, equip_char, extract_char, obj_to_char
from quickmud.systems import mobcmds, mobprog
from quickmud.world.index import Affect, MobProgRef

REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tools" / "fixtures" / "files" / "oldformat.are"
ROOM = 31000


class MobPrograms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "area.lst").write_text("oldformat.are\n$\n")
            Path(d, "music.txt").write_text("#\n")
            Path(d, "oldformat.are").write_bytes(FIXTURE.read_bytes())
            with log.capture():
                cls.game = boot_db(Path(d), 1763400000, {"QUICKMUD_SEED": "1"})

    def setUp(self):
        self.previous, game_module.current = game_module.current, self.game
        self.made = []

    def tearDown(self):
        for ch in self.made:
            if ch.valid:
                extract_char(self.game, ch, True)
        game_module.current = self.previous

    def mob(self, vnum=31000, progs=()):
        p = self.game.index.mobs[vnum]
        if progs:
            p = replace(p, mprogs=list(progs), mprog_flags=sum({r.trig_type for r in progs}))
        ch = create_mobile(self.game, p)
        char_to_room(ch, self.game.index.get_room_index(ROOM))
        self.made.append(ch)
        return ch

    def test_hpcnt_on_a_mob_with_no_hit_points(self):
        # the C divided by max_hit; now it's UMAX (1, max_hit), as the hpcnt if-check has it
        doll = self.mob(progs=[MobProgRef(C.TRIG_HPCNT, 1, "50", "sleep")])
        doll.hit = doll.max_hit = 0
        with log.capture():
            mobprog.mp_hprct_trigger(doll, None)
        self.assertEqual(doll.position, C.POS_SLEEPING)

    def test_a_line_past_max_string_length_is_cut_and_the_program_goes_on(self):
        mob = self.mob()
        with log.capture():
            mobprog.program_flow(1, "nod " + "x" * 5000 + "\nsleep\n", mob, None, None, None)
        self.assertEqual(mob.position, C.POS_SLEEPING)
        self.assertEqual(self.game.mprog_call_level, 0)

    def test_mob_remove_unequips_the_victim(self):
        # the C unequipped the mob, so a worn object's bonus came off the mob and stayed on the victim (#89)
        mob, victim = self.mob(), self.mob(31001)
        ring = create_object(self.game, self.game.index.objs[31000], 0)
        ring.affected.append(Affect(C.TO_OBJECT, -1, 10, -1, C.APPLY_STR, 2, 0))
        obj_to_char(ring, victim)
        equip_char(victim, ring, C.WEAR_FINGER_L)
        self.assertEqual(victim.mod_stat[C.STAT_STR], 2)
        with log.capture() as lines:
            mobcmds.do_mpremove(mob, "%s all" % victim.name.split()[0])
        self.assertEqual((victim.mod_stat[C.STAT_STR], mob.mod_stat[C.STAT_STR]), (0, 0))
        self.assertEqual(victim.carrying, [])
        self.assertEqual(lines, [])  # no "Unequip_char: already unequipped."

    def test_an_expansion_past_max_string_length_is_cut(self):
        # the C wrote past program_flow's buffer (#131)
        mob = self.mob()
        text = mobprog.expand_arg("$I" * 400, mob, None, None, None, [None])
        self.assertEqual(len(text), C.MAX_STRING_LENGTH - 1)
        self.assertTrue(text.startswith(mob.short_descr * 2))

    def test_mob_flee_only_when_fighting_and_the_fight_ends(self):
        # the C fled only when not fighting (#89); getting out ends the fight, as do_flee does
        coward, foe = self.mob(), self.mob(31001)
        with mock.patch.object(mobcmds, "number_door", lambda: 1), log.capture():  # 31000's only exit, east
            mobcmds.do_mpflee(coward, "")
            self.assertEqual(coward.in_room.vnum, ROOM)
            coward.fighting, foe.fighting = foe, coward
            coward.position = foe.position = C.POS_FIGHTING
            mobcmds.do_mpflee(coward, "")
        self.assertEqual(coward.in_room.vnum, 31001)
        self.assertEqual((coward.fighting, foe.fighting), (None, None))

    def forced(self, run, victims):
        """Run a force, where forcing the first victim frees the second; return which victims were forced."""
        calls = []

        def fake_interpret(ch, argument):
            calls.append(ch)
            if ch is victims[0]:
                extract_char(self.game, victims[1], True)

        with mock.patch.object(mobcmds, "interpret", fake_interpret):
            run()
        return [ch for ch in calls if ch in victims]  # the fixture's own guard is forced too

    def test_force_all_goes_on_past_a_character_the_command_frees(self):
        forcer = self.mob()
        forcer.level = 60  # force all reaches those of lower trust
        c, b, a = self.mob(), self.mob(), self.mob()  # each goes to the head of char_list: a, b, c
        calls = self.forced(lambda: mobcmds.do_mpforce(forcer, "all smile"), [a, b, c])
        self.assertEqual(calls, [a, c])

    def test_vforce_goes_on_past_a_character_the_command_frees(self):
        forcer = self.mob(31001)
        c, b, a = self.mob(), self.mob(), self.mob()
        calls = self.forced(lambda: mobcmds.do_mpvforce(forcer, "31000 smile"), [a, b, c])
        self.assertEqual(calls, [a, c])


if __name__ == "__main__":
    unittest.main()
