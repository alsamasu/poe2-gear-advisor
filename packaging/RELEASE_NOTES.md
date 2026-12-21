Windows preview. It is built and smoke-tested by automation, but it has not yet been
run against the game on Windows, so treat it as a preview.

- `poe2-gear-advisor-<version>-setup.exe` installs for the current user and starts with Windows.
- `poe2-gear-advisor-<version>-portable.zip` runs from any folder; nothing is installed.

It waits in the background and shows itself only while Path of Exile 2 has the keyboard.
Run the game windowed or borderless. Hold Shift over an item for a verdict; Shift+` opens
the menu (add a Maxroll guide, pick a character, quit).

Verdicts come from Path of Building's calculation engine, which ships inside the
program folder (Path of Building for PoE2 and LuaJIT, both MIT licensed; their licence
files are in the `engine` folder). The headline shows the change in damage and in
effective health.

The programs are not code-signed, so Windows SmartScreen will warn on first run.
