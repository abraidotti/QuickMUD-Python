"""Prototypes, resets and the handler functions, on small synthetic areas booted through boot_db.

The stock areas are compared with the C game line by line by ``quickmud_tools port world`` (and its test, which uses
the saved capture). These cover what the stock areas don't reach, or reach too rarely to pin down: the 'F' line
after the race flags, the anti-alignment zap, a dark room's infrared, nested container weights, the UMIN double
draw, an area range of "0 0", the NotPorted branches, and the music file's edge cases.

Part of QuickMUD-Python, derived from DikuMUD (c) 1990-91 Sebastian Hammer, Michael Seifert, Hans Henrik Staerfeldt,
Tom Madsen and Katja Nyboe; Merc (c) 1992-93 Michael Chastain, Michael Quan and Mitchell Tse; and ROM 2.4
(c) 1993-98 Russ Taylor. Written for QuickMUD-Python; no single C source.
Licence terms: README.md#licence-terms and doc/.
"""

import tempfile
import unittest
from pathlib import Path

from quickmud.core import log, rng
from quickmud.core.errors import NotPorted
from quickmud.data import constants as C
from quickmud.data.races import RACE_TABLE
from quickmud.entities import handler
from quickmud.entities.boot import boot_db
from quickmud.entities.resets import _umin_fuzzy
from quickmud.entities.things import Char, Obj
from quickmud.persist import player
from quickmud.world import lookup
from quickmud.world.areafile.reader import Reader
from quickmud.world.index import Affect

BAT = next(r for r in RACE_TABLE if r.name == "bat")
BAT_AFF_BIT = BAT.aff & -BAT.aff  # the lowest affect bit the race gives; the 'F' line below removes it

AREA = f"""#AREA
t.are~
Test~
{{ 1 5}} Me  Test~
0 0

#MOBILES
#30000
guard~
a guard~
a guard stands here.
~
he looks evil.
~
bat~
2 0 -1000 0
5 0 2d6+10 1d1+99 1d4+0 punch
1 2 3 4
0 0 0 0
stand stand male 100
0 0 medium flesh
F aff {BAT_AFF_BIT}
{{trigger}}#0

#OBJECTS
#30010
sack~
a sack~
A sack lies here.~
cloth~
container 0 1
50 0 0 10 50
1 10 0 P
#30011
sword holy~
a holy sword~
A holy sword lies here.~
steel~
weapon {C.ITEM_ANTI_EVIL} 8193
sword 1 6 slash 0
1 60 250 P
#30012
pebble~
a pebble~
A pebble lies here.~
stone~
trash 0 1
0 0 0 0 0
1 7 0 P
#0

#ROOMS
#30000
Dark~
A dark room.
~
0 {C.ROOM_DARK} 3
D1
~
~
0 -1 30001
S
#30001
Light~
A lit room.
~
0 0 0
D3
~
~
0 -1 30000
S
#0

#RESETS
M 0 30000 5 30000 2
E 0 30011 0 16
M 0 30000 5 30000 2
G 0 30012 0
M 0 30000 5 30000 2
O 0 30010 0 30001
P 0 30012 -1 30010 3
S

{{progs}}#$
"""

PROGS = "#MOBPROGS\n#30050\nsay hi~\n#0\n\n"


def boot_area(trigger: str = "", progs: str = "", seed: str = "1", music: str | None = "#\n"):
    text = AREA.replace("{trigger}", trigger).replace("{progs}", progs)
    with tempfile.TemporaryDirectory() as d:
        Path(d, "area.lst").write_text("t.are\n$\n")
        if music is not None:
            Path(d, "music.txt").write_text(music)  # load_songs crashes the C without one
        Path(d, "t.are").write_text(text)
        with log.capture() as lines:
            game = boot_db(Path(d), 1763400000, {"QUICKMUD_SEED": seed})
    return game, lines


class Prototypes(unittest.TestCase):
    def test_load_mobiles_transforms(self):
        game, _ = boot_area()
        m = game.index.get_mob_index(30000)
        self.assertEqual(m.act, 2 | C.ACT_IS_NPC | BAT.act)
        self.assertEqual(m.affected_by, BAT.aff & ~BAT_AFF_BIT)  # race flags in, then the 'F' line out
        self.assertEqual(m.race, lookup.race_lookup("bat"))
        self.assertEqual(m.long_descr, "A guard stands here.\n\r")  # upper-cased, and fread_string's \n\r
        self.assertEqual(m.description, "He looks evil.\n\r")
        self.assertEqual(m.ac, (10, 20, 30, 40))
        self.assertEqual(m.dam_type, lookup.attack_lookup("punch"))

    def test_assign_area_vnum(self):
        game, _ = boot_area()
        area = game.index.areas[0]
        self.assertEqual((area.min_vnum, area.max_vnum), (30000, 30012))  # "0 0" in the file


class Resets(unittest.TestCase):
    def setUp(self):
        self.game, self.log = boot_area()
        ix = self.game.index
        self.dark, self.lit = ix.get_room_index(30000), ix.get_room_index(30001)

    def test_room_limit_and_infrared(self):
        self.assertEqual(len(self.dark.people), 2)  # the third 'M' finds two there already
        for mob in self.dark.people:
            self.assertTrue(mob.affected_by & C.AFF_INFRARED)  # made in a dark room
        self.assertEqual(self.game.index.get_mob_index(30000).count, 2)

    def test_evil_guard_is_zapped_by_the_holy_sword(self):
        sword = next(o for o in self.game.object_list if o.index.vnum == 30011)
        self.assertIs(sword.in_room, self.dark)
        self.assertIsNone(sword.carried_by)
        self.assertEqual(sword.wear_loc, -1)
        first = self.game.char_list[-1]  # created first: the char list is newest first
        self.assertEqual((first.carry_number, first.carry_weight), (0, 0))
        self.assertEqual(first.armor, [10, 20, 30, 40])  # nothing was worn

    def test_given_item(self):
        second = self.game.char_list[0]
        pebble = second.carrying[0]
        self.assertEqual(pebble.index.vnum, 30012)
        self.assertEqual((pebble.wear_loc, second.carry_number, second.carry_weight), (-1, 1, 7))

    def test_container_filled(self):
        (sack,) = self.lit.contents
        self.assertEqual(sack.index.vnum, 30010)
        self.assertEqual(len(sack.contains), 3)
        self.assertEqual(sack.cost, 0)  # 'O' resets make it free
        # value[4] is 50%, applied to each item and truncated each time: 10 + 3 * 3, not 10 + 21 / 2
        self.assertEqual(handler.get_obj_weight(sack), 10 + 3 * (7 * 50 // 100))

    def test_act_trigger_runs_only_on_its_phrase(self):
        # The zap's act() messages reach the guards. A trigger whose phrase isn't in them does nothing, as in the C.
        from unittest import mock

        from quickmud.systems import mobprog

        with mock.patch.object(mobprog, "program_flow") as flow:
            boot_area(trigger="M act 30050 hello~\n", progs=PROGS)
            self.assertFalse(flow.called)
            boot_area(trigger="M act 30050 zapped~\n", progs=PROGS)
            self.assertTrue(flow.called)
            self.assertEqual(flow.call_args.args[0], 30050)


class OwnStrings(unittest.TestCase):
    """The C's pointer comparison in fwrite_obj and fwrite_pet: a string is the object's own once it's assigned."""

    def setUp(self):
        self.game, _ = boot_area()

    def test_construction_marks_nothing(self):
        # Fails if own_strings is moved before the string fields: __init__ would mark them.
        self.assertEqual(Obj(name="a", short_descr="b", description="c").own_strings, set())
        self.assertEqual(Char(short_descr="a", long_descr="b", description="c").own_strings, set())

    def test_made_from_a_prototype_marks_nothing(self):
        self.assertTrue(self.game.object_list and self.game.char_list)
        for thing in self.game.object_list + self.game.char_list:
            self.assertEqual(thing.own_strings, set())

    def test_assigning_marks_even_the_same_text(self):
        obj = self.game.object_list[0]
        obj.short_descr = obj.index.short_descr  # a restring to the same text is still a new pointer in the C
        self.assertEqual(obj.own_strings, {"short_descr"})
        mob = self.game.char_list[0]
        mob.name = "renamed"  # not compared: fwrite_pet always writes Name
        mob.description = "A neck tag.\n\r"
        self.assertEqual(mob.own_strings, {"description"})

    def test_read_from_a_player_file_and_written_again(self):
        ch = Char(level=5)
        text = "Vnum 30012\nNest 0\nName pebble~\nEnd\n"  # fread_obj has read "#O"; the Name is the prototype's
        player.fread_obj(self.game, ch, Reader(text), [None] * 100)
        (pebble,) = ch.carrying
        self.assertEqual(pebble.own_strings, {"name"})
        written = player.fwrite_obj(ch, ch.carrying, 0)
        self.assertIn("Name pebble~\n", written)
        self.assertNotIn("ShD", written)


class Handler(unittest.TestCase):
    def test_weight_and_number_of_nested_containers(self):
        inner = Obj(item_type=C.ITEM_CONTAINER, weight=4, value=[0, 0, 0, 0, 50])
        stone = Obj(item_type=C.ITEM_TRASH, weight=7)
        inner.contains.append(stone)
        outer = Obj(item_type=C.ITEM_CONTAINER, weight=10, value=[0, 0, 0, 0, 100])
        outer.contains.append(inner)
        self.assertEqual(handler.get_obj_weight(inner), 4 + 3)  # 7 * 50 / 100, truncated
        self.assertEqual(handler.get_obj_weight(outer), 10 + 7)
        self.assertEqual(handler.get_obj_number(outer), 1)  # containers don't count; the stone does

    def test_affect_modify_adds_and_removes(self):
        game, _ = boot_area()
        mob = game.char_list[0]
        before = (mob.affected_by, list(mob.armor), mob.saving_throw)
        paf = Affect(C.TO_AFFECTS, -1, 1, -1, C.APPLY_AC, -5, C.AFF_HASTE)
        handler.affect_modify(mob, paf, True)
        self.assertTrue(mob.affected_by & C.AFF_HASTE)
        self.assertEqual(mob.armor, [a - 5 for a in before[1]])
        handler.affect_modify(mob, paf, False)
        self.assertEqual((mob.affected_by, mob.armor, mob.saving_throw), before)


class UminTwice(unittest.TestCase):
    def draws(self, fn):
        rng.srandom(7)
        out = fn()
        return out, rng.random()  # the next draw shows how many were used

    def test_two_draws_below_the_cap(self):
        expected = self.draws(lambda: (rng.number_fuzzy(10), rng.number_fuzzy(10))[1])
        self.assertEqual(self.draws(lambda: _umin_fuzzy(10)), expected)

    def test_one_draw_at_the_cap(self):
        expected = self.draws(lambda: (rng.number_fuzzy(60), C.LEVEL_HERO - 1)[1])
        self.assertEqual(self.draws(lambda: _umin_fuzzy(60)), expected)


class Lookups(unittest.TestCase):
    def test_what_each_returns_for_no_match(self):
        self.assertEqual(lookup.race_lookup("nonesuch"), 0)
        self.assertEqual(lookup.attack_lookup(""), 0)
        self.assertEqual(lookup.weapon_type("nonesuch"), C.WEAPON_EXOTIC)
        self.assertEqual(lookup.skill_lookup("nonesuch"), -1)
        self.assertEqual(lookup.item_lookup("nonesuch"), -1)

    def test_first_prefix_match_wins(self):
        self.assertEqual(lookup.position_lookup("st"), C.POS_STUNNED)  # before "standing" in position_table
        self.assertEqual(lookup.skill_lookup("sanct"), lookup.skill_lookup("sanctuary"))


class Songs(unittest.TestCase):
    """music.c load_songs, on files the stock music.txt doesn't stand for."""

    def test_songs_up_to_the_hash(self):
        game, _ = boot_area(music="Band~\nFirst~\n  one\ntwo\n~\nOther~\nSecond~\n~\n#\n")
        first, second, third = game.songs[:3]
        self.assertEqual((first.group, first.name, first.lines, first.lyrics[:2]), ("Band", "First", 2, ["one", "two"]))
        self.assertEqual((second.name, second.lines), ("Second", 0))
        self.assertIsNone(third.name)  # do_play's lists stop here
        self.assertEqual(game.channel_songs, [-1] * 11)

    def test_too_many_lines(self):
        # The 101st line logs a bug; the song keeps its first 100 lines, and the rest of its lyrics are skipped to its
        # ~, so the next song reads as it should. It used to stop without setting lines, and read the rest as the next
        # song (abraidotti/QuickMUD-Python#83).
        lyrics = "".join("line %d\n" % i for i in range(103))
        game, lines = boot_area(music="Band~\nLong~\n" + lyrics + "~\nOther~\nSong~\nx\n~\n#\n")
        self.assertTrue(any("Too many lines in a song -- limit is  100." in line for line in lines), lines)
        first, second = game.songs[:2]
        self.assertEqual((first.lines, first.lyrics[99]), (100, "line 99"))
        self.assertEqual((second.group, second.name, second.lines, second.lyrics[0]), ("Other", "Song", 1, "x"))

    def test_no_music_file(self):
        # fopen fails: a bug is logged and the boot goes on with no songs. The C called fclose (NULL), a crash
        # (abraidotti/QuickMUD-Python#83).
        game, lines = boot_area(music=None)
        self.assertTrue(any("Couldn't open music file, no songs available." in line for line in lines), lines)
        self.assertIsNone(game.songs[0].name)


if __name__ == "__main__":
    unittest.main()
