# PoE2 Gear Advisor

Hold a key over an item in Path of Exile 2 and a panel beside the cursor says whether it
beats what you are wearing, judged by your build guide's stat priorities, and whether a
better base item is within reach.

It only uses what the game gives every player: the item text the game copies to the
clipboard, and the game's own log file for your character's level. It does not read or
change game memory or game files. One press of the key sends exactly one copy keystroke.

## Windows

Download from the Releases page: the setup program installs for the current user and
starts with Windows; the portable zip runs from any folder. Either way the program waits
in the background and shows itself only while Path of Exile 2 has the keyboard. Run the
game windowed or borderless. The menu (Shift+`) has a Quit row. Settings live in
`%APPDATA%\poe2-gear-advisor`, data and `log.txt` in `%LOCALAPPDATA%\poe2-gear-advisor`.

On Windows the copy keystroke goes through the system keyboard (Windows has no way to
address one window), still one keystroke per hold and never touching a key you hold.
The Windows build is made and smoke-tested by automation; it is a preview until it has
been run against the game there.

## Running it

    python3 -m gear_advisor run

or set it up under "Start and stop with the game" and never type that again. It
downloads the game data it needs on first start and sits idle until the game has focus.

It works out by itself:

- **Which character you are playing**, from the game log. The log also records other
  players levelling up near you; anyone who ever "joined the area" is not you.
- **Your level**, from the same log, and from it the guide's level bracket.
- **Which guide applies**: the one you picked for that character, else the only imported
  guide written for its class.

## In game

| Key | Does |
|-----|------|
| hold `Shift` over an item | shows the verdict beside the game's own comparison; release to hide |
| hold `Shift` over an item you are wearing | notes it as worn, in the slot it sits in |
| `Shift` + `` ` `` | opens or closes the menu |
| `Ctrl` + `` ` `` over an item | records it as worn by hand (rarely needed) |

Shift is the game's own compare key. The tool only watches it; the game still receives it.
Shift has to be held alone for a moment, so typing capitals or shift-clicking does nothing.
Each hold sends the game one copy keystroke and reads the clipboard once. Nothing is read
from the screen.

The copy keystroke (Ctrl+C or Ctrl+Alt+C) is the only input the tool ever makes. It is
addressed to the game's window alone: the tool does not use the desktop's synthetic
keyboard, so it needs no "control input devices" permission, no other program sees the
keystroke, and it never presses or releases a key you are holding.

Pressing the game's copy key yourself over an item shows the panel too, with nothing sent
by the tool at all.

When a level-up puts a base within reach that, with nothing on it, already beats a piece
you wear as it is (its modifiers and quality counted), a one-line box
appears at the top of the game window for ten seconds ("Level 16 - Gamble: Bow - ..."),
and once more the next time you enter a town. Where the guide wears a different armour
type than you do, the tip is for the guide's type. The same list is in the menu.

The game log names every passive you take or refund. The tool follows that against the
guide's passive tree. Nothing opens by itself for this: open the menu and a box at the top
of the game window says what the guide takes next and which notable it leads to. The menu
shows the count, the next steps, and anything off the guide.
Under that line a small map shows the step the way the guide does: what you hold in
gold, the way to the next notable in blue (the large blue dot), and the next pick in a
white ring. Attribute nodes on the way are red, green or blue for Strength, Dexterity or
Intelligence. A node that offers a
choice of attribute is named with the attribute the guide takes there. Where the guide
stores no choice for a node, the attribute comes from what the guide's gems require.
The game writes a pick to its log when you click the node, before you apply it, and writes
nothing if you drop it. So the newest pick is not counted until a level-up or another pick
follows it; until then it stays the next pick, marked "clicked but not applied".
The log does not say whose a passive is, so it is credited to your character that levelled last.

Worn gear is learned from where the cursor is: an item in the upper part of the inventory
panel is something you wear. A worn item later seen in the backpack is forgotten again, and
the panel asks you to hold Shift over its replacement.

The keys only act while the game window has focus. The menu is clicked with the mouse
and does not take the keyboard away from the game. In it you can:

- follow a character by hand instead of automatically,
- pick the guide for the current character,
- add a guide: copy a Maxroll guide link in your browser, then click
  "Add the guide whose link you copied",
- pin a level bracket (for example the endgame set),
- see which worn items are on record.

Every choice is remembered per character.

The verdict compares both items without quality and runes, so a fresh drop is not judged
against your worn item's sockets. The "as worn today" line gives the difference as they
are right now.

The command line (`import`, `update-data`, `status`, `use`, `eval`, `mark`) still exists
for checking things offline; nothing in normal play needs it.

## Settings

`~/.config/poe2-gear-advisor/config.toml`, all optional:

    evaluate_key = "Shift"       # a modifier is watched; any other key is taken from the game
    mark_key = "Control+grave"
    menu_key = "Shift+grave"
    copy_key = "auto"            # tries the known copy keystrokes, one per press, and keeps
                                 # the first that returns an item
    trigger = "hold"             # or "clipboard": nothing is sent to the game; press the
                                 # game's own copy key and the panel shows for a few seconds
    decay = 0.75                 # each guide rank is worth this much of the one above
    sidegrade_pct = 5
    panel_offset = [24, 0]
    level = 14                   # command line only: used when the log has no level-up yet

Crafting advice lives in `~/.config/poe2-gear-advisor/builds/<id>.rules.toml` and is plain
text you can edit. It holds what the guide's prose says about orbs; the tool adds nothing
of its own.

## How an item is judged

Path of Building's calculation engine decides the verdict. The tool gives it your
character (level and class from the game log, passives from the log, the gear you have
hovered while worn) with the guide's gems and attribute choices, then asks what the
hovered item would change. The headline shows two numbers: damage of the main skill and
toughness (effective health). UPGRADE means one rises by more than `sidegrade_pct` and
the other does not fall by more than it; WORSE is the reverse; MIXED means they pull
opposite ways; SIDEGRADE means neither moves much. The guide's ranked stats are listed
underneath.

The engine (Path of Building for PoE2, MIT licence, and the LuaJIT it needs) is fetched
on first start into `~/.local/share/poe2-gear-advisor/engine/`: a download of about
500 MB of which 80 MB is kept, and a short compile that needs `make` and a C compiler.
Until it is ready, and for anything it cannot judge (flasks, charms, an item it cannot
read), the verdict comes from the guide's ranked stats alone. `engine = false` in the
settings turns it off. The Windows build ships with the engine inside its folder.

## When a verdict looks wrong

Every item you evaluate is appended to
`~/.local/share/poe2-gear-advisor/captures.log`. Save the item's text to a file and run

    python3 -m gear_advisor eval item.txt

to see the same verdict offline. `mark item.txt` records an item as equipped the same way.
"(partial)" in a verdict means part of the item or the guide's list could not be judged;
the panel lists what.

## Start and stop with the game

    mkdir -p ~/.config/systemd/user
    cp dist/poe2-gear-advisor.service dist/poe2-gear-advisor.path ~/.config/systemd/user/
    systemctl --user daemon-reload
    systemctl --user enable --now poe2-gear-advisor.path

Nothing of the tool runs while the game is closed: systemd watches the game's log file,
starts the tool when the game writes to it, and the tool leaves within a few seconds of
the game window closing. The path in the `.path` file must point at your game's
`logs/Client.txt`.

## Tests

    python3 -m unittest discover -s tests -t .

The end-to-end test starts the program on a private X server (`xvfb-run`) with a stand-in
game window; it is skipped when `xvfb-run`, `xdotool` or `xprop` is missing.

## Known limits

- The item reader is tested against real copy text from another tool's test data
  (`tests/fixtures/clip/`), not yet against captures from this game version.
- The inventory areas and the room left for the game's tooltips are proportions of the
  window (`gear_advisor/layout.py`), not measured from this game version.
- Restoring the clipboard works for plain text. An image, copied files or formatted text
  on the clipboard come back as plain text or not at all.
- The keys do nothing while another modifier (Alt, Shift) is held.
- Only Maxroll guides can be imported.
- Damage is worked out with the guide's gems for your level, not the gems you have
  socketed, and with the guide's attribute choices.
- The engine uses Path of Building's default enemy and no flask, charge or buff settings.
