"""Configurable Energy Point extraction wait-time reduction for SaGa 2 (NDS, EN v2.12).

Every Energy Point in SaGa 2 runs a field script event handler (inside 30 field `.scripb`
files, 50 handlers total) that:
  1. Locks field control via `SYSCALL 0x9B`
  2. Spawns the Energy orb particle effect `0x25D` via `SYSCALL 0x56`
  3. Waits for fixed 60 Hz tick durations via `SYSCALL 0x19(ticks)` (`ARM9 @ 0x02036358`)
     across the charge phase (`10`, `120` ticks) and the 4 recovery outcome branches
     (`20/70`, `20/40/70`, `40/50/70`, `80/70` — or `20/70`, `40/70`, `20/70`, `80/70`
     for the 2 spa/spring variants in `w09d01a01` and `w13d01a15`)
  4. Unlocks field control via `SYSCALL 0x9A`

Reducing those `SYSCALL 0x19` wait counts by `reduction_percent` (0..90%, default 40%)
shortens the Energy Point extraction sequence proportionally with zero impact on any other
cutscene, dialogue, audio pitch, or gameplay balance.
"""

from __future__ import annotations

import struct

ENERGY_EFFECT_ID = 0x25D
EXPECTED_ENERGY_SCRIPT_COUNT = 30
EXPECTED_ENERGY_HANDLER_COUNT = 50

VALID_WAIT_PATTERNS: frozenset[tuple[int, ...]] = frozenset(
    {
        (10, 120, 20, 70, 20, 40, 70, 40, 50, 70, 80, 70),
        (10, 120, 20, 70, 40, 70, 20, 70, 80, 70),
    }
)


def scale_energy_wait(orig_ticks: int, reduction_percent: int) -> int:
    """Scale a 60 Hz tick wait duration down by `reduction_percent` (0..90%)."""
    if (
        isinstance(reduction_percent, bool)
        or not isinstance(reduction_percent, int)
        or not (0 <= reduction_percent <= 90)
    ):
        raise ValueError(
            f'energy_extract_reduction_percent must be an integer 0..90, got {reduction_percent!r}'
        )
    if reduction_percent == 0:
        return orig_ticks
    return max(1, round(orig_ticks * (100 - reduction_percent) / 100))


def find_energy_wait_sites(script_bytes: bytes) -> list[tuple[int, int]]:
    """Return `[(u32_byte_offset, orig_ticks), ...]` for every `SYSCALL 0x19` inside Energy handlers."""
    if len(script_bytes) < 16 or script_bytes[:4] != b'DCPB':
        return []
    code_end = struct.unpack_from('<I', script_bytes, 4)[0]
    word_count = min(code_end, len(script_bytes)) // 4
    u32s = struct.unpack_from(f'<{word_count}I', script_bytes, 0)

    # Locate every Energy Point orb spawn: PUSH_INT 0x25D; SYSCALL(1, 0x56)
    effect_indices = [
        i
        for i in range(word_count - 4)
        if u32s[i] == 0x02
        and u32s[i + 1] == ENERGY_EFFECT_ID
        and u32s[i + 2] == 0x0E
        and u32s[i + 3] == 0x01
        and u32s[i + 4] == 0x56
    ]
    if not effect_indices:
        return []

    sites: list[tuple[int, int]] = []
    seen_ranges: set[tuple[int, int]] = set()
    for eff_idx in effect_indices:
        s_idx = eff_idx
        while s_idx >= 0 and not (
            s_idx + 2 < word_count
            and u32s[s_idx] == 0x0E
            and u32s[s_idx + 1] == 0x01
            and u32s[s_idx + 2] == 0x9B
        ):
            s_idx -= 1
        assert s_idx >= 0, f'Could not find enclosing SYSCALL 0x9B before effect 0x25D @ {eff_idx * 4:#x}'

        e_idx = eff_idx
        while e_idx + 2 < word_count and not (
            u32s[e_idx] == 0x0E
            and u32s[e_idx + 1] == 0x01
            and u32s[e_idx + 2] == 0x9A
        ):
            e_idx += 1
        assert e_idx + 2 < word_count, f'Could not find enclosing SYSCALL 0x9A after effect 0x25D @ {eff_idx * 4:#x}'

        rng = (s_idx, e_idx)
        assert rng not in seen_ranges, f'Duplicate Energy Point handler range {rng}'
        seen_ranges.add(rng)

        handler_sites: list[tuple[int, int]] = []
        for k in range(s_idx + 3, e_idx):
            if u32s[k] == 0x0E and u32s[k + 1] == 0x01 and u32s[k + 2] == 0x19:
                assert k >= 2 and u32s[k - 2] == 0x02, (
                    f'Expected PUSH_INT before SYSCALL 0x19 @ {k * 4:#x}, got {u32s[k - 2]:#x}'
                )
                handler_sites.append(((k - 1) * 4, u32s[k - 1]))

        pattern = tuple(val for _, val in handler_sites)
        assert pattern in VALID_WAIT_PATTERNS, (
            f'Unexpected Energy Point wait pattern @ {s_idx * 4:#x}..{e_idx * 4:#x}: {pattern}'
        )
        sites.extend(handler_sites)

    return sites


def expected_energy_files(
    clean_rom: bytes,
    clean_files: dict[str, tuple[int, int, int]],
) -> set[str]:
    """Return the exact set of Energy Point `.scripb` NitroFS paths."""
    found: set[str] = set()
    for path, (_, off, sz) in clean_files.items():
        if path.startswith('data/script/field/') and path.endswith('.scripb'):
            if find_energy_wait_sites(clean_rom[off : off + sz]):
                found.add(path)
    assert len(found) == EXPECTED_ENERGY_SCRIPT_COUNT, (
        f'Expected {EXPECTED_ENERGY_SCRIPT_COUNT} Energy Point scripts, found {len(found)}'
    )
    return found


def patch_energy_scripts(
    clean_rom: bytes,
    clean_files: dict[str, tuple[int, int, int]],
    reduction_percent: int,
    *,
    existing_patched: dict[str, bytes] | None = None,
) -> tuple[dict[str, bytes], dict[str, int]]:
    """Patch all Energy Point wait durations in-place across all 30 field scripts."""
    if reduction_percent == 0:
        return {}, {'files': 0, 'handlers': 0, 'wait_sites': 0}

    patched_out: dict[str, bytes] = {}
    total_handlers = 0
    total_sites = 0

    for path in sorted(clean_files):
        if not (path.startswith('data/script/field/') and path.endswith('.scripb')):
            continue
        _, off, sz = clean_files[path]
        clean_bytes = clean_rom[off : off + sz]
        sites = find_energy_wait_sites(clean_bytes)
        if not sites:
            continue

        base_bytes = (
            existing_patched[path]
            if existing_patched is not None and path in existing_patched
            else clean_bytes
        )
        buf = bytearray(base_bytes)
        for byte_off, orig_ticks in sites:
            actual = struct.unpack_from('<I', buf, byte_off)[0]
            assert actual == orig_ticks, (
                f'{path}+{byte_off:#x}: expected {orig_ticks}, got {actual}'
            )
            struct.pack_into('<I', buf, byte_off, scale_energy_wait(orig_ticks, reduction_percent))
            total_sites += 1

        # Count handlers cleanly via number of effect spawns
        code_end = struct.unpack_from('<I', clean_bytes, 4)[0]
        u32s = struct.unpack_from(f'<{min(code_end, len(clean_bytes)) // 4}I', clean_bytes, 0)
        total_handlers += sum(
            1
            for i in range(len(u32s) - 4)
            if u32s[i] == 0x02
            and u32s[i + 1] == ENERGY_EFFECT_ID
            and u32s[i + 2] == 0x0E
            and u32s[i + 3] == 0x01
            and u32s[i + 4] == 0x56
        )
        patched_out[path] = bytes(buf)

    assert len(patched_out) == EXPECTED_ENERGY_SCRIPT_COUNT, (
        f'Expected {EXPECTED_ENERGY_SCRIPT_COUNT} Energy Point scripts, patched {len(patched_out)}'
    )
    assert total_handlers == EXPECTED_ENERGY_HANDLER_COUNT, (
        f'Expected {EXPECTED_ENERGY_HANDLER_COUNT} Energy Point handlers, patched {total_handlers}'
    )
    return patched_out, {
        'files': len(patched_out),
        'handlers': total_handlers,
        'wait_sites': total_sites,
    }


def verify_energy_scripts(
    clean_rom: bytes,
    clean_files: dict[str, tuple[int, int, int]],
    patched_rom: bytes,
    patched_files: dict[str, tuple[int, int, int]],
    reduction_percent: int,
) -> dict[str, int]:
    """Verify every Energy Point wait site matches `reduction_percent` and no stray bytecode changed."""
    checked_files = 0
    checked_sites = 0

    for path in sorted(clean_files):
        if not (path.startswith('data/script/field/') and path.endswith('.scripb')):
            continue
        _, coff, csz = clean_files[path]
        clean_bytes = clean_rom[coff : coff + csz]
        sites = find_energy_wait_sites(clean_bytes)
        if not sites:
            continue

        _, poff, psz = patched_files[path]
        patched_bytes = patched_rom[poff : poff + psz]

        code_end = struct.unpack_from('<I', clean_bytes, 4)[0]
        assert struct.unpack_from('<I', patched_bytes, 4)[0] == code_end, (
            f'{path}: DCPB bytecode size changed!'
        )

        # Verify every wait site has the exact expected tick count
        wait_byte_ranges: set[int] = set()
        for byte_off, orig_ticks in sites:
            expected_ticks = scale_energy_wait(orig_ticks, reduction_percent)
            got_ticks = struct.unpack_from('<I', patched_bytes, byte_off)[0]
            assert got_ticks == expected_ticks, (
                f'{path}+{byte_off:#x}: expected wait {expected_ticks}, got {got_ticks} '
                f'(orig={orig_ticks}, reduction={reduction_percent}%)'
            )
            wait_byte_ranges.update(range(byte_off, byte_off + 4))
            checked_sites += 1

        # Verify ZERO non-wait bytecode bytes changed
        stray = [
            i
            for i in range(code_end)
            if clean_bytes[i] != patched_bytes[i] and i not in wait_byte_ranges
        ]
        assert not stray, f'{path}: found {len(stray)} stray bytecode byte diffs (first: {stray[:8]})'
        checked_files += 1

    assert checked_files == EXPECTED_ENERGY_SCRIPT_COUNT, (
        f'Expected {EXPECTED_ENERGY_SCRIPT_COUNT} Energy Point scripts, verified {checked_files}'
    )
    return {'files': checked_files, 'wait_sites': checked_sites}
