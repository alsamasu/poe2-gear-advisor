# PoE2 Gear Advisor

Hold a key over an item in Path of Exile 2 and a panel beside the cursor says whether it
beats what you are wearing, judged by your build guide's stat priorities, and whether a
better base item is within reach.

It only uses what the game gives every player: the item text the game copies to the
clipboard, and the game's own log file for your character's level. It does not read or
change game memory or game files. One press of the key sends exactly one copy keystroke.

## Running it

    python3 -m gear_advisor run

or enable the service under "Start with the desktop" and never type that again. It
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
| hold `` ` `` over an item | shows the verdict; release to hide |
| `Ctrl` + `` ` `` over an item you are wearing | records it as worn |
| `Shift` + `` ` `` | opens or closes the menu |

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

    evaluate_key = "grave"
    mark_key = "Control+grave"
    menu_key = "Shift+grave"
    copy_key = "Control+Alt+c"   # the game's detailed item copy; "Control+c" for the plain one
    trigger = "hold"             # or "clipboard": nothing is sent to the game; press the
                                 # game's own copy key and the panel shows for a few seconds
    decay = 0.75                 # each guide rank is worth this much of the one above
    sidegrade_pct = 5
    panel_offset = [24, 0]
    level = 14                   # command line only: used when the log has no level-up yet

Crafting advice lives in `~/.config/poe2-gear-advisor/builds/<id>.rules.toml` and is plain
text you can edit. It holds what the guide's prose says about orbs; the tool adds nothing
of its own.

## When a verdict looks wrong

Every item you evaluate is appended to
`~/.local/share/poe2-gear-advisor/captures.log`. Save the item's text to a file and run

    python3 -m gear_advisor eval item.txt

to see the same verdict offline. `mark item.txt` records an item as equipped the same way.
"(partial)" in a verdict means part of the item or the guide's list could not be judged;
the panel lists what.

## Start with the desktop

    mkdir -p ~/.config/systemd/user
    cp dist/poe2-gear-advisor.service ~/.config/systemd/user/
    systemctl --user enable --now poe2-gear-advisor

## Tests

    python3 -m unittest discover -s tests -t .

The end-to-end test starts the program on a private X server (`xvfb-run`) with a stand-in
game window; it is skipped when `xvfb-run`, `xdotool` or `xprop` is missing.

## Known limits

- The item reader was written against the copy format of earlier game versions; the
  samples in `tests/fixtures/clip-synth/` are hand-made. Real captures belong in
  `tests/fixtures/clip/`.
- The panel sits beside the cursor, not docked to the game's tooltip frame.
- Restoring the clipboard works for plain text. An image, copied files or formatted text
  on the clipboard come back as plain text or not at all.
- The keys do nothing while another modifier (Alt, Shift) is held.
- Only Maxroll guides can be imported.
