#!/bin/sh
# Runs inside a private X server (xvfb-run). Args: project-dir work-dir
# Prints one line per check: "<name> <observed>".
set -u
P=$1; W=$2
cd "$P" || exit 1
export GDK_BACKEND=x11 PYTHONPATH="$P"
python3 tests/fake_game.py "$W/item.txt" "$W/game.log" &
GAME=$!
python3 -m gear_advisor run > "$W/app.log" 2>&1 &
APP=$!
shown() { [ -n "$(xdotool search --onlyvisible --name '^poe2-gear-advisor$' 2>/dev/null | head -1)" ] && echo yes || echo no; }
for i in $(seq 1 50); do xdotool search --name 'fake game' >/dev/null 2>&1 && break; sleep 0.1; done
sleep 1.5
xdotool windowfocus "$(xdotool search --name 'fake game' | head -1)"
xdotool mousemove 300 300
printf "previous clipboard" | xclip -selection clipboard 2>/dev/null || true
sleep 0.3

# No window manager here, so nothing has announced the game as the active window yet:
# the hotkey must behave like an ordinary key.
xdotool keydown grave; sleep 0.6
echo "unfocused_panel $(shown)"
xdotool keyup grave; sleep 0.3
echo "unfocused_grave_typed $(grep -c 'key grave' "$W/game.log")"
: > "$W/game.log"
GAMEWIN=$(xdotool search --name 'fake game' | head -1)
xprop -root -f _NET_ACTIVE_WINDOW 32x -set _NET_ACTIVE_WINDOW "$(printf '0x%x' "$GAMEWIN")"
sleep 0.4

xdotool keydown grave; sleep 0.8
echo "held_panel $(shown)"
echo "copy_chords $(grep -c 'key c ctrl=1 alt=1' "$W/game.log")"
echo "grave_leaked $(grep -c 'key grave' "$W/game.log")"
xdotool keyup grave; sleep 0.4
echo "released_panel $(shown)"
echo "clipboard_after $(xclip -o -selection clipboard 2>/dev/null | head -1)"
echo "captures $(grep -c '^Item Class:' "$W/data/poe2-gear-advisor/captures.log" 2>/dev/null || echo 0)"

: > "$W/item.txt"
xdotool keydown grave; sleep 0.8
echo "empty_panel $(shown)"
xdotool keyup grave; sleep 0.4
echo "chords_after_two_presses $(grep -c 'key c ctrl=1 alt=1' "$W/game.log")"

cp "$W/item.orig" "$W/item.txt"
xdotool keydown ctrl; xdotool key grave; xdotool keyup ctrl; sleep 0.6
echo "mark_panel $(shown)"
echo "equipped_files $(ls "$W/data/poe2-gear-advisor/equipped" 2>/dev/null | wc -l)"
sleep 2.2
echo "mark_panel_after_timeout $(shown)"

# Ctrl stays down while the mark key is tapped twice: the second tap moves the item on.
sleep 2.5; : > "$W/game.log"
xdotool keydown ctrl; xdotool key grave; sleep 0.7; xdotool key grave; sleep 0.5; xdotool keyup ctrl; sleep 0.4
echo "double_mark_chords $(grep -c 'key c ctrl=1 alt=1' "$W/game.log")"
echo "double_mark_slots $(python3 -c "import json,sys,glob; print(','.join(sorted(json.load(open(glob.glob(sys.argv[1]+'/*.json')[0])))))" "$W/data/poe2-gear-advisor/equipped")"

# The mark key held down long enough to auto-repeat is still one press.
sleep 2.5; : > "$W/game.log"
# (A press of a key that is already down is how the X server reports auto-repeat.)
xdotool keydown ctrl; xdotool keydown grave; sleep 0.4; xdotool keydown grave; sleep 0.4; xdotool keydown grave; sleep 0.4
xdotool keyup grave; xdotool keyup ctrl; sleep 0.4
echo "long_mark_chords $(grep -c 'key c ctrl=1 alt=1' "$W/game.log")"

# Focus leaves the game: the hotkey is an ordinary key again.
xprop -root -f _NET_ACTIVE_WINDOW 32x -set _NET_ACTIVE_WINDOW 0x0
sleep 0.4; : > "$W/game.log"
xdotool keydown grave; sleep 0.6
echo "after_focus_loss_panel $(shown)"
xdotool keyup grave; sleep 0.3
echo "after_focus_loss_grave_typed $(grep -c 'key grave' "$W/game.log")"

kill -TERM $APP 2>/dev/null; sleep 0.5
kill -0 $APP 2>/dev/null && echo "app_exit hung" || echo "app_exit clean"
echo "tracebacks $(grep -c Traceback "$W/app.log")"
kill $GAME 2>/dev/null
exit 0
