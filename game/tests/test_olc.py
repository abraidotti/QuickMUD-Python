"""The online builder, offline: bit.c's flag helpers and the parts of olc_save.c no scenario can reach.

What asave writes was compared with the C game byte for byte by port asave until cut-over (every stock area), and the
asave-* scenarios (a fixture area in OLC's format). These pin down fix_string, flag_value, the paths where the C
would crash or can't open a file, and the batch 7a fixes no scenario can reach (#92, #94, #102).

Part of QuickMUD-Python, derived from DikuMUD (c) 1990-91 Sebastian Hammer, Michael Seifert, Hans Henrik Staerfeldt,
Tom Madsen and Katja Nyboe; Merc (c) 1992-93 Michael Chastain, Michael Quan and Mitchell Tse; and ROM 2.4
(c) 1993-98 Russ Taylor. Written for QuickMUD-Python; no single C source.
Licence terms: README.md#licence-terms and doc/.
"""

import io
import tempfile
import unittest
from pathlib import Path

from quickmud.core import log
from quickmud.core.errors import CWouldCrash
from quickmud.data import constants as C
from quickmud.data import flags as F
from quickmud.entities import game as game_module
from quickmud.olc import bits, save
from quickmud.world.index import Reset
from tests.test_commands import boot_game


class Bits(unittest.TestCase):
    def test_stat_or_flags(self):
        self.assertTrue(bits.is_stat(F.SECTOR_FLAGS))
        self.assertFalse(bits.is_stat(F.ROOM_FLAGS))
        self.assertFalse(bits.is_stat(F.PLR_FLAGS))  # not in flag_stat_table at all
        self.assertFalse(bits.is_stat(list(F.SECTOR_FLAGS)))  # by identity, as the C compares pointers

    def test_flag_value(self):
        self.assertEqual(bits.flag_value(F.ROOM_FLAGS, "dark indoors"), C.ROOM_DARK | C.ROOM_INDOORS)
        self.assertEqual(bits.flag_value(F.ROOM_FLAGS, "dark nonsense"), C.ROOM_DARK)
        self.assertEqual(bits.flag_value(F.ROOM_FLAGS, "nonsense"), C.NO_FLAG)
        self.assertEqual(bits.flag_value(F.ROOM_FLAGS, ""), C.NO_FLAG)
        self.assertEqual(bits.flag_value(F.SECTOR_FLAGS, "forest"), C.SECT_FOREST)  # a stat: the whole argument
        self.assertEqual(bits.flag_value(F.SECTOR_FLAGS, "forest city"), C.NO_FLAG)

    def test_flag_string(self):
        self.assertEqual(bits.flag_string(F.ROOM_FLAGS, C.ROOM_DARK | C.ROOM_INDOORS), "dark indoors")
        self.assertEqual(bits.flag_string(F.ROOM_FLAGS, 0), "none")
        self.assertEqual(bits.flag_string(F.SECTOR_FLAGS, C.SECT_FOREST), "forest")
        self.assertEqual(bits.flag_string(F.SECTOR_FLAGS, 99), "none")
        self.assertEqual(bits.flag_string(F.AREA_FLAGS, 0), "none")  # "none" is bit 0, which equals 0
        self.assertEqual(bits.flag_string(F.WEAR_LOC_STRINGS, -1), "in the inventory")


class FixString(unittest.TestCase):
    def test_strips_returns_and_tildes(self):
        self.assertEqual(save.fix_string("one\n\rtwo\n\r"), "one\ntwo\n")
        self.assertEqual(save.fix_string("a~b"), "ab")
        self.assertIsNone(save.fix_string(None))
        self.assertEqual(save._s(save.fix_string(None)), "(null)")

    def test_every_return_and_tilde_goes(self):
        # The C copied the character after one it skipped without looking at it, and a skip onto the end read past
        # the string (#92).
        self.assertEqual(save.fix_string("a\r\rb"), "ab")
        self.assertEqual(save.fix_string("a~~b"), "ab")
        self.assertEqual(save.fix_string("a\r~b"), "ab")
        self.assertEqual(save.fix_string("ab~"), "ab")
        self.assertEqual(save.fix_string("ab\r"), "ab")

    def test_its_buffer_overflows(self):
        self.assertEqual(len(save.fix_string("x" * (save.STRFIX - 1))), save.STRFIX - 1)
        with self.assertRaises(CWouldCrash):
            save.fix_string("x" * save.STRFIX)

    def test_fwrite_flag(self):
        self.assertEqual(save.fwrite_flag(0), "0")
        self.assertEqual(save.fwrite_flag(1 | (1 << 25) | (1 << 26) | (1 << 31)), "AZaf")
        self.assertEqual(save.fwrite_flag(-1), "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef")
        self.assertEqual(save.fwrite_flag(1 << 32), "")  # past the 32 bits it looks at: nothing (the C's long)


class Strings(unittest.TestCase):
    def test_string_replace(self):
        from quickmud.olc.strings import string_replace

        self.assertEqual(string_replace("Planner Delver", "Del", ""), "Planner ver")  # strstr: inside a word
        self.assertEqual(string_replace("a b a", "a", "c"), "c b a")  # the first only
        self.assertEqual(string_replace("abc", "x", "y"), "abc")
        with self.assertRaises(CWouldCrash):
            string_replace("x" * C.MAX_STRING_LENGTH, "x", "")

    def test_unpad_and_proper(self):
        from quickmud.olc.strings import string_proper, string_unpad

        self.assertEqual(string_unpad("  a b  "), "a b")
        self.assertEqual(string_unpad("\ta "), "\ta")  # spaces only
        self.assertEqual(string_unpad("   "), "")
        self.assertEqual(string_proper("ver ver  planner"), "Ver Ver  Planner")
        self.assertEqual(string_proper(""), "")


class StringEditor(unittest.TestCase):
    def test_format_string(self):
        from quickmud.olc.strings import format_string

        self.assertEqual(format_string("hello.  there\n\r"), "Hello.  There\n\r")  # no trailing space (#96)
        self.assertEqual(format_string('a (b.) c "d." e'), 'A (b.)  C "d."  E\n\r')
        self.assertEqual(format_string("x... y"), "X...  Y\n\r")
        wrapped = format_string("word " * 30)
        self.assertTrue(all(len(line) <= 77 for line in wrapped.split("\n\r")))
        with log.capture() as lines:
            self.assertEqual(format_string("a" * 80), "A" + "a" * 74 + "-\n\r" + "a" * 5 + "\n\r")  # none lost (#96)
        self.assertIn("No spaces", "".join(lines))

    def test_format_string_at_the_start_of_its_buffer(self):
        from quickmud.olc.strings import format_string

        # The C read before its buffer for these (#96); now the start of the text is taken as a space.
        for text, out in (("", ""), (" leading", "Leading\n\r"), ("\nx", "X\n\r"), (". x", ".  X\n\r")):
            with self.subTest(text=text):
                self.assertEqual(format_string(text), out)

    def test_lines(self):
        from quickmud.olc.strings import first_arg, merc_getline, numlines, string_lineadd, string_linedel

        text = "one\n\rtwo\n\rthree\n\r"
        self.assertEqual(string_linedel(text, 2), "one\n\rthree\n\r")
        self.assertEqual(string_linedel(text, 9), text)
        self.assertEqual(string_lineadd(text, "new", 1), "new\n\r" + text)
        self.assertEqual(string_lineadd(text, "new", 4), text + "new\n\r")  # one past the last line
        self.assertEqual(string_lineadd(text, "new", 9), text)
        self.assertEqual(string_lineadd("", "new", 1), "new\n\r")
        self.assertEqual(numlines(text), " 1. one\n\r 2. two\n\r 3. three\n\r")
        self.assertEqual(merc_getline("no end"), ("", "no end"))
        self.assertEqual(merc_getline("a\nb"), ("b", "a"))
        self.assertEqual(first_arg("  (two words) rest", False), ("rest", "two words"))
        self.assertEqual(first_arg("%Pct% x", True), ("x", "pct"))

    def test_too_long_and_none(self):
        from quickmud.olc.strings import string_add, string_append
        from quickmud.net.descriptor import new_descriptor
        from quickmud.entities.things import new_char
        from quickmud.world.index import ExtraDescr

        ch = new_char(0)
        ch.desc = new_descriptor()
        ed = ExtraDescr("k", None)
        string_append(ch, (ed, "description"))
        self.assertEqual(ed.description, "")  # a NULL string is made empty
        ed.description = "x" * (C.MAX_STRING_LENGTH - 10)
        string_add(ch, "123456")
        self.assertIsNone(ch.desc.pString)  # "String too long, last line skipped." and out of the editor
        self.assertIn("String too long", ch.desc.outbuf)


class RoomEditor(unittest.TestCase):
    def setUp(self):
        from tests.test_commands import Commands

        self.case = Commands()
        self.case.setUp()
        self.game, self.ch = self.case.game, self.case.ch
        self.ch.pcdata.security = 9
        self.room = self.ch.in_room

    def tearDown(self):
        self.case.tearDown()

    def test_add_reset_slots(self):
        from quickmud.olc.olc import add_reset

        room = self.room
        room.resets = []
        a, b, c, d, e = (Reset(x, 0, 0, 0, 0) for x in "ABCDE")
        add_reset(room, a, 5)  # the first reset goes in whatever the slot
        add_reset(room, b, 1)  # slot 1: first
        add_reset(room, c, 0)  # 0: last
        add_reset(room, d, 2)  # slot 2
        add_reset(room, e, -3)  # negative: last
        self.assertEqual([r.command for r in room.resets], ["B", "D", "A", "C", "E"])

    def test_an_exit_to_nowhere(self):
        from quickmud.olc.act import change_exit
        from quickmud.olc.mem import new_exit

        self.room.exit[1] = new_exit()  # to_room None: the C crashed on its far side (#96)
        self.ch.desc.outbuf = ""
        self.assertTrue(change_exit(self.ch, "door", 1))
        self.assertEqual((self.ch.desc.outbuf, self.room.exit[1].rs_flags), ("Exit flag toggled.\n\r", C.EX_ISDOOR))
        self.ch.desc.outbuf = ""
        self.assertTrue(change_exit(self.ch, "delete", 1))
        self.assertEqual((self.ch.desc.outbuf, self.room.exit[1]), ("Exit unlinked.\n\r", None))

    def test_removing_no_shop_and_a_negative_slot(self):
        from quickmud.olc.act import medit_shop

        self.ch.desc.pEdit = next(iter(self.game.index.mobs.values()))
        self.ch.desc.pEdit.shop = None
        self.ch.desc.outbuf = ""
        self.assertFalse(medit_shop(self.ch, "remove"))  # the C crashed (#100)
        self.assertEqual(self.ch.desc.outbuf, "That mobile has no shop.\n\r")
        medit_shop(self.ch, "assign")
        self.ch.desc.outbuf = ""
        self.assertFalse(medit_shop(self.ch, "type -1 food"))  # the C wrote before the array (#100)
        self.assertEqual(self.ch.desc.outbuf, "Syntax:  shop type [#x0-4] [item type]\n\r")
        self.assertEqual(list(self.ch.desc.pEdit.shop.buy_type), [0] * C.MAX_TRADE)

    def test_dice_are_cut_at_non_digits(self):
        from quickmud.olc.act import _dice_parts

        self.assertEqual(_dice_parts("2d6+10"), ("2", "6", "10"))
        self.assertEqual(_dice_parts("3 d 4 + 5x9"), ("3", "4", "5"))
        self.assertEqual(_dice_parts("d6"), ("", "6", ""))

    def test_resets_inside_nothing(self):
        from quickmud.olc.olc import do_resets

        self.room.area.security = 0
        obj = next(iter(self.game.index.objs))
        before = list(self.room.resets)
        for line in ("1 obj %d inside 99999" % obj, "1 obj 99999 inside %d" % obj):  # the C crashed on the first (#96)
            with self.subTest(line):
                self.ch.desc.outbuf = ""
                do_resets(self.ch, line)
                self.assertEqual(self.ch.desc.outbuf, "Vnum doesn't exist.\n\r")
                self.assertEqual(self.room.resets, before)

    def test_a_bad_reset_is_listed(self):
        from quickmud.olc.olc import display_resets

        self.room.resets = [Reset("O", 99999, 0, self.room.vnum, 0)]
        self.ch.desc.outbuf = ""
        display_resets(self.ch)
        self.assertIn("[ 1] Load Object - Bad Object 99999\n\r", self.ch.desc.outbuf)  # the C never sent it (#96)

    def test_oreset_onto_a_mob(self):
        from quickmud.entities.create import create_mobile, create_object
        from quickmud.entities.handler import char_to_room, get_eq_char, obj_to_char
        from quickmud.olc.act import redit_oreset

        index = self.game.index
        guard = create_mobile(self.game, index.mobs[30000])
        guard.alignment = 0  # or the holy sword zaps him
        char_to_room(guard, self.room)
        obj_to_char(create_object(self.game, index.objs[30012], 0), guard)  # carried, not worn
        self.room.resets = []
        for line, vnum, command in (("30012 guard none", 30012, "G"), ("30011 guard wield", 30011, "E")):
            with self.subTest(line):
                count = index.objs[vnum].count
                self.assertTrue(redit_oreset(self.ch, line))
                self.assertEqual(index.objs[vnum].count, count + 1)  # the C made two (#96)
                rs = self.room.resets[-1]
                self.assertEqual((rs.command, rs.arg1, rs.arg2), (command, vnum, -1))  # no limit (#134 decision 4)
        self.assertEqual(sorted(o.index.vnum for o in guard.carrying), [30011, 30012, 30012])
        self.assertEqual(get_eq_char(guard, C.WEAR_WIELD).index.vnum, 30011)

    def test_oreset_onto_a_player(self):
        from quickmud.olc.act import redit_oreset

        self.room.resets = []
        self.ch.desc.outbuf = ""
        self.assertFalse(redit_oreset(self.ch, "30012 tester none"))  # the C crashed (#96)
        self.assertEqual((self.ch.desc.outbuf, self.room.resets), ("REdit:  That's not a mobile.\n\r", []))


class StringSpaceAndOdds(unittest.TestCase):
    def test_strings_are_kept_once(self):
        from quickmud.world.areafile.reader import Reader, StringSpace

        space = StringSpace()
        r = Reader("one~ two~ one~ ~ three\n")
        r.space = space
        for _ in range(4):
            r.read_string()
        r.read_string_eol()
        self.assertEqual((space.count, space.used), (3, (8 + 3 + 1) * 2 + (8 + 5 + 1)))  # "" and a repeat take nothing

    def test_the_space_runs_out(self):
        from quickmud.world.areafile.reader import MAX_STRING, AreaParseError, Reader, StringSpace

        space = StringSpace()
        space.used = MAX_STRING - C.MAX_STRING_LENGTH - 8  # just room for one more check
        r = Reader("a~ b~\n")
        r.space = space
        r.read_string()
        with self.assertRaises(AreaParseError) as e:
            r.read_string()
        self.assertIn("Fread_string: MAX_STRING 1413120 exceeded.", str(e.exception))

    def test_slot_lookup(self):
        from quickmud.data.skills import SKILL_TABLE
        from quickmud.systems.magic import slot_lookup

        sn = next(k for k, s in enumerate(SKILL_TABLE) if s.slot > 0)
        self.assertEqual(slot_lookup(SKILL_TABLE[sn].slot), sn)
        self.assertEqual(slot_lookup(0), -1)
        self.assertEqual(slot_lookup(99999), -1)
        with log.capture(), self.assertRaises(SystemExit):
            slot_lookup(99999, booting=True)

    def test_a_dazed_level_based_skill_and_a_bad_sn(self):
        # sn -1 is the level-based shorthand: dazed, it's two thirds, as a skill (#104). MAX_SKILL is one past the
        # table, and -1000 far before it: bad sns, logged, and not read, dazed or not. (Python's [-1] is recall,
        # whose spell_fun is spell_null, so sn -1 alone can't show the daze branch reading the table.)
        from quickmud.entities.handler import get_skill
        from quickmud.entities.things import new_char, new_pcdata

        ch = new_char(0)
        ch.pcdata = new_pcdata()
        ch.level, ch.daze = 12, 1
        self.assertEqual(get_skill(ch, -1), 20)  # 12 * 5 / 2 = 30, dazed: 2 * 30 / 3
        with log.capture() as lines:
            self.assertEqual(get_skill(ch, C.MAX_SKILL), 0)
            self.assertEqual(get_skill(ch, -1000), 0)
        self.assertEqual(lines, ["[*****] BUG: Bad sn %d in get_skill." % C.MAX_SKILL,
                                 "[*****] BUG: Bad sn -1000 in get_skill."])

    def test_improving_an_exotic_weapon_does_nothing(self):
        # An exotic weapon's sn is -1, no skill: check_improve returns (#104). Python's [-1] would read
        # skill_table's last row (recall, learnable at level 1) and learned's last slot, which is set here, so
        # reading them would draw a random number.
        import copy

        from quickmud.core import rng
        from quickmud.entities.things import new_char, new_pcdata
        from quickmud.systems.skills import check_improve

        ch = new_char(0)
        ch.pcdata = new_pcdata()
        ch.level = 10
        ch.pcdata.learned[-1] = 50
        before = copy.deepcopy(rng._rng.__dict__)
        check_improve(ch, -1, True, 2)
        self.assertEqual(rng._rng.__dict__, before)
        self.assertEqual((ch.pcdata.learned[-1], ch.exp), (50, 0))


class Saving(unittest.TestCase):
    def setUp(self):
        self.game = boot_game()
        self.saved, game_module.current = game_module.current, self.game
        self.dir = tempfile.TemporaryDirectory()
        self.game.area_dir = self.dir.name
        self.area = self.game.index.areas[0]

    def tearDown(self):
        game_module.current = self.saved
        self.dir.cleanup()

    def resets(self, *resets) -> str:
        room = next(r for r in self.game.index.rooms.values() if r.area is self.area)
        room.resets = list(resets)
        out = io.StringIO()
        with log.capture() as lines:
            save.save_resets(out, self.area)
        return out.getvalue(), lines

    def test_resets_with_no_mob_and_bad_commands(self):
        obj = next(iter(self.game.index.objs))
        text, lines = self.resets(Reset("G", obj, 0, 0, 0), Reset("D", 0, 0, 0, 0), Reset("X", 0, 0, 0, 0))
        self.assertIn("is given to !NO_MOB!\n", text)
        self.assertIn("Save_resets: !NO_MOB! in [t.are]", "".join(lines))
        self.assertIn("Save_resets: bad command X.", "".join(lines))

    def test_resets_to_nothing_crash(self):
        for rs in (Reset("M", 99999, 0, 0, 0), Reset("O", 99999, 0, 0, 0), Reset("R", 99999, 0, 0, 0)):
            with self.subTest(rs.command), self.assertRaises(CWouldCrash):
                self.resets(rs)

    def test_an_invalid_affect_where(self):
        obj = next(iter(self.game.index.objs.values()))
        obj.affected = [save_affect(where=9)]
        out = io.StringIO()
        with log.capture() as lines:
            save.save_object(out, obj)
        self.assertIn("F\n1 2 C\n", out.getvalue())  # the where letter is left out
        self.assertIn("olc_save: Invalid Affect->where", "".join(lines))

    def test_a_file_that_wont_open(self):
        # save_area logs and returns; the C went on, and wrote to a NULL file (#92).
        self.game.area_dir = str(Path(self.dir.name) / "missing")
        with log.capture() as lines:
            save.save_area_list(self.game)
        self.assertIn("Save_area_list: fopen", "".join(lines))
        with log.capture() as lines:
            save.save_area(self.area)
        self.assertEqual(lines, ["[*****] BUG: Open_area: fopen"])

    def test_changed_help_files(self):
        ha = save_help_area(self.game)
        save.do_asave(None, "world")  # with no character: saves the changed help file, and says nothing
        text = (Path(self.dir.name) / "h.hlp").read_text(encoding="latin-1")
        self.assertEqual(text, "#HELPS\n0 TEST~\nSome text.\n~\n\n-1 $~\n\n#$\n")
        self.assertFalse(ha.changed)

    def test_an_areas_own_help_file_is_left_to_the_area(self):
        # The help file of an area is the area's file: save_other_helps leaves it for save_area, which writes it
        # whole. The C wrote it with nothing but the helps (#102).
        from quickmud.world.index import Help, HelpArea

        path = Path(self.dir.name) / self.area.file_name
        path.write_text("the area's file\n", encoding="latin-1")
        ha = HelpArea(self.area.file_name, self.area, [Help(0, "TEST", "Some text.\n\r")], changed=True)
        self.game.index.had_list.insert(0, ha)
        save.save_other_helps(None)
        self.assertEqual(path.read_text(encoding="latin-1"), "the area's file\n")
        self.assertTrue(ha.changed)  # still to be saved, with the area

    def test_changed_areas_from_no_character(self):
        self.area.area_flags |= C.AREA_CHANGED
        with log.capture() as lines:
            save.do_asave(None, "changed")
        text = "".join(lines)
        self.assertIn("Saved zones:", text)
        self.assertIn("%24s - '%s'" % (self.area.name, self.area.file_name), text)
        self.assertNotIn("None.", text)
        self.assertFalse(self.area.area_flags & C.AREA_CHANGED)
        with log.capture() as lines:
            save.do_asave(None, "changed")
        self.assertIn("None.", "".join(lines))


class Builders(unittest.TestCase):
    """IS_BUILDER (#94): security 0 is never enough, and builder names are whole words, ignoring case."""

    def setUp(self):
        from quickmud.entities.things import new_char, new_pcdata

        self.game = boot_game()
        self.area = self.game.index.areas[0]
        self.ch = new_char(0)
        self.ch.name, self.ch.pcdata = "Del", new_pcdata()

    def builds(self, builders: str, security: int, own: int) -> bool:
        from quickmud.entities.handler import is_builder

        self.area.builders, self.area.security, self.ch.pcdata.security = builders, security, own
        return is_builder(self.ch, self.area)

    def test_security(self):
        self.assertTrue(self.builds("None", 3, 5))
        self.assertFalse(self.builds("None", 5, 3))
        self.assertFalse(self.builds("None", 0, 0))  # the C let anyone edit an area at security 0
        self.assertTrue(self.builds("None", 0, 1))

    def test_names_are_whole_words(self):
        self.assertFalse(self.builds("Delver", 9, 0))  # the C found "Del" inside "Delver"
        self.assertTrue(self.builds("Planner Del", 9, 0))
        self.assertTrue(self.builds("planner del", 9, 0))  # ignoring case: the C's strstr didn't
        self.assertFalse(self.builds("Allan", 9, 0))  # the C read "All" inside "Allan" as everyone
        self.assertTrue(self.builds("Planner All", 9, 0))


class Scan(unittest.TestCase):
    def test_an_exit_to_no_room(self):
        # scan stops at an exit to no room; the C read that room's exits (#102).
        from quickmud.commands.scan import do_scan
        from quickmud.olc.mem import new_exit
        from tests.test_commands import Commands

        case = Commands()
        case.setUp()
        try:
            case.ch.in_room.exit[C.DIR_NORTH] = new_exit()  # to_room None
            self.assertIn("Looking north you see:\n\r", case.say("scan north"))
        finally:
            case.tearDown()


def save_affect(where):
    from quickmud.world.index import Affect

    return Affect(where, -1, 1, -1, 1, 2, 4)


def save_help_area(game):
    from quickmud.world.index import Help, HelpArea

    ha = HelpArea("h.hlp", None, [Help(0, "TEST", "Some text.\n\r")], changed=True)
    game.index.had_list.insert(0, ha)
    return ha


if __name__ == "__main__":
    unittest.main()
