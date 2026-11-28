"""Self-contained Thumb-1 assembler and ITCM Native 60 FPS Fast-Forward payload."""

from __future__ import annotations

import struct

ITCM_PATCH_BASE = 0x01FFDE00
ITCM_PATCH_SIZE = 0x100
ITCM_PATCH_BSS_SIZE = 0x0  # Native 60 FPS unlock needs zero static BSS!

# ARM9 Thumb hook sites (EN v2.12):
#   1. 0x02000d3a: `bl #0x0207c0ac` (Clock_StepFrame — ONLY caller in entire ROM!)
#      SaGa 2 natively runs at 30 FPS (vblanks_per_frame = 2 at 0x02000cfc).
#      Stepping 1 VBlank instead of 2 runs the entire engine at native 60 FPS (2.0x)
#      with zero 2D UI glitches, zero 3D model flicker, 1x BGM, and exact play-time clock!
#   2. 0x0203b1bc: `bl #0x02014c28` inside SetSymbolDrawDistance script builtin (msg 0x279C)
#      Scales any script-supplied positive enemy/symbol draw distance by 2x (preserving -1).
HOOK_SITES: dict[str, tuple[int, bytes, str]] = {
    'clock_step': (0x02000D3A, bytes.fromhex('7bf0b7f9'), 'fast_60fps_hook'),
    'symbol_draw_dist': (0x0203B1BC, bytes.fromhex('d9f734fd'), 'scale_draw_dist'),
}

# Overlay (OV9) Thumb hook sites (applied in-place to uncompressed overlays):
#   1. OV9_2 @ 0x02142606: replaces `movs r0, #0x30; ldrsh r1, [r5, r0]` in the field symbol
#      visibility/culling check. For defeated enemies (`symbol_info->state == 8`), halves the
#      positive draw distance back to exact vanilla (`800 -> 400`, `2*d -> d`) so defeated-enemy
#      respawn timers stay 100% vanilla while live enemies render at 2x distance!
OV9_HOOK_SITES: dict[str, tuple[int, int, bytes, str]] = {
    'ov9_2_sym_respawn_vanilla': (2, 0x02142606, bytes.fromhex('3020295e'), 'sym_dist_check'),
}

# Surgical ARM9 patches for faster menus, fades, file loading, ITCM arena metadata & 2x draw dist:
#   - Fade::Start (0x02042c48) & Fade::StartIfDifferent (0x02042c9e):
#       `lsls r0, r2, #0xc` (1.0x) -> `lsls r0, r2, #0xa` (4x faster smooth fade)
#   - BlendFade::Start (0x02042e60):
#       `lsls r0, r3, #0xc` (1.0x) -> `lsls r0, r3, #0xa` (4x faster smooth blend fade)
#   - Sliding Menu Window Class #1 (0x020a3b7c) & Class #2 (0x020a42b0):
#       `movs r0, #4` (4-frame slide) -> `movs r0, #1` (1-frame snappy open/close)
#   - Async File Read Budget (0x0210ae38):
#       `0x00002800` (10 KB/tick) -> `0x000A0000` (640 KB/tick = 64x higher for
#       CMemoryFile::AsyncReadStep @ 0x02073864 & CNarcFile::AsyncReadStep @ 0x02098034)
#   - Split Memory File Chunk Size (0x02073c3c, CSplitMemoryFile::ctor):
#       `lsls r1, r1, #0xa` (5 << 10 = 5 KB/tick) -> `lsls r1, r1, #0x10` (5 << 16 = 320 KB/tick)
#   - Field Symbol Default Draw Distance (SymbolInfo::ctor @ 0x020571be & Reset @ 0x0205725a):
#       `0x19 << 4` (400 units) -> `0x19 << 5` (800 units = 2x radius / 4x visible area;
#       enemy aggro radius stays vanilla & defeated-enemy respawn distance is decoupled via
#       `sym_dist_check` so respawn stays 100% vanilla)
#   - NitroSDK OS_GetInitArenaLo(OS_ARENA_ITCM) literal (0x020ca358):
#       `0x01FFDE00` -> `0x01FFDF00` so ITCM arena metadata accurately reflects Entry 2.
FAST_MENU_PATCHES: dict[str, tuple[int, bytes, bytes]] = {
    'fade_start_4x': (0x02042C48, bytes.fromhex('1003'), bytes.fromhex('9002')),
    'fade_start_if_diff_4x': (0x02042C9E, bytes.fromhex('1003'), bytes.fromhex('9002')),
    'blend_fade_start_4x': (0x02042E60, bytes.fromhex('1803'), bytes.fromhex('9802')),
    'menu_slide_class1_fast': (0x020A3B7C, bytes.fromhex('0420'), bytes.fromhex('0120')),
    'menu_slide_class2_fast': (0x020A42B0, bytes.fromhex('0420'), bytes.fromhex('0120')),
    'async_load_budget_640kb': (0x0210AE38, bytes.fromhex('00280000'), bytes.fromhex('00000a00')),
    'split_load_chunk_320kb': (0x02073C3C, bytes.fromhex('8902'), bytes.fromhex('0904')),
    'symbol_ctor_draw_dist_2x': (0x020571BE, bytes.fromhex('0901'), bytes.fromhex('4901')),
    'symbol_reset_draw_dist_2x': (0x0205725A, bytes.fromhex('0001'), bytes.fromhex('4001')),
    'itcm_arena_lo_end': (0x020CA358, bytes.fromhex('00deff01'), bytes.fromhex('00dfff01')),
}

# Surgical Overlay (OV9) patches (applied in-place to uncompressed overlay files):
#   - OV9_4 (Title Screen destructors @ 0x0214337c & 0x0214340c):
#       Vanilla title destructors overwrite *(0x0210AE38) back to `0x0A << 10` (10 KB/tick)
#       the moment you load your save! Changing `lsls r1, r1, #0xa` -> `#0x10` writes
#       `0x0A << 16` = 640 KB/tick so fast async loading persists throughout gameplay.
#   - OV9_2 (Field house/map transition @ 0x0214c9f4 & 0x0214ca02):
#       Vanilla field warp stalls on a black screen waiting for door/stairs sound effects
#       (`0x0204405c`) to finish playing before starting to load the next map.
#       NOP-ing the two SE-wait branches starts loading immediately (Field's destructor
#       cleanly stops SE channels 3..11 via 0x02043fc4 before sound-bank unload, cutting
#       the door SE short with zero ARM7 audio risk).
#   - OV9_2 (Field Player B-button slow walk @ 0x02146640):
#       Vanilla holding B while moving sets bit 1 (`0x02`) of `[player + 0x454]` (slow walk).
#       Changing `beq #0x2146650` -> `b #0x2146650` disables B slow-walk so holding B runs
#       at full speed in native 60 FPS (2x) without breaking B = Cancel in dialogues/menus.
#   - OV9_2 (Field symbol -1 fallback distance checks @ 0x02142672, 0x02142682, 0x02142692):
#       Raises hardcoded `0x19 << 4` (400) -> `0x19 << 5` (800) to match 2x symbol draw distance.
#   - OV9_2 & OV9_0 (Field <-> Camp instant 1-frame fades):
#       Reduces Field->Camp fade-out (OV9_2 @ 0x0214c9b6: 8 -> 1), Field fade-in
#       (OV9_2 @ 0x02148e80: 8 -> 1), Camp fade-in (OV9_0 @ 0x0213f104: 15 -> 1), and
#       Camp->Field fade-out (OV9_0 @ 0x02149504: 15 -> 1) so opening/closing Camp feels snappy.
OVERLAY_PATCHES: dict[str, tuple[int, int, bytes, bytes]] = {
    'ov9_4_dtor1_keep_640kb': (4, 0x0214337C, bytes.fromhex('8902'), bytes.fromhex('0904')),
    'ov9_4_dtor2_keep_640kb': (4, 0x0214340C, bytes.fromhex('8902'), bytes.fromhex('0904')),
    'ov9_2_warp_no_se1_wait': (2, 0x0214C9F4, bytes.fromhex('3bd0'), bytes.fromhex('c046')),
    'ov9_2_warp_no_se2_wait': (2, 0x0214CA02, bytes.fromhex('34d0'), bytes.fromhex('c046')),
    'ov9_2_b_no_slow_walk': (2, 0x02146640, bytes.fromhex('06d0'), bytes.fromhex('06e0')),
    'ov9_2_sym_dist_x_2x': (2, 0x02142672, bytes.fromhex('0001'), bytes.fromhex('4001')),
    'ov9_2_sym_dist_y_2x': (2, 0x02142682, bytes.fromhex('0001'), bytes.fromhex('4001')),
    'ov9_2_sym_dist_z_2x': (2, 0x02142692, bytes.fromhex('0001'), bytes.fromhex('4001')),
    'ov9_2_field_to_camp_fade': (2, 0x0214C9B6, bytes.fromhex('0822'), bytes.fromhex('0122')),
    'ov9_2_field_fade_in': (2, 0x02148E80, bytes.fromhex('0822'), bytes.fromhex('0122')),
    'ov9_0_camp_fade_in': (0, 0x0213F104, bytes.fromhex('0f22'), bytes.fromhex('0122')),
    'ov9_0_camp_to_field_fade': (0, 0x02149504, bytes.fromhex('0f22'), bytes.fromhex('0122')),
}


def encode_thumb_bl(src_pc: int, dst_addr: int) -> bytes:
    """Encode a 32-bit Thumb-1 BL instruction from `src_pc` to `dst_addr`."""
    off = dst_addr - (src_pc + 4)
    assert off % 2 == 0 and -0x400000 <= off < 0x400000, (
        f'BL out of range: {src_pc:#x} -> {dst_addr:#x}'
    )
    hi = (off >> 12) & 0x7FF
    lo = (off >> 1) & 0x7FF
    return struct.pack('<HH', 0xF000 | hi, 0xF800 | lo)


class ThumbAsm:
    """Minimal zero-dependency Thumb-1 assembler with automatic literal pool deduplication."""

    def __init__(self, base_addr: int) -> None:
        self.base = base_addr
        self.buf = bytearray()
        self.labels: dict[str, int] = {}
        self.fixups: list[tuple[str, int, tuple[int, str]]] = []
        self.pool: list[tuple[int, int, int]] = []

    @property
    def pc(self) -> int:
        return self.base + len(self.buf)

    def label(self, name: str) -> None:
        self.labels[name] = self.pc

    def emit16(self, hw: int) -> None:
        self.buf += struct.pack('<H', hw & 0xFFFF)

    def align4(self) -> None:
        if len(self.buf) % 4:
            self.emit16(0x46C0)  # nop (mov r8, r8)

    def push(self, regs_mask: int, lr: bool = False) -> None:
        self.emit16(0xB400 | (0x100 if lr else 0) | (regs_mask & 0xFF))

    def pop(self, regs_mask: int, pc: bool = False) -> None:
        self.emit16(0xBC00 | (0x100 if pc else 0) | (regs_mask & 0xFF))

    def movs_imm(self, rd: int, imm8: int) -> None:
        self.emit16(0x2000 | (rd << 8) | (imm8 & 0xFF))

    def cmp_imm(self, rn: int, imm8: int) -> None:
        self.emit16(0x2800 | (rn << 8) | (imm8 & 0xFF))

    def cmp_reg(self, rn: int, rm: int) -> None:
        self.emit16(0x4280 | (rm << 3) | rn)

    def adds_imm3(self, rd: int, rn: int, imm3: int) -> None:
        self.emit16(0x1C00 | ((imm3 & 0x7) << 6) | (rn << 3) | rd)

    def adds_reg(self, rd: int, rn: int, rm: int) -> None:
        self.emit16(0x1800 | (rm << 6) | (rn << 3) | rd)

    def subs_reg(self, rd: int, rn: int, rm: int) -> None:
        self.emit16(0x1A00 | (rm << 6) | (rn << 3) | rd)

    def lsls_imm(self, rd: int, rs: int, imm5: int) -> None:
        self.emit16(0x0000 | ((imm5 & 0x1F) << 6) | (rs << 3) | rd)

    def asrs_imm(self, rd: int, rs: int, imm5: int) -> None:
        self.emit16(0x1000 | ((imm5 & 0x1F) << 6) | (rs << 3) | rd)

    def tst(self, rn: int, rm: int) -> None:
        self.emit16(0x4200 | (rm << 3) | rn)

    def ldr_imm(self, rd: int, rb: int, imm_bytes: int) -> None:
        assert imm_bytes % 4 == 0 and 0 <= imm_bytes <= 124
        self.emit16(0x6800 | ((imm_bytes >> 2) << 6) | (rb << 3) | rd)

    def str_imm(self, rs: int, rb: int, imm_bytes: int) -> None:
        assert imm_bytes % 4 == 0 and 0 <= imm_bytes <= 124
        self.emit16(0x6000 | ((imm_bytes >> 2) << 6) | (rb << 3) | rs)

    def ldr_reg(self, rd: int, rb: int, ro: int) -> None:
        self.emit16(0x5800 | (ro << 6) | (rb << 3) | rd)

    def ldrsh_reg(self, rd: int, rb: int, ro: int) -> None:
        self.emit16(0x5E00 | (ro << 6) | (rb << 3) | rd)

    def ldrh_imm(self, rd: int, rb: int, imm_bytes: int = 0) -> None:
        assert imm_bytes % 2 == 0 and 0 <= imm_bytes <= 62
        self.emit16(0x8800 | ((imm_bytes >> 1) << 6) | (rb << 3) | rd)

    def bl_abs(self, target: int) -> None:
        self.buf += encode_thumb_bl(self.pc, target)

    def bx_lr(self) -> None:
        self.emit16(0x4770)

    def b(self, lbl: str) -> None:
        self.fixups.append(('b', len(self.buf), (0, lbl)))
        self.emit16(0xE000)

    def b_cond(self, cond: int, lbl: str) -> None:
        self.fixups.append(('bcond', len(self.buf), (cond, lbl)))
        self.emit16(0xD000 | (cond << 8))

    def beq(self, lbl: str) -> None:
        self.b_cond(0x0, lbl)

    def bne(self, lbl: str) -> None:
        self.b_cond(0x1, lbl)

    def bhs(self, lbl: str) -> None:
        self.b_cond(0x2, lbl)

    def bls(self, lbl: str) -> None:
        self.b_cond(0x9, lbl)

    def ble(self, lbl: str) -> None:
        self.b_cond(0xD, lbl)

    def ldr_lit(self, rd: int, val: int) -> None:
        self.pool.append((len(self.buf), rd, val))
        self.emit16(0x4800 | (rd << 8))

    def finalize(self, total_size: int) -> bytes:
        self.align4()
        val_addrs: dict[int, int] = {}
        for pos, rd, val in self.pool:
            if val not in val_addrs:
                val_addrs[val] = self.pc
                self.buf += struct.pack('<I', val & 0xFFFFFFFF)
            lit_addr = val_addrs[val]
            src_pc = self.base + pos
            disp = lit_addr - ((src_pc + 4) & ~3)
            assert disp >= 0 and disp % 4 == 0 and disp <= 1020, (
                f'Literal pool out of range: {disp}'
            )
            struct.pack_into('<H', self.buf, pos, 0x4800 | (rd << 8) | (disp >> 2))

        for kind, pos, info in self.fixups:
            if kind == 'bcond':
                cond, lbl = info
                target = self.labels[lbl]
                src_pc = self.base + pos
                off = target - (src_pc + 4)
                assert off % 2 == 0 and -256 <= off <= 254, (
                    f'Bcond out of range: {off} -> {lbl}'
                )
                struct.pack_into('<H', self.buf, pos, 0xD000 | (cond << 8) | ((off >> 1) & 0xFF))
            elif kind == 'b':
                _, lbl = info
                target = self.labels[lbl]
                src_pc = self.base + pos
                off = target - (src_pc + 4)
                assert off % 2 == 0 and -2048 <= off <= 2046, (
                    f'B out of range: {off} -> {lbl}'
                )
                struct.pack_into('<H', self.buf, pos, 0xE000 | ((off >> 1) & 0x7FF))

        assert len(self.buf) <= total_size, (
            f'Payload too large: {len(self.buf):#x} > {total_size:#x}'
        )
        self.buf += b'\x00' * (total_size - len(self.buf))
        return bytes(self.buf)


def build_itcm_patch() -> tuple[int, int, bytes, dict[str, int]]:
    """Assemble the ITCM Autoload Entry 2 binary for Native 60 FPS & 2x Symbol Draw Distance.

    Memory layout:
      RAM  = 0x01FFDE00
      SIZE = 0x00000100 (256 bytes code + literal pool)
      BSS  = 0x00000000 (zero static RAM needed)

    Entry points:
      1. `fast_60fps_hook` (hooked at ARM9 @ 0x02000d3a, replaces `bl #0x0207c0ac`):
         Unlocks native 60 FPS (1 VBlank/frame instead of 2 = exact 2.0x speed) when:
           - Scene swap is in progress (`app->active_scene == NULL`), OR
           - Field  (OV9_2, scene_id == 2) is in init/load/exit states
             (`[0x00124F80..0x00124F83]` or `[0x00124FE4..0x00124FE7]`), OR
           - Camp   (OV9_0, scene_id == 7 or 14) is in init/load/exit states
             (`[0x00155CC0..0x00155CC4]` or `[0x00155DEF..0x00155DF1]`), OR
           - Active Field  (scene_id == 2) AND Hardware B is held (REG_KEYINPUT bit 1 == 0), OR
           - Active Battle (scene_id == 3) AND Hardware R is held (REG_KEYINPUT bit 8 == 0),
         AND soft-reset combo (L+R+START+SELECT = 0x030C) is NOT held,
         AND Wireless / Multiplayer is NOT active.
         Always runs vanilla 30 FPS (`Clock_StepFrame`) everywhere else.
      2. `scale_draw_dist` (hooked at ARM9 @ 0x0203b1bc, replaces `bl #0x02014c28`):
         Doubles any positive distance passed to SetSymbolDrawDistance (clamped to 0x7FFF),
         preserving -1 (unlimited) and <= 0 unchanged.
    """
    a = ThumbAsm(ITCM_PATCH_BASE)

    a.label('fast_60fps_hook')
    a.push((1 << 4), lr=True)                        # push {r4, lr}

    # 1. Load app* from g_app (0x02121C8C); bail to 30fps if NULL
    a.ldr_lit(0, 0x02121C8C)
    a.ldr_imm(4, 0, 0)                               # r4 = app*
    a.cmp_imm(4, 0)
    a.beq('normal_30fps')

    # 2. Read hardware REG_KEYINPUT (0x04000130, active low)
    a.ldr_lit(1, 0x04000130)
    a.ldrh_imm(1, 1, 0)                              # r1 = REG_KEYINPUT

    # 3. Auto-60fps during scene-swap frames (app->active_scene == NULL)
    a.ldr_imm(3, 4, 0x68)                            # r3 = app->active_scene
    a.cmp_imm(3, 0)
    a.beq('check_guards')

    # 4. Dispatch by app->scene_id ([r4 + 0x6C]):
    #      2       -> Field  (auto-60fps during load/exit, Hold B in gameplay)
    #      3       -> Battle (Hold R in gameplay)
    #      7 / 14  -> Camp   (auto-60fps during load/exit only)
    a.ldr_imm(0, 4, 0x6C)                            # r0 = app->scene_id
    a.cmp_imm(0, 2)
    a.beq('scene_field')
    a.cmp_imm(0, 3)
    a.beq('scene_battle')
    a.cmp_imm(0, 7)
    a.beq('scene_camp')
    a.cmp_imm(0, 14)
    a.bne('normal_30fps')

    a.label('scene_camp')
    a.ldr_imm(2, 3, 0x34)                            # r2 = active_scene->state
    a.ldr_lit(0, 0x00155CC0)                         # Camp init/load/fade-in: 0x155CC0..0x155CC4
    a.subs_reg(0, 2, 0)
    a.cmp_imm(0, 4)
    a.bls('check_guards')
    a.ldr_lit(0, 0x00155DEF)                         # Camp exit/fade-out: 0x155DEF..0x155DF1
    a.subs_reg(0, 2, 0)
    a.cmp_imm(0, 2)
    a.bls('check_guards')
    a.b('normal_30fps')

    a.label('scene_field')
    a.ldr_imm(2, 3, 0x34)                            # r2 = active_scene->state
    a.ldr_lit(0, 0x00124F80)                         # Field init/load/fade-in: 0x124F80..0x124F83
    a.subs_reg(0, 2, 0)
    a.cmp_imm(0, 3)
    a.bls('check_guards')
    a.ldr_lit(0, 0x00124FE4)                         # Field exit/fade-out: 0x124FE4..0x124FE7
    a.subs_reg(0, 2, 0)
    a.cmp_imm(0, 3)
    a.bls('check_guards')
    a.movs_imm(2, 2)                                 # Active Field: Hold B (bit 1 = 0x0002)
    a.b('test_trigger')

    a.label('scene_battle')
    a.movs_imm(2, 1)
    a.lsls_imm(2, 2, 8)                              # Active Battle: Hold R (bit 8 = 0x0100)

    a.label('test_trigger')
    a.tst(1, 2)
    a.bne('normal_30fps')                            # bit == 1 => trigger button not held

    # 5. Safety guards: soft-reset combo (L+R+START+SELECT = 0x030C) & Wireless
    a.label('check_guards')
    a.ldr_lit(2, 0x0000030C)
    a.tst(1, 2)
    a.beq('normal_30fps')

    a.bl_abs(0x020A3A80)                             # IsWirelessActive() (queries singleton directly)
    a.cmp_imm(0, 0)
    a.bne('normal_30fps')

    # --- NATIVE 60 FPS FRAME CLOCK STEP (+1 VBlank instead of +2) ---
    a.label('do_60fps')
    a.ldr_lit(0, 0x0212F84C)                         # r0 = &g_clock
    a.movs_imm(4, 1)                                 # step = 1 VBlank (60 Hz)
    a.ldr_imm(1, 0, 0x00)                            # next_update_vblank
    a.adds_reg(1, 1, 4)
    a.str_imm(1, 0, 0x00)
    a.ldr_imm(1, 0, 0x04)                            # total_vblanks
    a.adds_reg(1, 1, 4)
    a.str_imm(1, 0, 0x04)
    a.ldr_imm(3, 0, 0x0C)                            # max_ticks
    a.ldr_imm(1, 0, 0x08)                            # play_time_ticks (60 ticks = 1 real sec)
    a.subs_reg(2, 3, 1)                              # r2 = max_ticks - play_time_ticks
    a.cmp_reg(2, 4)                                  # remaining >= 1?
    a.bhs('add_playtime')
    a.str_imm(3, 0, 0x08)                            # clamp to max_ticks
    a.pop((1 << 4), pc=True)

    a.label('add_playtime')
    a.adds_reg(1, 1, 4)
    a.str_imm(1, 0, 0x08)
    a.pop((1 << 4), pc=True)

    # --- VANILLA 30 FPS FRAME CLOCK STEP (+2 VBlanks) ---
    a.label('normal_30fps')
    a.bl_abs(0x0207C0AC)                             # Vanilla Clock_StepFrame()
    a.label('done')
    a.pop((1 << 4), pc=True)

    # --- SCRIPT SYMBOL DRAW DISTANCE 2X SCALER (hooked at ARM9 0x0203B1BC) ---
    a.label('scale_draw_dist')
    a.push((1 << 3), lr=True)                        # push {r3, lr} (8-byte stack align)
    a.cmp_imm(2, 0)
    a.ble('sdd_send')                                # preserve -1 (unlimited) & <= 0
    a.lsls_imm(2, 2, 1)                              # unsigned [2, 0xFFFFFFFE] (no 32-bit wrap)
    a.ldr_lit(3, 0x00007FFF)                         # s16 max positive clamp
    a.cmp_reg(2, 3)
    a.bls('sdd_send')                                # unsigned <= 0x7FFF handles even >= 0x40000000
    a.adds_imm3(2, 3, 0)                             # r2 = 0x7FFF
    a.label('sdd_send')
    a.bl_abs(0x02014C28)                             # SendMessage(obj, 0x279C, scaled_dist)
    a.label('sdd_done')
    a.pop((1 << 3), pc=True)

    # --- FIELD SYMBOL RESPAWN DISTANCE DECOUPLER (hooked at OV9_2 0x02142606) ---
    # Replaces `movs r0, #0x30; ldrsh r1, [r5, r0]`. Returns r0 = 0x30, r1 = threshold.
    # For defeated enemies (`symbol_info->state == 8`), halves positive distance back to exact
    # vanilla (`800 -> 400`, `2*d -> d`) so respawn timers stay 100% vanilla while live symbols
    # render at full 2x draw distance. Clobbers zero extra registers.
    a.label('sym_dist_check')
    a.movs_imm(0, 0x30)
    a.ldrsh_reg(1, 5, 0)                             # r1 = (s16)[symbol_info + 0x30]
    a.cmp_imm(1, 0)
    a.ble('sdc_ret')                                 # keep -1 & <= 0 unchanged (r0 == 0x30)
    a.ldr_imm(0, 5, 0x28)                            # r0 = symbol_info->state
    a.cmp_imm(0, 8)                                  # state == 8 (defeated, waiting to respawn)?
    a.bne('sdc_restore')
    a.asrs_imm(1, 1, 1)                              # halve back to exact vanilla respawn radius
    a.label('sdc_restore')
    a.movs_imm(0, 0x30)                              # restore r0 = 0x30 for `subs r0, #0x31`
    a.label('sdc_ret')
    a.bx_lr()

    payload = a.finalize(ITCM_PATCH_SIZE)
    return ITCM_PATCH_BASE, ITCM_PATCH_SIZE, payload, a.labels


def format_disassembly(
    patch_base: int,
    patch_size: int,
    payload: bytes,
    labels: dict[str, int],
) -> str:
    """Return a Capstone Thumb disassembly of the assembled ITCM payload (if installed)."""
    try:
        from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
    except ImportError:
        return '(capstone not installed; install requirements-dev.txt to print disassembly)'

    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    lines: list[str] = []
    addr_to_lbl = {addr: name for name, addr in labels.items()}
    start = labels['fast_60fps_hook']
    end_lbl = labels['sdc_ret']
    for ins in md.disasm(payload[start - patch_base :], start):
        if ins.address in addr_to_lbl:
            lines.append(f'<{addr_to_lbl[ins.address]} @ {ins.address:#x}>:')
        extra = ''
        if ins.mnemonic == 'ldr' and '[pc,' in ins.op_str:
            disp = int(ins.op_str.split('#')[1].split(']')[0], 0)
            lit = ((ins.address + 4) & ~3) + disp
            if patch_base <= lit < patch_base + patch_size:
                val = struct.unpack_from('<I', payload, lit - patch_base)[0]
                extra = f' ; ={val:#x}'
        lines.append(
            f'  {ins.address:08x}: {ins.bytes.hex():8s} {ins.mnemonic:8s} {ins.op_str}{extra}'
        )
        if ins.mnemonic == 'bx' and ins.op_str == 'lr' and ins.address >= end_lbl:
            break
    return '\n'.join(lines)
