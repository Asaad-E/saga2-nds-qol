#!/usr/bin/env python3
"""CLI builder for SaGa 2 (NDS, EN v2.12) — Tutorial Text Fix + Hold-R Battle 2x Speed.

Usage:
    python -m patcher.build <source_en_v2.12.nds> -o <output.nds> [--xdelta <patch.xdelta>] [--disasm]
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

from .battle_2x_asm import (
    FAST_MENU_PATCHES,
    HOOK_SITES,
    ITCM_PATCH_BSS_SIZE,
    OV9_HOOK_SITES,
    OVERLAY_PATCHES,
    build_itcm_patch,
    encode_thumb_bl,
    format_disassembly,
)
from .nitrofs import crc16_nds, parse_nftr, parse_nitrofs
from .translation_fixes import (
    ARM9_TEXT_PATCHES,
    OV9_TEXT_PATCHES,
    fix_translation_bugs,
)
from .tutorial_fix import fix_tutorial_texts

EXPECTED_ARM9_OFF = 0x4000
EXPECTED_ARM9_RAM = 0x02000000
EXPECTED_ARM9_SIZE = 0x1274CC
EXPECTED_AL_LIST_START = 0x1274B4
EXPECTED_AL_LIST_END = 0x1274CC


def _pad512(buf: bytearray) -> None:
    rem = len(buf) % 0x200
    if rem:
        buf += b'\xFF' * (0x200 - rem)


def patch_rom_bytes(
    src_rom: bytes,
    *,
    show_disasm: bool = False,
    verbose: bool = True,
) -> bytes:
    """Apply both Tutorial Text fixes and Hold-R Battle 2x Speed to EN v2.12 ROM bytes."""
    rom = bytearray(src_rom)
    files, fat_off, _ = parse_nitrofs(rom)

    def read_nfs(name: str) -> bytes:
        _, off, sz = files[name]
        return bytes(rom[off : off + sz])

    sys_font = parse_nftr(read_nfs('data/font/system.NFTR'))
    iwa_font = parse_nftr(read_nfs('data/font/iwa_min.NFTR'))

    # 1. Fix and pixel-verify all Tutorial NPC text files
    if verbose:
        print('[1/4] Fixing and pixel-verifying all Tutorial NPC texts...')
    patched_files, _, _ = fix_tutorial_texts(bytes(rom), files, sys_font, iwa_font)
    if verbose:
        for k, v in patched_files.items():
            print(f'  {k}: {files[k][2]} -> {len(v)} bytes (OK)')

    # 2. Apply full EN v2.12 translation bug fixes (scripts, DMST overflows, typos, terminology)
    if verbose:
        print('\n[2/4] Applying verified EN v2.12 translation bug fixes...')
    tx_files, tx_stats = fix_translation_bugs(bytes(rom), files, iwa_font)
    overlap = set(patched_files) & set(tx_files)
    assert not overlap, f'Unexpected file overlap between tutorial_fix and translation_fixes: {overlap}'
    patched_files.update(tx_files)
    if verbose:
        print(
            f'  Patched {len(tx_files)} NitroFS files '
            f"(DCPB={tx_stats['dcpb_files']} [{tx_stats['dcpb_slots']} slots], "
            f"MSB={tx_stats['msb_files']}, "
            f"DNGC={tx_stats['dngc_files']} [{tx_stats['dngc_edits']} edits], "
            f"DMST={tx_stats['dmst_files']} [{tx_stats['dmst_text_edits']} text edits, "
            f"{tx_stats['dmst_ellipsis_edits']} ellipses, "
            f"{tx_stats['dmst_pages_rewrapped']} pages re-wrapped])"
        )

    # 3. Assemble ITCM Native 60 FPS & 2x Symbol Draw Distance payload
    if verbose:
        print(
            '\n[3/4] Assembling ITCM payload '
            '(Hold R in Battle / Hold B in Field -> 60 FPS, 2x enemy draw distance)...'
        )
    patch_base, patch_size, payload, labels = build_itcm_patch()
    if verbose:
        lbl_str = ', '.join(f'{k}={v:#x}' for k, v in labels.items())
        print(f'  ITCM payload @ {patch_base:#x} ({patch_size:#x} bytes), labels: {lbl_str}')
    if show_disasm:
        print('\n--- Disassembly of assembled ITCM payload ---')
        print(format_disassembly(patch_base, patch_size, payload, labels))

    # 4. Patch ARM9, overlays, relocate OV9 table, and append updated NitroFS files
    if verbose:
        print('\n[4/4] Patching ARM9, overlays, relocating OV9 table, and updating NitroFS FAT...')
    arm9_off, _, arm9_ram, arm9_size = struct.unpack_from('<IIII', rom, 0x20)
    arm7_off = struct.unpack_from('<I', rom, 0x30)[0]
    ov9_off, ov9_size = struct.unpack_from('<II', rom, 0x50)

    if (arm9_off, arm9_ram, arm9_size) != (EXPECTED_ARM9_OFF, EXPECTED_ARM9_RAM, EXPECTED_ARM9_SIZE):
        raise ValueError(
            'Input ROM does not match Crimson Nocturnal EN v2.12 ARM9 layout '
            f'(got off={arm9_off:#x}, ram={arm9_ram:#x}, size={arm9_size:#x}; '
            f'expected off={EXPECTED_ARM9_OFF:#x}, ram={EXPECTED_ARM9_RAM:#x}, size={EXPECTED_ARM9_SIZE:#x}).'
        )

    arm9 = bytearray(rom[arm9_off : arm9_off + arm9_size])
    arm9_footer = bytes(rom[arm9_off + arm9_size : arm9_off + arm9_size + 0x18])
    assert arm9_footer[:4] == b'\x21\x06\xc0\xde', f'Unexpected ARM9 footer: {arm9_footer.hex()}'
    ov9_table = bytes(rom[ov9_off : ov9_off + ov9_size])

    # Verify original bytes at each hook site before writing Thumb BLs
    for name, (vaddr, expected_bytes, target_label) in HOOK_SITES.items():
        off = vaddr - arm9_ram
        actual = bytes(arm9[off : off + 4])
        if actual != expected_bytes:
            raise ValueError(
                f'Unexpected bytes at hook {name!r} ({vaddr:#x}): '
                f'got {actual.hex()}, expected {expected_bytes.hex()}'
            )
        arm9[off : off + 4] = encode_thumb_bl(vaddr, labels[target_label])

    # Apply 4x faster menu open/close, screen fade, and hardcoded ARM9 text patches
    for name, (vaddr, expected_bytes, patched_bytes) in {**FAST_MENU_PATCHES, **ARM9_TEXT_PATCHES}.items():
        off = vaddr - arm9_ram
        n = len(expected_bytes)
        assert len(patched_bytes) == n, f'ARM9 patch {name!r} length mismatch: {len(patched_bytes)} != {n}'
        actual = bytes(arm9[off : off + n])
        if actual != expected_bytes:
            raise ValueError(
                f'Unexpected bytes at ARM9 patch {name!r} ({vaddr:#x}): '
                f'got {actual.hex()}, expected {expected_bytes.hex()}'
            )
        arm9[off : off + n] = patched_bytes
        if verbose:
            print(f'  ARM9 patch      {name:24s} @ {vaddr:#010x}: ({n}B OK)')

    # Apply surgical in-place overlay (OV9) patches (speed + hardcoded text)
    ov9_entries: dict[int, tuple[int, int, int, int]] = {}
    for i in range(ov9_size // 32):
        ov_id, ram_addr, ram_sz, _, _, _, fid, flags = struct.unpack_from('<IIIIIIII', ov9_table, i * 32)
        f_start, f_end = struct.unpack_from('<II', rom, fat_off + fid * 8)
        ov9_entries[ov_id] = (ram_addr, ram_sz, f_start, flags)

    for name, (ov_id, vaddr, expected_bytes, target_label) in OV9_HOOK_SITES.items():
        ram_addr, ram_sz, f_start, flags = ov9_entries[ov_id]
        assert flags == 0, f'OV9_{ov_id} is unexpectedly compressed (flags={flags:#x})!'
        off = vaddr - ram_addr
        assert 0 <= off and off + 4 <= ram_sz, f'Overlay hook {name!r} out of range in OV9_{ov_id}'
        rom_pos = f_start + off
        actual = bytes(rom[rom_pos : rom_pos + 4])
        if actual != expected_bytes:
            raise ValueError(
                f'Unexpected bytes at overlay hook {name!r} (OV9_{ov_id} @ {vaddr:#x}): '
                f'got {actual.hex()}, expected {expected_bytes.hex()}'
            )
        rom[rom_pos : rom_pos + 4] = encode_thumb_bl(vaddr, labels[target_label])
        if verbose:
            print(f'  Overlay hook    {name:24s} @ OV9_{ov_id}:{vaddr:#010x} -> {labels[target_label]:#010x}')

    for name, (ov_id, vaddr, expected_bytes, patched_bytes) in {**OVERLAY_PATCHES, **OV9_TEXT_PATCHES}.items():
        ram_addr, ram_sz, f_start, flags = ov9_entries[ov_id]
        assert flags == 0, f'OV9_{ov_id} is unexpectedly compressed (flags={flags:#x})!'
        off = vaddr - ram_addr
        n = len(expected_bytes)
        assert len(patched_bytes) == n, f'OV9 patch {name!r} length mismatch: {len(patched_bytes)} != {n}'
        assert 0 <= off and off + n <= ram_sz, f'Overlay patch {name!r} out of range in OV9_{ov_id}'
        rom_pos = f_start + off
        actual = bytes(rom[rom_pos : rom_pos + n])
        if actual != expected_bytes:
            raise ValueError(
                f'Unexpected bytes at overlay patch {name!r} (OV9_{ov_id} @ {vaddr:#x}): '
                f'got {actual.hex()}, expected {expected_bytes.hex()}'
            )
        rom[rom_pos : rom_pos + n] = patched_bytes
        if verbose:
            print(f'  Overlay patch   {name:24s} @ OV9_{ov_id}:{vaddr:#010x}: ({n}B OK)')

    # Append ITCM payload + 3-entry autoload table (preserving original ITCM & DTCM entries)
    mp_list = struct.unpack_from('<II', arm9, 0xB9C)
    assert mp_list == (arm9_ram + EXPECTED_AL_LIST_START, arm9_ram + EXPECTED_AL_LIST_END), (
        f'Unexpected moduleParams autoload list: {tuple(hex(x) for x in mp_list)}'
    )
    old_al_entries = bytes(arm9[EXPECTED_AL_LIST_START:EXPECTED_AL_LIST_END])
    new_al_entry = struct.pack('<III', patch_base, patch_size, ITCM_PATCH_BSS_SIZE)

    new_arm9 = bytearray(arm9[:EXPECTED_AL_LIST_START])
    new_arm9 += payload
    new_al_list_off = len(new_arm9)
    new_arm9 += old_al_entries + new_al_entry
    new_al_list_end = len(new_arm9)

    struct.pack_into('<II', new_arm9, 0xB9C, arm9_ram + new_al_list_off, arm9_ram + new_al_list_end)
    new_arm9_size = len(new_arm9)
    assert arm9_off + new_arm9_size + len(arm9_footer) <= arm7_off, (
        f'Expanded ARM9 ({arm9_off + new_arm9_size + len(arm9_footer):#x}) '
        f'would collide with ARM7 ({arm7_off:#x})!'
    )

    rom[arm9_off : arm9_off + new_arm9_size] = new_arm9
    rom[arm9_off + new_arm9_size : arm9_off + new_arm9_size + len(arm9_footer)] = arm9_footer
    gap_start = arm9_off + new_arm9_size + len(arm9_footer)
    rom[gap_start:arm7_off] = b'\x00' * (arm7_off - gap_start)
    struct.pack_into('<I', rom, 0x2C, new_arm9_size)

    # Relocate OV9 table and append patched tutorial files on 512-byte boundaries
    _pad512(rom)
    new_ov9_off = len(rom)
    rom += ov9_table
    struct.pack_into('<I', rom, 0x50, new_ov9_off)

    for fname, fdata in patched_files.items():
        _pad512(rom)
        fid = files[fname][0]
        fstart = len(rom)
        rom += fdata
        fend = len(rom)
        struct.pack_into('<II', rom, fat_off + fid * 8, fstart, fend)
        if verbose:
            print(f'  FAT[{fid:4d}] {fname} -> {fstart:#x}..{fend:#x} ({len(fdata)} bytes)')

    # Update used ROM size (0x80) and recompute Header CRC16 (0x15E)
    struct.pack_into('<I', rom, 0x80, len(rom))
    new_hdr_crc = crc16_nds(bytes(rom[:0x15E]))
    struct.pack_into('<H', rom, 0x15E, new_hdr_crc)

    if verbose:
        print(f'  New ARM9 size: {new_arm9_size:#x} (footer @ {arm9_off + new_arm9_size:#x}, ARM7 @ {arm7_off:#x})')
        print(f'  New OV9 table: {new_ov9_off:#x} ({ov9_size:#x} bytes)')
        print(f'  New ROM size:  {len(rom):#x} ({len(rom):,} bytes)')
        print(f'  Header CRC16:  {new_hdr_crc:#06x}')

    return bytes(rom)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            'Patch SaGa 2 (NDS, Crimson Nocturnal EN v2.12) to fix all Tutorial NPC text '
            'overflows and add Hold-R Battle 2x Speed (without skipping animations).'
        )
    )
    parser.add_argument('input_rom', type=Path, help='Path to the source EN v2.12 .nds ROM (never modified).')
    parser.add_argument('-o', '--output', type=Path, required=True, help='Path to write the patched .nds ROM.')
    parser.add_argument('--xdelta', type=Path, default=None, help='Optional path to also generate an xdelta3 patch.')
    parser.add_argument('--disasm', action='store_true', help='Print Capstone Thumb disassembly of the ITCM payload.')
    args = parser.parse_args(argv)

    src_path = args.input_rom.resolve()
    out_path = args.output.resolve()
    if src_path == out_path:
        parser.error('Output path must be different from input ROM path to avoid overwriting the source ROM.')

    print(f'Reading source ROM: {src_path}')
    src_bytes = src_path.read_bytes()
    patched_bytes = patch_rom_bytes(src_bytes, show_disasm=args.disasm, verbose=True)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(patched_bytes)
    print(f'\nWrote patched ROM: {out_path}')

    if args.xdelta is not None:
        xd_path = args.xdelta.resolve()
        xd_path.parent.mkdir(parents=True, exist_ok=True)
        if xd_path.exists():
            xd_path.unlink()
        xdelta_bin = shutil.which('xdelta3')
        if xdelta_bin is None:
            print('Warning: xdelta3 executable not found on PATH; skipping .xdelta generation.', file=sys.stderr)
        else:
            res = subprocess.run(
                [xdelta_bin, '-e', '-s', str(src_path), str(out_path), str(xd_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode == 0:
                print(f'Created xdelta3 patch: {xd_path} ({os.path.getsize(xd_path):,} bytes)')
            else:
                print(f'xdelta3 error: {res.stderr}', file=sys.stderr)
                return 1

    print('\nDone! All assertions passed.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
