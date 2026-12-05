#!/usr/bin/env python3
"""CLI builder for SaGa 2 (NDS, EN v2.12) — Configurable QoL, Translation & Speed Patcher.

Usage:
    python -m patcher.build                                        # uses patch_config.json
    python -m patcher.build --config my_config.json                # custom JSON config
    python -m patcher.build <source.nds> -o <output.nds> [--config patch_config.json] [--xdelta <patch.xdelta>] [--disasm]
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
    ITCM_PATCH_BSS_SIZE,
    build_itcm_patch,
    draw_distance_fixed_point,
    encode_thumb_bl,
    field_b_speed_fixed_point,
    format_disassembly,
    select_arm9_hooks,
    select_arm9_patches,
    select_ov9_hooks,
    select_ov9_patches,
)
from .config import DEFAULT_CONFIG_FILENAME, PatchConfig, PatchOptions, load_config
from .energy_fix import patch_energy_scripts
from .minimap_fix import MINIMAP_MARK_FILE, patch_minimap_icons
from .nitrofs import crc16_nds, parse_nftr, parse_nitrofs
from .teleport_fix import (
    FINAL_BOSS_ANGLE,
    FINAL_BOSS_MAP_ID,
    FINAL_BOSS_POS,
    FINAL_BOSS_UNLOCK_FLAG,
    TELEPORT_TABLE_FILE,
    patch_teleport_table,
)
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

REPO_ROOT = Path(__file__).resolve().parent.parent


def _pad512(buf: bytearray) -> None:
    rem = len(buf) % 0x200
    if rem:
        buf += b'\xFF' * (0x200 - rem)


def _format_options_summary(options: PatchOptions) -> str:
    mul, shift = field_b_speed_fixed_point(options.field_b_speed_percent)
    ratio = 2.0 if shift == 0 else mul / (1 << shift)
    lines = [
        f'  tutorial_text_fix      : {"ON" if options.tutorial_text_fix else "OFF"}',
        f'  translation_bug_fixes  : {"ON" if options.translation_bug_fixes else "OFF"}',
        f'  battle_r_60fps         : {"ON" if options.battle_r_60fps else "OFF"}',
        (
            f'  field_b_speed          : ON (+{options.field_b_speed_percent}% -> {ratio:.3f}x)'
            if options.field_b_speed
            else '  field_b_speed          : OFF'
        ),
        f'  fast_loading_60fps     : {"ON" if options.fast_loading_60fps else "OFF"}',
        f'  fast_menus_and_fades   : {"ON" if options.fast_menus_and_fades else "OFF"}',
        (
            f'  enemy_draw_distance    : ON ({options.enemy_draw_distance_multiplier:g}x -> '
            f'{draw_distance_fixed_point(options.enemy_draw_distance_multiplier)[0] / (1 << draw_distance_fixed_point(options.enemy_draw_distance_multiplier)[1]):.3f}x, '
            f'vanilla respawn)'
            if options.enemy_draw_distance_enabled
            else '  enemy_draw_distance    : OFF (1.0x vanilla)'
        ),
        (
            f'  minimap_enemy_dot_rad  : {options.minimap_enemy_dot_radius:g} px '
            f'(diameter {options.minimap_enemy_dot_diameter} px)'
            if options.minimap_enemy_dot_enabled
            else '  minimap_enemy_dot_rad  : 4 px (diameter 8 px, vanilla/off)'
        ),
        (
            f'  minimap_energy_icon    : {options.minimap_energy_icon_size}x{options.minimap_energy_icon_size} px '
            f'({round((1 - options.minimap_energy_icon_size / 13) * 100)}% smaller)'
            if options.minimap_energy_icon_enabled
            else '  minimap_energy_icon    : 13x13 px (vanilla/off)'
        ),
        (
            f'  energy_extract_reduce  : -{options.energy_extract_reduction_percent}% wait time'
            if options.energy_extract_enabled
            else '  energy_extract_reduce  : OFF (0% vanilla)'
        ),
        (
            f'  final_boss_teleport    : ON ("The Lowest Floor" -> map#{FINAL_BOSS_MAP_ID}, flag {FINAL_BOSS_UNLOCK_FLAG})'
            if options.final_boss_teleport
            else '  final_boss_teleport    : OFF (vanilla 18 destinations)'
        ),
    ]
    return '\n'.join(lines)


def patch_rom_bytes(
    src_rom: bytes,
    *,
    options: PatchOptions | None = None,
    show_disasm: bool = False,
    verbose: bool = True,
) -> bytes:
    """Apply all enabled patch options to EN v2.12 ROM bytes."""
    if options is None:
        options = PatchOptions()

    rom = bytearray(src_rom)
    files, fat_off, _ = parse_nitrofs(rom)

    def read_nfs(name: str) -> bytes:
        _, off, sz = files[name]
        return bytes(rom[off : off + sz])

    if verbose:
        print('Active patch options:')
        print(_format_options_summary(options))
        print()

    patched_files: dict[str, bytes] = {}
    sys_font = parse_nftr(read_nfs('data/font/system.NFTR')) if options.tutorial_text_fix else None
    iwa_font = (
        parse_nftr(read_nfs('data/font/iwa_min.NFTR'))
        if (options.tutorial_text_fix or options.translation_bug_fixes)
        else None
    )

    # 1. Fix and pixel-verify all Tutorial NPC text files
    if options.tutorial_text_fix:
        if verbose:
            print('[1/4] Fixing and pixel-verifying all Tutorial NPC texts...')
        assert sys_font is not None and iwa_font is not None
        tut_files, _, _ = fix_tutorial_texts(bytes(rom), files, sys_font, iwa_font)
        patched_files.update(tut_files)
        if verbose:
            for k, v in tut_files.items():
                print(f'  {k}: {files[k][2]} -> {len(v)} bytes (OK)')
    elif verbose:
        print('[1/4] Tutorial NPC text fixes: SKIPPED (disabled in config)')

    # 2. Apply full EN v2.12 translation bug fixes (scripts, DMST overflows, typos, terminology)
    if options.translation_bug_fixes:
        if verbose:
            print('\n[2/4] Applying verified EN v2.12 translation bug fixes...')
        assert iwa_font is not None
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
    elif verbose:
        print('\n[2/4] EN v2.12 translation bug fixes: SKIPPED (disabled in config)')

    # 2b. Configurable minimap marker sprites (Eye of Truth enemy dot + Energy Point icon)
    if options.minimap_mark_patched:
        patched_files[MINIMAP_MARK_FILE] = patch_minimap_icons(
            read_nfs(MINIMAP_MARK_FILE),
            enemy_dot_radius=options.minimap_enemy_dot_radius,
            energy_icon_size=options.minimap_energy_icon_size,
        )
        if verbose:
            parts = []
            if options.minimap_enemy_dot_enabled:
                parts.append(
                    f'Cell 15 enemy dot (radius 4 px -> {options.minimap_enemy_dot_radius:g} px, '
                    f'diameter {options.minimap_enemy_dot_diameter} px)'
                )
            if options.minimap_energy_icon_enabled:
                parts.append(
                    f'Cell 6 Energy icon (13x13 -> {options.minimap_energy_icon_size}x{options.minimap_energy_icon_size} px)'
                )
            print(f'\n[2b] Minimap icons: patched {MINIMAP_MARK_FILE} — {"; ".join(parts)}.')

    # 2c. Configurable Energy Point extraction wait-time reduction (30 field scripts, 50 handlers)
    if options.energy_extract_enabled:
        ep_patched, ep_stats = patch_energy_scripts(
            bytes(rom),
            files,
            options.energy_extract_reduction_percent,
            existing_patched=patched_files,
        )
        patched_files.update(ep_patched)
        if verbose:
            print(
                f'\n[2c] Energy Point extraction: shortened {ep_stats["wait_sites"]} waits across '
                f'{ep_stats["handlers"]} handlers in {ep_stats["files"]} field scripts '
                f'(-{options.energy_extract_reduction_percent}%).'
            )

    # 2d. Optional Final Boss ("The Lowest Floor") Teleport destination
    if options.final_boss_teleport:
        patched_files[TELEPORT_TABLE_FILE] = patch_teleport_table(read_nfs(TELEPORT_TABLE_FILE))
        if verbose:
            print(
                f'\n[2d] Final Boss Teleport: added entry #18 ("The Lowest Floor", '
                f'map#{FINAL_BOSS_MAP_ID} pos={FINAL_BOSS_POS} ang={FINAL_BOSS_ANGLE}, '
                f'unlock flag {FINAL_BOSS_UNLOCK_FLAG}) to {TELEPORT_TABLE_FILE}.'
            )

    # 3. Assemble ITCM payload (only if any ITCM-dependent option is enabled)
    patch_base = 0
    patch_size = 0
    payload = b''
    labels: dict[str, int] = {}
    if options.needs_itcm:
        if verbose:
            print('\n[3/4] Assembling ITCM payload for enabled ASM/QoL hooks...')
        patch_base, patch_size, payload, labels = build_itcm_patch(options)
        if verbose:
            used_bytes = len(payload.rstrip(b'\x00'))
            lbl_str = ', '.join(
                f'{k}={v:#x}' for k, v in labels.items() if not k.startswith('_')
            )
            print(f'  ITCM payload @ {patch_base:#x} ({used_bytes}/{patch_size} bytes used), labels: {lbl_str}')
        if show_disasm:
            print('\n--- Disassembly of assembled ITCM payload ---')
            print(format_disassembly(patch_base, patch_size, payload, labels))
    elif verbose:
        print('\n[3/4] ITCM payload: SKIPPED (all ASM/speed/draw-distance options disabled)')

    # 4. Patch ARM9, overlays, relocate OV9 table (if ITCM enabled), and append updated NitroFS files
    if verbose:
        print('\n[4/4] Patching ARM9, overlays, and updating NitroFS FAT...')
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

    # Apply enabled ARM9 BL hooks
    for name, (vaddr, expected_bytes, target_label) in select_arm9_hooks(options).items():
        off = vaddr - arm9_ram
        actual = bytes(arm9[off : off + 4])
        if actual != expected_bytes:
            raise ValueError(
                f'Unexpected bytes at hook {name!r} ({vaddr:#x}): '
                f'got {actual.hex()}, expected {expected_bytes.hex()}'
            )
        arm9[off : off + 4] = encode_thumb_bl(vaddr, labels[target_label])
        if verbose:
            print(f'  ARM9 hook       {name:24s} @ {vaddr:#010x} -> {labels[target_label]:#010x}')

    # Apply enabled surgical ARM9 patches (+ hardcoded ARM9 text patches if enabled)
    arm9_patches = select_arm9_patches(options)
    if options.translation_bug_fixes:
        arm9_patches.update(ARM9_TEXT_PATCHES)
    for name, (vaddr, expected_bytes, patched_bytes) in arm9_patches.items():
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

    # Build OV9 lookup map
    ov9_entries: dict[int, tuple[int, int, int, int]] = {}
    for i in range(ov9_size // 32):
        ov_id, ram_addr, ram_sz, _, _, _, fid, flags = struct.unpack_from('<IIIIIIII', ov9_table, i * 32)
        f_start, _ = struct.unpack_from('<II', rom, fat_off + fid * 8)
        ov9_entries[ov_id] = (ram_addr, ram_sz, f_start, flags)

    # Apply enabled OV9 BL hooks
    for name, (ov_id, vaddr, expected_bytes, target_label) in select_ov9_hooks(options).items():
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

    # Apply enabled surgical OV9 patches (+ hardcoded OV9 text patches if enabled)
    ov9_patches = select_ov9_patches(options)
    if options.translation_bug_fixes:
        ov9_patches.update(OV9_TEXT_PATCHES)
    for name, (ov_id, vaddr, expected_bytes, patched_bytes) in ov9_patches.items():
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

    new_ov9_off = ov9_off
    new_arm9_size = arm9_size
    if options.needs_itcm:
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

        # Relocate OV9 table to end of ROM on 512-byte boundary
        _pad512(rom)
        new_ov9_off = len(rom)
        rom += ov9_table
        struct.pack_into('<I', rom, 0x50, new_ov9_off)
    else:
        # Write ARM9 back in-place (unchanged size, OV9 stays in-place)
        rom[arm9_off : arm9_off + arm9_size] = arm9

    # Append patched NitroFS files on 512-byte boundaries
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
            'Patch SaGa 2 (NDS, Crimson Nocturnal EN v2.12) using toggleable options '
            'from patch_config.json.'
        )
    )
    parser.add_argument(
        'input_rom',
        type=Path,
        nargs='?',
        default=None,
        help='Path to the source EN v2.12 .nds ROM (defaults to paths.input_rom in patch_config.json).',
    )
    parser.add_argument(
        '-o',
        '--output',
        type=Path,
        default=None,
        help='Path to write the patched .nds ROM (defaults to paths.output_rom in patch_config.json).',
    )
    parser.add_argument(
        '-c',
        '--config',
        type=Path,
        default=None,
        help=f'Path to JSON config file (defaults to {DEFAULT_CONFIG_FILENAME} if present).',
    )
    parser.add_argument(
        '--xdelta',
        type=Path,
        default=None,
        help='Optional path to also generate an xdelta3 patch (defaults to paths.xdelta in config).',
    )
    parser.add_argument(
        '--no-xdelta',
        action='store_true',
        help='Skip generating an .xdelta patch even if paths.xdelta is set in the JSON config.',
    )
    parser.add_argument('--disasm', action='store_true', help='Print Capstone Thumb disassembly of the ITCM payload.')
    args = parser.parse_args(argv)

    default_cfg_path = REPO_ROOT / DEFAULT_CONFIG_FILENAME
    cfg_path = args.config if args.config is not None else (default_cfg_path if default_cfg_path.exists() else None)
    cfg = load_config(cfg_path) if cfg_path is not None else PatchConfig()

    src_path = (args.input_rom or cfg.paths.input_rom)
    out_path = (args.output or cfg.paths.output_rom)
    xd_path = None if args.no_xdelta else (args.xdelta or cfg.paths.xdelta)

    if src_path is None:
        parser.error('input_rom is required (pass it on the command line or set paths.input_rom in patch_config.json).')
    if out_path is None:
        parser.error('-o/--output is required (pass it on the command line or set paths.output_rom in patch_config.json).')

    src_path = src_path.resolve()
    out_path = out_path.resolve()
    if src_path == out_path:
        parser.error('Output path must be different from input ROM path to avoid overwriting the source ROM.')

    if cfg.source_path is not None:
        print(f'Loaded config: {cfg.source_path}')
    print(f'Reading source ROM: {src_path}')
    src_bytes = src_path.read_bytes()
    patched_bytes = patch_rom_bytes(src_bytes, options=cfg.options, show_disasm=args.disasm, verbose=True)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(patched_bytes)
    print(f'\nWrote patched ROM: {out_path}')

    if xd_path is not None:
        xd_path = xd_path.resolve()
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
