"""Self-contained Thumb-1 assembler and ITCM Hold-R Battle 2x Speed payload."""

from __future__ import annotations

import struct

ITCM_PATCH_BASE = 0x01FFDE00
ITCM_PATCH_SIZE = 0x100
ITCM_PATCH_BSS_SIZE = 0x10
SKIP_3D_FLAG_ADDR = 0x01FFDF00  # First byte of Entry 2 BSS (auto-zeroed by NitroSDK _start)

# Expected original bytes at the three ARM9 Thumb hook sites (EN v2.12).
HOOK_SITES: dict[str, tuple[int, bytes, str]] = {
    'main_loop': (0x02014650, bytes.fromhex('e5f794f8'), 'battle_2x_update_hook'),
    'send_dl': (0x020BD3D2, bytes.fromhex('051c0120'), 'hook_send_dl'),
    'buffer_op': (0x020BD442, bytes.fromhex('051c1e48'), 'hook_buffer_op'),
}

# Surgical ARM9 patches for faster menus, fades, and loading:
#   - Fade::Start (0x02042c48) & Fade::StartIfDifferent (0x02042c9e):
#       `lsls r0, r2, #0xc` (1.0x) -> `lsls r0, r2, #0xa` (4x faster smooth fade)
#   - BlendFade::Start (0x02042e60):
#       `lsls r0, r3, #0xc` (1.0x) -> `lsls r0, r3, #0xa` (4x faster smooth blend fade)
#   - Sliding Menu Window Class #1 (0x020a3b7c) & Class #2 (0x020a42b0):
#       `movs r0, #4` (4-frame slide) -> `movs r0, #1` (1-frame snappy open/close)
#   - Async File Streaming Budget (0x0210ae38):
#       `0x00002800` (10 KB/frame throttle!) -> `0x00080000` (512 KB/frame = 51x higher,
#       eliminating 10-60 wasted VBlank frames + fragmented SD reads on map/menu loads!)
FAST_MENU_PATCHES: dict[str, tuple[int, bytes, bytes]] = {
    'fade_start_4x': (0x02042C48, bytes.fromhex('1003'), bytes.fromhex('9002')),
    'fade_start_if_diff_4x': (0x02042C9E, bytes.fromhex('1003'), bytes.fromhex('9002')),
    'blend_fade_start_4x': (0x02042E60, bytes.fromhex('1803'), bytes.fromhex('9802')),
    'menu_slide_class1_fast': (0x020A3B7C, bytes.fromhex('0420'), bytes.fromhex('0120')),
    'menu_slide_class2_fast': (0x020A42B0, bytes.fromhex('0420'), bytes.fromhex('0120')),
    'async_load_budget_512kb': (0x0210AE38, bytes.fromhex('00280000'), bytes.fromhex('00000800')),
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

    def mov_lo(self, rd: int, rs: int) -> None:
        self.emit16(0x1C00 | (rs << 3) | rd)  # adds rd, rs, #0

    def movs_imm(self, rd: int, imm8: int) -> None:
        self.emit16(0x2000 | (rd << 8) | (imm8 & 0xFF))

    def cmp_imm(self, rn: int, imm8: int) -> None:
        self.emit16(0x2800 | (rn << 8) | (imm8 & 0xFF))

    def subs_imm8(self, rd: int, imm8: int) -> None:
        self.emit16(0x3800 | (rd << 8) | (imm8 & 0xFF))

    def adds_imm3(self, rd: int, rn: int, imm3: int) -> None:
        self.emit16(0x1C00 | ((imm3 & 7) << 6) | (rn << 3) | rd)

    def subs_imm3(self, rd: int, rn: int, imm3: int) -> None:
        self.emit16(0x1E00 | ((imm3 & 7) << 6) | (rn << 3) | rd)

    def eors(self, rd: int, rm: int) -> None:
        self.emit16(0x4040 | (rm << 3) | rd)

    def lsls_imm(self, rd: int, rs: int, imm5: int) -> None:
        self.emit16(0x0000 | ((imm5 & 0x1F) << 6) | (rs << 3) | rd)

    def tst(self, rn: int, rm: int) -> None:
        self.emit16(0x4200 | (rm << 3) | rn)

    def ldr_imm(self, rd: int, rb: int, imm_bytes: int) -> None:
        assert imm_bytes % 4 == 0 and 0 <= imm_bytes <= 124
        self.emit16(0x6800 | ((imm_bytes >> 2) << 6) | (rb << 3) | rd)

    def ldr_reg(self, rd: int, rb: int, ro: int) -> None:
        self.emit16(0x5800 | (ro << 6) | (rb << 3) | rd)

    def ldrh_imm(self, rd: int, rb: int, imm_bytes: int = 0) -> None:
        assert imm_bytes % 2 == 0 and 0 <= imm_bytes <= 62
        self.emit16(0x8800 | ((imm_bytes >> 1) << 6) | (rb << 3) | rd)

    def ldrb_imm(self, rd: int, rb: int, imm_bytes: int = 0) -> None:
        assert 0 <= imm_bytes <= 31
        self.emit16(0x7800 | (imm_bytes << 6) | (rb << 3) | rd)

    def strb_imm(self, rs: int, rb: int, imm_bytes: int = 0) -> None:
        assert 0 <= imm_bytes <= 31
        self.emit16(0x7000 | (imm_bytes << 6) | (rb << 3) | rs)

    def blx_reg(self, rm: int) -> None:
        self.emit16(0x4780 | (rm << 3))

    def bx_lr(self) -> None:
        self.emit16(0x4770)

    def bl_abs(self, target: int) -> None:
        self.buf += encode_thumb_bl(self.pc, target)

    def b_cond(self, cond: int, lbl: str) -> None:
        self.fixups.append(('bcond', len(self.buf), (cond, lbl)))
        self.emit16(0xD000 | (cond << 8))

    def beq(self, lbl: str) -> None:
        self.b_cond(0x0, lbl)

    def bne(self, lbl: str) -> None:
        self.b_cond(0x1, lbl)

    def bls(self, lbl: str) -> None:
        self.b_cond(0x9, lbl)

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
    """Assemble the ITCM Autoload Entry 2 binary for Hold-R Battle 2.5x Speed.

    Memory layout:
      RAM  = 0x01FFDE00
      SIZE = 0x00000100 (256 bytes code + literal pool)
      BSS  = 0x00000010 (auto-zeroed at boot):
             0x01FFDF00 = g_skip_3d_draw (u8)
             0x01FFDF01 = g_turbo_toggle (u8, alternates 2 vs 3 ticks/frame -> 2.5x avg)
    """
    a = ThumbAsm(ITCM_PATCH_BASE)

    # ------------------------------------------------------------------
    # 1. battle_2x_update_hook(r0 = app*)
    #    Called from ARM9 @ 0x02014650 (replaces `bl #0x01ff977c`)
    #    When holding R in Battle: alternates 3 ticks (2 headless + 1 drawn)
    #    and 2 ticks (1 headless + 1 drawn) per VBlank => exact 2.5x speed!
    # ------------------------------------------------------------------
    a.label('battle_2x_update_hook')
    a.push((1 << 4) | (1 << 5) | (1 << 6), lr=True)  # push {r4, r5, r6, lr}
    a.mov_lo(4, 0)                                   # r4 = app*

    # Active only in Battle scene (OV9_1, scene_id == 3)
    a.ldr_imm(1, 4, 0x6C)                            # r1 = app->scene_id
    a.cmp_imm(1, 3)
    a.bne('normal_1x')

    # Check hardware R button held: REG_KEYINPUT (0x04000130) bit 8 == 0
    a.ldr_lit(1, 0x04000130)
    a.ldrh_imm(1, 1, 0)                              # r1 = REG_KEYINPUT (active low)
    a.movs_imm(2, 1)
    a.lsls_imm(2, 2, 8)                              # r2 = 0x0100 (R)
    a.tst(1, 2)
    a.bne('normal_1x')                               # bit 8 == 1 => R not held

    # Disable if soft-reset combo (L+R+START+SELECT = 0x030C) is held
    a.ldr_lit(2, 0x030C)
    a.tst(1, 2)
    a.beq('normal_1x')

    # Disable during Wireless / Multiplayer ([app + 0x130] -> 0x020a3a80() != 0)
    a.movs_imm(0, 0x13)
    a.lsls_imm(0, 0, 4)                              # 0x130
    a.ldr_reg(0, 4, 0)                               # r0 = app->wireless_mgr
    a.cmp_imm(0, 0)
    a.beq('do_2_5x')
    a.bl_abs(0x020A3A80)                             # IsWirelessActive()
    a.cmp_imm(0, 0)
    a.bne('normal_1x')

    a.label('do_2_5x')
    # Compute headless tick count: toggle ^= 1; r6 = 1 + toggle (alternates 2 and 1 -> 2.5x avg)
    a.ldr_lit(5, SKIP_3D_FLAG_ADDR)
    a.ldrb_imm(6, 5, 1)                              # r6 = g_turbo_toggle
    a.movs_imm(1, 1)
    a.eors(6, 1)                                     # toggle ^= 1
    a.strb_imm(6, 5, 1)                              # save g_turbo_toggle
    a.adds_imm3(6, 6, 1)                             # r6 = 2 or 1 headless ticks

    a.label('headless_tick')
    # --- HEADLESS TICK: advance logic/animations/scripts with 3D polygons suppressed ---
    a.movs_imm(1, 1)
    a.strb_imm(1, 5, 0)                              # g_skip_3d_draw = 1

    a.mov_lo(0, 4)
    a.bl_abs(0x01FF977C)                             # Headless SceneTree::UpdateAll(app*)

    a.movs_imm(1, 0)
    a.strb_imm(1, 5, 0)                              # g_skip_3d_draw = 0

    # Drain headless tick's 2D OAM sprite queue so final tick submits clean single-frame sprites
    a.bl_abs(0x02067570)                             # OAM_Mgr*
    a.ldr_imm(1, 0, 0)
    a.ldr_imm(1, 1, 0x3C)                            # OAM_Mgr::PostUpdate
    a.blx_reg(1)

    # Flush any matrix commands buffered in RAM during the headless tick
    a.bl_abs(0x020BD374)                             # NNS_G3dGeFlushBuffer()

    # Wait for GXSTAT busy bit (0x04000600 bit 27) to clear
    a.ldr_lit(2, 0x04000600)
    a.movs_imm(0, 2)
    a.lsls_imm(0, 0, 0x1A)                           # 0x08000000
    a.label('wait_gx')
    a.ldr_imm(1, 2, 0)
    a.tst(1, 0)
    a.bne('wait_gx')

    # Run per-frame 3D reset (G3X_Reset + G3X_ResetMtxStack + DISP3DCNT/ClearColor/Fog/Toon)
    # without calling Init3D (0x02022bac), which would invoke G3X_Init + NNS_G3dGlbInit
    # and wipe 3D texturing/camera/lights (causing a white screen)!
    a.bl_abs(0x02022C2C)                             # BeginFrame3D() = (app + 0xfc)->vtable[+0x10]()

    # Run per-tick engine updates (deliberately skipping InputManager & SoundDriver!)
    a.bl_abs(0x01FFA25C)                             # Deferred message queue flush
    a.bl_abs(0x01FFB150)                             # Global 32-slot frame timer decrement
    a.mov_lo(0, 4)
    a.bl_abs(0x02014CBC)                             # app->vtable[+0xd4]() (event/task queue)

    # Ensure active scene still exists (in case headless tick exited battle)
    a.ldr_imm(0, 4, 0x68)                            # r0 = app->active_scene
    a.cmp_imm(0, 0)
    a.beq('done')

    a.subs_imm3(6, 6, 1)
    a.bne('headless_tick')

    # --- FINAL RENDERED TICK (or normal 1x frame): full update + normal 3D/2D rendering ---
    a.label('normal_1x')
    a.mov_lo(0, 4)
    a.bl_abs(0x01FF977C)                             # SceneTree::UpdateAll(app*)

    a.label('done')
    a.pop((1 << 4) | (1 << 5) | (1 << 6), pc=True)   # pop {r4, r5, r6, pc}

    # ------------------------------------------------------------------
    # 2. hook_send_dl (replaces 0x020bd3d2..0x020bd3d5 inside NNS_G3dGeSendDL)
    #    At entry: {r3, r4, r5, lr} already pushed; r0=src, r1=sz; r2 is scratch.
    # ------------------------------------------------------------------
    a.align4()
    a.label('hook_send_dl')
    a.ldr_lit(2, SKIP_3D_FLAG_ADDR)
    a.ldrb_imm(2, 2, 0)
    a.cmp_imm(2, 0)
    a.bne('skip_dl')
    a.mov_lo(5, 0)                            # displaced: adds r5, r0, #0
    a.movs_imm(0, 1)                          # displaced: movs r0, #1
    a.bx_lr()                                 # return to 0x020bd3d6
    a.label('skip_dl')
    a.pop((1 << 3) | (1 << 4) | (1 << 5), pc=True)

    # ------------------------------------------------------------------
    # 3. hook_buffer_op (replaces 0x020bd442..0x020bd445 inside NNS_G3dGeBufferOP_N)
    #    At entry: {r3..r7, lr} already pushed; r0=op, r1=args, r2=num; r3 is scratch.
    # ------------------------------------------------------------------
    a.align4()
    a.label('hook_buffer_op')
    a.ldr_lit(3, SKIP_3D_FLAG_ADDR)
    a.ldrb_imm(3, 3, 0)
    a.cmp_imm(3, 0)
    a.beq('normal_op')
    # Suppress geometry opcodes: BEGIN_VTXS (0x40), END_VTXS (0x41), COLOR..PLTT_BASE (0x20..0x2B)
    a.cmp_imm(0, 0x40)
    a.beq('skip_op')
    a.cmp_imm(0, 0x41)
    a.beq('skip_op')
    a.mov_lo(3, 0)
    a.subs_imm8(3, 0x20)
    a.cmp_imm(3, 0x0B)
    a.bls('skip_op')
    a.label('normal_op')
    a.mov_lo(5, 0)                            # displaced: adds r5, r0, #0
    a.ldr_lit(0, 0x02134BAC)                  # displaced: ldr r0, [pc, #0x78] (=0x02134bac)
    a.bx_lr()                                 # return to 0x020bd446
    a.label('skip_op')
    a.pop((1 << 3) | (1 << 4) | (1 << 5) | (1 << 6) | (1 << 7), pc=True)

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
    for fn_lbl, end_lbl in [
        ('battle_2x_update_hook', 'done'),
        ('hook_send_dl', 'skip_dl'),
        ('hook_buffer_op', 'skip_op'),
    ]:
        start = labels[fn_lbl]
        lines.append(f'<{fn_lbl} @ {start:#x}>:')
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
            if ins.mnemonic == 'pop' and 'pc' in ins.op_str and ins.address >= labels[end_lbl]:
                break
    return '\n'.join(lines)
