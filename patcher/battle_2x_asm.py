"""Self-contained Thumb-1 assembler and ITCM Native 60 FPS Fast-Forward payload."""

from __future__ import annotations

import struct

from .config import PatchOptions

ITCM_PATCH_BASE = 0x01FFDE00
ITCM_PATCH_SIZE = 0x108
ITCM_PATCH_BSS_SIZE = 0x0  # Native 60 FPS unlock needs zero static BSS!

# ARM9 Thumb hook sites (EN v2.12):
#   1. 0x02000d3a: `bl #0x0207c0ac` (Clock_StepFrame — ONLY caller in entire ROM!)
#      SaGa 2 natively runs at 30 FPS (vblanks_per_frame = 2 at 0x02000cfc).
#      Stepping 1 VBlank instead of 2 runs the entire engine at native 60 FPS (2.0x)
#      with zero 2D UI glitches, zero 3D model flicker, 1x BGM, and exact play-time clock!
HOOK_SITES: dict[str, tuple[int, bytes, str]] = {
    'clock_step': (0x02000D3A, bytes.fromhex('7bf0b7f9'), 'fast_60fps_hook'),
}

# Overlay (OV9) Thumb hook sites (applied in-place to uncompressed overlays):
#   1. OV9_2 @ 0x021420FC: replaces `movs r1, #0x30; ldrsh r2, [r2, r1]` in the symbol
#      spawn/initial draw-culling check. Scales positive draw_dist at read time by
#      `enemy_draw_distance_multiplier` (clamped to 0x7FFF) without mutating SymbolInfo.
#   2. OV9_2 @ 0x02142606: replaces `movs r0, #0x30; ldrsh r1, [r5, r0]` in the per-frame
#      field symbol visibility/culling check. Live enemies (`state != 8`) get scaled draw
#      distance; defeated enemies (`state == 8`) keep exact unmodified vanilla distance so
#      respawn stays 100% vanilla for any multiplier!
#   3. OV9_2 @ 0x02144BFA: Player & vehicle movement speed (scaled while holding B at 30 FPS).
#   4. OV9_2 @ 0x02144E26: Enemy symbol waypoint/patrol/wander/return movement helper, synced.
#   5. OV9_2 @ 0x021455F4: Enemy symbol special/charge (`0x6B`) movement, synced.
#   6. OV9_2 @ 0x02145D7C: Enemy symbol chase (State 5) & patrol (State 4) commit, synced.
#   7. OV9_2 @ 0x02144C12: Lava / damage-floor per-tick FX32 HP delta scaling (inside the
#      dead B-slow-walk gap 0x02144C02..0x02144C19, called from 0x021441FC). When moving
#      while holding B, scales -0x1000 (-1.0 HP) by the exact same speed multiplier so
#      total HP lost crossing lava is 100% identical to vanilla (standing still stays 1.0x).
OV9_HOOK_SITES: dict[str, tuple[int, int, bytes, str]] = {
    'ov9_2_sym_spawn_dist': (2, 0x021420FC, bytes.fromhex('3021525e'), 'sym_dist_spawn'),
    'ov9_2_sym_cull_respawn': (2, 0x02142606, bytes.fromhex('3020295e'), 'sym_dist_cull'),
    'ov9_2_player_b_speed': (2, 0x02144BFA, bytes.fromhex('28588007'), 'scale_field_speed'),
    'ov9_2_sym_speed_a': (2, 0x02144E26, bytes.fromhex('0a988002'), 'field_sym_spd_a'),
    'ov9_2_sym_speed_b': (2, 0x021455F4, bytes.fromhex('131c8002'), 'field_sym_spd_b'),
    'ov9_2_sym_speed_c': (2, 0x02145D7C, bytes.fromhex('12010002'), 'field_sym_spd_c'),
    'ov9_2_lava_dmg_scale': (2, 0x02144C12, bytes.fromhex('0e9002e0'), 'scale_field_speed'),
}

# Surgical ARM9 patches for faster menus, fades, file loading & ITCM arena metadata:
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
#   - NitroSDK OS_GetInitArenaLo(OS_ARENA_ITCM) literal (0x020ca358):
#       `0x01FFDE00` -> `0x01FFDF08` (ITCM_PATCH_BASE + ITCM_PATCH_SIZE) so ITCM arena
#       metadata accurately reflects Entry 2.
FAST_MENU_PATCHES: dict[str, tuple[int, bytes, bytes]] = {
    'fade_start_4x': (0x02042C48, bytes.fromhex('1003'), bytes.fromhex('9002')),
    'fade_start_if_diff_4x': (0x02042C9E, bytes.fromhex('1003'), bytes.fromhex('9002')),
    'blend_fade_start_4x': (0x02042E60, bytes.fromhex('1803'), bytes.fromhex('9802')),
    'menu_slide_class1_fast': (0x020A3B7C, bytes.fromhex('0420'), bytes.fromhex('0120')),
    'menu_slide_class2_fast': (0x020A42B0, bytes.fromhex('0420'), bytes.fromhex('0120')),
    'async_load_budget_640kb': (0x0210AE38, bytes.fromhex('00280000'), bytes.fromhex('00000a00')),
    'split_load_chunk_320kb': (0x02073C3C, bytes.fromhex('8902'), bytes.fromhex('0904')),
    'itcm_arena_lo_end': (
        0x020CA358,
        bytes.fromhex('00deff01'),
        struct.pack('<I', ITCM_PATCH_BASE + ITCM_PATCH_SIZE),
    ),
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
#       Changing `beq #0x2146650` -> `b #0x2146650` disables B slow-walk so holding B keeps the
#       full Run animation while moving at the configured synced Field speed (without breaking B = Cancel).
#   - OV9_2 (Field Player speed wrapper @ 0x02144BF8 & 0x02144BFE, plus collision sub-step @ 0x02145E3C):
#       Calls `scale_field_speed` at 0x02144BFA with `r0 = r4`, stores result to `[sp, #0x38]`,
#       and branches to `0x02144C1C`. NOP-ing `0x02145E3C` (`beq #0x2145e50`) enables the engine's
#       built-in `0x2800` (2.5-unit) collision sub-stepper for Player too so boosted speeds
#       automatically split into normal collision sub-steps with zero wall clipping!
#   - OV9_2 (Field symbol -1 fallback distance checks @ 0x02142670, 0x02142680, 0x02142690):
#       Dynamically encodes `movs r0, #imm8; lsls r0, r0, #shift` for `round(400 * mult)`
#       to match `enemy_draw_distance_multiplier` (1.0x..8.0x).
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
    'ov9_2_player_spd_pre': (2, 0x02144BF8, bytes.fromhex('5f48'), bytes.fromhex('201c')),
    'ov9_2_player_spd_post': (2, 0x02144BFE, bytes.fromhex('c00f01d1'), bytes.fromhex('0e900ce0')),
    'ov9_2_lava_dmg_call': (2, 0x021441FC, bytes.fromhex('ac490691'), bytes.fromhex('00f001fd')),
    'ov9_2_lava_dmg_pre': (
        2,
        0x02144C02,
        bytes.fromhex('0e940ae00020305e002803d101200003'),
        bytes.fromhex('01b50120000340425b496958490801d3'),
    ),
    'ov9_2_lava_dmg_post': (2, 0x02144C16, bytes.fromhex('06208002'), bytes.fromhex('089001bd')),
    'ov9_2_player_substep_col': (2, 0x02145E3C, bytes.fromhex('08d0'), bytes.fromhex('c046')),
    'ov9_2_field_to_camp_fade': (2, 0x0214C9B6, bytes.fromhex('0822'), bytes.fromhex('0122')),
    'ov9_2_field_fade_in': (2, 0x02148E80, bytes.fromhex('0822'), bytes.fromhex('0122')),
    'ov9_0_camp_fade_in': (0, 0x0213F104, bytes.fromhex('0f22'), bytes.fromhex('0122')),
    'ov9_0_camp_to_field_fade': (0, 0x02149504, bytes.fromhex('0f22'), bytes.fromhex('0122')),
}

# OV9_2 -1 fallback distance checks (vanilla `movs r0, #0x19; lsls r0, r0, #4` = 400)
OV9_FALLBACK_DIST_SITES: dict[str, tuple[int, int, bytes]] = {
    'ov9_2_sym_dist_x': (2, 0x02142670, bytes.fromhex('19200001')),
    'ov9_2_sym_dist_y': (2, 0x02142680, bytes.fromhex('19200001')),
    'ov9_2_sym_dist_z': (2, 0x02142690, bytes.fromhex('19200001')),
}


def draw_distance_fixed_point(multiplier: float) -> tuple[int, int]:
    """Return (mul, shift) for `(dist * mul) >> shift` with `mul <= 255` (`movs` imm8)."""
    if not (1.0 < multiplier <= 8.0):
        raise ValueError(f'enemy_draw_distance_multiplier must be in (1.0, 8.0], got {multiplier}')
    for shift in (7, 6, 5):
        mul = round(multiplier * (1 << shift))
        if mul <= 255:
            return (max(mul, (1 << shift) + 1), shift)
    return (255, 5)


def encode_fallback_dist_4b(multiplier: float) -> bytes:
    """Encode `movs r0, #imm8; lsls r0, r0, #shift` for `round(400 * multiplier)` (clamped <= 0x7FFF)."""
    target = min(round(400.0 * multiplier), 0x7FFF)
    best_err = 10**9
    best_pair = (0x19, 4)
    for shift in range(8):
        imm = round(target / (1 << shift))
        if 1 <= imm <= 255:
            val = imm << shift
            if val <= 0x7FFF:
                err = abs(val - target)
                if err < best_err:
                    best_err = err
                    best_pair = (imm, shift)
                    if err == 0:
                        break
    imm, shift = best_pair
    return struct.pack('<HH', 0x2000 | imm, (shift << 6))


def field_b_speed_fixed_point(percent: int) -> tuple[int, int]:
    """Return (multiplier, shift) implementing `(r0 * mul) >> shift` for `+(percent)%` speed.

    - `percent == 100`: returns `(2, 0)` -> exact `lsls r0, r0, #1` (2.00x).
    - `1 <= percent <= 99`: Q7 fixed-point (`shift = 7`, `mul in 129..255`, fits in `movs r1, #imm8`).
    - `101 <= percent <= 200`: Q6 fixed-point (`shift = 6`, `mul in 129..192`, fits in `movs r1, #imm8`).
    """
    if percent == 100:
        return (2, 0)
    if 1 <= percent <= 99:
        mul = round((100 + percent) * 128 / 100)
        return (min(max(mul, 129), 255), 7)
    if 101 <= percent <= 200:
        mul = round((100 + percent) * 64 / 100)
        return (min(max(mul, 129), 255), 6)
    raise ValueError(f'field_b_speed_percent must be 1..200, got {percent}')


def select_arm9_hooks(options: PatchOptions) -> dict[str, tuple[int, bytes, str]]:
    """Return the subset of ARM9 hook sites enabled by `options`."""
    out: dict[str, tuple[int, bytes, str]] = {}
    if options.needs_clock_hook:
        out['clock_step'] = HOOK_SITES['clock_step']
    return out


def select_ov9_hooks(options: PatchOptions) -> dict[str, tuple[int, int, bytes, str]]:
    """Return the subset of OV9 overlay hook sites enabled by `options`."""
    out: dict[str, tuple[int, int, bytes, str]] = {}
    if options.enemy_draw_distance_enabled:
        out['ov9_2_sym_spawn_dist'] = OV9_HOOK_SITES['ov9_2_sym_spawn_dist']
        out['ov9_2_sym_cull_respawn'] = OV9_HOOK_SITES['ov9_2_sym_cull_respawn']
    if options.field_b_speed:
        for k in (
            'ov9_2_player_b_speed',
            'ov9_2_sym_speed_a',
            'ov9_2_sym_speed_b',
            'ov9_2_sym_speed_c',
            'ov9_2_lava_dmg_scale',
        ):
            out[k] = OV9_HOOK_SITES[k]
    return out


def select_arm9_patches(options: PatchOptions) -> dict[str, tuple[int, bytes, bytes]]:
    """Return the subset of surgical ARM9 patches enabled by `options`."""
    out: dict[str, tuple[int, bytes, bytes]] = {}
    if options.fast_menus_and_fades:
        for k in (
            'fade_start_4x',
            'fade_start_if_diff_4x',
            'blend_fade_start_4x',
            'menu_slide_class1_fast',
            'menu_slide_class2_fast',
        ):
            out[k] = FAST_MENU_PATCHES[k]
    if options.fast_loading_60fps:
        for k in ('async_load_budget_640kb', 'split_load_chunk_320kb'):
            out[k] = FAST_MENU_PATCHES[k]
    if options.needs_itcm:
        out['itcm_arena_lo_end'] = FAST_MENU_PATCHES['itcm_arena_lo_end']
    return out


def select_ov9_patches(options: PatchOptions) -> dict[str, tuple[int, int, bytes, bytes]]:
    """Return the subset of surgical OV9 overlay patches enabled by `options`."""
    out: dict[str, tuple[int, int, bytes, bytes]] = {}
    if options.fast_loading_60fps:
        for k in (
            'ov9_4_dtor1_keep_640kb',
            'ov9_4_dtor2_keep_640kb',
            'ov9_2_warp_no_se1_wait',
            'ov9_2_warp_no_se2_wait',
        ):
            out[k] = OVERLAY_PATCHES[k]
    if options.field_b_speed:
        for k in (
            'ov9_2_b_no_slow_walk',
            'ov9_2_player_spd_pre',
            'ov9_2_player_spd_post',
            'ov9_2_lava_dmg_call',
            'ov9_2_lava_dmg_pre',
            'ov9_2_lava_dmg_post',
            'ov9_2_player_substep_col',
        ):
            out[k] = OVERLAY_PATCHES[k]
    if options.enemy_draw_distance_enabled:
        patched_4b = encode_fallback_dist_4b(options.enemy_draw_distance_multiplier)
        for k, (ov_id, vaddr, orig_4b) in OV9_FALLBACK_DIST_SITES.items():
            out[k] = (ov_id, vaddr, orig_4b, patched_4b)
    if options.fast_menus_and_fades:
        for k in (
            'ov9_2_field_to_camp_fade',
            'ov9_2_field_fade_in',
            'ov9_0_camp_fade_in',
            'ov9_0_camp_to_field_fade',
        ):
            out[k] = OVERLAY_PATCHES[k]
    return out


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

    def subs_imm8(self, rn: int, imm8: int) -> None:
        self.emit16(0x3800 | (rn << 8) | (imm8 & 0xFF))

    def lsls_imm(self, rd: int, rs: int, imm5: int) -> None:
        self.emit16(0x0000 | ((imm5 & 0x1F) << 6) | (rs << 3) | rd)

    def lsrs_imm(self, rd: int, rs: int, imm5: int) -> None:
        assert 1 <= imm5 <= 31
        self.emit16(0x0800 | ((imm5 & 0x1F) << 6) | (rs << 3) | rd)

    def asrs_imm(self, rd: int, rs: int, imm5: int) -> None:
        self.emit16(0x1000 | ((imm5 & 0x1F) << 6) | (rs << 3) | rd)

    def tst(self, rn: int, rm: int) -> None:
        self.emit16(0x4200 | (rm << 3) | rn)

    def muls(self, rd: int, rm: int) -> None:
        self.emit16(0x4340 | ((rm & 0x7) << 3) | (rd & 0x7))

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

    def ldr_sp(self, rd: int, imm_bytes: int) -> None:
        assert imm_bytes % 4 == 0 and 0 <= imm_bytes <= 1020
        self.emit16(0x9800 | (rd << 8) | (imm_bytes >> 2))

    def bl_abs(self, target: int) -> None:
        self.buf += encode_thumb_bl(self.pc, target)

    def bl(self, lbl: str) -> None:
        self.fixups.append(('bl', len(self.buf), (0, lbl)))
        self.buf += b'\x00\xf0\x00\xf8'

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
            elif kind == 'bl':
                _, lbl = info
                target = self.labels[lbl]
                src_pc = self.base + pos
                self.buf[pos : pos + 4] = encode_thumb_bl(src_pc, target)

        assert len(self.buf) <= total_size, (
            f'Payload too large: {len(self.buf):#x} > {total_size:#x}'
        )
        self.buf += b'\x00' * (total_size - len(self.buf))
        return bytes(self.buf)


def build_itcm_patch(
    options: PatchOptions | None = None,
) -> tuple[int, int, bytes, dict[str, int]]:
    """Assemble the ITCM Autoload Entry 2 binary according to `options`.

    Memory layout:
      RAM  = 0x01FFDE00
      SIZE = 0x00000108 (264 bytes code + literal pool; leaves 8B headroom before ARM7)
      BSS  = 0x00000000 (zero static RAM needed)
    """
    if options is None:
        options = PatchOptions()

    a = ThumbAsm(ITCM_PATCH_BASE)

    if options.needs_clock_hook:
        a.label('fast_60fps_hook')
        a.push((1 << 4) | (1 << 5) | (1 << 6), lr=True)  # push {r4, r5, r6, lr} (8-byte stack align)

        # 1. Load app* from g_app (0x02121C8C); bail to 30fps if NULL
        a.ldr_lit(0, 0x02121C8C)
        a.ldr_imm(4, 0, 0)                               # r4 = app*
        a.cmp_imm(4, 0)
        a.beq('normal_30fps')

        # 2. Read hardware REG_KEYINPUT (0x04000130, active low)
        a.ldr_lit(1, 0x04000130)
        a.ldrh_imm(1, 1, 0)                              # r1 = REG_KEYINPUT

        # 3. Check app->active_scene ([r4 + 0x68])
        a.ldr_imm(3, 4, 0x68)                            # r3 = app->active_scene
        a.cmp_imm(3, 0)
        a.beq('check_guards' if options.fast_loading_60fps else 'normal_30fps')

        # 4. Dispatch by app->scene_id ([r4 + 0x6C])
        a.ldr_imm(0, 4, 0x6C)                            # r0 = app->scene_id
        if options.fast_loading_60fps:
            a.cmp_imm(0, 2)
            a.beq('scene_field')
        if options.battle_r_60fps:
            a.cmp_imm(0, 3)
            a.beq('scene_battle')
        if options.fast_loading_60fps:
            a.cmp_imm(0, 7)
            a.beq('scene_camp')
            a.cmp_imm(0, 14)
            a.bne('normal_30fps')

            a.label('scene_camp')
            a.ldr_imm(2, 3, 0x34)                        # r2 = active_scene->state
            a.ldr_lit(0, 0x00155CC0)                     # Camp init/load/fade-in: 0x155CC0..0x155CC4
            a.subs_reg(0, 2, 0)
            a.cmp_imm(0, 4)
            a.bls('check_guards')
            a.subs_imm8(0, 0xFF)                         # Camp exit/fade-out: 0x155DEF..0x155DF1
            a.subs_imm8(0, 0x30)                         # (0x155DEF - 0x155CC0 == 0x12F == 0xFF + 0x30)
            a.cmp_imm(0, 2)
            a.bls('check_guards')
            a.b('normal_30fps')

            a.label('scene_field')
            a.ldr_imm(2, 3, 0x34)                        # r2 = active_scene->state
            a.ldr_lit(0, 0x00124F80)                     # Field init/load/fade-in: 0x124F80..0x124F83
            a.subs_reg(0, 2, 0)
            a.cmp_imm(0, 3)
            a.bls('check_guards')
            a.subs_imm8(0, 0x64)                         # Field exit/fade-out: 0x124FE4..0x124FE7
            a.cmp_imm(0, 3)                              # (0x124FE4 - 0x124F80 == 0x64)
            a.bls('check_guards')
            a.b('normal_30fps')                          # Active Field stays rock-solid 30 FPS!
        else:
            a.b('normal_30fps')

        if options.battle_r_60fps:
            a.label('scene_battle')
            a.lsrs_imm(2, 1, 9)                          # C = bit 8 of REG_KEYINPUT (R button, active-low)
            a.bhs('normal_30fps')                        # C == 1 => R not held

        # 5. Safety guards: soft-reset combo (L+R+START+SELECT = 0x030C) & Wireless
        a.label('check_guards')
        a.ldr_lit(2, 0x0000030C)
        a.tst(1, 2)
        a.beq('normal_30fps')

        a.bl_abs(0x020A3A80)                             # IsWirelessActive() (queries singleton directly)
        a.cmp_imm(0, 0)
        a.bne('normal_30fps')

        # --- NATIVE 60 FPS FRAME CLOCK STEP (+1 VBlank, preserving vanilla <= 1 modes) ---
        a.label('do_60fps')
        a.ldr_lit(4, 0x0212F84C)                         # r4 = &g_clock
        a.ldr_imm(5, 4, 0x14)                            # r5 = original vblanks_per_frame
        a.cmp_imm(5, 1)
        a.bls('normal_30fps')                            # already <= 1 (vanilla 60 FPS) -> untouched!
        a.movs_imm(0, 1)
        a.str_imm(0, 4, 0x14)                            # vblanks_per_frame = 1 (60 Hz)
        a.bl_abs(0x0207C0AC)                             # Clock_StepFrame()
        a.str_imm(5, 4, 0x14)                            # restore exact original vblanks_per_frame
        a.pop((1 << 4) | (1 << 5) | (1 << 6), pc=True)

        # --- VANILLA 30 FPS FRAME CLOCK STEP (+2 VBlanks) ---
        a.label('normal_30fps')
        a.bl_abs(0x0207C0AC)                             # Vanilla Clock_StepFrame()
        a.label('done')
        a.pop((1 << 4) | (1 << 5) | (1 << 6), pc=True)

    if options.enemy_draw_distance_enabled:
        # --- CONFIGURABLE READ-TIME SYMBOL DRAW DISTANCE (VANILLA RESPAWN) ---
        # Scales positive draw_dist by `enemy_draw_distance_multiplier` at read time
        # without mutating SymbolInfo in RAM or save data. Defeated enemies (`state == 8`)
        # bypass scaling completely so respawn timers stay 100% vanilla at any multiplier!
        d_mul, d_shift = draw_distance_fixed_point(options.enemy_draw_distance_multiplier)

        # Hooked at OV9_2 @ 0x02142606: replaces `movs r0, #0x30; ldrsh r1, [r5, r0]`.
        # Live outputs: r0 (= 0x30 for `subs r0, #0x31`), r1 (= effective dist). r2, r3 dead.
        a.label('sym_dist_cull')
        a.push(0, lr=True)                               # push {lr}
        a.movs_imm(0, 0x30)
        a.ldrsh_reg(2, 5, 0)                             # r2 = (s16)[symbol_info + 0x30]
        a.ldr_imm(3, 5, 0x28)                            # r3 = symbol_info->state
        a.cmp_imm(3, 8)                                  # defeated enemy waiting to respawn?
        a.beq('sdc_done')                                # keep exact vanilla respawn radius!
        a.bl('scale_pos_r2')
        a.label('sdc_done')
        a.adds_imm3(1, 2, 0)                             # r1 = r2 (r0 still == 0x30)
        a.pop(0, pc=True)

        # Hooked at OV9_2 @ 0x021420FC: replaces `movs r1, #0x30; ldrsh r2, [r2, r1]`.
        # Live outputs: r0 (untouched dx), r1 (= 0x30), r2 (= scaled dist). r3 dead.
        a.label('sym_dist_spawn')
        a.movs_imm(1, 0x30)
        a.ldrsh_reg(2, 2, 1)                             # r2 = (s16)[symbol_info + 0x30]
        # falls straight through to scale_pos_r2!

        a.label('scale_pos_r2')
        a.cmp_imm(2, 0)
        a.ble('spr2_ret')                                # preserve -1 (unlimited) & <= 0
        a.movs_imm(3, d_mul)
        a.muls(2, 3)                                     # r2 * d_mul (max 32767 * 255 = 8.3M, no overflow)
        a.asrs_imm(2, 2, d_shift)                        # >> d_shift
        a.ldr_lit(3, 0x00007FFF)                         # s16 max positive clamp
        a.cmp_reg(2, 3)
        a.bls('spr2_ret')
        a.adds_imm3(2, 3, 0)                             # r2 = 0x7FFF
        a.label('spr2_ret')
        a.bx_lr()

    if options.field_b_speed:
        # --- SYNCED FIELD MOVEMENT SPEED (HOLD B AT ROCK-SOLID 30 FPS) ---
        # Scales Player + Vehicles (0x02144BFA) AND all 3 Enemy Symbol movement paths
        # (0x02144E26, 0x021455F4, 0x02145D7C) identically by +(field_b_speed_percent)%
        # while holding B in active free-roam Field (`state == 0x00124F84` and no event active).
        a.label('field_sym_spd_a')
        a.ldr_sp(0, 0x28)                                # r0 = [caller_sp + 0x28] (speed)
        a.lsls_imm(0, 0, 10)                             # r0 <<= 10
        a.b('scale_field_speed')

        a.label('field_sym_spd_b')
        a.adds_imm3(3, 2, 0)                             # r3 = r2
        a.lsls_imm(0, 0, 10)                             # r0 <<= 10
        a.b('scale_field_speed')

        a.label('field_sym_spd_c')
        a.lsls_imm(2, 2, 4)                              # r2 = 0x230
        a.lsls_imm(0, 0, 8)                              # r0 <<= 8 (falls through!)

        a.label('scale_field_speed')
        a.push((1 << 1) | (1 << 2), lr=True)             # leaf function; preserves r1..r7
        a.ldr_lit(1, 0x04000130)                         # REG_KEYINPUT (shared literal)
        a.ldrh_imm(1, 1, 0)
        a.lsrs_imm(2, 1, 2)                              # C = bit 1 of REG_KEYINPUT (B button, active-low)
        a.bhs('sfs_ret')                                 # C == 1 => B not held -> 1.0x
        a.ldr_lit(2, 0x0000030C)                         # soft-reset mask (shared literal)
        a.tst(1, 2)
        a.beq('sfs_ret')                                 # soft-reset held -> 1.0x
        a.ldr_lit(1, 0x02121C8C)                         # g_app (shared literal; non-NULL inside OV9_2)
        a.ldr_imm(1, 1, 0)
        a.ldr_imm(1, 1, 0x68)                            # active_scene (CSceneField, non-NULL inside OV9_2)
        a.ldr_imm(1, 1, 0x34)                            # active_scene->state
        a.ldr_lit(2, 0x00124F80)                         # shared literal
        a.adds_imm3(2, 2, 4)                             # r2 = 0x00124F84 (active free-roam Field)
        a.cmp_reg(1, 2)
        a.bne('sfs_ret')                                 # init/exit/menu/shop/fade -> 1.0x
        a.ldr_lit(1, 0x02125220)                         # *(u32*)(0x0212521C + 4) = event bitset ptr
        a.ldr_imm(1, 1, 0)
        a.ldr_imm(1, 1, 0)                               # bitset[0]
        a.lsrs_imm(1, 1, 1)                              # C = bit 0 (event/dialogue active)
        a.bhs('sfs_ret')                                 # C == 1 => cutscene/dialogue active -> 1.0x
        mul, shift = field_b_speed_fixed_point(options.field_b_speed_percent)
        if shift == 0:
            a.lsls_imm(0, 0, 1)                          # exact 2.0x (+100%)
        else:
            a.movs_imm(1, mul)                           # fixed-point numerator (e.g. 166/128 = 1.297x for +30%)
            a.muls(0, 1)                                 # r0 = r0 * mul (no overflow; speed <= 0x4000)
            a.asrs_imm(0, 0, shift)                      # r0 >>= shift (preserves sign)
        a.label('sfs_ret')
        a.pop((1 << 1) | (1 << 2), pc=True)

    a.label('_code_end')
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
    addr_to_lbl = {addr: name for name, addr in labels.items() if not name.startswith('_')}
    code_end = labels.get('_code_end', patch_base + patch_size)
    code_bytes = payload[: code_end - patch_base]
    for ins in md.disasm(code_bytes, patch_base):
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
    return '\n'.join(lines)
