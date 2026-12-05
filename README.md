# SaGa 2: Goddess of Destiny (NDS) — QoL, Speedup & Translation Fix Mod

A quality-of-life, speedup, and bug-fix mod for the **Crimson Nocturnal English Translation (v2.12)** of *SaGa 2: Legend of the Relics — Goddess of Destiny* on Nintendo DS.

**Played and tested from start to finish on a real modded Nintendo DSi XL** (`TWiLight Menu++` / `nds-bootstrap`) with zero crashes, freezes, or save issues. Your existing EN v2.12 save files are **100% compatible**.

---

## What This Mod Does

Everything is designed to make the game feel faster, smoother, and cleaner **without breaking game balance**:

### Speed & Smoothness
- **Hold `R` in Battle for 2x Speed (60 FPS):** Battles run twice as fast while holding `R`. Music stays at normal speed, the play-time clock stays accurate, and it automatically turns off during multiplayer or soft-reset (`L+R+START+SELECT`).
- **Hold `B` to Move Faster (+60% by default):** Hold `B` while exploring towns, fields, and dungeons to move faster.
  - **Fair enemy dodging:** Field enemies speed up by the exact same amount while you hold `B`, so you don't get an unfair dodging advantage.
  - **Fair lava floors:** Damage floors scale to match your speed, so crossing lava deals the exact same total damage as vanilla.
  - **Safe everywhere:** Automatically pauses during cutscenes, dialogue, and menus (`B` still works as Cancel normally).
- **Much Faster Menus, Fades & Loading:** Opening/closing the camp menu, entering doors, sliding menu windows, and loading maps are all dramatically faster.

### Quality of Life
- **Final Boss Teleport:** Once you reach the bottom of the final dungeon (*The Lowest Floor*), it is automatically added to your **Teleport** menu — letting you warp out to towns to change gear or restock, and warp straight back outside the final boss door without descending the whole dungeon again. *(Works on existing saves that have already reached the bottom!)*
- **40% Faster Energy Points:** Shortens the long waiting animation when extracting energy from Energy Points (without changing recovery chances or audio).
- **2x Enemy Draw Distance:** See roaming enemies from twice as far away in fields and dungeons, while keeping defeated enemy respawn rules 100% vanilla.
- **Cleaner Minimap Icons:** Slightly smaller red enemy dots (Eye of Truth) and green Energy Point icons so crowded dungeon corridors are much easier to read.

### EN v2.12 Translation & UI Fixes
- **Tutorial NPC Overhaul:** Fixes every cut-off menu title, overflowing help bar, typo, and awkwardly broken dialogue page in the Tutorial NPC.
- **Script & Translation Bug Fixes:** Fixes shifted/broken event scripts (such as garbled warp prompts), leftover untranslated Japanese lines, wrong Relic names (e.g., *"Flame Magi"* → *"Ice Crystal"*), broken player-name tags, and 44+ typos.
- **No More Cut-Off Text:** Re-wraps overflowing dialogue boxes across the game and widens clipped in-battle *Thread of Fate* popups and item-effect labels so everything fits cleanly inside its window.

---

## How to Install (Easy Way)

You will need your own copy of the already-translated English v2.12 ROM:
> `SaGa 2 - Legend of the Relics - Goddess of Destiny (Japan) [T-En by Crimson Nocturnal v2.12] [n].nds`

1. Download the pre-built patch file:
   [`patches/SaGa2_EN_v2.12_to_TutorialFix_Battle2x.xdelta`](patches/SaGa2_EN_v2.12_to_TutorialFix_Battle2x.xdelta)
2. Open [Delta Patcher](https://github.com/marco-calautti/DeltaPatcher) (Windows/macOS/Linux GUI):
   - **Original file:** select your EN v2.12 `.nds` ROM.
   - **XDelta patch:** select `SaGa2_EN_v2.12_to_TutorialFix_Battle2x.xdelta`.
   - Click **Apply patch**.
3. Copy the patched `.nds` file to your DSi/3DS SD card, flashcard, or emulator.
   - **Already mid-playthrough?** Just rename your existing `.sav` file to match the new `.nds` filename — it will load seamlessly.

*(Prefer the command line? Run `xdelta3 -d -s "SaGa2_EN_v2.12.nds" "patches/SaGa2_EN_v2.12_to_TutorialFix_Battle2x.xdelta" "SaGa2_Modded.nds"`.)*

---

## Recommended Hardware & Emulator Settings

### Nintendo DSi / DSi XL / 3DS (`TWiLight Menu++` / `nds-bootstrap`)
Press **`Y`** on the ROM in TWiLight Menu++ and set:
- **ARM9 CPU Speed:** `133 MHz (TWL)` *(gives plenty of headroom for locked 60 FPS battles; normal 1x gameplay and audio are unaffected)*
- **VRAM Mode:** `DS mode`
- **Card Read DMA:** `On` *(or Default)*
- **Async Card Read:** **`Off`** *(important — turning this On can cause freezes when closing the camp menu in SaGa 2)*

### DS / DS Lite (Flashcards) & Emulators (melonDS, DeSmuME)
- Works out of the box on original 4 MB DS hardware and all major emulators with no special settings required.

---

## Want to Customize Features? (Build from Source)

Don't want a specific tweak, or want to change the walking speed, draw distance, or icon sizes? Every feature can be turned on/off or tuned in [`patch_config.json`](patch_config.json) — **no extra Python libraries required** (just Python 3.10+).

| Option | Default | What It Controls |
| --- | :---: | --- |
| `battle_r_60fps` | `true` | Hold `R` in battle for 2x speed (60 FPS) |
| `field_b_speed` | `true` | Hold `B` in fields/dungeons to move faster (synced with enemies & lava) |
| `field_b_speed_percent` | `60` | Walking speed boost while holding `B` (`1`–`200`; `60` = +60%, `100` = 2x) |
| `fast_loading_60fps` | `true` | Faster map loading and screen transitions |
| `fast_menus_and_fades` | `true` | Faster menu slides and screen fades |
| `enemy_draw_distance_multiplier` | `2.0` | How far away roaming enemies appear (`1.0` = vanilla, up to `8.0`) |
| `minimap_enemy_dot_radius` | `3` | Minimap enemy dot radius in pixels (`0.5`–`4.0`; `4` = vanilla) |
| `minimap_energy_icon_size` | `9` | Minimap Energy Point icon size (`7`, `9`, `11`, or `13`; `13` = vanilla) |
| `energy_extract_reduction_percent` | `40` | How much faster Energy Points extract (`0`–`90`%; `0` = vanilla) |
| `final_boss_teleport` | `true` | Adds *The Lowest Floor* (outside the final boss) to the Teleport list |
| `tutorial_text_fix` | `true` | Fixes Tutorial NPC text overflows and typos |
| `translation_bug_fixes` | `true` | Fixes broken scripts, untranslated lines, overflows, and typos in EN v2.12 |

### Building Your Custom ROM
1. Edit [`patch_config.json`](patch_config.json) to your liking.
2. **Windows:** double-click or run [`build.bat`](build.bat) (builds the ROM and automatically verifies it).
3. **macOS / Linux / CLI:**
   ```bash
   python -m patcher.build "path/to/SaGa2_EN_v2.12.nds" -o "path/to/SaGa2_Custom.nds" --config patch_config.json
   ```

---

## Technical Documentation

Curious about the ARM9/OV9 Thumb assembly hooks, ITCM autoload injection, binary formats, or the complete list of text fixes?
- [Technical Architecture & Reverse-Engineering Notes](docs/TECHNICAL.md)
- [Tutorial NPC Text Changelog](docs/TUTORIAL_CHANGES.md)

---

## Legal & Credits

- This repository contains **no copyrighted game files or ROMs** — only original patcher code, documentation, and a binary delta patch.
- Built for the **Crimson Nocturnal English Translation v2.12** of *SaGa 2: Hihou Densetsu — Goddess of Destiny* (Square Enix / Racjin).
- Released under the [MIT License](LICENSE).
