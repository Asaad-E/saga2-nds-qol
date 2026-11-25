# SaGa 2: Legend of the Relics — Goddess of Destiny (NDS) — Tutorial Text Fix & Hold-R Battle 2x Speed

A quality-of-life ROM patch and reproducible Python builder for the **Crimson Nocturnal English Translation v2.12** of *SaGa 2: Hihou Densetsu — Goddess of Destiny* (`CSGJ`, Nintendo DS).

## Features

### 1. Tutorial / Explanation NPC Text Overflow Fixes
Fixes all text overflow issues in the Tutorial / Explanation NPC across every menu, help bar, and dialogue page:
- **Sub-menu titles (`w_07.NSCR`, 184 px box):** shortened overly long titles (e.g., *"Learn about weapon proficiency degrees"*) to **<= 144 px** in `system.NFTR` (`hSpace = 1`) so they fit cleanly even with the unread prefix.
- **Bottom help-bar descriptions (`tutorial_sub_help.bin`):** shortened overly long descriptions (previously up to 342 px) to **<= 209 px** matching the native `"Explanation of ..."` phrasing.
- **Dialogue pages (`tutorial_sub_msg.bin`):** fixed missing `\n` line breaks (previously up to 440 px), typos (`"Be caseful"`, `"transormation"`, `"varities"`, etc.), and re-wrapped every page pixel-by-pixel against the game's actual `iwa_min.NFTR` glyph width tables to **<= 220 px** per line (native Japanese max: 232 px) and **<= 2 lines per `\p` page**.
- Mirrors all changes into `data/msg/tutorial.mst`.

See [docs/TUTORIAL_CHANGES.md](docs/TUTORIAL_CHANGES.md) for the complete breakdown.

### 2. Native 60 FPS Battle 2x Speed (Hold `R`, Zero Glitches, 1x Music)
SaGa 2 natively runs at **30 FPS** (`vblanks_per_frame = 2` in `ARM9 @ 0x02000CFC`), while the engine itself is already 100% 60 FPS-safe (vanilla credits & title dynamically call `Clock_SetVBlanksPerFrame(1)`). This mod installs a single 4-byte `BL` hook on `Clock_StepFrame` (`ARM9 @ 0x02000D3A`) running in zero-wait-state ITCM (`0x01FFDE00`, 0 bytes BSS):
- **Hold `R` during battle** (`scene_id == 3`) to step the frame clock by **1 VBlank instead of 2** — unlocking **exact 2.0x speed at butter-smooth native 60 FPS**.
- **Release `R`** to return instantaneously to **30 FPS (1x speed)**.
- **Zero visual bugs & zero model flicker** — every frame executes its complete VBlank-synced 2D/3D/OAM/DMA/SwapBuffers pipeline cleanly (no headless ticks, no GX opcode filtering, no mid-scanout resets).
- **Keeps all animations intact** — completely separate from the game's built-in `B`-button animation cut/skip.
- **1x BGM & accurate play-time clock** — ARM7 drives BGM/SFX tempo independently on hardware timers, and `play_time_ticks` steps by `+1` at 60 Hz (`60 ticks/sec` real-time).
- **Safety guards** — automatically disabled during Wireless/Multiplayer and when holding the soft-reset combo (`L + R + START + SELECT`).

### 3. Faster Menus, Fades & Loading Screens
Eliminates every major artificial bottleneck when opening/closing menus, entering/exiting houses, and switching scenes:
- **Auto-60 FPS Loading Transitions (`0x01FFDE00`):** automatically runs the engine at **60 FPS (2x)** during scene transitions (`active_scene == NULL`), active async file streaming (`g_async_active_count != 0`), and full-black/full-white loading screens (when both screens are solid black `0x8010` or white `0x4010`), cutting every multi-state scene/menu/map init in half.
- **Removed 10 KB/tick async file-read throttle (`ARM9 @ 0x0210AE38` + `OV9_4 @ 0x0214337C, 0x0214340C`):** raised the `CMemoryFile` / `CNarcFile` async read budget from **`10 KB/tick`** to **`640 KB/tick`**, AND patched both Title Screen (`OV9_4`) destructors that otherwise overwrote `0x0210AE38` right back to `10 KB/tick` as soon as you loaded your save.
- **Removed 5 KB/tick split-file throttle (`ARM9 @ 0x02073C3C`):** raised `CSplitMemoryFile` chunk size from **`5 KB/tick`** (`5 << 10`) to **`320 KB/tick`** (`5 << 16`, 64x faster).
- **Removed house/map door SFX blocking stall (`OV9_2 @ 0x0214C9F4, 0x0214CA02`):** stops Field warps from idling on a black screen waiting for door/stairs sound effects to finish before starting to load the destination map (ARM7 finishes playing the SFX cleanly while the new map loads).
- **Sliding menu windows (4x faster):** reduces default open/close slide duration from **4 frames -> 1 frame** in both base sliding window classes (`0x020A3B7C` & `0x020A42B0`).
- **Screen & blend fades (4x faster):** speeds up `Fade::Start` (`0x02042C48`), `Fade::StartIfDifferent` (`0x02042C9E`), and `BlendFade::Start` (`0x02042E60`) while preserving smooth interpolation.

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

### Option B — Build from Source (Zero Dependencies)
```bash
python -m patcher.build "SaGa2_EN_v2.12.nds" -o "SaGa2_EN_v2.12_TutorialFix_Battle2x.nds"
```

Optional flags:
- `--xdelta patches/out.xdelta` — also emit an `xdelta3` patch (requires `xdelta3` on `PATH`).
- `--disasm` — print Capstone Thumb disassembly of the assembled ITCM payload (requires `pip install -r requirements-dev.txt`).

### Verify a Patched ROM
```bash
python scripts/verify_rom.py \
  "SaGa2_EN_v2.12.nds" \
  "SaGa2_EN_v2.12_TutorialFix_Battle2x.nds" \
  --xdelta "patches/SaGa2_EN_v2.12_to_TutorialFix_Battle2x.xdelta"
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
│   ├── nitrofs.py          # NDS CRC16, NitroFS FNT/FAT, NFTR font metrics, DNGC & DMST codecs
│   ├── tutorial_fix.py     # Tutorial NPC text fixes, typo cleanup, and pixel-exact re-wrapping
│   ├── battle_2x_asm.py    # Zero-dependency Thumb-1 assembler & ITCM Battle 2x payload
│   └── build.py            # CLI entry point to build patched ROMs and optional xdelta3 patches
├── patches/
│   └── SaGa2_EN_v2.12_to_TutorialFix_Battle2x.xdelta
├── scripts/
│   └── verify_rom.py       # Independent ROM header, autoload, hook, text & xdelta3 verifier
├── docs/
│   ├── TECHNICAL.md        # Reverse-engineering & ASM architecture documentation
│   └── TUTORIAL_CHANGES.md # Tutorial NPC overflow analysis and text change log
├── requirements-dev.txt
├── LICENSE
└── README.md
```

---

## Legal & Credits

- This repository contains **no copyrighted game assets or ROM files** — only original patcher source code, documentation, and a small binary delta patch.
- Built on top of the **Crimson Nocturnal English Translation v2.12** for *SaGa 2: Hihou Densetsu — Goddess of Destiny* (Square Enix / Racjin).
- Released under the [MIT License](LICENSE).
