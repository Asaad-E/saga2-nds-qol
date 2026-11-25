"""Self-contained Thumb-1 assembler and ITCM Native 60 FPS Fast-Forward payload."""

from __future__ import annotations

import struct

ITCM_PATCH_BASE = 0x01FFDE00
ITCM_PATCH_SIZE = 0x100
ITCM_PATCH_BSS_SIZE = 0x0  # Native 60 FPS unlock needs zero static BSS!

# Single ARM9 Thumb hook site (EN v2.12):
#   0x02000d3a: `bl #0x0207c0ac` (Clock_StepFrame — ONLY caller in entire ROM!)
#   SaGa 2 natively runs at 30 FPS (vblanks_per_frame = 2 at 0x02000cfc).
#   Stepping 1 VBlank instead of 2 runs the entire engine at native 60 FPS (2.0x)
#   with zero 2D UI glitches, zero 3D model flicker, 1x BGM, and exact play-time clock!
HOOK_SITES: dict[str, tuple[int, bytes, str]] = {
    'clock_step': (0x02000D3A, bytes.fromhex('7bf0b7f9'), 'fast_60fps_hook'),
}

# Surgical ARM9 patches for faster menus, fades, and file loading:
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
FAST_MENU_PATCHES: dict[str, tuple[int, bytes, bytes]] = {
    'fade_start_4x': (0x02042C48, bytes.fromhex('1003'), bytes.fromhex('9002')),
    'fade_start_if_diff_4x': (0x02042C9E, bytes.fromhex('1003'), bytes.fromhex('9002')),
    'blend_fade_start_4x': (0x02042E60, bytes.fromhex('1803'), bytes.fromhex('9802')),
    'menu_slide_class1_fast': (0x020A3B7C, bytes.fromhex('0420'), bytes.fromhex('0120')),
    'menu_slide_class2_fast': (0x020A42B0, bytes.fromhex('0420'), bytes.fromhex('0120')),
    'async_load_budget_640kb': (0x0210AE38, bytes.fromhex('00280000'), bytes.fromhex('00000a00')),
    'split_load_chunk_320kb': (0x02073C3C, bytes.fromhex('8902'), bytes.fromhex('0904')),
}

# Surgical Overlay (OV9) patches (applied in-place to uncompressed overlay files):
#   - OV9_4 (Title Screen destructors @ 0x0214337c & 0x0214340c):
#       Vanilla title destructors overwrite *(0x0210AE38) back to `0x0A << 10` (10 KB/tick)
#       the moment you load your save! Changing `lsls r1, r1, #0xa` -> `#0x10` writes
#       `0x0A << 16` = 640 KB/tick so fast async loading persists throughout gameplay.
#   - OV9_2 (Field house/map transition @ 0x0214c9f4 & 0x0214ca02):
#       Vanilla field warp stalls on a black screen waiting for door/stairs sound effects
#       (`0x0204405c`) to finish playing before even beginning to load the next map.
#       NOP-ing the two SE-wait branches starts loading immediately while ARM7 finishes the SE.
OVERLAY_PATCHES: dict[str, tuple[int, int, bytes, bytes]] = {
    'ov9_4_dtor1_keep_640kb': (4, 0x0214337C, bytes.fromhex('8902'), bytes.fromhex('0904')),
    'ov9_4_dtor2_keep_640kb': (4, 0x0214340C, bytes.fromhex('8902'), bytes.fromhex('0904')),
    'ov9_2_warp_no_se1_wait': (2, 0x0214C9F4, bytes.fromhex('3bd0'), bytes.fromhex('c046')),
    'ov9_2_warp_no_se2_wait': (2, 0x0214CA02, bytes.fromhex('34d0'), bytes.fromhex('c046')),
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

    def adds_reg(self, rd: int, rn: int, rm: int) -> None:
        self.emit16(0x1800 | (rm << 6) | (rn << 3) | rd)

    def subs_reg(self, rd: int, rn: int, rm: int) -> None:
        self.emit16(0x1A00 | (rm << 6) | (rn << 3) | rd)

    def lsls_imm(self, rd: int, rs: int, imm5: int) -> None:
        self.emit16(0x0000 | ((imm5 & 0x1F) << 6) | (rs << 3) | rd)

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

    def ldrh_imm(self, rd: int, rb: int, imm_bytes: int = 0) -> None:
        assert imm_bytes % 2 == 0 and 0 <= imm_bytes <= 62
        self.emit16(0x8800 | ((imm_bytes >> 1) << 6) | (rb << 3) | rd)

    def bl_abs(self, target: int) -> None:
        self.buf += encode_thumb_bl(self.pc, target)

    def b_cond(self, cond: int, lbl: str) -> None:
        self.fixups.append(('bcond', len(self.buf), (cond, lbl)))
        self.emit16(0xD000 | (cond << 8))

    def beq(self, lbl: str) -> None:
        self.b_cond(0x0, lbl)

    def bne(self, lbl: str) -> None:
        self.b_cond(0x1, lbl)

    def bhs(self, lbl: str) -> None:
        self.b_cond(0x2, lbl)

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

        assert len(self.buf) <= total_size, (
            f'Payload too large: {len(self.buf):#x} > {total_size:#x}'
        )
        self.buf += b'\x00' * (total_size - len(self.buf))
        return bytes(self.buf)


def build_itcm_patch() -> tuple[int, int, bytes, dict[str, int]]:
    """Assemble the ITCM Autoload Entry 2 binary for Native 60 FPS Fast-Forward.

    Memory layout:
      RAM  = 0x01FFDE00
      SIZE = 0x00000100 (256 bytes code + literal pool)
      BSS  = 0x00000000 (zero static RAM needed)

    Hooked at ARM9 @ 0x02000d3a (replaces `bl #0x0207c0ac`, Clock_StepFrame).
    Unlocks native 60 FPS (1 VBlank/frame instead of 2 = exact 2.0x speed) when:
      1. Scene transition is in progress (app->active_scene == NULL), OR
      2. Async file streaming is active (g_async_active_count != 0), OR
      3. Both screens are fully faded to pure black (0x8010) or pure white (0x4010), OR
      4. Player holds R in Battle (scene_id == 3, excluding L+R+START+SELECT soft-reset).
    Always falls back to vanilla 30 FPS during Wireless / Multiplayer.
    """
    a = ThumbAsm(ITCM_PATCH_BASE)

    a.label('fast_60fps_hook')
    a.push((1 << 4), lr=True)                        # push {r4, lr}

    # 1. Load app* from g_app (0x02121C8C); bail to 30fps if NULL
    a.ldr_lit(0, 0x02121C8C)
    a.ldr_imm(4, 0, 0)                               # r4 = app*
    a.cmp_imm(4, 0)
    a.beq('normal_30fps')

    # 2. Disable during Wireless / Multiplayer ([app + 0x130] -> 0x020A3A80() != 0)
    a.movs_imm(0, 0x13)
    a.lsls_imm(0, 0, 4)                              # 0x130
    a.ldr_reg(0, 4, 0)                               # r0 = app->wireless_mgr
    a.cmp_imm(0, 0)
    a.beq('check_triggers')
    a.bl_abs(0x020A3A80)                             # IsWirelessActive(wireless_mgr*)
    a.cmp_imm(0, 0)
    a.bne('normal_30fps')

    a.label('check_triggers')
    # 3a. Auto-60fps during scene transition (app->active_scene == NULL)
    a.ldr_imm(0, 4, 0x68)                            # r0 = app->active_scene
    a.cmp_imm(0, 0)
    a.beq('do_60fps')

    # 3b. Auto-60fps while async files are actively streaming (g_async_active_count != 0)
    a.ldr_lit(0, 0x0212F830)
    a.ldr_imm(0, 0, 0)
    a.cmp_imm(0, 0)
    a.bne('do_60fps')

    # 3c. Auto-60fps when BOTH screens are pure black (0x8010) or pure white (0x4010)
    #     Main MASTER_BRIGHT shadow = 0x02126524 + 0x82 = 0x021265A6
    #     Sub  MASTER_BRIGHT shadow = 0x02126524 + 0xC4 + 0x82 = 0x0212666A
    a.ldr_lit(0, 0x021265A6)
    a.ldrh_imm(1, 0, 0)                              # r1 = main screen bright
    a.ldr_lit(0, 0x0212666A)
    a.ldrh_imm(2, 0, 0)                              # r2 = sub screen bright
    a.cmp_reg(1, 2)
    a.bne('check_battle_r')
    a.ldr_lit(0, 0x00008010)                         # pure black (-16)
    a.cmp_reg(1, 0)
    a.beq('do_60fps')
    a.ldr_lit(0, 0x00004010)                         # pure white (+16)
    a.cmp_reg(1, 0)
    a.beq('do_60fps')

    a.label('check_battle_r')
    # 3d. Hold-R in Battle (OV9_1, scene_id == 3)
    a.ldr_imm(1, 4, 0x6C)                            # r1 = app->scene_id
    a.cmp_imm(1, 3)
    a.bne('normal_30fps')

    # Check hardware R button held: REG_KEYINPUT (0x04000130) bit 8 == 0
    a.ldr_lit(1, 0x04000130)
    a.ldrh_imm(1, 1, 0)                              # r1 = REG_KEYINPUT (active low)
    a.movs_imm(2, 1)
    a.lsls_imm(2, 2, 8)                              # r2 = 0x0100 (R)
    a.tst(1, 2)
    a.bne('normal_30fps')                            # bit 8 == 1 => R not held

    # Disable if soft-reset combo (L+R+START+SELECT = 0x030C) is held
    a.ldr_lit(2, 0x0000030C)
    a.tst(1, 2)
    a.beq('normal_30fps')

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
    start = labels['fast_60fps_hook']
    end_lbl = labels['done']
    lines.append(f'<fast_60fps_hook @ {start:#x}>:')
    for ins in md.disasm(payload[start - patch_base :], start):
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
        if ins.mnemonic == 'pop' and 'pc' in ins.op_str and ins.address >= end_lbl:
            break
    return '\n'.join(lines)
