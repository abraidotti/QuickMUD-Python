"""hedit.c: the help editor, and lookup.c's help_lookup and had_lookup.

Helps are in two lists: every help (Index.helps, the C's help_first), and each help file's own (HelpArea.helps,
first and then next_area), which is what asave writes. Deleting a list's last help moves its end back. The C left
help_last, and a help file's last, on the deleted help, so a help made after that joined neither list: help and
hedit couldn't find it, and asave never wrote it (#102).

Editing a help marks its help file changed, and its area too when the help file is an area's own, so asave writes
the area whole (#102). The C marked only the help file, and asave changed then wrote the area's file with nothing
but its helps.

Part of QuickMUD-Python, derived from DikuMUD (c) 1990-91 Sebastian Hammer, Michael Seifert, Hans Henrik Staerfeldt,
Tom Madsen and Katja Nyboe; Merc (c) 1992-93 Michael Chastain, Michael Quan and Mitchell Tse; and ROM 2.4
(c) 1993-98 Russ Taylor. Ported from src/hedit.c, src/lookup.c. Licence terms: README.md#licence-terms and doc/.
"""

from __future__ import annotations

from quickmud.commands.interp import interpret, is_number, one_argument
from quickmud.core.log import bugf
from quickmud.core.strings import atoi, smash_tilde, str_cmp, str_prefix
from quickmud.data import constants as C
from quickmud.net.output import page_to_char, printf_to_char, send_to_char
from quickmud.olc import ED_HELP


def _game():
    from quickmud.entities import game as game_module

    return game_module.current


def _table():
    """hedit_table, in the C's order."""
    from quickmud.olc import act
    from quickmud.olc.olc import show_commands

    return (("keyword", hedit_keyword), ("text", hedit_text), ("new", hedit_new), ("level", hedit_level),
            ("commands", show_commands), ("delete", hedit_delete), ("list", hedit_list), ("show", hedit_show),
            ("?", act.show_help))


def _all_words(text: str) -> str:
    """The words of text, each as one_argument takes it (lower-cased, quotes grouping), joined by spaces."""
    words = []
    while text != "":
        text, word = one_argument(text)
        words.append(word)
    return " ".join(words)


# C: lookup.c help_lookup
def help_lookup(keyword: str):
    """The first help (in help_first's order) whose keywords hold every word of keyword."""
    from quickmud.entities.handler import is_name

    argall = _all_words(keyword)
    return next((h for h in _game().index.helps if is_name(argall, h.keyword)), None)


# C: lookup.c had_lookup
def had_lookup(arg: str):
    """The help file named arg."""
    return next((ha for ha in _game().index.had_list if str_cmp(arg, ha.filename)), None)


# C: hedit.c get_help_area
def get_help_area(help):
    return next((ha for ha in _game().index.had_list if any(h is help for h in ha.helps)), None)


def _mark_changed(had) -> None:
    """A help file changed, and its area, if it's an area's own file, so the area is saved whole (#102)."""
    had.changed = True
    if had.area is not None:
        had.area.area_flags |= C.AREA_CHANGED


# C: hedit.c hedit_show
def hedit_show(ch, argument: str) -> bool:
    help = ch.desc.pEdit
    send_to_char("Keyword : [%s]\n\rLevel   : [%d]\n\rText    :\n\r%s-END-\n\r" % (help.keyword, help.level, help.text),
                 ch)
    return False


# C: hedit.c hedit_level
def hedit_level(ch, argument: str) -> bool:
    if argument == "" or not is_number(argument):
        send_to_char("Syntax: level [-1..MAX_LEVEL]\n\r", ch)
        return False
    lev = atoi(argument)
    if lev < -1 or lev > C.MAX_LEVEL:
        printf_to_char(ch, "HEdit : levels are between -1 and %d inclusive.\n\r", C.MAX_LEVEL)
        return False
    ch.desc.pEdit.level = lev
    send_to_char("Ok.\n\r", ch)
    return True


# C: hedit.c hedit_keyword
def hedit_keyword(ch, argument: str) -> bool:
    if argument == "":
        send_to_char("Syntax: keyword [keywords]\n\r", ch)
        return False
    ch.desc.pEdit.keyword = argument
    send_to_char("Ok.\n\r", ch)
    return True


# C: recycle.c new_had
def new_had(filename: str, area):
    from quickmud.world.index import HelpArea

    return HelpArea(filename, area)


# C: recycle.c new_help
def new_help(keyword: str):
    from quickmud.world.index import Help

    return Help(0, keyword, "")


# C: hedit.c hedit_new
def hedit_new(ch, argument: str) -> bool:
    """new [file] name: a new help, in the help file named first (if it's one), or this area's (a new help file
    for it, if it has none). It's then the one being edited, and its help file is marked changed: the C didn't,
    so the help wasn't saved until something else marked the file (#102). Returns False, whatever happens."""
    index = _game().index
    if argument == "":
        send_to_char("Syntax: new [name]\n\r", ch)
        send_to_char("         new [area] [name]\n\r", ch)
        return False
    fullarg = argument
    argument, arg = one_argument(argument)
    had = had_lookup(arg)
    if had is None:
        had = ch.in_room.area.helps
        argument = fullarg
    if help_lookup(argument) is not None:
        send_to_char("HEdit : help exists.\n\r", ch)
        return False
    if had is None:  # "the area has no helps"
        area = ch.in_room.area
        had = new_had(area.file_name, area)
        had.changed = True
        index.had_list.insert(0, had)
        area.helps = had
        area.area_flags |= C.AREA_CHANGED
    help = new_help(argument)
    index.helps.append(help)  # help_last->next = help
    had.helps.append(help)
    _mark_changed(had)
    ch.desc.pEdit = help
    ch.desc.editor = ED_HELP
    send_to_char("Ok.\n\r", ch)
    return False


# C: hedit.c hedit_text
def hedit_text(ch, argument: str) -> bool:
    from quickmud.olc.strings import string_append

    if argument != "":
        send_to_char("Syntax: text\n\r", ch)
        return False
    string_append(ch, (ch.desc.pEdit, "text"))
    return True


# C: hedit.c hedit
def hedit(ch, argument: str) -> None:
    """A line typed in the help editor. Security 9 is needed, whatever the help file; an edit marks the help file
    changed, and its area if it's the area's own. An empty line shows the help before "done" is looked at."""
    from quickmud.olc.olc import edit_done

    argument = smash_tilde(argument)
    arg = argument
    argument, command = one_argument(argument)
    help = ch.desc.pEdit
    had = get_help_area(help)
    if had is None:
        bugf("hedit : had for help %s NULL", help.keyword)
        edit_done(ch)
        return
    if ch.pcdata.security < 9:
        send_to_char("HEdit: Insufficient security to edit helps.\n\r", ch)
        edit_done(ch)
        return
    if command == "":
        hedit_show(ch, argument)
        return
    if str_cmp(command, "done"):
        edit_done(ch)
        return
    for name, fun in _table():
        if str_prefix(command, name):
            if fun(ch, argument):
                _mark_changed(had)
            return
    interpret(ch, arg)


# C: hedit.c do_hedit
def do_hedit(ch, argument: str) -> None:
    """hedit new <name>, or hedit <keywords>: the first help they all name. A mob can't: the C's check was commented
    out, and a mob crashed it, having no connection (#102). "new" is looked at first: the C looked for a help first,
    so "hedit new" with no name opened a help whose keyword starts "new" (#102)."""
    from quickmud.entities.handler import is_name

    if ch.is_npc:
        return
    rest, arg1 = one_argument(argument)
    if str_cmp(arg1, "new"):
        if rest == "":
            send_to_char("Syntax: edit help new [topic]\n\r", ch)
            return
        if hedit_new(ch, rest):
            ch.desc.editor = ED_HELP
        return
    if argument != "":
        argall = _all_words(argument)  # "Taken from do_help"
        for help in _game().index.helps:
            if is_name(argall, help.keyword):
                ch.desc.pEdit = help
                ch.desc.editor = ED_HELP
                return
    send_to_char("HEdit:  There is no default help to edit.\n\r", ch)


# C: hedit.c hedit_delete
def hedit_delete(ch, argument: str) -> bool:
    """Delete the help being edited, taking everyone editing it out of the editor."""
    from quickmud.olc.olc import edit_done

    game = _game()
    index = game.index
    help = ch.desc.pEdit
    for d in game.descriptor_list:
        if d.editor == ED_HELP and d.pEdit is help:
            edit_done(d.character)
    if not any(h is help for h in index.helps):
        bugf("hedit_delete : help %s not found in help_first", help.keyword)
        return False
    index.helps[:] = [h for h in index.helps if h is not help]  # the C left help_last on it (#102)
    found = False
    for had in index.had_list:
        if had.helps and had.helps[0] is help:
            found = True
            had.helps.pop(0)
        elif any(h is help for h in had.helps):
            had.helps[:] = [h for h in had.helps if h is not help]  # the C left had->last on it (#102)
            found = True
            break
    if not found:
        bugf("hedit_delete : help %s not found in had_list", help.keyword)
        return False
    send_to_char("Ok.\n\r", ch)
    return True


def _numbered(helps) -> str:
    out, cnt = [], 0
    for help in helps:
        out.append("%3d. %-14.14s%s" % (cnt, help.keyword, "\n\r" if cnt % 4 == 3 else " "))  # non-negative: a count
        cnt += 1
    if cnt % 4:  # non-negative: a count
        out.append("\n\r")
    return "".join(out)


# C: hedit.c hedit_list
def hedit_list(ch, argument: str) -> bool:
    if str_cmp(argument, "all"):
        page_to_char(_numbered(_game().index.helps), ch)
        return False
    if str_cmp(argument, "area"):
        if ch.in_room.area.helps is None:
            send_to_char("No helps in this area.\n\r", ch)
            return False
        page_to_char(_numbered(ch.in_room.area.helps.helps), ch)
        return False
    if argument == "":
        send_to_char("Syntax: list all\n\r", ch)
        send_to_char("        list area\n\r", ch)
    return False
