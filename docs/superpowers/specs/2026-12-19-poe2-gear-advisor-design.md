# PoE2 Gear Advisor - design

Date: 2026-12-19. Status: awaiting approval.

## Intent

While leveling in Path of Exile 2, tell the player at a glance whether the item
under the cursor is better or worse than what they are wearing, judged by the
stat priorities of the build guide they are following, and tell them when they
have fallen behind on base items and should craft a newer base up with orbs.

The player follows a Maxroll guide (first one:
https://maxroll.gg/poe2/build-guides/the-dagger-shadow-leveling-guide). The
guide ranks stats per gear slot and changes its advice by level range. Doing
that comparison by eye on every drop is slow and error-prone; the tool does it.

## Goals

1. Hover an item, hold a key, see a verdict panel next to the item tooltip:
   upgrade / sidegrade / worse versus the equipped item in that slot, with the
   per-stat reasons in guide-priority order.
2. Base item stats count: weapon damage/crit/speed and armour/evasion/energy
   shield are part of the score, not just the rolled mods.
3. Flag when a better base of the same kind is available at the character's
   level than the one equipped, and say which orbs the guide would use on it.
4. The guide is an input: paste a Maxroll guide link and the tool imports its
   priorities. No hand transcription.
5. The right level bracket of the guide is selected automatically from the
   character's level.

## Non-goals

- Highlighting items on the ground. The player's loot filter already does
  base highlighting, and rolled stats are not available before pickup by any
  means this tool is allowed to use.
- A damage or defence simulator. Path of Building does that. Scores here are a
  ranked-priority heuristic, shown with their reasons so the player can
  overrule them.
- Price checking or trade.
- Guides from sites other than Maxroll (the importer is a seam, see below).
- Windows support. Target is this machine: Nobara, KDE Plasma (Wayland
  session), game under Steam Proton, borderless fullscreen at 5120x2160.

## Anti-goals

- Anything that puts the account at risk. No reading or writing game memory,
  no injection, no modifying game files, no input automation beyond one copy
  keystroke per player keypress. GGG's terms forbid modifying the client, and
  GGG publishes no approved-tools list; this tool stays inside what the
  long-standing clipboard-based trade tools do.
- A confident wrong verdict. When the tool cannot parse a mod or map a guide
  stat, it says so in the panel; it never drops it silently and never guesses.
- Running as root, or stopping/restarting the player's running game.

## Constraints and facts established

- **Game install:** `/mnt/SolidBank/Games/Steam/steamapps/common/Path of Exile 2`,
  Proton Experimental, Steam app id 2694490. Runs as user `asurry`; the tool
  must run as `asurry` too.
- **Item text:** the game copies the hovered item's text to the clipboard on
  Ctrl+C, and a more detailed form (mod tiers, prefix/suffix) on Ctrl+Alt+C.
  The exact PoE2 1.0 text layout has NOT been sampled yet; see "Left to the
  builder".
- **Character and level:** the game log
  `<install>/logs/Client.txt` contains lines of the form
  `2026/12/20 04:00:46 ... [INFO Client 324] : mcrphase (Shadow) is now level 10`.
  That gives character name, class and level passively.
- **Guide data:** the Maxroll page embeds a planner profile; its id is in the
  page HTML as `data-poe2-profile="5b9x6007"`. The profile is public JSON at
  `https://planners.maxroll.gg/profiles/poe2/<id>` (`data` field is a JSON
  string). Verified contents for this guide:
  - `profiles[]`: "Leveling" with `equipment.variants[]` named "Level 5+",
    "Level 10+", "Level 55+", "Early Endgame"; and "Endgame" with a single
    variant "Set 1" that carries no level.
  - Variant names are labels only. A reviewer's later fetch found "Level 55+"
    with `minLevel` 50 and "Early Endgame" with `minLevel` 65, so the author
    edits these; `buildMetadata.minLevel` is the authority wherever present.
  - A variant has `items` (slot -> item number), `slotMetadata` (slot -> rich
    text notes), and sometimes `priority` (slot -> `{required: [], optional:
    [{id, rank, value?}]}`) and `buildMetadata.minLevel`.
  - Priority order is the list order (every `rank` is 0). Ids are internal
    game stat ids (`base_maximum_life`, `local_physical_damage_+%`) or
    filter ids (`filters.weapon_filters.crit`, `.edps`,
    `filters.armour_filters.ev`, `.es`).
  - Some variants have no `priority` ("Level 5+" and "Early Endgame" at first
    fetch).
  - Lists for paired slots differ: Weapon ranks `melee_skill_gem_level_+`
    where Offhand ranks `attack_skill_gem_level_+`; Ring and Ring2 differ at
    "Level 55+" (mana leech first on Ring only).
  - `items{}` holds each example item: `base` (metadata path such as
    `Metadata/Items/Weapons/OneHandWeapons/Daggers/FourDagger3`), `ilvl`,
    `rarity`, `stats`, `mods`, `properties`.
  - Slots seen: Weapon, Offhand, Weapon2, Ring, Ring2, Amulet, Helm,
    BodyArmour, Gloves, Boots, Belt, Flask1, Flask2, Charm1, Charm2.
- **Game data:** `https://repoe-fork.github.io/poe2/` (last updated
  2026-12-18, contains the 1.0 item classes). Files used:
  `base_items.min.json` (keyed by the same metadata path the guide uses; has
  `name`, `item_class`, `drop_level`, `properties`, `requirements`, `tags`,
  `release_state`), `mods.min.json` (stat ids, min/max, `required_level`,
  `generation_type` prefix/suffix, spawn tags), `mods_by_base`,
  `stat_translations/stat_descriptions.min.json` (stat id <-> display text),
  `item_classes.min.json`.
- **Overlay technique on this desktop** is already proven by the EQL overlay
  (`/mnt/SolidBank/projects/EQL-route/overlay/eq-panels.py`): GTK 3 with
  `GDK_BACKEND=x11`, window type `_KDE_NET_WM_WINDOW_TYPE_ON_SCREEN_DISPLAY`
  to sit above a fullscreen game, everything drawn in one cairo DrawingArea
  (GtkButtons and GtkTextView misbehave in these windows), KWin re-centres an
  OSD window after a resize so position must be re-asserted, global hotkey by
  Xlib key grab.

## Approaches considered

1. **Clipboard-driven panel docked to the tooltip (chosen).** A held hotkey
   makes the game copy the item text; a separate always-on-top panel shows the
   verdict beside the tooltip. Uses only what the game offers every player.
   Cost: one key to hold; the panel is a separate window styled to match, not
   part of the game UI.
2. **Inject into the real game UI.** Would be truly integrated. Rejected:
   modifies the client, breaks the terms, ban risk on a live account.
3. **Read the tooltip off the screen (OCR), no keypress.** Rejected: number
   misreads would produce confident wrong verdicts, and screen capture on a
   Wayland session is slow and permission-gated.

The player chose approach 1 ("Continue, I'm good with it").

## Design

### Shape

One user-level program, run as `asurry`, with four parts that are testable
apart from each other:

| Part | Does | Depends on |
|------|------|------------|
| Guide importer | Maxroll link -> a normalized build file | network (import time only) |
| Game data | local snapshot of bases, mods, stat text | network (update time only) |
| Item reader | clipboard text -> item model | game data |
| Advisor | item + equipped + build + level -> verdict | the three above |
| Panel + input | hotkey, copy keystroke, clipboard, drawing | Advisor |

Nothing touches the network while playing.

### Guide importer

`gear-advisor import <maxroll-url>`:

1. Fetch the page, find `data-poe2-profile`.
2. Fetch the profile JSON, keep the raw copy (with its `date`) beside the
   output so a re-import can report "guide changed since last import".
3. Write a normalized build file: for each profile and each variant, a
   **bracket** with `name`, `min_level`, and per slot: ordered priority list,
   the example item (base, ilvl, stats, properties), and the notes as plain
   text.
4. `min_level` comes from `buildMetadata.minLevel`; only when that is absent,
   from a number in the variant name. A bracket with neither (the Endgame
   profile's "Set 1") is imported but never auto-selected; it is chosen by
   hand in the config. The panel shows the bracket's name and its effective
   minimum level.
5. A bracket with no priority list inherits the list of the nearest bracket
   that has one, and is marked as inherited in the panel.

The importer is behind a small interface (url -> build file) so another guide
site can be added later without touching the rest.

A hand-written **rules file** sits next to each build for what the planner
data does not carry (the guide's prose). For this guide:

- levels 1-9: Transmute + Augment only
- level 10+: Regal a magic item that has a good damage prefix
- no Exalted Orbs before level 30
- never Chaos Orbs during the campaign
- aim for at least one Mana Leech mod on rings or gloves from Act 2

Rules are data, not code. A rule has a level range, an optional slot or item
class, a condition, and the advice text. The condition vocabulary is closed:

- rarity is normal / magic / rare
- `has_ranked_prefix(n)`: the item has a prefix whose stat is one of the top
  `n` entries of the slot's priority list, or feeds a computed entry in the
  top `n` (for a dagger, flat or % physical damage). "A good damage prefix"
  in the guide is `has_ranked_prefix(3)`; no tier threshold.
- has an open prefix / open suffix
- base is better than the equipped base

The rules file holds only advice the guide actually gives. Where the guide is
silent for an item's rarity and level, the panel shows no craft line; the tool
does not invent crafting advice. Before writing the rules, the builder reads
the whole guide page (the first automated read covered about 60% of it).

### Item reader

Parses the clipboard text into: item class, rarity, name, base name, item
level, quality, requirements, base properties (physical/elemental damage,
crit chance, attacks per second; armour, evasion, energy shield), sockets and
runes, and mods as (stat id, value) pairs with prefix/suffix and tier when the
detailed copy provides them.

Mod lines are matched to stat ids through the stat-text data, in reverse
(text template -> id). A line that matches nothing becomes an "unrecognised"
mod carried through to the panel.

Every raw clipboard capture is appended to a local capture log. That log is
the source of test fixtures and the way to diagnose a bad parse later.

### Equipped gear and character

- Character name, class and level: tail `Client.txt` for the "is now level"
  line. On start, the most recent such line wins. Level can be overridden in
  the config for a character that has not levelled since install.
- Equipped items are stored per character. The player records one by hovering
  the equipped item and pressing a second hotkey ("mark as equipped"). The
  slot comes from the item class. For classes with two slots (rings, one-hand
  weapons), pressing the mark key again within two seconds moves the item to
  the second slot; the panel confirms which slot was saved.
- The tool cannot see the player equip something. After equipping an upgrade,
  the player marks it. The panel shows how long ago each slot was recorded so
  a stale slot is noticeable.

### Scoring

For a slot, the active bracket gives an ordered list of priority entries.

- **Weight by rank:** entry at position `i` (0-based) has weight `decay^i`,
  `decay` default 0.75, configurable. Position is the only thing the guide
  gives; the curve is this design's choice.
- **Value normalisation:** a mod's value is divided by the highest roll of the
  best tier of that stat that can exist on that item class at the character's
  level (from the mods data), capped at 1. So "42 life at level 12" and
  "90 life at level 50" are both judged against what is attainable then.
- **Base stats fold into the priorities:** entries that are weapon-local
  (`local_physical_damage_+%`, local flat physical, `local_attack_speed_+%`)
  and the weapon filter entries are scored from the item's resulting numbers
  (physical DPS, elemental DPS, crit chance), which include the base. Armour
  filter entries (`ev`, `es`) are scored from the item's resulting evasion and
  energy shield. That is how a better base raises the score with the same
  mods.
  - *Collapsing:* several guide entries that resolve to the same computed
    number become one row. The row sits at the best of their positions and
    carries the SUM of their weights (three physical entries at positions
    0-2 give one "Physical DPS" row weighted 1 + 0.75 + 0.5625).
  - *Normalisation:* a computed number is divided by a reference for the
    character's level: the best available base of that class and attribute
    family (see Base upgrade check) carrying the top attainable tier of each
    local mod that feeds the number, at maximum roll, no quality, no runes.
    Capped at 1. This needs a small reference calculator and is the same
    "what is attainable now" idea used for ordinary mods.
- **Equal footing for quality and runes:** worn gear usually has quality and
  runes; a fresh drop has neither, so comparing as-is would call real
  upgrades worse. The item reader separates quality and rune contributions.
  The headline verdict compares both items bare (no quality, no runes). A
  second line gives the as-is difference ("as worn today: -6%") and the
  socket counts of both, so the player sees the cost of re-socketing.
- **Item score** = sum of weight x normalised value over the slot's entries.
- **Verdict** against the equipped item in that slot: relative difference in
  score; within +/-5% is a sidegrade (threshold configurable).
- **Paired slots** (Ring/Ring2, Weapon/Offhand) each have their own priority
  list. The hovered item is scored once per slot with that slot's list and
  compared with that slot's equipped item, scored with the same list. The
  panel headlines the better swap ("Replace Ring 2: +12%") and shows the
  other as one line. Equipped state therefore records which item is in which
  of the two slots.
- **Not scored, but shown:** stats on either item that the guide does not
  rank for the slot (listed dimmed), unrecognised mods, and guide entries the
  tool has no rule for. If any guide entry for the slot could not be
  evaluated, the verdict is labelled "partial".
- **Loss warnings:** if swapping would lose resistance or a rules-file target
  (mana leech) that the equipped item provides, the panel says so even when
  the score says upgrade.

### Base upgrade check

Using the base data, for an item's class and attribute family (for example
dagger; or Dex/Int body armour, from the base's tags):

- **Best available base:** the released base with `drop_level` <= character
  level that has the highest base value (physical DPS for weapons, total
  defence for armour).
- **On the hovered item:** if its base is better than the equipped item's
  base, the panel says so and gives the crafting step from the rules file for
  the item's rarity and the character's level ("Magic with a damage prefix:
  Regal it").
- **On the equipped slot:** whenever a slot is compared, if the equipped base
  is behind the best available base, the panel adds a line naming both and
  the guide's own example base for the bracket ("You are on Crone Knife
  (level 5). Simple Dagger drops from level 10; the guide uses Simple
  Dagger.").
- Accessories with no base stats (rings, amulets, belts) get no base-tier
  line; the guide's example base is shown instead.

### Panel and input

- **Trigger:** a global hotkey, active only while the PoE2 window is focused.
  Press: the tool sends the game's detailed-copy keystroke once, reads the
  clipboard, restores the previous clipboard content, and shows the panel.
  Release: the panel hides. One player keypress causes exactly one copy.
- **Fallback trigger:** a mode with no synthetic input at all, where the
  player presses the game's own copy key and the tool reacts to the clipboard
  changing, showing the panel for a few seconds.
- **Placement:** the tool cannot know the game tooltip's rectangle without
  reading the screen. First version anchors the panel to the cursor with a
  configurable offset and flips sides near screen edges. Docking exactly to
  the tooltip frame is a follow-up once the first version has been seen in
  game.
- **Look:** dark panel with the game's tooltip feel (thin gold-brown border,
  serif small-caps header, rarity-coloured item name), cairo-drawn.

```
+------------------------------------------+
| UPGRADE   +18% vs equipped   [Level 10+]  |
|------------------------------------------|
| 1  Physical DPS      42.0  >  31.5     ^  |
| 4  +Melee skills        0  =  0           |
| 5  Crit chance       15.0% =  15.0%       |
| 6  Elemental DPS      0.0  <  4.2      v  |
|    (unranked) +12 mana on kill           |
|------------------------------------------|
| Base  Simple Dagger (10) beats your      |
|       Crone Knife (5)                    |
| Craft Magic with a damage prefix:        |
|       Regal it                           |
| Note  Any added damage is good, but      |
|       physical is best!                  |
+------------------------------------------+
```

- **Hotkeys (defaults, all configurable):** evaluate = hold `` ` ``;
  mark as equipped = `Ctrl+` `` ` ``.

### Running it

A `systemctl --user` service for `asurry` that idles until the PoE2 window
has focus. Config, builds, equipped state and the capture log live under
`~/.config/poe2-gear-advisor/` and `~/.local/share/poe2-gear-advisor/`.
Commands: `import <url>`, `update-data`, `run`, `status`.

### Technology (design's call, not the player's)

Python 3 with GTK 3 (PyGObject), cairo and python-xlib. Reason: the overlay
window behaviour on this KDE/Xwayland desktop was hard-won in the EQL overlay
and is in Python; the work here is text parsing and scoring, not compute. The
player's stated preference is Rust for new compiled code; this is a script-
level tool, so Python is used, and the advisor core is kept free of GTK so it
could be ported.

Project lives at `/mnt/SolidBank/projects/poe2-gear-advisor`, files
group-writable per the projects convention.

## Testing

- Importer: unit tests against the saved profile JSON for this guide
  (brackets, min levels, inheritance, slot lists).
- Item reader: fixture tests from real clipboard captures covering each item
  class the build uses, each rarity, and an item with an unrecognised mod.
- Scoring and base check: table tests with hand-computed expected results,
  including the "partial" verdict, the paired-slot comparison, collapsed
  rows, and bare versus as-worn.
- In game: the player hovers real items. The capture log plus a `status`
  command let a wrong verdict be reproduced offline from the captured text.
  Sending keystrokes to the player's running game happens only with the
  player present and aware.

## Left to the builder

- **Sample the real clipboard format first.** Capture Ctrl+C and Ctrl+Alt+C
  text for a handful of items in 1.0 before writing the reader; confirm what
  the detailed copy includes and which key combination the current client
  uses.
- Whether a synthesized copy keystroke reaches the game reliably under
  Xwayland while the evaluate key is held, and whether the key grab coexists
  with the game's own bindings. If not, the fallback trigger becomes the
  default.
- The meaning of `value: -2` on some priority entries (shown as ">= -2" on the
  Maxroll page). Until known, treat such entries as ordinary priorities.
- Rules for pseudo/filter ids beyond the four seen; add as encountered, shown
  as "no rule" until then.
- How the log reports the active character on login without a level-up (if it
  does); otherwise the last level-up line plus the config override stands.
- Exact attribute-family grouping from base tags.
- Module layout, config format, packaging.

## Addition 2026-12-20: gamble notice

Asked for by the player: say when a level threshold has been crossed and it is worth
gambling for a new piece, shown as a very small box at the top of the screen.

- A tip exists for a worn slot when a base with more base defence or weapon damage than
  the worn one is available at the character's level, within the same kind of item.
  Where the guide's base for that slot is a different armour type, the tip is for the
  best base of the guide's type instead.
- Shown as one line at the top centre of the game window for ten seconds: at the level-up
  that unlocked something, and once at the next town or hideout entered (areas come from
  the game log). A new session gives one town reminder for whatever is outstanding.
- The menu lists all outstanding tips.
- Approaches considered: a line in the Shift panel only (seen only when hovering an item);
  the larger panel at the cursor (too big, the player asked for small); the top box (chosen).
- Not known to the tool: gold, the act's gamble allowance, and how the gambler chooses the
  base. The tip assumes a base can be gambled once the character's level reaches the
  base's level; unverified.

## Addition 2026-12-20: passive tree against the guide

Asked for by the player. The game log records every passive allocated or refunded by node
id; the guide's saved page holds its tree as an ordered list of node numbers per profile;
the published passive tree data links the two.

- Shown in the small top box when a passive is taken ("Passives 16/79 - next: X (toward
  notable Y)", or "Not in the guide's tree: X"), and at a level-up when there is no gamble
  tip. The menu lists the count, the next steps, the next ascendancy node, refunds and
  nodes off the guide.
- Ascendancy nodes are a separate track: the guide lists them in between, but passive points
  do not buy them.
- The log has no character on passive lines: they go to the own character that levelled last.
- Skill gems were asked for and then dropped by the player the same day.

## Addition 2026-12-20: Path of Building decides the verdict

**Why.** The weighted guide rows cannot tell whether 119 evasion beats 53 evasion with
25 energy shield, or what a bow's accuracy is worth. Path of Building's calculation
engine can, so it decides the verdict; the guide rows stay as the detail underneath.

**Approaches considered.**
1. The tool builds the character itself: level and class from the log, passives from
   the log, worn items from hovers, gems and attribute choices from the guide. No login.
   Chosen (approved 2026-12-20).
2. The player imports the character in Path of Building and the tool reads the saved
   build. Accurate gems, but a manual step. Deferred: later its gems and attribute
   choices may replace the guide's.
3. The tool logs in to GGG with Path of Building's registration. Rejected: not ours to use.

**Design.**
- Engine files (Path of Building for PoE2 at a pinned release, and the LuaJIT commit it
  is built against) are downloaded on first run into the data directory, like game data.
  LuaJIT is compiled there; without a compiler the engine stays off.
- A worker process keeps the engine loaded. The tool sends it the character (class,
  level, held passives, attribute choices from the guide, worn items as copied text, the
  guide's skill groups) and then one item per hover; it answers with the character's
  numbers with and without the item.
- Verdict: damage is the main skill's combined damage per second, toughness is effective
  health. UPGRADE when one rises by more than the sidegrade margin and the other does
  not fall by more than it; WORSE for the reverse; MIXED when they pull opposite ways;
  SIDEGRADE when both stay inside the margin. No exchange rate between the two.
- The panel says the gems are the guide's. Gem levels are capped to what the character's
  level allows.
- Anything the engine cannot do (not installed, still starting, slot it does not model,
  item it cannot read, timeout) falls back to the guide-row verdict, never to silence.

**Not in this step.** Windows packaging of the engine; reading a Path of Building import.
