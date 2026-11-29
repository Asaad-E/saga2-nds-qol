# Technical Documentation

This document details the reverse-engineering findings, binary layout, and ARM9 Thumb-1 assembly architecture for the **SaGa 2 (NDS, EN v2.12)** Tutorial Fix & Hold-R Battle 2x Speed mod.

---

## 1. Target ROM Layout (Crimson Nocturnal EN v2.12)

| Field | Value | Notes |
| --- | --- | --- |
| Game Code | `CSGJ` | *SaGa 2: Hihou Densetsu — Goddess of Destiny* |
| ARM9 ROM Offset | `0x00004000` | Uncompressed (`compressed_static_end = 0`) |
| ARM9 Load Address | `0x02000000` | Standard NDS Main RAM base |
| ARM9 Original Size | `0x001274CC` | Followed immediately by 24-byte nitrocode footer (`2106c0de...`) |
| ARM7 ROM Offset | `0x0012B600` | `0x134` bytes of headroom after original ARM9 end (`0x12B4CC`) |
| OV9 Table | `0xA0` bytes | 5 uncompressed overlays all loaded at `0x0213C9C0` |
| Static BSS | `0x021216A0..0x0213C9C0` | Zeroed by `_start` after autoloader completes |

### Overlay Map (`OV9`)
- `OV9_0`: Camp / Menu (`scene_id = 7`)
- `OV9_1`: **Battle** (`scene_id = 3`)
- `OV9_2`: Field / Tutorial (`scene_id = 2`)
- `OV9_3`: Debug (`scene_id = 10`)
- `OV9_4`: Title / Character Creation

---

## 2. ARM9 Expansion & ITCM Autoload Injection

To avoid modifying `ARM7`, `FNT`, `ICON`, or any of the 6,167 untouched NitroFS files, the builder uses NitroSDK's built-in autoloader (`_start @ 0x02000800`, autoload loop at `0x02000a1c..0x02000aac`):

1. **Relocate `OV9` table (`0xA0` bytes)** to the end of the ROM on a 512-byte boundary and update header offset `0x50` (skipped automatically when `patch_config.json` disables all ITCM features).
2. **Grow `ARM9` in-place by `0x114` bytes** (`0x1274CC -> 0x1275E0`):
   - Replace the original 2-entry autoload table at `0x1274B4..0x1274CC` with:
     - `0x1274B4..0x1275BC`: **264-byte (`0x108`) ITCM payload** (Entry 2 source image).
     - `0x1275BC..0x1275E0`: **3-entry autoload table** (36 bytes).
   - Update `moduleParams` at `0x02000B9C`:
     - `autoload_list_start = 0x021275BC`
     - `autoload_list_end   = 0x021275E0`
   - Preserve the exact 24-byte nitrocode footer immediately after `ARM9` (`0x12B5E0..0x12B5F8`, leaving an 8-byte clean gap before `ARM7 @ 0x12B600`).
3. **Update NDS Header:**
   - `arm9_size` (`0x2C`), `ov9_offset` (`0x50`), `used_rom_size` (`0x80`), and `HeaderCRC16` (`0x15E`).
   - `SecureCRC` (`0x6C`) is left untouched (already non-encrypted in EN v2.12).

### NitroSDK Autoload Table After Patching

| Entry | Destination | Code Size | BSS Size | Source Offset in ARM9 | Notes |
| --- | --- | --- | --- | --- | --- |
| 0 | `0x01FF8000` | `0x5DBC` | `0x44` | `0x1216A0` | Original ITCM (`0x01FF8000..0x01FFDE00`) |
| 1 | `0x027E0000` | `0x58` | `0x4A8` | `0x12745C` | Original DTCM |
| **2** | **`0x01FFDE00`** | **`0x108`** | **`0x0`** | **`0x1274B4`** | **Mod ITCM payload (`fast_60fps_hook` + `sym_dist_cull` + `sym_dist_spawn` + `scale_field_speed`, 0 bytes BSS)** |

### Hardware Cache & Stack Safety
- On ARM946E-S, ITCM is 32 KB (`0x01FF8000..0x02000000`). Entry 2 ends at `0x01FFDF08`, leaving `0x20F8` (8,440 bytes) unused.
- `_start` places all CPU stacks (SVC, IRQ, SYS) in **DTCM** (`0x027E3FC0`), never ITCM.
- `_start` executes the autoloader (`0x02000a1c`) — including I-Cache invalidation (`mcr p15, 0, r4, c7, c5, 1`), D-Cache clean+invalidate (`c7, c14, 1`), and write-buffer drain (`c7, c10, 4`) — **before** zeroing Main RAM BSS (`0x021216A0..0x0213C9C0`). Thus the mod consumes **0 bytes of additional Main RAM**.

---

## 3. Native 60 FPS Fast-Forward Architecture

### Why `R` (Battle) and `B` (Field) Were Chosen
Reverse-engineering the virtual button mapper (`ARM9 @ 0x0206AF9C`, `CInputDevice::Init @ 0x0206B1B8`) and handlers in `OV9_1` / `OV9_2` confirmed:
- **Battle (`OV9_1`, `scene_id = 3`):** `A` = Confirm, `B` = Cancel / native animation cut (`cut.NCGR`, message `0x2DC860`), `X` = Link/Change, `Y` / `SELECT` = View toggle, `START` = Soft-reset combo only. **`L` and `R` are completely unused in battle.**
- **Field (`OV9_2`, `scene_id = 2`):** Holding `B` (HW bit 1 = `0x0002` -> virtual bit 3 = `0x0008`) in `CFieldPlayer` (`OV9_2 @ 0x0214663C..0x0214664E`) only sets bit 1 (`0x02`) of `[player + 0x454]` (slow walk), while `just_pressed B` (`0x02146C08`) handles Cancel in dialogues/menus. Patching `OV9_2 @ 0x02146640` (`beq #0x2146650` -> `b #0x2146650`) cleanly removes slow-walk so holding `B` runs at full speed in native 60 FPS (2x).

### Outer Frame Pacer (`ARM9 @ 0x02000CFC..0x02000D3E`)
*SaGa 2* is natively a **30 FPS** game (`vblanks_per_frame = 2`, set at `0x02000CFE` via `Clock_SetVBlanksPerFrame(2)`):
- VBlank ISR (`0x0206DF64`) increments `g_clock.vblank_count` (`[0x0212F84C + 0x10]`) at 60 Hz.
- The outer loop (`0x02000D14..0x02000D3E`) calls `OS_WaitVBlankIntr(1, 1)` (`0x020C90A0`) until `vblank_count >= next_update_vblank`, runs `App::MainLoopStep` (`0x02014554`), and calls `Clock_StepFrame()` (`0x0207C0AC`, called **only** at `0x02000D3A`), which adds `vblanks_per_frame` (`2`) to `next_update_vblank` (`+0x00`), `total_vblanks` (`+0x04`), and clamped `play_time_ticks` (`+0x08`, 60 ticks = 1 real second).
- Vanilla code itself switches to 60 FPS (`Clock_SetVBlanksPerFrame(1)`) during `OV9_2` Credits (`0x0214D864`) and `OV9_4` (`0x021501A6`), confirming the entire engine (3D GX, OAM, BG, VRAM DMA, `NNS_SndMain`) is natively 60 FPS-safe.

### ARM9 & OV9 Thumb Hooks

| Hook | Address | Original Bytes | Target in ITCM | Purpose |
| --- | --- | --- | --- | --- |
| 1 | `ARM9:0x02000D3A` | `7bf0 b7f9` (`bl #0x0207c0ac`) | `fast_60fps_hook` | Steps Frame Clock by +1 VBlank (60 FPS = 2.0x) in Battle (`R`) and loading/transitions while keeping active Field at rock-solid 30 FPS |
| 2 | `OV9_2:0x021420FC` | `3021 525e` (`movs r1,#0x30; ldrsh r2,[r2,r1]`) | `sym_dist_spawn` | Scales positive symbol spawn draw distance at read time by `enemy_draw_distance_multiplier` (clamped to `0x7FFF`; `-1` preserved) without mutating `SymbolInfo` |
| 3 | `OV9_2:0x02142606` | `3020 295e` (`movs r0,#0x30; ldrsh r1,[r5,r0]`) | `sym_dist_cull` | Scales live enemy (`state != 8`) draw distance at read time; defeated enemies (`state == 8`) keep exact unmodified vanilla distance so respawn remains 100% vanilla |
| 4 | `OV9_2:0x02144BFA` | `2858 8007` | `scale_field_speed` | Scales Player & Vehicle Field speed by `field_b_speed_percent` (`1..200%`, default `+60%`) via Q7/Q6 fixed-point (`lsls #1` for `100%`) while holding `B` in active free-roam (`state == 0x00124F84`, no event/dialogue) at 30 FPS |
| 5 | `OV9_2:0x02144E26` | `0a98 8002` | `field_sym_spd_a` | Syncs Enemy Symbol movement helper (`0x02144D90`, 5 states) to the exact same Hold-`B` multiplier |
| 6 | `OV9_2:0x021455F4` | `131c 8002` | `field_sym_spd_b` | Syncs Enemy Symbol charge/special (`0x6B`) movement (`0x0214555C`) to the exact same Hold-`B` multiplier |
| 7 | `OV9_2:0x02145D7C` | `1201 0002` | `field_sym_spd_c` | Syncs Enemy Symbol chase (State 5) & patrol (State 4) commit (`0x02145CC0`) to the exact same Hold-`B` multiplier |
| 8 | `OV9_2:0x02144C12` | `0e90 02e0` | `scale_field_speed` | Scales lava/damage-floor per-tick FX32 HP delta (`-0x1000`, hooked from `0x021441FC` -> `0x02144C02`) when moving (`[player + 0x454] & 1`) while holding `B`, matching vanilla total damage across lava to 1/4096 HP |

### Execution Flow of `fast_60fps_hook` (`0x01FFDE00`)
1. Load `r4 = *(0x02121C8C)` (`app*`); fall back to vanilla `Clock_StepFrame()` if `NULL`.
2. Read hardware `REG_KEYINPUT (0x04000130)` (active low).
3. If `app->active_scene ([r4 + 0x68]) == NULL` (scene-swap frames): jump straight to safety guards -> 60 FPS (when `fast_loading_60fps` is enabled).
4. Dispatch on `app->scene_id ([r4 + 0x6C])`:
   - `scene_id == 2` (Field, `OV9_2`): auto-60 FPS in init/load/exit states (`0x00124F80..0x00124F83` or `0x00124FE4..0x00124FE7`); active Field stays at rock-solid 30 FPS (Hold `B` uses synced speed scaling via `scale_field_speed`).
   - `scene_id == 3` (Battle, `OV9_1`): require bit 8 == 0 (`R` held).
   - `scene_id == 7` or `14` (Camp, `OV9_0`): auto-60 FPS strictly in init/load/exit states (`0x00155CC0..0x00155CC4` or `0x00155DEF..0x00155DF1`); normal 30 FPS in active Camp menus (`>= 0x00155CC5`).
   - All other scenes: fall back to vanilla 30 FPS.
5. Require `(keys & 0x030C) != 0` (not soft-resetting with `L+R+START+SELECT`).
6. Call `0x020A3A80` (`IsWirelessActive`, which directly queries the initialized singleton at `0x020675D0`) and fall back to 30 FPS if non-zero.
7. **60 FPS step:** Reads current `[g_clock + 0x14]`; if already `<= 1` (vanilla 60 FPS mode), invokes `Clock_StepFrame()` untouched. Otherwise temporarily sets `1`, invokes `Clock_StepFrame()`, and restores the exact original value.

---

## 4. Faster Menus, Fades, Loading Screens, Field B-Button & Configurable Enemy Draw Distance (`ARM9` + `OV9_0` + `OV9_2` + `OV9_4`)

Eight surgical patches in `ARM9` (plus the 4 text/UI fixes) and fifteen in-place patches in uncompressed overlays (`OV9_0`, `OV9_2`, `OV9_4`, plus the 1 `OV9_1` text fix) are individually toggled from `patch_config.json`:

| Patch | Location | Original | Patched | Effect |
| --- | --- | --- | --- | --- |
| `Fade::Start` | `ARM9:0x02042C48` | `10 03` (`lsls r0, r2, #0xc`) | `90 02` (`lsls r0, r2, #0xa`) | 4x faster smooth fx32 screen fades |
| `Fade::StartIfDifferent` | `ARM9:0x02042C9E` | `10 03` (`lsls r0, r2, #0xc`) | `90 02` (`lsls r0, r2, #0xa`) | 4x faster conditional screen fades |
| `BlendFade::Start` | `ARM9:0x02042E60` | `18 03` (`lsls r0, r3, #0xc`) | `98 02` (`lsls r0, r3, #0xa`) | 4x faster Field/UI blend fades |
| Sliding Window Class #1 ctor | `ARM9:0x020A3B7C` | `04 20` (`movs r0, #4`) | `01 20` (`movs r0, #1`) | 4x faster menu panel open/close slide (`[r4 + 0x74]`) |
| Sliding Window Class #2 ctor | `ARM9:0x020A42B0` | `04 20` (`movs r0, #4`) | `01 20` (`movs r0, #1`) | 4x faster secondary menu panel slide (`[r4 + 0x78]`) |
| Async File Read Budget | `ARM9:0x0210AE38` | `00 28 00 00` (`10 KB/tick`) | `00 00 0A 00` (`640 KB/tick`) | Removes 10 KB/tick throttle in `CMemoryFile` & `CNarcFile` |
| `CSplitMemoryFile::ctor` | `ARM9:0x02073C3C` | `89 02` (`lsls r1, r1, #0xa` = 5 KB) | `09 04` (`lsls r1, r1, #0x10` = 320 KB) | Removes 5 KB/tick split-file throttle (26 asset-loader sites) |
| `OS_GetInitArenaLo(ITCM)` | `ARM9:0x020CA358` | `00 de ff 01` (`0x01FFDE00`) | `08 df ff 01` (`0x01FFDF08`) | Keeps NitroSDK ITCM arena low-bound consistent with Autoload Entry 2 |
| Battle Fate popup width (`renkei6`) | `ARM9:0x020B78A4, 0x020B78C6` | `28 20` / `f4 35` (`W=40 px`, `+0xF4=0x11C`) | `30 20` / `ec 35` (`W=48 px`, `+0xEC=0x11C`) | Widens BG3 Thread of Fate text canvas from 5 -> 6 tiles (`X=32..79`, before count widget at `X=80`) so `Family`/`Friend`/`Strife`/`Loner Lv1–9` (41–44 px) never clip |
| Title Screen dtors (×2) | `OV9_4:0x0214337C, 0x0214340C` | `89 02` (`0x0A << 10` = 10 KB) | `09 04` (`0x0A << 16` = 640 KB) | Prevents Title Screen exit from resetting `0x0210AE38` back to 10 KB/tick |
| Field Warp SE waits (×2) | `OV9_2:0x0214C9F4, 0x0214CA02` | `3b d0` / `34 d0` (`beq #0x214ca6e`) | `c0 46` (`nop`) | Starts map load immediately; Field dtor (`0x02043FC4`) cleanly stops SE channels 3–11 before bank unload (cuts door SE short safely) |
| Field Player `B` slow-walk | `OV9_2:0x02146640` | `06 d0` (`beq #0x2146650`) | `06 e0` (`b #0x2146650`) | Disables held-`B` slow walk (`[player + 0x454] |= 2`) so Run animation stays active |
| Field Player speed wrapper | `OV9_2:0x02144BF8, 0x02144BFE` | `5f 48` / `c0 0f 01 d1` | `20 1c` / `0e 90 0c e0` | Routes Player/Vehicle speed `r4` through `scale_field_speed` at `0x02144BFA` |
| Field Lava damage scaling | `OV9_2:0x021441FC` & `0x02144C02..0x02144C19` | `ac49 0691` / dead slow-walk bytes | `bl 0x02144C02` + inline moving check -> `bl scale_field_speed` | Compensates frame-based lava damage (`-0x1000` FX32 HP/loop) when moving with `B` held (standing still stays `1.0x`) |
| Field Player sub-step col | `OV9_2:0x02145E3C` | `08 d0` (`beq #0x2145e50`) | `c0 46` (`nop`) | Enables built-in `0x2800` (2.5-unit) collision sub-stepper for Player too (zero wall clipping at boosted speeds) |
| Field Symbol fallback dist (×3) | `OV9_2:0x02142670, 80, 90` | `19 20 00 01` (`0x19 << 4` = 400) | dynamic `movs r0, #imm8; lsls r0, #sh` | Scales X/Y/Z `-1` fallback distance threshold to `round(400 * mult)` (default `800` = `0xC8 << 2`) |
| Field <-> Camp fades (×4) | `OV9_2:0x0214C9B6, 0x02148E80` & `OV9_0:0x0213F104, 0x02149504` | `08 22` / `0f 22` (`8` / `15` frames) | `01 22` (`1` frame) | Instant 1-frame fade (16.7 ms at 60 FPS) when opening/closing Camp |

---

## 5. Tutorial Text Binary Formats

Loaded by `ARM9 @ 0x0204C920`:
- `data/event/tutorial_main_help.bin` (`DNGC`, 12 entries)
- `data/event/tutorial_sub_help.bin` (`DNGC`, 36 entries)
- `data/event/tutorial_sub_msg.bin` (`DNGC`, 36 entries)
- `data/msg/tutorial.mst` (`DMST`, 132 entries = 12 + 12 + 36 + 36 + 36 mirror)

### Fonts & Text Rendering (`data/font/font.ftbl`)
- Font 0: `data/font/system.NFTR` (9 px tall) — menu titles (`S1`) and help-bar text (`S2` of `*_help.bin`).
- Font 1: `data/font/iwa_min.NFTR` (14 px tall) — dialogue pages (`S2` of `tutorial_sub_msg.bin`).
- Text engine (`ARM9 @ 0x020630E4` / `0x0208F8BC`) advances the pen by `CWDH[glyph].char_width + hSpace` (`hSpace = 1 px`), with **no automatic word-wrapping**; line breaks (`\n`) and page breaks (`\p`) must be explicit.

### `DNGC` Container Layout
```text
[0x00] char[4]   magic = "DNGC"
[0x04] u32       entry_count
[0x08] u32[N]    byte offsets to each entry from file start
Entry @ offset:
  u16 len1, char[len1] s1 (Shift-JIS, NUL-terminated), pad to 2-byte alignment
  u16 len2, char[len2] s2 (Shift-JIS, NUL-terminated), pad to 2-byte alignment
```

### `DMST` Container Layout
```text
[0x00] char[4]   magic = "DMST"
[0x04] u32       entry_count
[0x08] u32[N]    byte offsets to each entry from file start
Entry @ offset:
  u32 unk1, u32 unk2, u32 byte_len, u8[byte_len] shift_jis_bytes
```
