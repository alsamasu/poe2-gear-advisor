#!/bin/sh
# Runs inside a private X server (xvfb-run). Args: project-dir work-dir
# The stand-in game only answers Ctrl+Alt+C, so the tool has to find that.
set -u
P=$1; W=$2
cd "$P" || exit 1
export GDK_BACKEND=x11 PYTHONPATH="$P"
# The stand-in takes plain X key events, as the game does under Wine.
GDK_CORE_DEVICE_EVENTS=1 python3 tests/fake_game.py "$W/item.txt" "$W/game.log" &
GAME=$!
python3 -m gear_advisor run --with-game > "$W/app.log" 2>&1 &
APP=$!
shown() { [ -n "$(xdotool search --onlyvisible --name '^poe2-gear-advisor$' 2>/dev/null | head -1)" ] && echo yes || echo no; }
chords() { grep -c -i 'key c ctrl=1' "$W/game.log"; }
slots() { python3 -c "import json,sys,glob; f=glob.glob(sys.argv[1]+'/*.json'); print(','.join(sorted(json.load(open(f[0])))) if f else 'none')" "$W/data/poe2-gear-advisor/equipped"; }
for i in $(seq 1 50); do xdotool search --name 'fake game' >/dev/null 2>&1 && break; sleep 0.1; done
sleep 1.5
GAMEWIN=$(xdotool search --name 'fake game' | head -1)
xdotool windowfocus "$GAMEWIN"
xdotool mousemove 300 300

# Before the game is the active window, holding Shift does nothing.
xdotool keydown shift; sleep 0.5; xdotool keyup shift; sleep 0.2
echo "unfocused_chords $(chords)"
xprop -root -f _NET_ACTIVE_WINDOW 32x -set _NET_ACTIVE_WINDOW "$(printf '0x%x' "$GAMEWIN")"
sleep 0.4

xdotool key shift; sleep 0.6
echo "tap_chords $(chords)"
xdotool keydown shift; xdotool key a; xdotool keyup shift; sleep 0.6
echo "typing_chords $(chords)"
echo "game_saw_shift $(grep -q 'key Shift_L' "$W/game.log" && echo yes || echo no)"

: > "$W/game.log"
xdotool keydown shift; sleep 0.9
echo "press1_panel $(shown)"; echo "press1_chords $(chords)"
xdotool keyup shift; sleep 0.3

: > "$W/game.log"
xdotool keydown shift; sleep 0.9
echo "press2_panel $(shown)"; echo "press2_chords $(chords)"
xdotool key b; sleep 0.2
echo "shift_after_copy $(grep -c 'key B .*shift=1' "$W/game.log")"
xdotool keyup shift; sleep 0.4
echo "released_panel $(shown)"
# One Shift press came from the player in this stretch; the game must have seen exactly one.
[ "$(grep -c '^key Shift_L' "$W/game.log")" = 1 ] && echo "shift_events_match_the_players yes" || echo "shift_events_match_the_players no"

: > "$W/game.log"
xdotool keydown shift; sleep 0.9
echo "press3_panel $(shown)"; echo "press3_chords $(chords)"
xdotool keyup shift; sleep 0.3

: > "$W/item.txt"
xdotool keydown shift; sleep 0.9
echo "empty_panel $(shown)"
xdotool keyup shift; sleep 0.3
cp "$W/item.orig" "$W/item.txt"

# The cursor over the right-hand part of the worn-gear area: the dagger is the off hand.
eval "$(xdotool getwindowgeometry --shell "$GAMEWIN")"
xdotool mousemove $((X + WIDTH - 20)) $((Y + HEIGHT * 30 / 100)); sleep 0.2
xdotool keydown shift; sleep 0.9; xdotool keyup shift; sleep 0.3
echo "worn_slots $(slots)"
sed 's/^Item Level: .*/Item Level: 13/' "$W/item.orig" > "$W/item.txt"
xdotool mousemove $((X + WIDTH - HEIGHT * 370 / 600 + 20)) $((Y + HEIGHT * 30 / 100)); sleep 0.2
xdotool keydown shift; sleep 0.9; xdotool keyup shift; sleep 0.3
echo "worn_then_left $(slots)"

# A plainer dagger is worn in the main hand; levelling from 12 to 20 then puts a base
# within reach that beats it even bare: a small box at the top.
sed -e 's/^Physical Damage: .*/Physical Damage: 6-14/' -e '/^Elemental Damage:/d' -e '/^Fire Damage:/d' "$W/item.orig" > "$W/item.txt"
xdotool keydown shift; sleep 0.9; xdotool keyup shift; sleep 0.3
notice() { xdotool search --onlyvisible --name '^poe2-gear-advisor-notice$' 2>/dev/null | head -1; }
echo "notice_before $([ -n "$(notice)" ] && echo yes || echo no)"
printf '2026/12/20 05:00:00 1 ab [INFO Client 324] : mcrphase (Shadow) is now level 20\n' >> "$W/logs/Client.txt"
sleep 3.5
N=$(notice)
echo "notice_after_level $([ -n "$N" ] && echo yes || echo no)"
if [ -n "$N" ]; then
  eval "$(xdotool getwindowgeometry --shell "$N")"
  echo "notice_box ${WIDTH}x${HEIGHT} at y=$Y"
  [ "$Y" -lt 40 ] && [ "$HEIGHT" -lt 40 ] && echo "notice_small_and_at_top yes" || echo "notice_small_and_at_top no"
fi
echo "notice_line $(grep -c 'Level 20 - Gamble: Dagger - Moon Dagger (20)' "$W/app.log")"

# Started alongside the game, it leaves when the game does.
kill -0 $APP 2>/dev/null && echo "alive_with_game yes" || echo "alive_with_game no"
kill $GAME 2>/dev/null
for i in $(seq 1 24); do kill -0 $APP 2>/dev/null || break; sleep 0.5; done
kill -0 $APP 2>/dev/null && echo "app_exit hung" || echo "app_exit clean"
echo "tracebacks $(grep -c Traceback "$W/app.log")"
kill $APP 2>/dev/null
exit 0
