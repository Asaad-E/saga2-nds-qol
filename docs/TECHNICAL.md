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
| **2** | **`0x01FFDE00`** | **`0x100`** | **`0x10`** | **`0x1274B4`** | **Mod ITCM payload + `g_skip_3d_draw` (`0x01FFDF00`) & `g_turbo_toggle` (`0x01FFDF01`)** |

### Hardware Cache & Stack Safety
- On ARM946E-S, ITCM is 32 KB (`0x01FF8000..0x02000000`). Entry 2 ends at `0x01FFDF10`, leaving `0x20F0` (8,432 bytes) unused.
- `_start` places all CPU stacks (SVC, IRQ, SYS) in **DTCM** (`0x027E3FC0`), never ITCM.
- `_start` executes the autoloader (`0x02000a1c`) — including I-Cache invalidation (`mcr p15, 0, r4, c7, c5, 1`), D-Cache clean+invalidate (`c7, c14, 1`), and write-buffer drain (`c7, c10, 4`) — **before** zeroing Main RAM BSS (`0x021216A0..0x0213C9C0`). Thus the mod consumes **0 bytes of additional Main RAM**.

---

## 3. Hold-R Battle 2x Speed Architecture

### Why `R` Was Chosen
Reverse-engineering the virtual button mapper (`ARM9 @ 0x0206AF9C`) and all battle handlers in `OV9_1` confirmed:
- `A` = Confirm, `B` = Cancel / native animation cut (`cut.NCGR`, message `0x2DC860`), `X` = Link/Change, `Y` / `SELECT` = View toggle, `START` = Soft-reset combo only.
- **`L` and `R` are completely unused in battle (`OV9_1`).**

### Frame Loop & 3D Double-Draw Problem
In the main frame loop (`ARM9 @ 0x02014554`), each VBlank frame runs:
1. Sound driver updates (`0x020434B4`, `0x02043308`)
2. Deferred message flush (`0x01FFA25C`) & global 32-slot frame timers (`0x01FFB150`)
3. `InputManager::Update` (`0x0206B424`) — event-driven (`KEY_DOWN = 0xBD`, `KEY_UP = 0xBE`, `KEY_HELD = 0xBF`)
4. Event/task queue update (`app->vtable[+0xD4]`, `0x02014CBC`)
5. **`SceneTree::UpdateAll(app*)`** (`0x01FF977C`, called from `0x02014650`) — updates game logic, battle scripts, skeletal animations, particles, AND submits 2D OAM sprites + 3D polygons in the same traversal.
6. 2D OAM queue commit (`0x02067570->vtable[+0x3C]`) & GX wait / buffer swap.

On Nintendo DS hardware, `G3X_Reset` does **not** discard polygons already submitted to Polygon RAM prior to `G3_SwapBuffers`. Simply calling `SceneTree::UpdateAll` twice per frame would double-draw every 3D model and particle, corrupting visuals and overflowing the 2048-polygon / 6144-vertex hardware limits.

### The Three ARM9 Thumb Hooks

| Hook | Address | Original Bytes | Target in ITCM | Purpose |
| --- | --- | --- | --- | --- |
| 1 | `0x02014650` | `e5f7 94f8` (`bl #0x1ff977c`) | `0x01FFDE00` (`battle_2x_update_hook`) | Runs extra Tick 1 when Battle + R held |
| 2 | `0x020BD3D2` | `051c 0120` inside `NNS_G3dGeSendDL` | `0x01FFDE7C` (`hook_send_dl`) | Suppresses `.nsbmd` display lists during Tick 1 |
| 3 | `0x020BD442` | `051c 1e48` inside `NNS_G3dGeBufferOP_N` | `0x01FFDE8C` (`hook_buffer_op`) | Suppresses vertex/geometry opcodes (`0x40`, `0x41`, `0x20..0x2B`) during Tick 1 while keeping matrix ops (`0x10..0x1F`) intact |

### Execution Flow of `battle_2x_update_hook` (`0x01FFDE00`)
1. Check `app->scene_id ([app + 0x6C]) == 3` (Battle overlay `OV9_1`).
2. Read `REG_KEYINPUT` (`0x04000130`, active-low):
   - Require bit 8 == 0 (**R held**).
   - Require `(keys & 0x030C) != 0` (**not** holding `L+R+START+SELECT` soft-reset).
3. If `app->wireless_mgr ([app + 0x130]) != NULL`, call `0x020A3A80` (`IsWirelessActive`) and bail to 1x if non-zero.
4. **Headless Ticks (alternating 2 and 1 per VBlank => exact 2.5x average speed):**
   - Flip `g_turbo_toggle` (`0x01FFDF01`) via `toggle ^= 1`, then run `r6 = 1 + toggle` headless ticks (2 headless + 1 drawn = 3 ticks on odd frames; 1 headless + 1 drawn = 2 ticks on even frames):
   - Set `g_skip_3d_draw` (`0x01FFDF00`) = `1`.
   - Call `SceneTree::UpdateAll(app*)` (`0x01FF977C`).
   - Clear `g_skip_3d_draw` = `0`.
   - Drain the headless tick's 2D OAM queue via `0x02067570->vtable[+0x3C]()`.
   - Call `0x020BD374` (`NNS_G3dGeFlushBuffer`) to flush any matrix commands buffered in RAM during the headless tick.
   - Wait for `REG_GXSTAT` (`0x04000600`) busy bit 27 to clear.
   - Call `0x02022C2C` (`BeginFrame3D` = `(app + 0xfc)->vtable[+0x10]()`) to reset `G3X` + `MtxStack` and restore `DISP3DCNT`, `ClearColor`, `Fog`, `EdgeColor`, and `ToonTable` **without** invoking `Init3D` (`0x02022bac`, which calls `G3X_Init` + `NNS_G3dGlbInit` and wipes textures/camera/lights).
   - Advance per-tick deferred messages (`0x01FFA25C`), global timers (`0x01FFB150`), and task queue (`0x02014CBC`).
   - Intentionally **do not** re-run `SoundDriver::Update` (keeps music at 1x) or `InputManager::Update` (keeps menu presses crisp with no double-triggers).
   - Check `app->active_scene ([app + 0x68]) != NULL` after each headless tick in case battle ended mid-frame.
5. **Final Rendered Tick:**
   - Call `SceneTree::UpdateAll(app*)` (`0x01FF977C`) with `g_skip_3d_draw == 0`, rendering the up-to-date 2D/3D frame cleanly.

---

## 4. Faster Menu Open/Close, Fades & Async Loading (ARM9)

Six surgical patches in `ARM9` eliminate artificial menu and file-loading bottlenecks:

| Patch | ARM9 Address | Original | Patched | Effect |
| --- | --- | --- | --- | --- |
| `Fade::Start` | `0x02042C48` | `10 03` (`lsls r0, r2, #0xc`) | `90 02` (`lsls r0, r2, #0xa`) | 4x faster smooth fx32 screen fades (15f -> 4f, 30f -> 8f; `0` stays instant, `1` stays 1f) |
| `Fade::StartIfDifferent` | `0x02042C9E` | `10 03` (`lsls r0, r2, #0xc`) | `90 02` (`lsls r0, r2, #0xa`) | 4x faster conditional screen fades |
| `BlendFade::Start` | `0x02042E60` | `18 03` (`lsls r0, r3, #0xc`) | `98 02` (`lsls r0, r3, #0xa`) | 4x faster Field/UI blend fades |
| Sliding Window Class #1 ctor | `0x020A3B7C` | `04 20` (`movs r0, #4`) | `01 20` (`movs r0, #1`) | 4x faster menu panel open/close slide (4f -> 1f; `[r4 + 0x74]`) |
| Sliding Window Class #2 ctor | `0x020A42B0` | `04 20` (`movs r0, #4`) | `01 20` (`movs r0, #1`) | 4x faster secondary menu panel open/close slide (4f -> 1f; `[r4 + 0x78]`) |
| Async File Read Budget | `0x0210AE38` | `00 28 00 00` (`10 KB/frame`) | `00 00 08 00` (`512 KB/frame`) | Removes 10 KB/frame streaming throttle in `CMemoryFile::AsyncReadStep` (`0x02073864`) & NARC subfile reader (`0x02098040`) |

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
