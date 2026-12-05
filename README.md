# SaGa 2: Legend of the Relics — Goddess of Destiny (NDS) — Complete QoL, 60 FPS & Translation Fix Mod

A configurable quality-of-life ROM patch, EN v2.12 bug-fix pass, and zero-dependency Python builder for the **Crimson Nocturnal English Translation v2.12** of *SaGa 2: Hihou Densetsu — Goddess of Destiny* (`CSGJ`, Nintendo DS).

> **Real-Hardware Verified:** Completed start-to-finish in a full playthrough on a **modded Nintendo DSi XL** (`TWiLight Menu++` / `nds-bootstrap`) with zero crashes, freezes, softlocks, or save corruption.

---

## Features

Every feature is individually toggleable or tunable via [`patch_config.json`](patch_config.json).

### 1. Native 60 FPS Battle Speedup (Hold `R`) & Rock-Solid 30 FPS Synced Field Fast-Walk (Hold `B`)
- **Battle (`scene_id == 3`) — Hold `R` for Native 60 FPS (2.0x speed):**
  - Steps the frame clock by **1 VBlank instead of 2** via a 4-byte `BL` hook on `Clock_StepFrame` (`ARM9 @ 0x02000D3A`) in zero-wait-state ITCM (`0x01FFDE00`, 0 bytes BSS).
  - Preserves vanilla `<= 1` VBlank modes, keeps BGM at 1x, keeps the play-time clock exact, and automatically disables during Wireless/Multiplayer or soft-reset (`L + R + START + SELECT`).
- **Field / Dungeons / Towns (`scene_id == 2`) — Hold `B` for Synced Fast Movement at 30 FPS (Default `+60%`, Configurable `+1%..+200%`):**
  - Keeps active Field at **rock-solid 30 FPS** on real DS/DSi hardware while scaling **both** Player/Vehicle movement (`OV9_2 @ 0x02144BFA`) **and** all 3 Enemy Symbol movement paths (`OV9_2 @ 0x02144E26, 0x021455F4, 0x02145D7C`) symmetrically by `field_b_speed_percent` (default `+60%` / `1.602x`; `100` = exact `2.0x`).
  - **100% fair monster dodging:** enemies patrol, wander, charge, and chase at the exact same speed ratio while `B` is held.
  - **Exact vanilla lava / damage-floor compensation (`OV9_2 @ 0x021441FC` -> `0x02144C02`):** scales frame-based lava HP ticks (`-1.0` HP in FX32) by the exact same multiplier when moving with `B` held (standing still stays `1.0x`), matching vanilla total damage across lava to 1/4096 HP.
  - **Zero wall clipping:** enables the engine's built-in `0x2800` (2.5-unit) collision sub-stepper for the Player (`OV9_2 @ 0x02145E3C`).
  - **Cutscene/dialogue/menu safe:** strictly gated on active free-roam Field (`state == 0x00124F84`) with no active event/dialogue (`*(u32*)(*(u32*)0x02125220) & 1 == 0`). `B` slow-walk is disabled (`OV9_2 @ 0x02146640`) so the Run animation stays active, while `B` = Cancel works normally everywhere.

### 2. Quality-of-Life & Performance Improvements
- **Final Boss Teleport destination (`final_boss_teleport`, default `true`):**
  - Appends entry `#18` (**`The Lowest Floor`**) to `data/field/MA_telep.bin`, warping into the flat corridor facing directly toward the Final Boss door (`map#388` `w10d02a03`, `pos=(-503, 0, -2800)`, `angle=180`) right beside the final Energy Point.
  - Unlocks automatically upon reaching The Lowest Floor (`flag 1071`, already set on existing saves at the Final Boss) so you can teleport out to towns to re-equip and return straight to the boss without descending Emergency Stairs again.
- **Faster Energy Point extraction (`energy_extract_reduction_percent`, `0..90`, default `40`):**
  - Shortens all 592 `SYSCALL 0x19` wait timers inside all 50 Energy Point extraction handlers (across 30 field `.scripb` files) by the configured percentage (`40` = 40% shorter wait) without touching cutscenes, audio pitch, or recovery probabilities.
- **Cleaner minimap icons (`data/menu/cel/mark.NCGR`):**
  - **Eye of Truth enemy dot (`minimap_enemy_dot_radius`, `0.5..4.0` in `0.5` px steps, default `3`):** shrinks Cell 15 from vanilla 4 px radius (8 px diameter) to a centered 3 px radius (6 px diameter) orb.
  - **Energy Point icon (`minimap_energy_icon_size`, `7`, `9`, `11`, or `13` px, default `9`):** shrinks Cell 6 from vanilla `13×13` px to a symmetric `9×9` px icon (~31% smaller) at the exact vanilla `(7, 8)` center.
- **Configurable Field Enemy Draw Distance (`enemy_draw_distance_multiplier`, `1.0..8.0`, default `2.0`):**
  - Scales live enemy symbol spawn/cull distances at read time (`OV9_2 @ 0x021420FC, 0x02142606`, plus `-1` fallback thresholds at `0x02142670/80/90`) without mutating `SymbolInfo` in RAM. Defeated enemies (`state == 8`) keep exact vanilla respawn distance.
- **Ultra-fast loading, menus, and Field <-> Camp transitions (`fast_loading_60fps` & `fast_menus_and_fades`):**
  - Deterministic auto-60 FPS strictly during scene swaps and Field/Camp init/load/exit states, returning to 30 FPS the instant control begins.
  - 1-frame Field <-> Camp fades (`OV9_2 @ 0x0214C9B6, 0x02148E80` + `OV9_0 @ 0x0213F104, 0x02149504`), 4x faster sliding menu windows (`0x020A3B7C, 0x020A42B0`), and 4x faster screen/blend fades (`0x02042C48, 0x02042C9E, 0x02042E60`).
  - Raises async file-read budget from **10 KB/tick -> 640 KB/tick** (`ARM9 @ 0x0210AE38` + Title Screen dtors `OV9_4 @ 0x0214337C, 0x0214340C`), split-file chunk size from **5 KB/tick -> 320 KB/tick** (`ARM9 @ 0x02073C3C`), and removes blocking door-SFX warp stalls (`OV9_2 @ 0x0214C9F4, 0x0214CA02`).

### 3. Tutorial NPC Text Overflow Fixes
Fixes every text overflow, typo, and orphan page in the Tutorial / Explanation NPC (`tutorial_sub_help.bin`, `tutorial_sub_msg.bin`, `tutorial.mst`):
- Sub-menu titles (`w_07.NSCR`, 184 px box) fit cleanly at **<= 144 px** in `system.NFTR`.
- Bottom help-bar descriptions fit cleanly at **<= 209 px** (previously up to 342 px).
- All dialogue pages pixel-verified against `iwa_min.NFTR` at **<= 222 px** per line and **<= 2 lines per `\p` page** with zero 1–2 word orphan pages.
- See [docs/TUTORIAL_CHANGES.md](docs/TUTORIAL_CHANGES.md) for the full changelog.

### 4. Complete EN v2.12 Translation Bug-Fix Pass (62 NitroFS Files + ARM9 + OV9_1)
Fixes every confirmed bug uncovered by a full binary/NFTR/disassembly audit of EN v2.12:
- **Critical script & gameplay fixes:**
  - `data/script/symbol/jamp1.scripb`: restored 13-slot string table shifted up by 2 slots (previously broke `'in'`/`'out'` triggers and displayed wrong town warp destinations).
  - `data/script/field/2ta.scripb`: restored slots `[4..6]` shifted up by 1 (previously overwrote `../data/msg/MUESE2.mst`).
  - `data/msg/world_002.mst #45`: corrected wrong-Relic mistranslation (`"Flame Magi"` -> `"Ice Crystal"`, JP `氷のマギ`).
- **Untranslated live text, broken tags/escapes & hardcoded UI bugs:**
  - `ARM9 @ 0x02101C30`: translated missing Japanese Arena fight #2 dialogue.
  - `ARM9 @ 0x02116160`: translated UI fallback label (`非表示` -> `Hidden`).
  - `ARM9 @ 0x020B78A4, 0x020B78C6`: widened the in-battle Thread of Fate popup (`renkei6`) BG3 canvas from **40 px -> 48 px** so `Family`/`Friend`/`Strife`/`Loner Lv1–9` (41–44 px) display completely without clipping the level digit.
  - `OV9_1 @ 0x02174A0C`: removed stray double leading apostrophe (`"''%s' learned!"` -> `"'%s' learned!"`).
  - `data/script/field/2rp.scripb str#5`: translated `'５００ＭＰを手に入れた！'` -> `'500 MP obtained!'`.
  - `data/msg/MUESE1.mst #217 & #265`: fixed broken fullwidth `(主人公名）` name tag and `\So` escape.
  - `data/msg/camp_static_msg.msb #126` & `btl_static_msg.msb #112–116`: fixed spacing and shortened overflowing item-effect stat labels to fit cleanly inside the native 69 px stat box.
- **Dialogue box overflows & typos:** re-wrapped all overflowing `DMST` pages across 29 `.mst` files to **<= 232 px**, **<= 2 lines/page**, zero orphan pages; fixed 44+ verified typos/punctuation errors, unified Relic/item obtain popups, repaired Excel auto-date corruption in `w01t01a09.scripb`, and normalized `..` ellipses to `...`.

See [docs/TECHNICAL.md](docs/TECHNICAL.md) for full reverse-engineering notes, memory map, and assembly architecture.

---

## Requirements

- A legally obtained copy of **SaGa 2 - Legend of the Relics - Goddess of Destiny (Japan) [T-En by Crimson Nocturnal v2.12] [n].nds** (`GameID: CSGJ`, `ARM9 size: 0x1274CC`).
- **Option A (Quick Apply):** [xdelta3](https://github.com/jmacd/xdelta) or [Delta Patcher](https://github.com/marco-calautti/DeltaPatcher).
- **Option B (Build from Source):** Python **3.10+** (zero third-party runtime dependencies; optional `capstone` in [`requirements-dev.txt`](requirements-dev.txt) for Thumb disassembly output).

---

## Quick Start

### Option A — Apply the Pre-Built `.xdelta` Patch
Apply [`patches/SaGa2_EN_v2.12_to_TutorialFix_Battle2x.xdelta`](patches/SaGa2_EN_v2.12_to_TutorialFix_Battle2x.xdelta) to your **EN v2.12** ROM:

```bash
xdelta3 -d -s "SaGa2_EN_v2.12.nds" \
  "patches/SaGa2_EN_v2.12_to_TutorialFix_Battle2x.xdelta" \
  "SaGa2_EN_v2.12_Modded.nds"
```

### Option B — Build from Source (Configurable via `patch_config.json`)

Edit [`patch_config.json`](patch_config.json) to toggle or tune any option:

| Option | Default | Description |
| --- | :---: | --- |
| `tutorial_text_fix` | `true` | Tutorial NPC overflow, typo & orphan-page fixes |
| `translation_bug_fixes` | `true` | Full EN v2.12 script, binary, overflow, MSB, Fate popup & typo pass |
| `battle_r_60fps` | `true` | Hold `R` in Battle for native 60 FPS (2.0x speed) |
| `field_b_speed` | `true` | Hold `B` in Field for synced player + enemy speedup at 30 FPS (with exact vanilla lava compensation) |
| `field_b_speed_percent` | `60` | Hold-`B` speed boost percentage (`1..200`; `60` = `+60%` / `1.602x`, `100` = exact `2.0x`) |
| `fast_loading_60fps` | `true` | 640 KB/tick async loading, 320 KB/tick split files, door SE skip & auto-60 FPS transitions |
| `fast_menus_and_fades` | `true` | 4x faster screen/blend fades, 1-frame sliding windows & 1-frame Field <-> Camp fades |
| `enemy_draw_distance_multiplier` | `2.0` | Live enemy draw distance multiplier (`1.0..8.0`; `1.0` = vanilla/off; defeated respawn stays vanilla) |
| `minimap_enemy_dot_radius` | `3` | Eye of Truth minimap enemy dot radius in px (`0.5..4.0` in `0.5` steps; `4` = vanilla/off, `3` = 6 px diameter) |
| `minimap_energy_icon_size` | `9` | Minimap Energy Point icon size in px (`7`, `9`, `11`, or `13`; `13` = vanilla/off, `9` = `9×9` px, ~31% smaller) |
| `energy_extract_reduction_percent` | `40` | Reduction for Energy Point extraction wait timers (`0..90`; `0` = vanilla/off, `40` = 40% shorter wait) |
| `final_boss_teleport` | `true` | Adds `"The Lowest Floor"` (corridor facing the Final Boss door, `map#388`) to Teleport once reached (`flag 1071`) |

On Windows, run [`build.bat`](build.bat) (builds the ROM, emits `.xdelta`, and runs full verification):

```bat
build.bat
```

Or run the Python CLI directly on any OS:

```bash
python -m patcher.build "path/to/SaGa2_EN_v2.12.nds" -o "path/to/SaGa2_Modded.nds" --config patch_config.json
```

Optional CLI flags:
- `--config path/to/config.json` (`-c`) — use a custom JSON config file (also forwarded by `build.bat`).
- `-o output.nds` — override output ROM path.
- `--xdelta patches/out.xdelta` / `--no-xdelta` — emit or skip an `xdelta3` patch (requires `xdelta3` on `PATH`).
- `--disasm` — print Capstone Thumb disassembly of the assembled ITCM payload.

### Verify a Patched ROM
```bash
python scripts/verify_rom.py "path/to/SaGa2_EN_v2.12.nds" "path/to/SaGa2_Modded.nds" --config patch_config.json
```

---

## Hardware & Emulator Notes

- **Nintendo DSi / DSi XL / 3DS (TWiLight Menu++ / `nds-bootstrap`) — Full Playthrough Verified:**
  - Recommended per-game settings (press `Y` on the ROM):
    - **ARM9 CPU Speed:** `133 MHz (TWL)`
    - **VRAM Mode:** `DS mode`
    - **Card Read DMA:** `On` (or `Default`)
    - **Async Card Read:** `Off` *(important: `Async Card Read` can cause freezes when closing the camp menu / switching overlays in SaGa 2).*
  - Because the game is VBlank-synced, 1x gameplay and audio stay completely normal while `133 MHz` gives ample CPU headroom for locked 60 FPS (2x) battle speed even during heavy 3D spell effects.
- **Original Nintendo DS / DS Lite (Flashcard — Wood R4 / YSMenu):**
  - Fully compatible with original 4 MB Main RAM and ARM946E-S ITCM/cache rules (0 bytes extra Main RAM).
- **Emulators (melonDS, DeSmuME, etc.):**
  - Works out of the box. Existing EN v2.12 `.sav` files are **100% compatible** (simply rename your `.sav` to match the patched ROM filename).

---

## Repository Layout

```text
.
├── patcher/
│   ├── __init__.py
│   ├── config.py             # JSON config schema & validation (patch_config.json)
│   ├── nitrofs.py            # NDS CRC16, NitroFS FNT/FAT, NFTR metrics, DNGC/DMST/DCPB/MSB codecs
│   ├── tutorial_fix.py       # Tutorial NPC text fixes, typo cleanup, and pixel-exact re-wrapping
│   ├── translation_fixes.py  # Full EN v2.12 script, binary, overflow, MSB, Fate popup & typo fixes
│   ├── battle_2x_asm.py      # Zero-dependency Thumb-1 assembler & ITCM 60 FPS / QoL payload
│   ├── minimap_fix.py        # Configurable minimap enemy dot radius & Energy Point icon size (mark.NCGR)
│   ├── energy_fix.py         # Configurable Energy Point extraction wait-time reduction (30 .scripb files)
│   ├── teleport_fix.py       # Optional Final Boss ("The Lowest Floor") Teleport destination (MA_telep.bin)
│   └── build.py              # CLI entry point to build patched ROMs and optional xdelta3 patches
├── patches/
│   └── SaGa2_EN_v2.12_to_TutorialFix_Battle2x.xdelta
├── scripts/
│   └── verify_rom.py         # Independent ROM header, autoload, hook, sprite, script, text & xdelta3 verifier
├── docs/
│   ├── TECHNICAL.md          # Reverse-engineering & ASM/binary architecture documentation
│   └── TUTORIAL_CHANGES.md   # Tutorial NPC overflow analysis and text change log
├── patch_config.json         # User-editable feature toggles & default ROM paths
├── build.bat                 # One-click Windows build + verify script
├── requirements-dev.txt      # Optional Capstone disassembler for --disasm
├── .gitattributes            # Cross-platform line endings & binary .xdelta rules
├── .gitignore
├── LICENSE                   # MIT License
└── README.md
```

---

## Legal & Credits

- This repository contains **no copyrighted game assets or ROM files** — only original patcher source code, documentation, and a binary delta patch.
- Built on top of the **Crimson Nocturnal English Translation v2.12** for *SaGa 2: Hihou Densetsu — Goddess of Destiny* (Square Enix / Racjin).
- Released under the [MIT License](LICENSE).
