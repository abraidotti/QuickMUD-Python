# Fixing the "after cut-over" bugs

Step 1 of the plan in [python-port.md](python-port.md#after-cut-over-three-repos): fix the 43 open bugs labelled
"after cut-over", in seven batches, one PR each. Triaged on 2026-12-12.

**Where the items come from.** `2.4b6-fixed`'s [triage/bugs.csv](https://github.com/abraidotti/2.4b6-fixed/blob/main/triage/bugs.csv)
checked every item of these issues against stock ROM 2.4b6:

- **About 75 items, in 29 issues, are stock ROM's.** `2.4b6-fixed` has fixed all of them. The issue there (the
  "2.4b6-fixed" column below) holds the C change, which is the reference for the port. Batches 1 to 4 follow its
  decisions, the answers to its question issues (#51, #55, #66 and #69 there) included.
- **About 85 items are in QuickMUD's add-ons** (OLC, mob programs, notes, colour, copyover, old-format areas). They
  have no C fix to port. These counts are approximate: they come from the issues' summaries.

Each PR saves again the goldens it changes (`port scenarios --save --only NAME`), so the diff shows what changed.

## Batches

- [x] **1. Stock: player commands and messages** (14 issues, 23 items)
- [x] **2. Stock: crashes and ticks**
- [x] **3. Stock: bans and immortal commands**
- [x] **4. Stock: combat, spells and specials**
- [x] **5. Add-ons, small** (about 25 items)
- [x] **6. Mob programs**
- [x] **7a. OLC: saving, the area and help editors**, and #133 (decisions in #134)
- [x] **7b. OLC: the room, string, object and mob editors** (decisions in #134)

### 1. Stock: player commands and messages

| Issue | What | 2.4b6-fixed |
|---|---|---|
| #41 | wake | #30 |
| #43 | pick on a portal | #83 |
| #44 | stand and sit (3) | #85 |
| #46 | description `~` | #36 |
| #47 | wimpy | #32 |
| #50 | auction | #38 |
| #52 | tell when deaf | #89 |
| #53 | follow and split (2) | #87 |
| #54 | pmote | #93 |
| #55 | qui | #34 |
| #57 | put all (2) | #44, #91 |
| #58 | the pit's timer | #42 |
| #60 | object and shop messages (6) | #95 |
| #61 | sacrifice's autosplit | #46 |

### 2. Stock: crashes and ticks

| Issue | What | 2.4b6-fixed |
|---|---|---|
| #42 | enter a portal | #26 |
| #69 | prefix overflow | #7 |
| #72 | force players and gods | #22 |
| #109 | `bug()` hangs the boot | #11 |
| #85 | obj_update and dawn (3 stock; 1 add-on item goes to batch 5) | #24, #50, #51 |
| #104 | dump, `get_skill` and `check_improve` (2) | #53 |

`2.4b6-fixed`'s fix for #104 (commit `77509e0`) also fixes `get_skill`'s bound, which lets `sn == MAX_SKILL` through:
one past the end of the table. No issue here names it, but `entities/handler.py` has the same `sn > C.MAX_SKILL`.

### 3. Stock: bans and immortal commands

| Issue | What | 2.4b6-fixed |
|---|---|---|
| #65 | site bans (4 stock; 1 add-on item goes to batch 5) | #18, #20, #48 |
| #68 | immortal look-and-move commands (5) | #97 |
| #71 | immortal commands that change things (10 stock; 1 add-on item goes to batch 5) | #65, #66, #99 |

### 4. Stock: combat, spells and specials

| Issue | What | 2.4b6-fixed |
|---|---|---|
| #75 | fight.c (6 stock; 1 add-on item goes to batch 5) | #56, #74 |
| #77 | berserk and rescue | #55, #72 |
| #79 | spells, first half (4) | #58, #76 |
| #81 | spells, second half (5) | #61, #78 |
| #83 | specials and music (6) | #9, #63, #81 |

### 5. Add-ons, small

#49 (tell to a mob crashes the game), #51 (colour), #63, #64 and #66 (notes), #106 (copyover), #110 (old-format
areas), and the add-on items of #65, #71, #75 and #85.

### 6. Mob programs

#87 (`mob_prog.c`) and #89 (`mob_cmds.c`).

### 7. OLC

About 55 items, split in two PRs (#134, decision 12):

- **7a:** #92 (`asave`), #94 (area editor) and #102 (help editor), with #133 (`dam_message` divides by a 0
  `max_hit`), which isn't OLC but was the last open bug.
- **7b:** #96 (room and string editors), #98 (object editor) and #100 (mob editor).

## Xania

Xania (`mattgodbolt/xania`) is a separate ROM descendant, in C++. Two of its open PRs fix bugs that are here too:

- **#65 item 5 is mattgodbolt/xania#330:** the ban file is written through a NULL `FILE *` when it can't be opened.
- **#104 item 2 is close to mattgodbolt/xania#331:** the same functions, with `sn` -1. That's live in Xania, whose
  `one_hit` tests the wrong variable, and latent here. #331 also fixes the `get_skill` bound (batch 2).

mattgodbolt/xania#332 is about `force` too, like #72, but a different fault: a C++ vector moving as it grows.
