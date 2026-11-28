#!/usr/bin/env python3
"""Independent verifier for patched SaGa 2 (NDS) ROMs and xdelta3 patches.

Usage:
    python scripts/verify_rom.py <source_en_v2.12.nds> <patched.nds> [--xdelta <patch.xdelta>]
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

# Allow running directly as `python scripts/verify_rom.py` from repo root
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from patcher.battle_2x_asm import (
    FAST_MENU_PATCHES,
    HOOK_SITES,
    ITCM_PATCH_BASE,
    ITCM_PATCH_BSS_SIZE,
    ITCM_PATCH_SIZE,
    OV9_HOOK_SITES,
    OVERLAY_PATCHES,
)
from patcher.nitrofs import (
    crc16_nds,
    measure_px,
    parse_dcpb,
    parse_dmst_full,
    parse_dngc,
    parse_msb,
    parse_nftr,
    parse_nitrofs,
)
from patcher.translation_fixes import (
    ARM9_TEXT_PATCHES,
    DCPB_SLOT_FIXES,
    DMST_TEXT_FIXES,
    DNGC_FIXES,
    DOUBLE_DOT_RE,
    MAX_DMST_LINE_PX,
    MSB_SLOT_FIXES,
    OV9_TEXT_PATCHES,
    _dialogue_slots,
    measure_dialogue_line_px,
)
from patcher.tutorial_fix import MAX_DIALOGUE_LINE_PX, MAX_SUB_HELP_PX, MAX_SUB_S1_PX

EXPECTED_TUTORIAL_FILES = {
    'data/event/tutorial_sub_help.bin',
    'data/event/tutorial_sub_msg.bin',
    'data/msg/tutorial.mst',
}


def verify(src_path: Path, out_path: Path, xdelta_path: Path | None = None) -> None:
    src = src_path.read_bytes()
    out = out_path.read_bytes()

    # 1. NDS Header & CRC16
    hdr_crc = struct.unpack_from('<H', out, 0x15E)[0]
    calc_crc = crc16_nds(out[:0x15E])
    assert hdr_crc == calc_crc, f'Header CRC16 mismatch: {hdr_crc:#06x} != {calc_crc:#06x}'
    used_sz = struct.unpack_from('<I', out, 0x80)[0]
    assert used_sz == len(out), f'Header used_rom_size mismatch: {used_sz:#x} != {len(out):#x}'
    cap_byte = out[0x14]
    cart_capacity = (128 * 1024) << cap_byte
    assert len(out) <= cart_capacity, (
        f'Patched ROM ({len(out):#x}) exceeds header cartridge capacity ({cart_capacity:#x})!'
    )

    # 2. ARM9 / Footer / ARM7 / FNT / OV9 / FAT integrity
    arm9_off, _, arm9_ram, arm9_size = struct.unpack_from('<IIII', out, 0x20)
    src_arm9_size = struct.unpack_from('<I', src, 0x2C)[0]
    arm7_off, _, _, arm7_size = struct.unpack_from('<IIII', out, 0x30)
    assert src[arm7_off : arm7_off + arm7_size] == out[arm7_off : arm7_off + arm7_size], 'ARM7 modified!'

    fnt_off, fnt_sz, fat_off, fat_sz = struct.unpack_from('<IIII', out, 0x40)
    assert src[fnt_off : fnt_off + fnt_sz] == out[fnt_off : fnt_off + fnt_sz], 'FNT modified!'

    old_ov9_off, ov9_sz = struct.unpack_from('<II', src, 0x50)
    new_ov9_off, new_ov9_sz = struct.unpack_from('<II', out, 0x50)
    assert ov9_sz == new_ov9_sz, 'OV9 table size changed!'
    assert src[old_ov9_off : old_ov9_off + ov9_sz] == out[new_ov9_off : new_ov9_off + ov9_sz], 'OV9 table data mismatch!'

    assert arm9_off + arm9_size + 0x18 <= arm7_off, 'Expanded ARM9 collides with ARM7!'
    assert (
        out[arm9_off + arm9_size : arm9_off + arm9_size + 0x18]
        == src[arm9_off + src_arm9_size : arm9_off + src_arm9_size + 0x18]
    ), 'ARM9 nitrocode footer mismatch!'

    files, _, _ = parse_nitrofs(out)
    fid_to_name = {fid: name for name, (fid, _, _) in files.items()}
    changed_fids = [
        fid
        for fid in range(fat_sz // 8)
        if struct.unpack_from('<II', src, fat_off + fid * 8)
        != struct.unpack_from('<II', out, fat_off + fid * 8)
    ]
    changed_names = {fid_to_name[fid] for fid in changed_fids}
    allowed_names = (
        EXPECTED_TUTORIAL_FILES
        | set(DCPB_SLOT_FIXES)
        | set(MSB_SLOT_FIXES)
        | set(DNGC_FIXES)
        | {k for k in files if k.endswith('.mst') and k != 'data/msg/tutorial.mst'}
    )
    unexpected = changed_names - allowed_names
    assert not unexpected, f'Unexpected FAT changes: {sorted(unexpected)}'
    required = EXPECTED_TUTORIAL_FILES | set(DCPB_SLOT_FIXES) | set(MSB_SLOT_FIXES) | set(DNGC_FIXES) | set(DMST_TEXT_FIXES)
    missing = required - changed_names
    assert not missing, f'Expected patched files missing from FAT diff: {sorted(missing)}'
    print(f'[OK] NDS Header, CRC16, capacity, ARM7, FNT, OV9, ARM9 footer, and FAT diff ({len(changed_fids)} files) verified.')

    # 3. NitroSDK Autoload Table
    arm9 = out[arm9_off : arm9_off + arm9_size]
    al_s, al_e, al_data = struct.unpack_from('<III', arm9, 0xB9C)
    cur = al_data - arm9_ram
    entries = []
    for off in range(al_s - arm9_ram, al_e - arm9_ram, 12):
        dst, sz, bss = struct.unpack_from('<III', arm9, off)
        entries.append((dst, sz, bss, cur))
        cur += sz
    assert len(entries) == 3 and cur == al_s - arm9_ram, f'Autoload layout error: {entries}'
    assert entries[2][:3] == (ITCM_PATCH_BASE, ITCM_PATCH_SIZE, ITCM_PATCH_BSS_SIZE), (
        f'Unexpected Entry 2 autoload descriptor: {entries[2]}'
    )
    print('[OK] NitroSDK 3-entry autoload table verified:')
    for i, (dst, sz, bss, src_off) in enumerate(entries):
        print(f'     Entry {i}: dst={dst:#010x} sz={sz:#x} bss={bss:#x} src_off={src_off:#x}')

    # 4. Verify fast-menu, loading & hardcoded ARM9 text patches
    for name, (vaddr, _, expected_patched) in {**FAST_MENU_PATCHES, **ARM9_TEXT_PATCHES}.items():
        off = vaddr - arm9_ram
        actual = arm9[off : off + len(expected_patched)]
        assert actual == expected_patched, (
            f'ARM9 patch {name!r} @ {vaddr:#x} mismatch: got {actual.hex()}, expected {expected_patched.hex()}'
        )
    print(
        f'[OK] All {len(FAST_MENU_PATCHES)} speed/loading + {len(ARM9_TEXT_PATCHES)} '
        f'hardcoded-text ARM9 patches verified.'
    )

    # 4b. Verify in-place OV9 overlay patches (speed + hardcoded text)
    ov9_entries: dict[int, tuple[int, int, int, int]] = {}
    for i in range(new_ov9_sz // 32):
        ov_id, ram_addr, ram_sz, _, _, _, fid, flags = struct.unpack_from('<IIIIIIII', out, new_ov9_off + i * 32)
        f_start, _ = struct.unpack_from('<II', out, fat_off + fid * 8)
        ov9_entries[ov_id] = (ram_addr, ram_sz, f_start, flags)

    for name, (ov_id, vaddr, _, expected_patched) in {**OVERLAY_PATCHES, **OV9_TEXT_PATCHES}.items():
        ram_addr, _, f_start, flags = ov9_entries[ov_id]
        assert flags == 0
        rom_pos = f_start + (vaddr - ram_addr)
        actual = out[rom_pos : rom_pos + len(expected_patched)]
        assert actual == expected_patched, (
            f'Overlay patch {name!r} (OV9_{ov_id} @ {vaddr:#x}) mismatch: '
            f'got {actual.hex()}, expected {expected_patched.hex()}'
        )
    print(
        f'[OK] All {len(OVERLAY_PATCHES)} speed + {len(OV9_TEXT_PATCHES)} '
        f'hardcoded-text OV9 overlay patches verified.'
    )

    try:
        from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

        md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        print('[OK] Patched ARM9 & OV9 hook sites:')
        for name, (vaddr, _, _) in HOOK_SITES.items():
            off = vaddr - arm9_ram
            ins = next(md.disasm(arm9[off : off + 4], vaddr))
            print(f'     ARM9  {name:26s} @ {ins.address:#010x}: {ins.mnemonic} {ins.op_str}')
        for name, (ov_id, vaddr, _, _) in OV9_HOOK_SITES.items():
            ram_addr, _, f_start, _ = ov9_entries[ov_id]
            rom_pos = f_start + (vaddr - ram_addr)
            ins = next(md.disasm(out[rom_pos : rom_pos + 4], vaddr))
            print(f'     OV9_{ov_id} {name:26s} @ {ins.address:#010x}: {ins.mnemonic} {ins.op_str}')
    except ImportError:
        print('[INFO] Skipping hook disassembly (capstone not installed).')

    # 5. Read back Tutorial NPC text files and check pixel widths
    def read_nfs(name: str) -> bytes:
        _, off, sz = files[name]
        return out[off : off + sz]

    sys_f = parse_nftr(read_nfs('data/font/system.NFTR'))
    iwa_f = parse_nftr(read_nfs('data/font/iwa_min.NFTR'))
    sh = parse_dngc(read_nfs('data/event/tutorial_sub_help.bin'))
    sm = parse_dngc(read_nfs('data/event/tutorial_sub_msg.bin'))

    max_s1 = max(measure_px(s1, sys_f, 1) for s1, _ in sh)
    max_s2h = max(measure_px(s2, sys_f, 1) for _, s2 in sh)
    max_msg = max(
        measure_px(ln, iwa_f, 1)
        for _, s2 in sm
        for pg in s2.split('\\p')
        for ln in pg.split('\\n')
    )
    max_lines = max(len(pg.split('\\n')) for _, s2 in sm for pg in s2.split('\\p'))
    assert max_s1 <= MAX_SUB_S1_PX
    assert max_s2h <= MAX_SUB_HELP_PX
    assert max_msg <= MAX_DIALOGUE_LINE_PX
    assert max_lines <= 2
    print(
        f'[OK] Tutorial pixel widths verified: S1<={max_s1}px, '
        f'HelpBar<={max_s2h}px, Dialogue<={max_msg}px, Lines/Page<={max_lines}.'
    )

    # 5b. Read back and exhaustively verify ALL translation fixes across DCPB, MSB, DNGC, and DMST
    for fname, slot_map in DCPB_SLOT_FIXES.items():
        _, strs, _ = parse_dcpb(read_nfs(fname))
        for slot_idx, (_, expected_fixed) in slot_map.items():
            actual = strs[slot_idx].rstrip(b'\x00').decode('cp932')
            assert actual == expected_fixed, (
                f'Patched DCPB {fname} str#{slot_idx} mismatch: got {actual!r}, expected {expected_fixed!r}'
            )

    for fname, slot_map in MSB_SLOT_FIXES.items():
        strs, _ = parse_msb(read_nfs(fname))
        for slot_idx, (_, expected_fixed) in slot_map.items():
            actual = strs[slot_idx].rstrip(b'\x00').decode('cp932')
            assert actual == expected_fixed, (
                f'Patched MSB {fname} #{slot_idx} mismatch: got {actual!r}, expected {expected_fixed!r}'
            )

    for fname, edits in DNGC_FIXES.items():
        ents = parse_dngc(read_nfs(fname))
        for entry_idx, field_idx, old_sub, new_sub in edits:
            val = ents[entry_idx][field_idx]
            assert new_sub in val and (old_sub in new_sub or old_sub not in val), (
                f'Patched DNGC {fname} #{entry_idx}.s{field_idx + 1} failed: {val!r}'
            )
            assert not DOUBLE_DOT_RE.search(val), (
                f'Double dot remains in {fname} #{entry_idx}.s{field_idx + 1}: {val!r}'
            )

    max_dmst_w = 0
    max_dmst_l = 0
    checked_dmst_slots = 0
    for fname in sorted(files):
        if not fname.endswith('.mst') or fname == 'data/msg/tutorial.mst':
            continue
        entries = parse_dmst_full(read_nfs(fname))
        for idx, subs in enumerate(entries):
            for s_i in _dialogue_slots(len(subs)):
                txt = subs[s_i].rstrip(b'\x00').decode('cp932')
                if not txt or txt == 'deleted message':
                    continue
                checked_dmst_slots += 1
                assert '(主人公名）' not in txt, f'Broken tag remains in {fname} #{idx}.sub{s_i}'
                assert not re.search(r'\\[^np]', txt), f'Bad escape remains in {fname} #{idx}.sub{s_i}: {txt!r}'
                assert not DOUBLE_DOT_RE.search(txt), f'Double dot remains in {fname} #{idx}.sub{s_i}: {txt!r}'
                for pg in txt.split('\\p'):
                    lines = pg.split('\\n')
                    max_dmst_l = max(max_dmst_l, len(lines))
                    assert len(lines) <= 2, f'{fname} #{idx}.sub{s_i} has >2 lines: {pg!r}'
                    for ln in lines:
                        w = measure_dialogue_line_px(ln, iwa_f)
                        max_dmst_w = max(max_dmst_w, w)
                        assert w <= MAX_DMST_LINE_PX, f'{fname} #{idx}.sub{s_i} overflows ({w}px): {ln!r}'

    w02 = parse_dmst_full(read_nfs('data/msg/world_002.mst'))
    assert w02[45][0].decode('cp932') == 'Relic "Ice Crystal" obtained!', f'world_002 #45 wrong: {w02[45][0]!r}'
    print(
        f'[OK] All translation fixes verified across {len(DCPB_SLOT_FIXES)} scripts, '
        f'{len(DNGC_FIXES)} DNGC tables, {len(MSB_SLOT_FIXES)} MSB, and {checked_dmst_slots} DMST dialogue slots '
        f'(max line={max_dmst_w}px <= {MAX_DMST_LINE_PX}px, max lines/page={max_dmst_l}, 0 bad escapes/tags).'
    )

    # 6. Optional xdelta3 round-trip check
    if xdelta_path is not None:
        xdelta_bin = shutil.which('xdelta3')
        assert xdelta_bin is not None, 'xdelta3 not found on PATH!'
        with tempfile.TemporaryDirectory() as tmpdir:
            rebuilt = Path(tmpdir) / 'rebuilt.nds'
            res = subprocess.run(
                [xdelta_bin, '-d', '-s', str(src_path), str(xdelta_path), str(rebuilt)],
                capture_output=True,
                text=True,
                check=False,
            )
            assert res.returncode == 0, f'xdelta3 decode failed: {res.stderr}'
            h_out = hashlib.sha256(out).hexdigest()
            h_reb = hashlib.sha256(rebuilt.read_bytes()).hexdigest()
            assert h_out == h_reb, f'xdelta3 SHA-256 mismatch: {h_out} != {h_reb}'
            print(f'[OK] xdelta3 round-trip SHA-256 verified identical: {h_out}')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Verify a patched SaGa 2 (NDS) ROM and optional xdelta3 patch.')
    parser.add_argument('source_rom', type=Path, help='Original Crimson Nocturnal EN v2.12 .nds ROM.')
    parser.add_argument('patched_rom', type=Path, help='Patched .nds ROM to verify.')
    parser.add_argument('--xdelta', type=Path, default=None, help='Optional .xdelta patch to round-trip verify.')
    args = parser.parse_args(argv)
    verify(args.source_rom.resolve(), args.patched_rom.resolve(), args.xdelta.resolve() if args.xdelta else None)
    print('\nALL VERIFICATION CHECKS PASSED.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
