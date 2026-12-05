#!/usr/bin/env python3
"""Independent verifier for patched SaGa 2 (NDS) ROMs and xdelta3 patches.

Usage:
    python scripts/verify_rom.py                                                # uses patch_config.json
    python scripts/verify_rom.py <source.nds> <patched.nds> [--config patch_config.json] [--xdelta <patch.xdelta>]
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
    OV9_FALLBACK_DIST_SITES,
    OV9_HOOK_SITES,
    OVERLAY_PATCHES,
    build_itcm_patch,
    draw_distance_fixed_point,
    encode_thumb_bl,
    field_b_speed_fixed_point,
    select_arm9_hooks,
    select_arm9_patches,
    select_ov9_hooks,
    select_ov9_patches,
)
from patcher.config import DEFAULT_CONFIG_FILENAME, PatchConfig, PatchOptions, load_config
from patcher.energy_fix import expected_energy_files, verify_energy_scripts
from patcher.minimap_fix import (
    ENEMY_DOT_TILE_OFFSET,
    ENERGY_ICON_BYTE_SIZE,
    ENERGY_ICON_TILE_OFFSET,
    MINIMAP_MARK_FILE,
    build_enemy_dot_tile,
    build_energy_icon_tiles,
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
from patcher.teleport_fix import (
    FINAL_BOSS_MAP_ID,
    FINAL_BOSS_UNLOCK_FLAG,
    TELEPORT_TABLE_FILE,
    verify_teleport_table,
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


def verify(
    src_path: Path,
    out_path: Path,
    xdelta_path: Path | None = None,
    options: PatchOptions | None = None,
) -> None:
    if options is None:
        options = PatchOptions()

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
    clean_files, _, _ = parse_nitrofs(src)
    fid_to_name = {fid: name for name, (fid, _, _) in files.items()}
    changed_fids = [
        fid
        for fid in range(fat_sz // 8)
        if struct.unpack_from('<II', src, fat_off + fid * 8)
        != struct.unpack_from('<II', out, fat_off + fid * 8)
    ]
    changed_names = {fid_to_name[fid] for fid in changed_fids}

    allowed_names: set[str] = set()
    required_names: set[str] = set()
    if options.tutorial_text_fix:
        allowed_names |= EXPECTED_TUTORIAL_FILES
        required_names |= EXPECTED_TUTORIAL_FILES
    if options.translation_bug_fixes:
        allowed_names |= (
            set(DCPB_SLOT_FIXES)
            | set(MSB_SLOT_FIXES)
            | set(DNGC_FIXES)
            | {k for k in files if k.endswith('.mst') and k != 'data/msg/tutorial.mst'}
        )
        required_names |= set(DCPB_SLOT_FIXES) | set(MSB_SLOT_FIXES) | set(DNGC_FIXES) | set(DMST_TEXT_FIXES)
    if options.minimap_mark_patched:
        allowed_names.add(MINIMAP_MARK_FILE)
        required_names.add(MINIMAP_MARK_FILE)
    if options.energy_extract_enabled:
        ep_names = expected_energy_files(src, clean_files)
        allowed_names |= ep_names
        required_names |= ep_names
    if options.final_boss_teleport:
        allowed_names.add(TELEPORT_TABLE_FILE)
        required_names.add(TELEPORT_TABLE_FILE)

    unexpected = changed_names - allowed_names
    assert not unexpected, f'Unexpected FAT changes: {sorted(unexpected)}'
    missing = required_names - changed_names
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
    expected_entries = 3 if options.needs_itcm else 2
    assert len(entries) == expected_entries and cur == al_s - arm9_ram, f'Autoload layout error: {entries}'
    expected_labels: dict[str, int] = {}
    if options.needs_itcm:
        assert entries[2][:3] == (ITCM_PATCH_BASE, ITCM_PATCH_SIZE, ITCM_PATCH_BSS_SIZE), (
            f'Unexpected Entry 2 autoload descriptor: {entries[2]}'
        )
        _, _, expected_payload, expected_labels = build_itcm_patch(options)
        actual_payload = arm9[entries[2][3] : entries[2][3] + ITCM_PATCH_SIZE]
        assert actual_payload == expected_payload, 'ITCM Entry 2 payload bytes mismatch!'
        print('[OK] NitroSDK 3-entry autoload table & exact ITCM payload verified:')
    else:
        print('[OK] NitroSDK 2-entry vanilla autoload table verified (ITCM disabled):')
    for i, (dst, sz, bss, src_off) in enumerate(entries):
        print(f'     Entry {i}: dst={dst:#010x} sz={sz:#x} bss={bss:#x} src_off={src_off:#x}')

    # 4. Verify enabled & disabled ARM9 patches
    active_arm9 = select_arm9_patches(options)
    if options.translation_bug_fixes:
        active_arm9.update(ARM9_TEXT_PATCHES)
    all_arm9 = {**FAST_MENU_PATCHES, **ARM9_TEXT_PATCHES}
    for name, (vaddr, orig_bytes, patched_bytes) in all_arm9.items():
        off = vaddr - arm9_ram
        expected = patched_bytes if name in active_arm9 else orig_bytes
        actual = arm9[off : off + len(expected)]
        assert actual == expected, (
            f'ARM9 patch {name!r} @ {vaddr:#x} mismatch: got {actual.hex()}, expected {expected.hex()}'
        )
    print(f'[OK] ARM9 patches verified ({len(active_arm9)} enabled, {len(all_arm9) - len(active_arm9)} kept vanilla).')

    # 4b. Verify enabled & disabled OV9 overlay patches
    ov9_entries: dict[int, tuple[int, int, int, int]] = {}
    for i in range(new_ov9_sz // 32):
        ov_id, ram_addr, ram_sz, _, _, _, fid, flags = struct.unpack_from('<IIIIIIII', out, new_ov9_off + i * 32)
        f_start, _ = struct.unpack_from('<II', out, fat_off + fid * 8)
        ov9_entries[ov_id] = (ram_addr, ram_sz, f_start, flags)

    active_ov9 = select_ov9_patches(options)
    if options.translation_bug_fixes:
        active_ov9.update(OV9_TEXT_PATCHES)
    all_ov9 = {
        **OVERLAY_PATCHES,
        **OV9_TEXT_PATCHES,
        **{k: (ov_id, va, orig, orig) for k, (ov_id, va, orig) in OV9_FALLBACK_DIST_SITES.items()},
    }
    for name, (ov_id, vaddr, orig_bytes, _) in all_ov9.items():
        ram_addr, _, f_start, flags = ov9_entries[ov_id]
        assert flags == 0
        rom_pos = f_start + (vaddr - ram_addr)
        expected = active_ov9[name][3] if name in active_ov9 else orig_bytes
        actual = out[rom_pos : rom_pos + len(expected)]
        assert actual == expected, (
            f'Overlay patch {name!r} (OV9_{ov_id} @ {vaddr:#x}) mismatch: '
            f'got {actual.hex()}, expected {expected.hex()}'
        )
    print(f'[OK] OV9 overlay patches verified ({len(active_ov9)} enabled, {len(all_ov9) - len(active_ov9)} kept vanilla).')

    # 4c. Verify enabled & disabled ARM9 / OV9 hook sites
    active_arm9_hooks = select_arm9_hooks(options)
    for name, (vaddr, orig_bytes, target_label) in HOOK_SITES.items():
        off = vaddr - arm9_ram
        expected = encode_thumb_bl(vaddr, expected_labels[target_label]) if name in active_arm9_hooks else orig_bytes
        actual = arm9[off : off + 4]
        assert actual == expected, f'ARM9 hook {name!r} mismatch: got {actual.hex()}, expected {expected.hex()}'

    active_ov9_hooks = select_ov9_hooks(options)
    for name, (ov_id, vaddr, orig_bytes, target_label) in OV9_HOOK_SITES.items():
        ram_addr, _, f_start, _ = ov9_entries[ov_id]
        rom_pos = f_start + (vaddr - ram_addr)
        expected = encode_thumb_bl(vaddr, expected_labels[target_label]) if name in active_ov9_hooks else orig_bytes
        actual = out[rom_pos : rom_pos + 4]
        assert actual == expected, f'OV9_{ov_id} hook {name!r} mismatch: got {actual.hex()}, expected {expected.hex()}'

    if options.enemy_draw_distance_enabled:
        d_mul, d_shift = draw_distance_fixed_point(options.enemy_draw_distance_multiplier)
        print(
            f'[OK] Enemy draw distance verified: {options.enemy_draw_distance_multiplier:g}x '
            f'(effective {d_mul / (1 << d_shift):.3f}x, defeated respawn 100% vanilla).'
        )

    if options.field_b_speed:
        mul, shift = field_b_speed_fixed_point(options.field_b_speed_percent)
        ratio = 2.0 if shift == 0 else mul / (1 << shift)
        print(f'[OK] Field Hold-B synced speed verified: +{options.field_b_speed_percent}% (effective {ratio:.3f}x).')

    try:
        from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

        md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        if active_arm9_hooks or active_ov9_hooks:
            print('[OK] Active ARM9 & OV9 hook sites:')
            for name, (vaddr, _, _) in active_arm9_hooks.items():
                off = vaddr - arm9_ram
                ins = next(md.disasm(arm9[off : off + 4], vaddr))
                print(f'     ARM9  {name:26s} @ {ins.address:#010x}: {ins.mnemonic} {ins.op_str}')
            for name, (ov_id, vaddr, _, _) in active_ov9_hooks.items():
                ram_addr, _, f_start, _ = ov9_entries[ov_id]
                rom_pos = f_start + (vaddr - ram_addr)
                ins = next(md.disasm(out[rom_pos : rom_pos + 4], vaddr))
                print(f'     OV9_{ov_id} {name:26s} @ {ins.address:#010x}: {ins.mnemonic} {ins.op_str}')
    except ImportError:
        print('[INFO] Skipping hook disassembly (capstone not installed).')

    def read_nfs(name: str) -> bytes:
        _, off, sz = files[name]
        return out[off : off + sz]

    # 4d. Verify minimap marker sprites (Cell 15 enemy dot & Cell 6 Energy Point icon)
    mark_ncgr = read_nfs(MINIMAP_MARK_FILE)
    actual_dot = mark_ncgr[ENEMY_DOT_TILE_OFFSET : ENEMY_DOT_TILE_OFFSET + 64]
    expected_dot = build_enemy_dot_tile(options.minimap_enemy_dot_radius)
    assert actual_dot == expected_dot, (
        f'{MINIMAP_MARK_FILE} Cell 15 mismatch (radius={options.minimap_enemy_dot_radius:g}px)!'
    )
    actual_energy = mark_ncgr[ENERGY_ICON_TILE_OFFSET : ENERGY_ICON_TILE_OFFSET + ENERGY_ICON_BYTE_SIZE]
    expected_energy = build_energy_icon_tiles(options.minimap_energy_icon_size)
    assert actual_energy == expected_energy, (
        f'{MINIMAP_MARK_FILE} Cell 6 mismatch (size={options.minimap_energy_icon_size}px)!'
    )
    print(
        f'[OK] Minimap icons ({MINIMAP_MARK_FILE}) verified: '
        f'Cell 15 enemy dot radius {options.minimap_enemy_dot_radius:g} px '
        f'(diameter {options.minimap_enemy_dot_diameter} px)'
        f'{" (vanilla)" if not options.minimap_enemy_dot_enabled else ""}; '
        f'Cell 6 Energy icon {options.minimap_energy_icon_size}x{options.minimap_energy_icon_size} px'
        f'{" (vanilla)" if not options.minimap_energy_icon_enabled else ""}.'
    )

    # 4e. Verify Energy Point extraction wait-time reduction (30 field scripts, 50 handlers)
    ep_res = verify_energy_scripts(src, clean_files, out, files, options.energy_extract_reduction_percent)
    print(
        f'[OK] Energy Point extraction waits verified across {ep_res["files"]} scripts '
        f'({ep_res["wait_sites"]} wait sites): '
        f'{"-" + str(options.energy_extract_reduction_percent) + "%" if options.energy_extract_enabled else "vanilla (0%)"}.'
    )

    # 4f. Verify Final Boss Teleport destination (data/field/MA_telep.bin)
    _, src_tp_off, src_tp_sz = clean_files[TELEPORT_TABLE_FILE]
    tp_res = verify_teleport_table(
        src[src_tp_off : src_tp_off + src_tp_sz],
        read_nfs(TELEPORT_TABLE_FILE),
        options.final_boss_teleport,
    )
    print(
        f'[OK] Teleport table ({TELEPORT_TABLE_FILE}) verified: '
        f'{tp_res["count"]} destinations'
        f'{f" (includes The Lowest Floor -> map#{FINAL_BOSS_MAP_ID}, unlock flag {FINAL_BOSS_UNLOCK_FLAG})" if options.final_boss_teleport else " (vanilla)"}.'
    )

    # 5. Read back Tutorial NPC text files and check pixel widths (if enabled)
    if options.tutorial_text_fix:
        sys_f = parse_nftr(read_nfs('data/font/system.NFTR'))
        iwa_f = parse_nftr(read_nfs('data/font/iwa_min.NFTR'))
        sh = parse_dngc(read_nfs('data/event/tutorial_sub_help.bin'))
        sm = parse_dngc(read_nfs('data/event/tutorial_sub_msg.bin'))

        max_s1 = max(measure_px(s1, sys_f, 1) for s1, _ in sh)
        max_s2h = max(measure_px(s2, sys_f, 1) for _, s2 in sh)
        max_msg = max(
            (measure_px(ln, iwa_f, 1) - 1 if ln else 0)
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

    # 5b. Read back and exhaustively verify ALL translation fixes (if enabled)
    if options.translation_bug_fixes:
        iwa_f = parse_nftr(read_nfs('data/font/iwa_min.NFTR'))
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

        # Verify battle Thread of Fate popup width (renkei6, ARM9 @ 0x020B78A4 / 0x020B78C6)
        # fits all 72 Thread of Fate item names (item_help.bin #456, #479..#549) inside the
        # 48 px BG3 canvas (X=32..79) and inside the 45 px visible cream area (X=32..76).
        sys_f = parse_nftr(read_nfs('data/font/system.NFTR'))
        fate_w = arm9[0x020B78A4 - arm9_ram]
        fate_vt_add = arm9[0x020B78C6 - arm9_ram]
        assert fate_w == 0x30 and (fate_w + fate_vt_add) == 0x11C, (
            f'Battle Fate popup width/vtable mismatch: W={fate_w:#x}, vtable={fate_w + fate_vt_add:#x}'
        )
        item_help = parse_dngc(read_nfs('data/item/item_help.bin'))
        fate_ids = [456, *range(479, 550)]
        max_fate_px = max(measure_px(item_help[idx][0], sys_f, 1) - 1 for idx in fate_ids)
        assert max_fate_px <= 45 and max_fate_px <= fate_w, (
            f'Thread of Fate popup overflow: max={max_fate_px}px (canvas={fate_w}px, cream=45px)'
        )
        print(
            f'[OK] All translation fixes verified across {len(DCPB_SLOT_FIXES)} scripts, '
            f'{len(DNGC_FIXES)} DNGC tables, {len(MSB_SLOT_FIXES)} MSB, and {checked_dmst_slots} DMST dialogue slots '
            f'(max line={max_dmst_w}px <= {MAX_DMST_LINE_PX}px, max lines/page={max_dmst_l}, '
            f'battle Fate popup max={max_fate_px}px <= {fate_w}px, 0 bad escapes/tags).'
        )

    # 6. Optional xdelta3 round-trip check
    if xdelta_path is not None and xdelta_path.exists():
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
    parser.add_argument('source_rom', type=Path, nargs='?', default=None, help='Original EN v2.12 .nds ROM.')
    parser.add_argument('patched_rom', type=Path, nargs='?', default=None, help='Patched .nds ROM to verify.')
    parser.add_argument('-c', '--config', type=Path, default=None, help=f'Path to JSON config (defaults to {DEFAULT_CONFIG_FILENAME}).')
    parser.add_argument('--xdelta', type=Path, default=None, help='Optional .xdelta patch to round-trip verify.')
    parser.add_argument('--no-xdelta', action='store_true', help='Skip xdelta3 round-trip verification.')
    args = parser.parse_args(argv)

    default_cfg_path = REPO_ROOT / DEFAULT_CONFIG_FILENAME
    cfg_path = args.config if args.config is not None else (default_cfg_path if default_cfg_path.exists() else None)
    cfg = load_config(cfg_path) if cfg_path is not None else PatchConfig()

    src_path = args.source_rom or cfg.paths.input_rom
    out_path = args.patched_rom or cfg.paths.output_rom
    xd_path = None if args.no_xdelta else (args.xdelta or cfg.paths.xdelta)

    if src_path is None or out_path is None:
        parser.error('Provide source_rom and patched_rom (or configure paths in patch_config.json).')

    verify(src_path.resolve(), out_path.resolve(), xd_path.resolve() if xd_path else None, options=cfg.options)
    print('\nALL VERIFICATION CHECKS PASSED.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
