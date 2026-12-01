"""Configurable minimap enemy marker dot radius patch for SaGa 2 (NDS, EN v2.12).

Patches Cell 15 (Anim 15, tile 60, 8x8 8bpp) in `data/menu/cel/mark.NCGR`,
which is the Eye of Truth / minimap enemy indicator sprite, to any pixel
radius from 0.5 px to 4.0 px in 0.5 px steps (diameter 1..8 px; radius 4 =
vanilla / untouched) using the exact existing palette indices (3 = dark
outline, 7 = red-orange, 8 = orange, 9 = yellow).
"""

from __future__ import annotations

MINIMAP_MARK_FILE = 'data/menu/cel/mark.NCGR'
ENEMY_DOT_TILE_OFFSET = 0x0F30  # RAHC pixel data (0x30) + tile 60 * 64 B (8bpp)
VANILLA_ENEMY_DOT_RADIUS = 4.0
VANILLA_ENEMY_DOT_SIZE = 8


def radius_to_diameter_px(radius_px: int | float) -> int:
    """Convert a pixel radius (0.5..4.0 in 0.5 px steps) to integer pixel diameter (1..8)."""
    if isinstance(radius_px, bool) or not isinstance(radius_px, (int, float)):
        raise ValueError(
            f'minimap_enemy_dot_radius must be 0.5..4.0 in 0.5 px steps, got {radius_px!r}'
        )
    d2 = float(radius_px) * 2.0
    if not d2.is_integer() or not (1 <= int(d2) <= 8):
        raise ValueError(
            f'minimap_enemy_dot_radius must be 0.5..4.0 in 0.5 px steps, got {radius_px!r}'
        )
    return int(d2)


def _encode_8x8_8bpp(rows: list[str]) -> bytes:
    assert len(rows) == 8 and all(len(r) == 8 for r in rows)
    return bytes(0 if ch == '.' else int(ch, 16) for row in rows for ch in row)


def _center_pattern_8x8(pattern: list[str]) -> bytes:
    """Center a `d x d` pixel-art pattern inside an 8x8 8bpp tile."""
    h = len(pattern)
    w = len(pattern[0])
    top = (8 - h) // 2
    left = (8 - w) // 2
    rows = ['.' * 8 for _ in range(8)]
    for r, line in enumerate(pattern):
        row = ['.'] * 8
        for c, ch in enumerate(line):
            row[left + c] = ch
        rows[top + r] = ''.join(row)
    return _encode_8x8_8bpp(rows)


# Handcrafted centered pixel-art patterns for diameters 1..8 px
DOT_PATTERNS_8X8: dict[int, list[str]] = {
    1: [
        '7',
    ],
    2: [
        '78',
        '89',
    ],
    3: [
        '373',
        '797',
        '373',
    ],
    4: [
        '.33.',
        '3783',
        '3893',
        '.33.',
    ],
    5: [
        '.333.',
        '37773',
        '37983',
        '37873',
        '.333.',
    ],
    6: [
        '.3333.',
        '377773',
        '378973',
        '379873',
        '377773',
        '.3333.',
    ],
    7: [
        '..333..',
        '.37773.',
        '3778773',
        '3789873',
        '3778773',
        '.37773.',
        '..333..',
    ],
    8: [
        '..3333..',
        '.377773.',
        '37788773',
        '37899873',
        '37899873',
        '37788773',
        '.377773.',
        '..3333..',
    ],
}

VANILLA_ENEMY_DOT_8X8 = _center_pattern_8x8(DOT_PATTERNS_8X8[VANILLA_ENEMY_DOT_SIZE])


def build_enemy_dot_tile(radius_px: int | float) -> bytes:
    """Return the 64-byte 8x8 8bpp tile for the given enemy dot radius (0.5..4.0 px)."""
    diameter_px = radius_to_diameter_px(radius_px)
    return _center_pattern_8x8(DOT_PATTERNS_8X8[diameter_px])


def patch_minimap_enemy_dot(ncgr_bytes: bytes, radius_px: int | float) -> bytes:
    """Replace Cell 15 in `data/menu/cel/mark.NCGR` with a centered dot of radius `radius_px`."""
    actual = ncgr_bytes[ENEMY_DOT_TILE_OFFSET : ENEMY_DOT_TILE_OFFSET + 64]
    if actual != VANILLA_ENEMY_DOT_8X8:
        raise ValueError(
            f'Unexpected vanilla bytes at {MINIMAP_MARK_FILE}+{ENEMY_DOT_TILE_OFFSET:#x}: '
            f'got {actual[:16].hex()}...'
        )
    buf = bytearray(ncgr_bytes)
    buf[ENEMY_DOT_TILE_OFFSET : ENEMY_DOT_TILE_OFFSET + 64] = build_enemy_dot_tile(radius_px)
    return bytes(buf)
