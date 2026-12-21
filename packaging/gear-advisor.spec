# PyInstaller: one folder holding the background program and a console twin for commands.
block_cipher = None
a = Analysis(["launcher.py"], pathex=[".."], binaries=[],
             datas=[("../gear_advisor/pob_worker.lua", "gear_advisor")],
             hiddenimports=["gi", "cairo", "gi.repository.Gtk", "gi.repository.Gdk", "gi.repository.GLib",
                            "gi.repository.Pango", "gi.repository.PangoCairo"],
             hookspath=[], runtime_hooks=[], excludes=["Xlib", "tkinter"], cipher=block_cipher)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
background = EXE(pyz, a.scripts, [], exclude_binaries=True, name="poe2-gear-advisor", console=False)
commands = EXE(pyz, a.scripts, [], exclude_binaries=True, name="poe2-gear-advisor-cli", console=True)
COLLECT(background, commands, a.binaries, a.zipfiles, a.datas, name="poe2-gear-advisor")
