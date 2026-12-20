# PoE2 Gear Advisor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A held-hotkey panel for Path of Exile 2 that scores the hovered item against the equipped one using an imported Maxroll guide's stat priorities, and flags base items worth crafting up.

**Architecture:** A pure-Python core (guide import, game data, item text parser, scoring, base check, rules) with no GUI imports, driven by a thin GTK 3 / Xlib shell that grabs a hotkey, has the game copy the hovered item's text, and draws a cairo panel. All network access happens in two explicit commands (`import`, `update-data`), never while playing.

**Tech Stack:** Python 3.14 standard library (`tomllib`, `json`, `urllib`, `unittest`), PyGObject (GTK 3, cairo), python-xlib. No new packages: `pytest` is not installed, tests use `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-19-poe2-gear-advisor-design.md`

## Global Constraints

- No reading or writing game memory, no injection, no modifying game files. The only input sent to the game is one copy keystroke per player keypress.
- Never stop, restart or send input to the player's running game unless the player is present and has agreed to that test.
- Runtime runs as `asurry`, never root. `sudo` only for one-off inspection.
- No network access in `run`. Only `import` and `update-data` fetch.
- Unparsed mods and unmapped guide entries are surfaced in the panel, never dropped, never guessed.
- Project root `/mnt/SolidBank/projects/poe2-gear-advisor`; files 0664, dirs 0775.
- ASCII hyphen only in all text, code and commits; no em or en dashes.
- Comments say what and why only.
- Commits are local, authored as `alsamasu <alsamasu@users.noreply.github.com>`, with no assistant attribution of any kind. Commit steps apply only if the player agreed to local commits at handoff; otherwise skip them.
- Game install: `/mnt/SolidBank/Games/Steam/steamapps/common/Path of Exile 2`; log at `<install>/logs/Client.txt`; game window class contains `steam_app_2694490`.
- Defaults (all in config): `decay = 0.75`, `sidegrade_pct = 5`, evaluate key `grave`, mark key `Control+grave`, panel offset `(24, 0)`.
- Run tests with `python3 -m unittest discover -s tests -v` from the project root.

## Review Focus

1. Hotkey pressed with nothing hovered, or the clipboard holds non-item text: panel says "No item under the cursor", previous clipboard restored, no traceback. (Task 9, Task 11)
2. Slot has no equipped item recorded: panel shows the item's own rows and "No equipped <slot> recorded", never an UPGRADE verdict. (Task 8)
3. Item the build has no slot for (bow, gem, currency) or a unique: no-slot items get "Not a slot this build uses"; uniques are scored on what parses and labelled partial. (Task 5, Task 8)
4. No "is now level" line in the log, or a different character logs in: no bracket is guessed (panel asks for `level` in config); equipped gear is kept per character. (Task 7)
5. Game data older than the client (unknown base name, new mod text) or an equipped score of zero: base check is skipped with "base not in data - run update-data"; zero equipped score yields UPGRADE with no percentage, not a division error. (Task 5, Task 6, Task 8)

---

## File Structure

```
gear_advisor/
  __init__.py
  config.py        defaults + TOML load, XDG paths
  model.py         Mod, Item dataclasses
  build.py         Build, Bracket, SlotSpec, ExampleItem + bracket selection
  guide_maxroll.py Maxroll page/profile -> Build
  gamedata.py      local snapshot loader, base/mod/stat-text queries, updater
  itemtext.py      clipboard text -> Item
  derive.py        computed numbers (pdps, edps, crit, ev, es) + references
  scoring.py       rows, totals, verdicts
  basecheck.py     best-available base lines
  rules.py         rules TOML -> craft/target advice
  character.py     Client.txt tail -> character, class, level
  equipped.py      per-character equipped store, slot resolution
  advisor.py       glue: raw text -> PanelModel
  ui_input.py      hotkey grab, copy keystroke, clipboard (Xlib/GTK)
  ui_panel.py      cairo OSD panel
  app.py           main loop wiring ui_* to advisor
  cli.py           import | update-data | run | status | eval
tools/capture_clip.py   standalone clipboard sampler
builds/5b9x6007.rules.toml
tests/  test_*.py, fixtures/profile_5b9x6007.json, fixtures/clip/*.txt,
        fixtures/gamedata/ (trimmed snapshot)
dist/poe2-gear-advisor.service
```

`advisor.py` and everything it imports must not import `gi` or `Xlib`.

---

### Task 1: Project skeleton and clipboard sampler

The item reader cannot be written until real PoE2 1.0 clipboard text exists. This task produces the sampler and the fixtures; it needs the player in game.

**Files:**
- Create: `gear_advisor/__init__.py`, `gear_advisor/config.py`, `tools/capture_clip.py`, `tests/test_config.py`, `.gitignore`
- Create (from captures): `tests/fixtures/clip/*.txt`

**Interfaces:**
- Produces: `config.load(path: Path | None = None) -> Config` with fields `decay: float`, `sidegrade_pct: float`, `evaluate_key: str`, `mark_key: str`, `panel_offset: tuple[int, int]`, `level: int | None`, `bracket: str | None`, `build: str | None`, `trigger: str` (`"hold"` or `"clipboard"`), `game_dir: Path`; `config.config_dir() -> Path` (`$XDG_CONFIG_HOME/poe2-gear-advisor`), `config.data_dir() -> Path` (`$XDG_DATA_HOME/poe2-gear-advisor`).

- [ ] **Step 1:** `git init` if agreed; write `.gitignore` (`__pycache__/`, `data/`).
- [ ] **Step 2: Failing test** `tests/test_config.py`:

```python
def test_defaults(self):
    c = config.load(Path("/nonexistent.toml"))
    self.assertEqual((c.decay, c.sidegrade_pct, c.evaluate_key, c.mark_key),
                     (0.75, 5, "grave", "Control+grave"))
    self.assertEqual(c.trigger, "hold"); self.assertIsNone(c.level)
def test_override(self):   # file with: decay = 0.6 / level = 12
    self.assertEqual((c.decay, c.level, c.sidegrade_pct), (0.6, 12, 5))
def test_xdg(self):        # XDG_CONFIG_HOME=/tmp/x
    self.assertEqual(config.config_dir(), Path("/tmp/x/poe2-gear-advisor"))
```

- [ ] **Step 3:** Run, expect FAIL (module missing). Implement `config.py`. Run, expect PASS.
- [ ] **Step 4:** Write `tools/capture_clip.py`: standalone (stdlib + `gi` only), `GDK_BACKEND=x11`, polls the CLIPBOARD selection every 100 ms; each time the text changes and its first line starts with `Item Class:`, writes it to `<out-dir>/NNN.txt` and prints the first three lines. Argument: output directory. Sends no input.
- [ ] **Step 5 (player, in game):** player runs it as `asurry` and, for each of: equipped dagger, a ring, amulet, helm, body armour, gloves, boots, belt, a flask, a normal item, a magic item, a unique, an item with a rune socketed, an item with quality - presses Ctrl+C then Ctrl+Alt+C while hovering. Copy the files into `tests/fixtures/clip/` named `<class>_<rarity>_<plain|adv>.txt`.
- [ ] **Step 6:** Read the fixtures and write `tests/fixtures/clip/FORMAT.md`: the section separator, header lines, property line names, how implicit/rune/enchant mods are tagged, what the advanced copy adds (tier, prefix/suffix, roll ranges), and whether Ctrl+Alt+C is the right combination in this client. This file is the grammar for Task 5. If the advanced copy does not exist, say so there; Task 5 then leaves `affix` and `tier` as `None`.
- [ ] **Step 7:** Commit `chore: skeleton, config, clipboard sampler, fixtures`.

### Task 2: Build model and Maxroll importer

**Files:**
- Create: `gear_advisor/build.py`, `gear_advisor/guide_maxroll.py`, `tests/test_guide_maxroll.py`
- Create: `tests/fixtures/profile_5b9x6007.json` (copy of `https://planners.maxroll.gg/profiles/poe2/5b9x6007` fetched once), `tests/fixtures/guide_page.html` (trimmed to the two `poe2-embed` tags)

**Interfaces:**
- Produces:
  - `ExampleItem(base_id: str, ilvl: int, rarity: str, stats: dict[str, float], properties: dict[str, float])`
  - `SlotSpec(priorities: list[str], example: ExampleItem | None, notes: str, inherited_from: str | None)`
  - `Bracket(profile: str, name: str, min_level: int | None, slots: dict[str, SlotSpec])`
  - `Build(id: str, name: str, source_url: str, date: str, brackets: list[Bracket])` with `to_json()/from_json()`, and `bracket_for(level: int | None, pinned: str | None = None) -> Bracket | None`
  - `guide_maxroll.profile_id_from_html(html: str) -> str`
  - `guide_maxroll.normalize(profile: dict, source_url: str) -> Build`
  - `guide_maxroll.import_url(url: str, dest_dir: Path, fetch: Callable[[str], bytes] = _http_get) -> tuple[Build, bool]` (bool = guide date changed since previous import; writes `<id>.build.json` and `<id>.raw.json`)

Decisions:
- Slot notes are flattened from the Lexical tree by joining every `text` node, paragraphs separated by `\n`.
- `min_level`: `buildMetadata.minLevel` if present, else the first integer in the variant name, else `None`.
- A slot with no priority list in its bracket takes the list from the nearest bracket of the same profile that has one for that slot (smallest `abs(min_level difference)`, lower wins ties) and sets `inherited_from` to that bracket's name.
- `priorities` keeps the guide ids verbatim, order = list order. The `value` field is ignored.
- `bracket_for`: `pinned` name wins; else among brackets with `min_level is not None` and `min_level <= level`, the highest `min_level`; `None` when `level is None` or below every bracket.
- `profile_id_from_html` raises `ValueError("no Maxroll planner found on that page")` when absent.

- [ ] **Step 1: Failing tests** (fixture values are whatever the saved JSON holds; read them from the fixture when writing asserts for `min_level`):

```python
def test_profile_id(self):
    self.assertEqual(profile_id_from_html(PAGE), "5b9x6007")
def test_no_planner(self):
    with self.assertRaisesRegex(ValueError, "no Maxroll planner"): profile_id_from_html("<html></html>")
def test_brackets(self):
    names = [(b.profile, b.name) for b in BUILD.brackets]
    self.assertIn(("Leveling", "Level 10+"), names); self.assertIn(("Endgame", "Set 1"), names)
def test_weapon_priorities_level10(self):
    self.assertEqual(L10.slots["Weapon"].priorities[:4],
        ["local_physical_damage_+%", "local_minimum_added_physical_damage",
         "local_attack_speed_+%", "melee_skill_gem_level_+"])
def test_example_base(self):
    self.assertEqual(L10.slots["Weapon"].example.base_id,
        "Metadata/Items/Weapons/OneHandWeapons/Daggers/FourDagger3")
def test_notes_flattened(self):
    self.assertIn("physical is best", L10.slots["Weapon"].notes)
def test_inherits_when_no_priority(self):
    s = L5.slots["Weapon"]; self.assertTrue(s.priorities); self.assertEqual(s.inherited_from, "Level 10+")
def test_bracket_for(self):
    self.assertEqual(BUILD.bracket_for(12).name, "Level 10+")
    self.assertIsNone(BUILD.bracket_for(None)); self.assertIsNone(BUILD.bracket_for(1))
    self.assertEqual(BUILD.bracket_for(12, pinned="Set 1").name, "Set 1")
def test_no_level_bracket_never_auto(self):
    self.assertNotEqual(BUILD.bracket_for(100).name, "Set 1")
def test_import_reports_change(self):   # fake fetch; second import with altered "date"
    self.assertEqual((first_changed, second_changed), (False, True))
def test_roundtrip(self):
    self.assertEqual(Build.from_json(BUILD.to_json()), BUILD)
```

- [ ] **Step 2:** Run, expect FAIL. Implement. Run, expect PASS.
- [ ] **Step 3:** Commit `feat: Maxroll guide importer`.

### Task 3: Game data snapshot

**Files:**
- Create: `gear_advisor/gamedata.py`, `tests/test_gamedata.py`, `tests/fixtures/gamedata/` (trimmed: every Dagger base, the DexInt body armours, rings, the mods touching the stat ids in the fixture build, and their stat descriptions; keep each file's real structure)

**Interfaces:**
- Produces:
  - `Base(id: str, name: str, item_class: str, drop_level: int, tags: tuple[str, ...], properties: dict[str, float])`
  - `GameData.load(dir: Path) -> GameData`
  - `.base_by_id(id) -> Base | None`, `.base_by_name(name) -> Base | None`
  - `.family(base: Base) -> list[Base]`
  - `.best_base(base: Base, level: int) -> Base`
  - `.top_roll(stat_id: str, base: Base, level: int) -> float | None`
  - `.match_line(text: str, base: Base | None) -> list[tuple[str, float]] | None`
  - `.stat_text(stat_id: str) -> str`
  - `update_data(dest: Path, fetch=_http_get) -> None` downloading `base_items.min.json`, `mods.min.json`, `mods_by_base.min.json`, `item_classes.min.json`, `stat_translations/stat_descriptions.min.json` from `https://repoe-fork.github.io/poe2/` into `dest`, writing to temp names and renaming only when all five succeed.

Decisions:
- `family`: released bases with the same `item_class`; for armour classes additionally the same attribute tag set (the `str_armour`/`dex_armour`/`int_armour`-style tags present on the base; confirm the exact tag names in the data and record them in a module constant). Unique-only bases (id contains `Unique`) are excluded.
- `best_base`: in `family`, `drop_level <= level`, maximise base physical DPS (`(min+max)/2 * 1000/attack_time`) for weapons, sum of armour+evasion+energy shield for armour; ties go to the higher `drop_level`. If nothing qualifies, return the input base.
- `top_roll`: over mods with `domain == "item"`, `generation_type` in prefix/suffix, `required_level <= level`, that can spawn on the base (first `spawn_weights` entry whose tag is in the base's tags has weight > 0), the largest `max` for that stat id. `None` if no such mod.
- `match_line`: reverse of the stat descriptions: each translation string becomes a regex with numeric captures; strip `[Tag|Shown]` and `[Tag]` markup to the shown word before compiling. When several stat-id sets match the same text, prefer the set for which `top_roll(id, base, 100)` is not `None`; otherwise the first. Returns `None` for no match.

- [ ] **Step 1: Failing tests:**

```python
def test_base_lookup(self):
    b = GD.base_by_name("Simple Dagger")
    self.assertEqual((b.id.rsplit("/",1)[1], b.drop_level, b.item_class), ("FourDagger3", 10, "Dagger"))
def test_family_excludes_unique_base(self):
    self.assertNotIn("Winged Dagger", [b.name for b in GD.family(GD.base_by_name("Simple Dagger"))])
def test_best_base_by_level(self):
    crone = GD.base_by_name("Crone Knife")
    self.assertEqual(GD.best_base(crone, 9).name, "Crone Knife")
    self.assertNotEqual(GD.best_base(crone, 16).name, "Crone Knife")
    self.assertLessEqual(GD.best_base(crone, 16).drop_level, 16)
def test_top_roll_respects_level(self):
    b = GD.base_by_name("Simple Dagger")
    self.assertEqual(GD.top_roll("local_physical_damage_+%", b, 8), 64)   # "Serrated", required_level 8
    self.assertGreater(GD.top_roll("local_physical_damage_+%", b, 80), 64)
    self.assertIsNone(GD.top_roll("base_movement_velocity_+%", b, 80))
def test_match_line_local_vs_global(self):
    dagger = GD.base_by_name("Simple Dagger")
    self.assertEqual(GD.match_line("64% increased Physical Damage", dagger), [("local_physical_damage_+%", 64.0)])
def test_match_line_two_values(self):
    ids = [i for i, _ in GD.match_line("Adds 6 to 11 Physical Damage", dagger)]
    self.assertEqual(ids, ["local_minimum_added_physical_damage", "local_maximum_added_physical_damage"])
def test_match_line_unknown(self):
    self.assertIsNone(GD.match_line("Grants a pony", dagger))
def test_update_is_atomic(self):   # fetch raises on the 3rd file
    self.assertEqual(list(dest.iterdir()), [])
```

- [ ] **Step 2:** Run, expect FAIL. Implement. Run, expect PASS.
- [ ] **Step 3:** Run `update_data` once for real into `./data/` and check `GameData.load(Path("data")).base_by_name("Simple Dagger")` is not `None`.
- [ ] **Step 4:** Commit `feat: game data snapshot and queries`.

### Task 4: Item model and derived numbers

**Files:**
- Create: `gear_advisor/model.py`, `gear_advisor/derive.py`, `tests/test_derive.py`

**Interfaces:**
- Produces:
  - `Mod(text: str, stats: list[tuple[str, float]], kind: str, affix: str | None = None, tier: int | None = None)`; `kind` in `explicit|implicit|rune|enchant|unrecognised`
  - `Item(item_class: str, rarity: str, name: str, base_name: str, base: Base | None, ilvl: int | None, quality: int, sockets: int, properties: dict[str, float], mods: list[Mod], raw: str)`; `Item.stat(stat_id: str, bare: bool) -> float` sums that id over mods, skipping `kind == "rune"` when `bare`; `to_json()/from_json()`
  - `derive.COMPUTED: dict[str, tuple[str, ...]]` mapping computed keys to the guide ids that collapse into them:
    - `pdps`: `local_physical_damage_+%`, `local_minimum_added_physical_damage`, `local_maximum_added_physical_damage`, `local_attack_speed_+%`
    - `edps`: `filters.weapon_filters.edps`
    - `crit`: `filters.weapon_filters.crit`
    - `ev`: `filters.armour_filters.ev`
    - `es`: `filters.armour_filters.es`
  - `derive.value(item: Item, key: str, bare: bool) -> float | None`
  - `derive.reference(base: Base, key: str, level: int, gd: GameData) -> float | None`

Decisions:
- As-worn (`bare=False`) reads the item's displayed properties from the clipboard (`properties`), so quality and runes are included exactly as the game shows them: `pdps = avg(physical) * aps`, `edps = sum of elemental avgs * aps`.
- Bare (`bare=True`) recomputes from `item.base.properties` and non-rune mods, ignoring quality: `pdps = ((bmin+fmin)+(bmax+fmax))/2 * (1+phys%/100) * base_aps * (1+speed%/100)`; `ev = (base_ev + flat) * (1 + local%/100)`, same for `es`; `crit` = base crit plus any local crit mods present in the data; `edps` = non-rune elemental adds times bare aps.
- `value` returns `None` when `item.base is None` and `bare` is requested.
- `reference(base, key, level, gd)` = the bare formula applied to `gd.best_base(base, level)` with every feeding stat at `gd.top_roll(...)` (0 where `None`); for `edps` the single element with the largest top roll.
- Use the local-evasion and local-ES stat ids found in the game data; record them as module constants beside `COMPUTED`.

- [ ] **Step 1: Failing tests** (items built by hand on fixture bases):

```python
def test_bare_pdps_simple_dagger(self):
    # Simple Dagger 6-14, attack_time 526; +6/+11 flat, 64% phys, 10% speed
    self.assertAlmostEqual(derive.value(item, "pdps", bare=True),
        ((6+6)+(14+11))/2 * 1.64 * (1000/526) * 1.10, places=2)
def test_bare_skips_rune_mod(self):      # same item + rune mod 16% phys
    self.assertAlmostEqual(derive.value(runed, "pdps", bare=True), derive.value(item, "pdps", bare=True))
def test_as_worn_uses_displayed(self):   # properties: phys 20-41, aps 2.09
    self.assertAlmostEqual(derive.value(shown, "pdps", bare=False), 30.5 * 2.09, places=2)
def test_reference_grows_with_level(self):
    self.assertGreater(derive.reference(dagger, "pdps", 40, GD), derive.reference(dagger, "pdps", 10, GD))
def test_bare_without_base_is_none(self):
    self.assertIsNone(derive.value(nobase, "pdps", bare=True))
```

- [ ] **Step 2:** Run, expect FAIL. Implement. Run, expect PASS.
- [ ] **Step 3:** Commit `feat: item model and derived numbers`.

### Task 5: Item text reader

**Files:**
- Create: `gear_advisor/itemtext.py`, `tests/test_itemtext.py`
- Read first: `tests/fixtures/clip/FORMAT.md` (Task 1)

**Interfaces:**
- Consumes: `GameData.base_by_name`, `GameData.match_line`, `Item`, `Mod`
- Produces: `itemtext.parse_item(text: str, gd: GameData) -> Item | None` (`None` when the text is not an item copy)

Decisions:
- Not an item: first non-empty line does not start with `Item Class:`.
- Base name: for magic items the base is found by longest base-name substring of the name line; for rare/unique it is the second header line.
- A base name absent from the data gives `base=None`; parsing continues.
- A mod line `match_line` cannot map becomes `Mod(kind="unrecognised", stats=[])` with its text.
- `kind`, `affix`, `tier`, quality, sockets and property names follow `FORMAT.md`.

- [ ] **Step 1: Failing tests,** one per fixture file, asserting the values visible in that file (class, rarity, base name, ilvl, quality, each displayed property, each mod's stat ids and values, rune/implicit kinds), plus:

```python
def test_not_an_item(self):
    self.assertIsNone(parse_item("https://example.com", GD)); self.assertIsNone(parse_item("", GD))
def test_unknown_base_keeps_parsing(self):   # fixture with base renamed to "Zzz Dagger"
    it = parse_item(txt, GD); self.assertIsNone(it.base); self.assertTrue(it.mods)
def test_unrecognised_mod_kept(self):        # fixture with an appended "Grants a pony"
    self.assertIn("Grants a pony", [m.text for m in it.mods if m.kind == "unrecognised"])
def test_plain_and_advanced_agree(self):     # same item, both copies
    self.assertEqual(sorted(s for m in plain.mods for s in m.stats), sorted(s for m in adv.mods for s in m.stats))
def test_bare_matches_displayed_when_clean(self):
    # every fixture with quality 0 and no rune: recomputed equals what the game shows
    self.assertAlmostEqual(derive.value(it, "pdps", True), derive.value(it, "pdps", False), delta=0.6)
```

`test_bare_matches_displayed_when_clean` is the check that the Task 4 formulas are right against real items; if it fails, fix `derive.py`, not the tolerance.

- [ ] **Step 2:** Run, expect FAIL. Implement. Run, expect PASS.
- [ ] **Step 3:** Commit `feat: clipboard item reader`.

### Task 6: Scoring

**Files:**
- Create: `gear_advisor/scoring.py`, `tests/test_scoring.py`

**Interfaces:**
- Consumes: `SlotSpec`, `Item`, `derive.COMPUTED/value/reference`, `GameData.top_roll/stat_text`, `Config.decay/sidegrade_pct`
- Produces:
  - `Row(label: str, position: int, weight: float, value: float | None, norm: float | None, evaluated: bool)`
  - `SlotScore(rows: list[Row], total: float, partial: bool, unranked: list[str], unrecognised: list[str])`
  - `score(item: Item, spec: SlotSpec, level: int, gd: GameData, cfg: Config, bare: bool = True) -> SlotScore`
  - `Verdict(kind: str, pct: float | None)`; `kind` in `UPGRADE|SIDEGRADE|WORSE`
  - `verdict(new: SlotScore, old: SlotScore, cfg: Config) -> Verdict`

Decisions:
- Entry at 0-based position `i` has weight `decay ** i`.
- Collapse applies only when `item.base` is a weapon (for `pdps`/`edps`/`crit`) or has defences (for `ev`/`es`): guide entries in the same `COMPUTED` group become one row at the smallest position with the sum of their weights. Displayed positions are 1-based.
- Ordinary entry: `value = item.stat(id, bare)`, `norm = min(1, value / gd.top_roll(id, base, level))`. Computed row: `norm = min(1, derive.value(...) / derive.reference(...))`.
- An entry is `evaluated=False` (and the score `partial`) when its id is neither a stat id present in the game data nor a known filter id, when `top_roll`/`reference` is `None`, or when `item.base is None`. It contributes 0.
- `partial` is also true when the item has any unrecognised mod.
- `unranked`: display text of non-rune mods whose stats are in no row.
- `verdict`: `old.total == 0 and new.total > 0` gives `UPGRADE` with `pct=None`; both zero gives `SIDEGRADE` with `pct=0`; else `pct = (new-old)/old*100`, `SIDEGRADE` when `abs(pct) <= sidegrade_pct`.

- [ ] **Step 1: Failing tests:**

```python
def test_weights_decay(self):          # life, fire, cold on a body armour
    self.assertEqual([r.weight for r in s.rows[:3]], [1, 0.75, 0.5625])
def test_weapon_rows_collapse(self):   # Level 10+ Weapon spec on a dagger
    self.assertEqual(s.rows[0].label, "Physical DPS")
    self.assertAlmostEqual(s.rows[0].weight, 1 + 0.75 + 0.5625)
    self.assertEqual(s.rows[1].position, 4)
def test_norm_capped(self):
    self.assertEqual(score(godroll, spec, 1, GD, CFG).rows[0].norm, 1)
def test_better_base_same_mods_scores_higher(self):   # Crone Knife vs Simple Dagger, identical mods
    self.assertGreater(score(simple, wspec, 12, GD, CFG).total, score(crone, wspec, 12, GD, CFG).total)
def test_runes_ignored_when_bare(self):
    self.assertEqual(score(runed, wspec, 12, GD, CFG).total, score(plain, wspec, 12, GD, CFG).total)
    self.assertGreater(score(runed, wspec, 12, GD, CFG, bare=False).total, score(plain, wspec, 12, GD, CFG, bare=False).total)
def test_unknown_guide_id_is_partial(self):   # spec with "filters.misc.mystery"
    self.assertTrue(s.partial); self.assertFalse(s.rows[-1].evaluated)
def test_unrecognised_mod_is_partial(self): self.assertTrue(s.partial)
def test_unranked_listed(self):        # dagger with mana-on-kill
    self.assertEqual(len(s.unranked), 1)
def test_verdicts(self):
    self.assertEqual(verdict(S(1.18), S(1.0), CFG), Verdict("UPGRADE", 18.0))   # compare pct with places=6
    self.assertEqual(verdict(S(1.04), S(1.0), CFG).kind, "SIDEGRADE")
    self.assertEqual(verdict(S(0.5), S(1.0), CFG).kind, "WORSE")
    self.assertEqual(verdict(S(0.3), S(0.0), CFG), Verdict("UPGRADE", None))
    self.assertEqual(verdict(S(0.0), S(0.0), CFG), Verdict("SIDEGRADE", 0))
```

- [ ] **Step 2:** Run, expect FAIL. Implement. Run, expect PASS.
- [ ] **Step 3:** Commit `feat: guide-priority scoring`.

### Task 7: Character, equipped store, slot resolution

**Files:**
- Create: `gear_advisor/character.py`, `gear_advisor/equipped.py`, `tests/test_character.py`, `tests/test_equipped.py`

**Interfaces:**
- Produces:
  - `Character(name: str, cls: str, level: int)`
  - `character.parse_line(line: str) -> Character | None`
  - `character.latest(log: Path) -> Character | None` (reads the file backwards in chunks; the log is large)
  - `character.LogTail(log: Path)` with `.poll() -> Character | None` (new level line since last poll; survives truncation or replacement of the file)
  - `equipped.slots_for(item: Item, bracket: Bracket) -> list[str]`
  - `EquippedStore(dir: Path, character: str)`: `.get(slot) -> tuple[Item, float] | None` (item, unix time recorded), `.mark(item: Item, bracket: Bracket, now: float) -> str | None` (slot saved, or `None` if the item fits no slot), `.all() -> dict`

Decisions:
- Line pattern: `: (?P<name>\S+) \((?P<cls>[^)]+)\) is now level (?P<level>\d+)$`.
- `slots_for`: slots of the bracket whose example item's base has the same `item_class` as the item, in the bracket's slot order; if none, a static table for classes the guide might omit: `Ring -> [Ring, Ring2]`, `Amulet`, `Belt`, `Helmet -> [Helm]`, `Body Armour -> [BodyArmour]`, `Gloves`, `Boots` (use the class spellings found in the fixtures). Empty list means "not a slot this build uses".
- `mark`: with one candidate slot, save there. With several, save to the first; if the same store was marked for that class less than 2.0 s earlier, move that item to the next candidate instead (restoring what the first slot held before).
- One JSON file per character: `<dir>/equipped/<character>.json`.

- [ ] **Step 1: Failing tests:**

```python
def test_parse_line(self):
    c = parse_line("2026/12/20 04:00:46 123 abc [INFO Client 324] : mcrphase (Shadow) is now level 10")
    self.assertEqual(c, Character("mcrphase", "Shadow", 10))
    self.assertIsNone(parse_line('[DEBUG Client 324] Generating level 15 area "G1_town" with seed 1'))
def test_latest_picks_last(self):          # two characters interleaved
    self.assertEqual(latest(p), Character("other", "Monk", 3))
def test_latest_none(self): self.assertIsNone(latest(empty)); self.assertIsNone(latest(missing))
def test_tail_survives_truncate(self):     # write, poll, truncate, write new line, poll
    self.assertEqual(tail.poll().level, 11)
def test_slots_for_dagger(self): self.assertEqual(slots_for(dagger, L10), ["Weapon", "Offhand"])
def test_slots_for_ring(self): self.assertEqual(slots_for(ring, L10), ["Ring", "Ring2"])
def test_slots_for_bow(self): self.assertEqual(slots_for(bow, L10), [])
def test_mark_single(self): self.assertEqual(store.mark(helm, L10, 100.0), "Helm")
def test_mark_twice_moves_to_second(self):
    store.mark(old_ring, L10, 50.0)
    self.assertEqual(store.mark(new_ring, L10, 100.0), "Ring")
    self.assertEqual(store.mark(new_ring, L10, 101.0), "Ring2")
    self.assertEqual(store.get("Ring")[0].name, old_ring.name)
def test_mark_after_window_stays_first(self):
    self.assertEqual(store.mark(new_ring, L10, 103.5), "Ring")
def test_per_character(self):
    self.assertIsNone(EquippedStore(d, "other").get("Helm"))
def test_persist(self): self.assertEqual(EquippedStore(d, "mcrphase").get("Helm")[0].name, helm.name)
```

- [ ] **Step 2:** Run, expect FAIL. Implement. Run, expect PASS.
- [ ] **Step 3:** Commit `feat: character tracking and equipped store`.

### Task 8: Base check, rules, advisor

**Files:**
- Create: `gear_advisor/basecheck.py`, `gear_advisor/rules.py`, `gear_advisor/advisor.py`, `builds/5b9x6007.rules.toml`, `tests/test_basecheck.py`, `tests/test_rules.py`, `tests/test_advisor.py`
- Read first: the full guide page text (all of it, including the part after "Clearing with Eclipse") before writing the rules file.

**Interfaces:**
- Consumes: everything from Tasks 2-7.
- Produces:
  - `basecheck.lines(hovered: Item, equipped: Item | None, spec: SlotSpec, level: int, gd: GameData) -> list[str]`
  - `rules.load(path: Path) -> list[Rule]`; `rules.advice(rules, item: Item, slot: str, spec: SlotSpec, level: int, base_better: bool) -> list[str]`
  - `PanelModel(state: str, headline: str, bracket: str, rows: list[PanelRow], extra: list[str], base: list[str], craft: list[str], note: str, alt: str | None)`; `state` in `verdict|no_item|no_slot|no_equipped|no_level|saved`
  - `PanelRow(position: int | None, label: str, new: str, old: str, arrow: str)`; `arrow` in `^`, `v`, `=`, `?`
  - `Advisor(cfg, gd, build, rules, store, character: Character | None)`: `.evaluate(raw: str | None) -> PanelModel`, `.mark_equipped(raw: str | None, now: float) -> PanelModel`, `.set_character(c: Character)`

Decisions:
- Rules TOML: `[[rule]]` with `min_level`, `max_level` (optional), `slots` (optional list), `when` (list of conditions, all must hold), `advice`. Conditions: `"normal"`, `"magic"`, `"rare"`, `"ranked_prefix:N"`, `"open_prefix"`, `"open_suffix"`, `"base_better"`. An unknown condition is a load error naming the rule. `ranked_prefix:N` holds when a prefix mod's stat is among the first N guide entries of the slot or belongs to a `COMPUTED` group containing one of them; when `affix` is unknown (no advanced copy), treat every explicit mod on a normal-or-magic item as a possible prefix. `open_prefix`/`open_suffix` use the affix limits for the rarity (magic 1/1, rare 3/3) and are false when `affix` is unknown.
- Rules file content: only what the guide states. Minimum set from the spec: levels 1-9 Transmute + Augment; level 10+ magic with `ranked_prefix:3` -> Regal; no Exalts before 30 (advice on rare with an open affix at 30+ only); never Chaos in the campaign; mana leech target from Act 2 on rings/gloves as a `[[target]]` entry `{stat ids, slots, text}`.
- `basecheck.lines`: hovered base better than equipped base (higher `derive` base value in the same family) -> `"<hovered base> (<drop_level>) beats your <equipped base> (<drop_level>)"`. Equipped base behind `best_base(level)` -> `"You are on <equipped> (<lvl>). <best> drops from level <lvl>; the guide uses <example base name>."` Classes with no base stats: `"Guide base: <example base name>"`. `hovered.base is None` -> `"Base not in data - run update-data"`.
- `evaluate` flow: `raw` not an item -> `no_item` "No item under the cursor". No character level and no `cfg.level` -> `no_level` "Level unknown - set level in config". `slots_for` empty -> `no_slot` "Not a slot this build uses". For each candidate slot: score hovered and that slot's equipped item with that slot's spec, bare. Headline is the slot with the highest `pct` (`"Replace Ring 2: +12%"` when several slots, else `"UPGRADE +18% vs equipped"`), `alt` is the one-line result for the other slot. Slot with nothing equipped -> `no_equipped` "No equipped <slot> recorded", rows show the hovered item only. Append `" (partial)"` to the headline when either score is partial. `extra` holds: the as-worn line (`"as worn today: -6%, sockets 1 vs 2"`), loss warnings, unranked and unrecognised mods, and the age of the equipped record when older than 24 h.
- Loss warning: for each resistance stat id and each `[[target]]` stat, if the equipped item has it and the hovered has less: `"Loses 18% Fire Resistance"`.
- `mark_equipped` returns `state="saved"`, headline `"Saved as <slot>"`, or `no_slot`.

- [ ] **Step 1: Failing tests** covering, with exact strings from the decisions above: each `PanelModel.state`; headline for single and paired slots; `(partial)`; base lines for the three cases plus missing base; each rule condition true/false; unknown condition load error; loss warning; no craft line when no rule matches; unique item scored and partial when it has an unparsed mod.
- [ ] **Step 2:** Run, expect FAIL. Implement. Run, expect PASS.
- [ ] **Step 3:** Commit `feat: base check, rules and advisor`.

### Task 9: CLI

**Files:**
- Create: `gear_advisor/cli.py`, `gear_advisor/__main__.py`, `tests/test_cli.py`

**Interfaces:**
- Produces: `cli.main(argv: list[str]) -> int`; commands `import <url>`, `update-data`, `status`, `eval <file|->`, `run`.

Decisions:
- `import` writes into `config_dir()/builds/`, copies a rules file from the project `builds/` when one exists for that id, sets `build` in the config if unset, and prints bracket names with min levels and whether the guide changed.
- `status` prints character, level, active bracket, build name and date, data snapshot date, and each slot's equipped item with age.
- `eval` reads item text from a file or stdin and prints the `PanelModel` as text. This is how a wrong in-game verdict is reproduced from the capture log.
- Missing build or data: exit 2 with `"Run: gear-advisor import <url>"` / `"Run: gear-advisor update-data"`.

- [ ] **Step 1: Failing tests** (temp XDG dirs, fake fetch): `eval` of a dagger fixture prints a headline and a "Physical DPS" row; `eval` of non-item text prints "No item under the cursor" and returns 0; `status` with no build returns 2 with the import hint.
- [ ] **Step 2:** Run, expect FAIL. Implement. Run, expect PASS.
- [ ] **Step 3:** Commit `feat: command line`.

### Task 10: Panel

**Files:**
- Create: `gear_advisor/ui_panel.py`, `tools/panel_demo.py`
- Reference: `/mnt/SolidBank/projects/EQL-route/overlay/eq-panels.py` (`show_as_osd`, `_lock_pos`)

**Interfaces:**
- Consumes: `PanelModel`
- Produces: `Panel()` with `.show(model: PanelModel, x: int, y: int)`, `.hide()`; `ui_panel.place(cursor: tuple[int,int], size: tuple[int,int], screen: tuple[int,int,int,int], offset: tuple[int,int]) -> tuple[int,int]` (pure; flips to the cursor's left when the panel would cross the right edge, clamps vertically)

Decisions:
- GTK 3, `GDK_BACKEND=x11` set before importing `gi`, RGBA visual, one `DrawingArea`, no GtkButton or GtkTextView, window type `_KDE_NET_WM_WINDOW_TYPE_ON_SCREEN_DISPLAY`, input-transparent (empty input shape) so it never takes clicks from the game.
- After every size change, re-assert position ~10 times at 15 ms (KWin re-centres OSD windows).
- Look: near-black fill at 0.92 alpha, 1 px border `#8a6f3c`, header in a serif small-caps face; headline colour by verdict (UPGRADE green `#5fd35f`, WORSE red `#e05a4f`, SIDEGRADE and others `#c8c8c8`); arrows coloured the same way; `extra` dimmed.
- Size is computed from the text; width 420 px at 1080p scaled by `screen_height / 1080`.

- [ ] **Step 1: Failing test** `tests/test_place.py`:

```python
def test_right_of_cursor(self): self.assertEqual(place((100,100),(400,300),(0,0,5120,2160),(24,0)), (124,100))
def test_flips_at_right_edge(self): self.assertEqual(place((5000,100),(400,300),(0,0,5120,2160),(24,0)), (4576,100))
def test_clamps_bottom(self): self.assertEqual(place((100,2100),(400,300),(0,0,5120,2160),(24,0))[1], 1860)
```

- [ ] **Step 2:** Run, expect FAIL. Implement `place` then the panel. Run, expect PASS.
- [ ] **Step 3:** `tools/panel_demo.py` shows one hard-coded `PanelModel` of each state for 3 s each at the cursor. Run it as `asurry` on the desktop with no game focused, screenshot with `spectacle -b -n -f`, and check every state is legible and the panel sits above a fullscreen window.
- [ ] **Step 4:** Commit `feat: verdict panel`.

### Task 11: Input and app loop

**Files:**
- Create: `gear_advisor/ui_input.py`, `gear_advisor/app.py`, `dist/poe2-gear-advisor.service`, `README.md`
- Modify: `gear_advisor/cli.py` (`run` calls `app.main`)

**Interfaces:**
- Consumes: `Advisor`, `Panel`, `LogTail`, `Config`
- Produces: `ui_input.Hotkeys(cfg, on_evaluate_down, on_evaluate_up, on_mark)`, `ui_input.game_focused() -> bool`, `ui_input.copy_item() -> str | None`, `app.main(cfg) -> int`

Decisions:
- Hotkeys by Xlib `XGrabKey` on the root window, for the configured keys with and without NumLock/CapsLock. A keypress while `game_focused()` is false is replayed to no one and ignored.
- `game_focused`: `_NET_ACTIVE_WINDOW` on the root, `WM_CLASS` contains `steam_app_2694490`.
- A triggered passive grab captures the keyboard, and synthesized keys would go to this program instead of the game. So on evaluate-down: `XUngrabKeyboard`, flush, then send the copy chord with XTest, then detect release by polling `XQueryKeymap` every 30 ms.
- `copy_item`: remember current clipboard text; clear it; send the copy chord (the combination recorded in `FORMAT.md`); wait up to 250 ms for new text; restore the remembered text; return the new text or `None`. Exactly one chord per call; `on_evaluate_down` fires once per physical press (key repeat ignored).
- `trigger = "clipboard"` mode: no grabs and no XTest; watch the clipboard for text starting `Item Class:` and show the panel for 6 s.
- Every non-`None` capture is appended to `data_dir()/captures.log` with a timestamp separator.
- `LogTail.poll()` every 2 s; a new character switches the `EquippedStore`.
- Service unit: `ExecStart=/usr/bin/python3 -m gear_advisor run`, `WorkingDirectory` the project root, `Environment=GDK_BACKEND=x11`, `Restart=on-failure`, `WantedBy=graphical-session.target`. Installed for `asurry` with `systemctl --user`, not enabled by this task.
- README: install, import, the two keys, marking equipped gear, the fallback trigger, how to reproduce a verdict with `eval`.

- [ ] **Step 1:** Implement `ui_input.py` and `app.py`.
- [ ] **Step 2: Test without the game:** with a text editor focused and `game_focused` patched to return true via `GEAR_ADVISOR_ANY_WINDOW=1`, copy a fixture's text to the clipboard by hand in `clipboard` trigger mode; expect the panel with that item's verdict and the capture appended to `captures.log`. Then copy a URL; expect no panel.
- [ ] **Step 3 (player present, with their agreement):** in game, run `python3 -m gear_advisor run` as `asurry`. Check in order: hold `` ` `` over an inventory item shows the panel within ~0.3 s and it hides on release; the clipboard is unchanged afterwards; holding over empty ground shows "No item under the cursor"; `Ctrl+` `` ` `` on a worn item shows "Saved as <slot>"; chat still accepts typing with the tool running. If the copy chord does not reach the game or the grab disturbs play, set `trigger = "clipboard"` as the default in `config.py` and note it in the README.
- [ ] **Step 4:** Commit `feat: hotkeys, clipboard capture, app loop, service unit`.

### Task 12: Live acceptance

- [ ] **Step 1 (player):** `import` the guide, `update-data`, mark every equipped slot, `status` shows all slots filled and the right bracket for the character's level.
- [ ] **Step 2 (player):** hover ten varied items (a clear upgrade, a clear downgrade, a ring, a white dagger of a newer base, a unique). For each, the player says whether the verdict and reasons match their own judgment.
- [ ] **Step 3:** For every disagreement, reproduce with `gear-advisor eval` from `captures.log`, add the capture as a fixture with the expected result, fix, rerun the whole suite.
- [ ] **Step 4:** With the player's go-ahead, enable the service for `asurry` and confirm it survives a game restart.
- [ ] **Step 5:** Commit `test: live acceptance fixtures`.
