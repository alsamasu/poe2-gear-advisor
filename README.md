# PoE2 Gear Advisor

Hold a key over an item in Path of Exile 2 and a panel beside the cursor says whether it
beats what you are wearing, judged by your build guide's stat priorities, and whether a
better base item is within reach.

It only uses what the game gives every player: the item text the game copies to the
clipboard, and the game's own log file for your character's level. It does not read or
change game memory or game files. One press of the key sends exactly one copy keystroke.

## Setup

Run these as the user who plays the game, from this directory.

    python3 -m gear_advisor import https://maxroll.gg/poe2/build-guides/the-dagger-shadow-leveling-guide
    python3 -m gear_advisor update-data
    python3 -m gear_advisor status
    python3 -m gear_advisor use <your character name>
    python3 -m gear_advisor run

`import` reads the guide's planner data (ranked stats per slot and level bracket, example
items, notes). `update-data` downloads the current base and mod tables. Neither is
contacted while you play. `use` matters because the game log also records other
characters levelling up (your own alts and players near you); without it the tool follows
whoever levelled last. The panel shows the character and level it is using. Re-run `import` when the guide changes and `update-data` after a
game patch.

## In game

| Key | Does |
|-----|------|
| hold `` ` `` over an item | shows the verdict; release to hide |
| `Ctrl` + `` ` `` over an item you are wearing | records it as equipped |

The keys only act while the game window has focus.

Record each worn item once. For rings and one-handed weapons, pressing `Ctrl` + `` ` ``
again within two seconds moves the item to the second slot. After you equip an upgrade,
record it again: the tool cannot see you change gear.

The verdict compares both items without quality and runes, so a fresh drop is not judged
against your worn item's sockets. The "as worn today" line gives the difference as they
are right now.

## Settings

`~/.config/poe2-gear-advisor/config.toml`, all optional:

    evaluate_key = "grave"
    mark_key = "Control+grave"
    copy_key = "Control+Alt+c"   # the game's detailed item copy; "Control+c" for the plain one
    trigger = "hold"             # or "clipboard": nothing is sent to the game; press the
                                 # game's own copy key and the panel shows for a few seconds
    decay = 0.75                 # each guide rank is worth this much of the one above
    sidegrade_pct = 5
    panel_offset = [24, 0]
    character = "mcrphase"       # written by the use command
    level = 14                   # only used when the game log has no level-up for that character
    bracket = "Set 1"            # pin a guide bracket instead of choosing by level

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
