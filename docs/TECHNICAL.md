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

1. **Relocate `OV9` table (`0xA0` bytes)** to the end of the ROM on a 512-byte boundary and update header offset `0x50`.
2. **Grow `ARM9` in-place by `0x10C` bytes** (`0x1274CC -> 0x1275D8`):
   - Replace the original 2-entry autoload table at `0x1274B4..0x1274CC` with:
     - `0x1274B4..0x1275B4`: **256-byte ITCM payload** (Entry 2 source image).
     - `0x1275B4..0x1275D8`: **3-entry autoload table** (36 bytes).
   - Update `moduleParams` at `0x02000B9C`:
     - `autoload_list_start = 0x021275B4`
     - `autoload_list_end   = 0x021275D8`
   - Preserve the exact 24-byte nitrocode footer immediately after `ARM9` (`0x12B5D8..0x12B5F0`, safely before `ARM7 @ 0x12B600`).
3. **Update NDS Header:**
   - `arm9_size` (`0x2C`), `ov9_offset` (`0x50`), `used_rom_size` (`0x80`), and `HeaderCRC16` (`0x15E`).
   - `SecureCRC` (`0x6C`) is left untouched (already non-encrypted in EN v2.12).

### NitroSDK Autoload Table After Patching

| Entry | Destination | Code Size | BSS Size | Source Offset in ARM9 | Notes |
| --- | --- | --- | --- | --- | --- |
| 0 | `0x01FF8000` | `0x5DBC` | `0x44` | `0x1216A0` | Original ITCM (`0x01FF8000..0x01FFDE00`) |
| 1 | `0x027E0000` | `0x58` | `0x4A8` | `0x12745C` | Original DTCM |
| **2** | **`0x01FFDE00`** | **`0x100`** | **`0x0`** | **`0x1274B4`** | **Mod ITCM payload (`fast_60fps_hook` + `scale_draw_dist` + `sym_dist_check`, 0 bytes BSS)** |

### Hardware Cache & Stack Safety
- On ARM946E-S, ITCM is 32 KB (`0x01FF8000..0x02000000`). Entry 2 ends at `0x01FFDF00`, leaving `0x2100` (8,448 bytes) unused.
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
| 1 | `ARM9:0x02000D3A` | `7bf0 b7f9` (`bl #0x0207c0ac`) | `fast_60fps_hook` | Steps Frame Clock by +1 VBlank (60 FPS = 2.0x) instead of +2 when triggered |
| 2 | `ARM9:0x0203B1BC` | `d9f7 34fd` (`bl #0x02014c28`) | `scale_draw_dist` | Doubles positive script-supplied symbol draw distances (unsigned-clamped to `0x7FFF`; `-1` preserved) |
| 3 | `OV9_2:0x02142606` | `3020 295e` (`movs r0,#0x30; ldrsh r1,[r5,r0]`) | `sym_dist_check` | Halves positive draw distance back to exact vanilla (`800 -> 400`, `2*d -> d`) for defeated enemies (`state == 8`) so respawn timers remain 100% vanilla |

### Execution Flow of `fast_60fps_hook` (`0x01FFDE00`)
1. Load `r4 = *(0x02121C8C)` (`app*`); fall back to vanilla `Clock_StepFrame()` if `NULL`.
2. Read hardware `REG_KEYINPUT (0x04000130)` (active low).
3. If `app->active_scene ([r4 + 0x68]) == NULL` (scene-swap frames): jump straight to safety guards -> 60 FPS.
4. Dispatch on `app->scene_id ([r4 + 0x6C])`:
   - `scene_id == 2` (Field, `OV9_2`): auto-60 FPS in init/load/exit states (`0x00124F80..0x00124F83` or `0x00124FE4..0x00124FE7`); otherwise require bit 1 == 0 (`B` held).
   - `scene_id == 3` (Battle, `OV9_1`): require bit 8 == 0 (`R` held).
   - `scene_id == 7` or `14` (Camp, `OV9_0`): auto-60 FPS strictly in init/load/exit states (`0x00155CC0..0x00155CC4` or `0x00155DEF..0x00155DF1`); normal 30 FPS in active Camp menus (`>= 0x00155CC5`).
   - All other scenes: fall back to vanilla 30 FPS.
5. Require `(keys & 0x030C) != 0` (not soft-resetting with `L+R+START+SELECT`).
6. Call `0x020A3A80` (`IsWirelessActive`, which directly queries the initialized singleton at `0x020675D0`) and fall back to 30 FPS if non-zero.
7. **60 FPS step:** Adds `1` to `g_clock.next_update_vblank`, `g_clock.total_vblanks`, and clamped `g_clock.play_time_ticks` (`0x0212F84C`) without ever mutating `g_clock.vblanks_per_frame` (`+0x14`), ensuring zero stuck-state risk and 100% accurate real-time play time.

---

## 4. Faster Menus, Fades, Loading Screens, Field B-Button & 2x Enemy Draw Distance (`ARM9` + `OV9_0` + `OV9_2` + `OV9_4`)

Ten surgical patches in `ARM9` and twelve in-place patches in uncompressed overlays (`OV9_0`, `OV9_2`, `OV9_4`) eliminate artificial menu/fade/loading bottlenecks, replace Field `B` slow-walk, keep ITCM arena metadata consistent, and double live field enemy symbol draw distance (`400 -> 800` units = 4x visible ground area) while keeping aggro radius (`+0x1C`) and defeated-enemy respawn distance (`state == 8`, decoupled via `sym_dist_check`) 100% vanilla:

| Patch | Location | Original | Patched | Effect |
| --- | --- | --- | --- | --- |
| `Fade::Start` | `ARM9:0x02042C48` | `10 03` (`lsls r0, r2, #0xc`) | `90 02` (`lsls r0, r2, #0xa`) | 4x faster smooth fx32 screen fades |
| `Fade::StartIfDifferent` | `ARM9:0x02042C9E` | `10 03` (`lsls r0, r2, #0xc`) | `90 02` (`lsls r0, r2, #0xa`) | 4x faster conditional screen fades |
| `BlendFade::Start` | `ARM9:0x02042E60` | `18 03` (`lsls r0, r3, #0xc`) | `98 02` (`lsls r0, r3, #0xa`) | 4x faster Field/UI blend fades |
| Sliding Window Class #1 ctor | `ARM9:0x020A3B7C` | `04 20` (`movs r0, #4`) | `01 20` (`movs r0, #1`) | 4x faster menu panel open/close slide (`[r4 + 0x74]`) |
| Sliding Window Class #2 ctor | `ARM9:0x020A42B0` | `04 20` (`movs r0, #4`) | `01 20` (`movs r0, #1`) | 4x faster secondary menu panel slide (`[r4 + 0x78]`) |
| Async File Read Budget | `ARM9:0x0210AE38` | `00 28 00 00` (`10 KB/tick`) | `00 00 0A 00` (`640 KB/tick`) | Removes 10 KB/tick throttle in `CMemoryFile` & `CNarcFile` |
| `CSplitMemoryFile::ctor` | `ARM9:0x02073C3C` | `89 02` (`lsls r1, r1, #0xa` = 5 KB) | `09 04` (`lsls r1, r1, #0x10` = 320 KB) | Removes 5 KB/tick split-file throttle (26 asset-loader sites) |
| `SymbolInfo::ctor` draw dist | `ARM9:0x020571BE` | `09 01` (`0x19 << 4` = 400) | `49 01` (`0x19 << 5` = 800) | Doubles default field symbol draw distance (`+0x30`) |
| `SymbolInfo::Reset` draw dist | `ARM9:0x0205725A` | `00 01` (`0x19 << 4` = 400) | `40 01` (`0x19 << 5` = 800) | Doubles reset field symbol draw distance (`+0x30`) |
| `OS_GetInitArenaLo(ITCM)` | `ARM9:0x020CA358` | `00 de ff 01` (`0x01FFDE00`) | `00 df ff 01` (`0x01FFDF00`) | Keeps NitroSDK ITCM arena low-bound consistent with Autoload Entry 2 |
| Title Screen dtors (×2) | `OV9_4:0x0214337C, 0x0214340C` | `89 02` (`0x0A << 10` = 10 KB) | `09 04` (`0x0A << 16` = 640 KB) | Prevents Title Screen exit from resetting `0x0210AE38` back to 10 KB/tick |
| Field Warp SE waits (×2) | `OV9_2:0x0214C9F4, 0x0214CA02` | `3b d0` / `34 d0` (`beq #0x214ca6e`) | `c0 46` (`nop`) | Starts map load immediately; Field dtor (`0x02043FC4`) cleanly stops SE channels 3–11 before bank unload (cuts door SE short safely) |
| Field Player `B` slow-walk | `OV9_2:0x02146640` | `06 d0` (`beq #0x2146650`) | `06 e0` (`b #0x2146650`) | Disables held-`B` slow walk (`[player + 0x454] |= 2`) in Field |
| Field Symbol fallback dist (×3) | `OV9_2:0x02142672, 82, 92` | `00 01` (`0x19 << 4` = 400) | `40 01` (`0x19 << 5` = 800) | Doubles X/Y/Z fallback draw distance threshold in `OV9_2` |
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
