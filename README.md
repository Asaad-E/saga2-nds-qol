# SaGa 2: Legend of the Relics — Goddess of Destiny (NDS) — Tutorial Text Fix & Hold-R Battle 2x Speed

A quality-of-life ROM patch and reproducible Python builder for the **Crimson Nocturnal English Translation v2.12** of *SaGa 2: Hihou Densetsu — Goddess of Destiny* (`CSGJ`, Nintendo DS).

## Features

### 1. Tutorial / Explanation NPC Text Overflow Fixes
Fixes all text overflow issues in the Tutorial / Explanation NPC across every menu, help bar, and dialogue page:
- **Sub-menu titles (`w_07.NSCR`, 184 px box):** shortened overly long titles (e.g., *"Learn about weapon proficiency degrees"*) to **<= 144 px** in `system.NFTR` (`hSpace = 1`) so they fit cleanly even with the unread prefix.
- **Bottom help-bar descriptions (`tutorial_sub_help.bin`):** shortened overly long descriptions (previously up to 342 px) to **<= 209 px** matching the native `"Explanation of ..."` phrasing.
- **Dialogue pages (`tutorial_sub_msg.bin`):** fixed missing `\n` line breaks (previously up to 440 px), typos (`"Be caseful"`, `"transormation"`, `"varities"`, `"a Muses'"`, etc.), and re-wrapped every page pixel-by-pixel against the game's actual `iwa_min.NFTR` glyph width tables to **<= 222 px** per line (native Japanese max: 232 px) and **<= 2 lines per `\p` page** with **zero 1–2 word orphan pages**.
- Mirrors all changes into `data/msg/tutorial.mst`.

See [docs/TUTORIAL_CHANGES.md](docs/TUTORIAL_CHANGES.md) for the complete breakdown.

### 2. Battle Native 60 FPS (Hold `R`) & Rock-Solid 30 FPS Synced Field Fast-Walk (Hold `B`)
- **Battle (`scene_id == 3`) — Hold `R` for Native 60 FPS (2.0x speed):**
  - Steps the frame clock by **1 VBlank instead of 2** via a 4-byte `BL` hook on `Clock_StepFrame` (`ARM9 @ 0x02000D3A`) in zero-wait-state ITCM (`0x01FFDE00`, 0 bytes BSS).
  - Preserves any vanilla `<= 1` VBlank mode, keeps BGM at 1x, keeps the play-time clock exact, and automatically disables during Wireless/Multiplayer or soft-reset (`L + R + START + SELECT`).
- **Field / Dungeons / Towns (`scene_id == 2`) — Hold `B` for Synced Fast Movement at Rock-Solid 30 FPS (Configurable `+1%` to `+200%`, Default `+60%`):**
  - On real DS/DSi hardware, Field's 3D scene frequently exceeds the 16.67 ms (60 FPS) VBlank budget, so unlocking 60 FPS in Field drops back to 30 FPS on most maps.
  - Instead, active Field stays at **rock-solid 30 FPS** and holding **`B`** scales **both** Player/Vehicle movement (`OV9_2 @ 0x02144BFA`) **and** all 3 Enemy Symbol movement paths (`OV9_2 @ 0x02144E26, 0x021455F4, 0x02145D7C`) identically by the configured `field_b_speed_percent` (default **`+60%`** / `1.602x`; configurable anywhere from `1` to `200`, e.g., `100` = exact `2.0x`).
  - **100% fair monster dodging:** enemies patrol, wander, charge, and chase at the exact same ratio while `B` is held — shortening walking time without giving an unfair speed advantage.
  - **Exact vanilla lava / damage-floor compensation (`OV9_2 @ 0x021441FC` -> `0x02144C02`):** because lava/damage floors tick on a fixed frame timer (`-1.0` HP in FX32 per effect loop) rather than per step, crossing lava faster would otherwise deal less total damage. When moving (`[player + 0x454] & 1`) while holding `B`, each lava tick scales its FX32 HP delta by the exact same `scale_field_speed` multiplier (standing still stays `1.0x`), keeping total HP lost across lava 100% identical to vanilla.
  - **Zero wall clipping:** enables the engine's built-in `0x2800` (2.5-unit) collision sub-stepper for the Player (`OV9_2 @ 0x02145E3C`), automatically splitting boosted steps into normal collision sub-steps.
  - **Cutscene/dialogue/menu safe:** strictly gated on active free-roam Field (`state == 0x00124F84`) with no active event/dialogue (`*(u32*)(*(u32*)0x02125220) & 1 == 0`). `B` slow-walk is disabled (`OV9_2 @ 0x02146640`) so the Run animation stays active, while `B` = Cancel works normally everywhere.

### 3. Faster Menus, Fades, Loading Screens, Enemy Draw Distance & Compact Minimap Dot
Eliminates artificial stalls, improves minimap readability, and extends field enemy visibility without changing gameplay balance:
- **Configurable Eye of Truth minimap enemy dot radius (`minimap_enemy_dot_radius`, `0.5..4.0` in `0.5` px steps, default `3`):** resizes Cell 15 of `data/menu/cel/mark.NCGR` from its vanilla 4 px radius / 8 px diameter orb (`4` = vanilla/off) to any centered pixel-art radius (`0.5`–`3.5` px, default `3` px radius = `6` px diameter) using the existing palette so dense corridors remain easy to read.
- **Configurable minimap Energy Point icon size (`minimap_energy_icon_size`, `7`, `9`, `11`, or `13` px, default `9`):** resizes Cell 6 of `data/menu/cel/mark.NCGR` (`field_access` type 4) from its vanilla `13×13` px green star orb (`13` = vanilla/off) to a symmetric pixel-art `9×9` px icon (~31% smaller) at the exact same `(7, 8)` center using the existing palette.
- **Configurable Energy Point extraction speedup (`energy_extract_reduction_percent`, `0..90`, default `40`):** shortens every `SYSCALL 0x19` wait duration inside all 50 Energy Point extraction handlers (across 30 field `.scripb` files) by the configured percentage (`40` = 40% shorter wait: `10/120/20/40/50/70/80` → `6/72/12/24/30/42/48` ticks) without altering any other cutscenes, audio pitch, or recovery probabilities.
- **Final Boss Teleport destination (`final_boss_teleport`, default `true`):** appends entry `#18` (**`The Lowest Floor`**) to `data/field/MA_telep.bin`, warping into the corridor facing the Final Boss door (`map#388` `w10d02a03`, `pos=(-503, 0, -2800)`, `angle=180`) right beside the final Energy Point. Unlocks automatically once you reach The Lowest Floor (`flag 1071`, already set on existing saves at the Final Boss) so you can teleport out to towns to re-equip and return straight to the boss without descending Emergency Stairs again.
- **Ultra-fast Field <-> Camp menu open/close (Approach 3):**
  - **Deterministic 60 FPS during transitions:** `fast_60fps_hook` automatically runs at native 60 FPS strictly during scene-swap frames (`app->active_scene == NULL`), Field init/load/exit states (`0x00124F80..0x00124F83`, `0x00124FE4..0x00124FE7`), and Camp init/load/exit states (`0x00155CC0..0x00155CC4`, `0x00155DEF..0x00155DF1`) — returning immediately to 30 FPS the instant active gameplay or menu control begins.
  - **1-frame Field <-> Camp fades (`OV9_2 @ 0x0214C9B6, 0x02148E80` + `OV9_0 @ 0x0213F104, 0x02149504`):** reduces Field/Camp open & close fade durations from 8–15 frames down to 1 frame (16.7 ms at 60 FPS).
- **Configurable Field Enemy Symbol Draw Distance (`1.0x..8.0x`, default `2.0x` = 4x visible ground area, 100% vanilla respawn):** scales positive enemy symbol draw distances at **read time** via `sym_dist_spawn` (`OV9_2 @ 0x021420FC`) and `sym_dist_cull` (`OV9_2 @ 0x02142606`) — plus dynamic scaling of the `400`-unit `-1` fallback thresholds (`OV9_2 @ 0x02142670/80/90`) — without mutating `SymbolInfo` in RAM. Defeated enemies (`state == 8`) keep their exact unmodified vanilla distance so respawn rules, enemy aggro radius, and collision radius all remain 100% vanilla.
- **Removed 10 KB/tick async file-read throttle (`ARM9 @ 0x0210AE38` + `OV9_4 @ 0x0214337C, 0x0214340C`):** raised the `CMemoryFile` / `CNarcFile` async read budget from **`10 KB/tick`** to **`640 KB/tick`**, AND patched both Title Screen (`OV9_4`) destructors that otherwise overwrote `0x0210AE38` right back to `10 KB/tick` as soon as you loaded your save.
- **Removed 5 KB/tick split-file throttle (`ARM9 @ 0x02073C3C`):** raised `CSplitMemoryFile` chunk size from **`5 KB/tick`** (`5 << 10`) to **`320 KB/tick`** (`5 << 16`, 64x faster).
- **Removed house/map door SFX blocking stall (`OV9_2 @ 0x0214C9F4, 0x0214CA02`):** stops Field warps from idling on a black screen waiting for door/stairs sound effects to finish before loading the destination map (Field's destructor cleanly stops SE channels 3–11 before unloading the sound bank, cutting the door SE short cleanly with zero ARM7 audio risk).
- **Sliding menu windows (4x faster):** reduces default open/close slide duration from **4 frames -> 1 frame** in both base sliding window classes (`0x020A3B7C` & `0x020A42B0`).
- **Screen & blend fades (4x faster):** speeds up `Fade::Start` (`0x02042C48`), `Fade::StartIfDifferent` (`0x02042C9E`), and `BlendFade::Start` (`0x02042E60`) while preserving smooth interpolation.

### 4. Complete EN v2.12 Translation Bug-Fix Pass (62 NitroFS Files + ARM9 + OV9_1)
Fixes every confirmed bug uncovered by a full binary/NFTR/disassembly audit of all 512 modified NitroFS files plus `ARM9` and overlays:
- **Critical script & gameplay fixes:**
  - `data/script/symbol/jamp1.scripb`: restored 13-slot string table shifted up by 2 slots (previously overwrote `'in'`/`'out'` triggers and displayed wrong town warp destinations).
  - `data/script/field/2ta.scripb`: restored slots `[4..6]` shifted up by 1 (previously overwrote the `../data/msg/MUESE2.mst` path with `'500 MP obtained!'` and blanked slot `[6]`).
  - `data/msg/world_002.mst #45`: corrected wrong-Relic mistranslation (`"Flame Magi"` -> `"Ice Crystal"`, JP `氷のマギ`).
- **Untranslated live text, broken tags/escapes & hardcoded UI bugs:**
  - `ARM9 @ 0x02101C30`: translated missing Japanese Arena fight #2 dialogue (`なかなかやるな。\n次は、第２戦目だ！` -> `Not bad.\nNext is fight number 2!`).
  - `ARM9 @ 0x02116160`: translated UI fallback label (`非表示` -> `Hidden`).
  - `ARM9 @ 0x020B78A4, 0x020B78C6`: widened the in-battle Thread of Fate popup (`renkei6`) BG3 text canvas from **40 px (`0x28`) -> 48 px (`0x30`)** (keeping `InitTextWindow` vtable offset `0x11C` intact) so `Family Lv1–9` (44 px), `Friend Lv2–9` (43 px), `Strife Lv2–9` (42 px), and `Loner Lv2–9` (41 px) display completely without clipping the level digit.
  - `OV9_1 @ 0x02174A0C`: removed stray double leading apostrophe (`"''%s' learned!"` -> `"'%s' learned!"`).
  - `data/script/field/2rp.scripb str#5`: translated `'５００ＭＰを手に入れた！'` -> `'500 MP obtained!'`.
  - `data/msg/MUESE1.mst #217`: fixed fullwidth closing paren in `(主人公名）` -> `(主人公名)` so name substitution works in `ARM9 @ 0x0204DB0C`.
  - `data/msg/MUESE1.mst #265`: fixed broken `\So` escape -> `\nSo`.
  - `data/msg/camp_static_msg.msb #126`: added missing space in `%s⇔%s Relationship`.
  - `data/msg/btl_static_msg.msb #112–116`: shortened overflowing item-effect stat labels (`RECOVERY %3d` -> `HEAL %3d`, `SPRT RECOVERY×%3d` -> `SPRT HEAL×%3d`, `PERCENT RECOVERY %3d%` -> `HEAL %3d%`, `EVASION %3d%` -> `EVADE %3d%`, `AGL EVASION` -> `AGL EVADE`) so every label fits cleanly inside the native 69 px stat box without clipping.
- **Non-tutorial dialogue box overflows:** pixel-verified and cleanly re-wrapped all overflowing `DMST` dialogue pages across 29 `.mst` files (previously up to **334 px** in `SUBEVENT3.mst #4`, **280 px** in `Apollon.mst #3`, **276 px** in `SUBEVENT2.mst #49`, etc.) so **every single dialogue line across all 38 `.mst` files is strictly <= 232 px, <= 2 lines/page, and introduces zero 1–2 word orphan pages**.
- **Typos, punctuation & terminology:** fixed all 44+ verified spelling/spacing/punctuation bugs (including `Magic Power Circuit`, `Explosion Attack`, `Repsira`, `Shachihoko`, `one's own life`, `magical`, `highly`, `moderate strength`, `evaluation`, `abilities`, `to to`, `?What?`, `.Wait`), unified all 47 Relic/item obtain popups with canonical `legend_name.bin` / `item_help.bin` names, fixed `subevent_message.bin #46` (`Quest` -> `Chest`), repaired Excel auto-date corruption in `w01t01a09.scripb`, and normalized informal `..` ellipses to `...`.

See [docs/TECHNICAL.md](docs/TECHNICAL.md) for full reverse-engineering notes, memory map, and assembly architecture.

---

## Requirements

- A legally obtained copy of **SaGa 2 - Legend of the Relics - Goddess of Destiny (Japan) [T-En by Crimson Nocturnal v2.12] [n].nds** (`GameID: CSGJ`, `ARM9 size: 0x1274CC`).
- **Option A (Quick Apply):** [xdelta3](https://github.com/jmacd/xdelta) or [Delta Patcher](https://github.com/marco-calautti/DeltaPatcher).
- **Option B (Build from Source):** Python **3.10+** (no third-party packages required to build; optional `capstone` in `requirements-dev.txt` for Thumb disassembly output).

---

## Quick Start

### Option A — Apply the Pre-Built `.xdelta` Patch
Apply [`patches/SaGa2_EN_v2.12_to_TutorialFix_Battle2x.xdelta`](patches/SaGa2_EN_v2.12_to_TutorialFix_Battle2x.xdelta) to your **EN v2.12** ROM:

```bash
xdelta3 -d -s "SaGa2_EN_v2.12.nds" \
  "patches/SaGa2_EN_v2.12_to_TutorialFix_Battle2x.xdelta" \
  "SaGa2_EN_v2.12_TutorialFix_Battle2x.nds"
```

### Option B — Build from Source (Zero Dependencies, Configurable via `patch_config.json`)

Every feature can be toggled or tuned in [`patch_config.json`](patch_config.json):

| Option | Default | Description |
| --- | --- | --- |
| `tutorial_text_fix` | `true` | Tutorial NPC overflow, typo & orphan-page fixes |
| `translation_bug_fixes` | `true` | Full EN v2.12 script, binary, overflow, MSB & typo pass |
| `battle_r_60fps` | `true` | Hold `R` in Battle for native 60 FPS (2.0x speed) |
| `field_b_speed` | `true` | Hold `B` in Field for synced player + enemy speedup at 30 FPS (with exact vanilla lava compensation) |
| `field_b_speed_percent` | `60` | Hold-`B` speed boost percentage (`1..200`; `60` = `+60%` / `1.602x`, `100` = exact `2.0x`) |
| `fast_loading_60fps` | `true` | 640 KB/tick async loading, 320 KB/tick split files, door SE skip & auto-60 FPS transitions |
| `fast_menus_and_fades` | `true` | 4x faster screen/blend fades, 1-frame sliding windows & 1-frame Field <-> Camp fades |
| `enemy_draw_distance_multiplier` | `2.0` | Live enemy draw distance multiplier (`1.0..8.0`; `1.0` = vanilla/off; defeated respawn stays vanilla) |
| `minimap_enemy_dot_radius` | `3` | Eye of Truth minimap enemy dot radius in pixels (`0.5..4.0` in `0.5` steps; `4` = vanilla/off, `3` = 3 px radius / 6 px diameter) |
| `minimap_energy_icon_size` | `9` | Minimap Energy Point icon size in pixels (`7`, `9`, `11`, or `13`; `13` = vanilla/off, `9` = `9×9` px, ~31% smaller) |
| `energy_extract_reduction_percent` | `40` | Percentage reduction for Energy Point extraction wait timers (`0..90`; `0` = vanilla/off, `40` = 40% shorter wait) |
| `final_boss_teleport` | `true` | Adds `"The Lowest Floor"` (right outside the Final Boss door, `map#388`) to the Teleport menu once reached (`flag 1071`) |

On Windows, simply edit `patch_config.json` and double-click or run [`build.bat`](build.bat) (builds the ROM, emits `.xdelta`, and runs full verification):

```bat
build.bat
```

Or run the Python CLI directly on any OS:

```bash
python -m patcher.build --config patch_config.json
```

Optional flags:
- `--config path/to/config.json` (`-c`) — use a custom JSON config file (also forwarded by `build.bat`).
- `-o output.nds` — override output ROM path.
- `--xdelta patches/out.xdelta` / `--no-xdelta` — emit or skip an `xdelta3` patch (requires `xdelta3` on `PATH`).
- `--disasm` — print Capstone Thumb disassembly of the assembled ITCM payload (requires `pip install -r requirements-dev.txt`).

### Verify a Patched ROM
```bash
python scripts/verify_rom.py --config patch_config.json
```

---

## Hardware & Emulator Notes

- **Nintendo DSi / DSi XL / 3DS (TWiLight Menu++ / `nds-bootstrap`):**
  - Recommended per-game settings (press `Y` on the ROM):
    - **ARM9 CPU Speed:** `133 MHz (TWL)`
    - **VRAM Mode:** `DS mode`
    - **Card Read DMA:** `On` (or `Default`)
    - **Async Card Read:** `Off` *(important: `Async Card Read` causes freezes when closing the camp menu / switching overlays in SaGa 2).*
  - Because the game is VBlank-synced, 1x gameplay and audio stay completely normal while `133 MHz` gives ample CPU headroom for locked 60 FPS (2x) speed even during the heaviest 3D spell effects.
- **Original Nintendo DS / DS Lite (Flashcard — Wood R4 / YSMenu):**
  - Fully compatible with original 4 MB Main RAM and standard ARM946E-S ITCM/cache rules.
  - At 67 MHz NTR clock, standard attacks/turns run at smooth 2x; during peak particle-heavy spells, speed may gracefully dip to ~1.3x–1.5x for those frames without audio desync or crashes.
- **Emulators (melonDS, DeSmuME, etc.):**
  - Works out of the box. Existing EN v2.12 `.sav` files remain 100% compatible (just rename the `.sav` to match the patched ROM filename).

---

## Repository Layout

```text
.
├── patcher/
│   ├── __init__.py
│   ├── config.py             # JSON config schema & validation (patch_config.json)
│   ├── nitrofs.py            # NDS CRC16, NitroFS FNT/FAT, NFTR metrics, DNGC/DMST/DCPB/MSB codecs
│   ├── tutorial_fix.py       # Tutorial NPC text fixes, typo cleanup, and pixel-exact re-wrapping
│   ├── translation_fixes.py  # Full EN v2.12 script, binary, overflow, typo & terminology fixes
│   ├── battle_2x_asm.py      # Zero-dependency Thumb-1 assembler & ITCM 60 FPS / QoL payload
│   ├── minimap_fix.py        # Configurable Eye of Truth minimap enemy dot radius (mark.NCGR)
│   ├── energy_fix.py         # Configurable Energy Point extraction wait-time reduction (.scripb)
│   ├── teleport_fix.py       # Optional Final Boss ("The Lowest Floor") Teleport destination (MA_telep.bin)
│   └── build.py              # CLI entry point to build patched ROMs and optional xdelta3 patches
├── patches/
│   └── SaGa2_EN_v2.12_to_TutorialFix_Battle2x.xdelta
├── scripts/
│   └── verify_rom.py       # Independent ROM header, autoload, hook, text & xdelta3 verifier
├── docs/
│   ├── TECHNICAL.md        # Reverse-engineering & ASM architecture documentation
│   └── TUTORIAL_CHANGES.md # Tutorial NPC overflow analysis and text change log
├── patch_config.json       # User-editable feature toggles & default ROM paths
├── build.bat               # One-click Windows build + verify script
├── requirements-dev.txt
├── LICENSE
└── README.md
```

---

## Legal & Credits

- This repository contains **no copyrighted game assets or ROM files** — only original patcher source code, documentation, and a small binary delta patch.
- Built on top of the **Crimson Nocturnal English Translation v2.12** for *SaGa 2: Hihou Densetsu — Goddess of Destiny* (Square Enix / Racjin).
- Released under the [MIT License](LICENSE).
