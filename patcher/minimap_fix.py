"""Configurable minimap marker sprite patches for SaGa 2 (NDS, EN v2.12).

Patches sprites inside `data/menu/cel/mark.NCGR` (8bpp):
- **Cell 15 (Anim 15, tile 60, 8x8):** Eye of Truth enemy dot, configurable
  radius `0.5..4.0` px in `0.5` px steps (diameter `1..8` px; radius `4` =
  vanilla/off).
- **Cell 6 (Anim 6, tiles 24..27, 16x16):** Energy Point minimap icon (`field_access`
  type 4, `OV9_2 @ 0x021552E2`), configurable size `7`, `9`, `11`, or `13` px
  (`13` = vanilla/off; `9` = ~31% smaller), centered at the exact vanilla pixel
  center `(7, 8)` using the existing 5-color green/white/outline palette.
"""

from __future__ import annotations

MINIMAP_MARK_FILE = 'data/menu/cel/mark.NCGR'
ENEMY_DOT_TILE_OFFSET = 0x0F30  # RAHC pixel data (0x30) + tile 60 * 64 B (8bpp)
VANILLA_ENEMY_DOT_RADIUS = 4.0
VANILLA_ENEMY_DOT_SIZE = 8

ENERGY_ICON_TILE_OFFSET = 0x0630  # RAHC pixel data (0x30) + tiles 24..27 * 64 B (16x16 8bpp)
ENERGY_ICON_BYTE_SIZE = 256
VANILLA_ENERGY_ICON_SIZE = 13
VALID_ENERGY_ICON_SIZES = (7, 9, 11, 13)
ENERGY_ICON_CENTER_X = 7
ENERGY_ICON_CENTER_Y = 8

_ENERGY_PALETTE_CHAR: dict[str, int] = {
    '.': 0x00,  # transparent
    '3': 0x03,  # dark outline RGB(32, 16, 16)
    '5': 0x05,  # white halo / center spark RGB(248, 248, 248)
    'a': 0x0A,  # bright lime green RGB(104, 224, 0)
    'G': 0x16,  # mid green RGB(56, 160, 16)
    'K': 0x1A,  # dark emerald star RGB(16, 104, 32)
}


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


def validate_energy_icon_size(size_px: int) -> int:
    """Validate Energy Point minimap icon diameter in pixels (7, 9, 11, or 13)."""
    if isinstance(size_px, bool) or not isinstance(size_px, int) or size_px not in VALID_ENERGY_ICON_SIZES:
        raise ValueError(
            f'minimap_energy_icon_size must be one of {VALID_ENERGY_ICON_SIZES} '
            f'(13 = vanilla/off), got {size_px!r}'
        )
    return size_px


def _encode_8x8_8bpp(rows: list[str]) -> bytes:
    assert len(rows) == 8 and all(len(r) == 8 for r in rows)
    return bytes(0 if ch == '.' else int(ch, 16) for row in rows for ch in row)


def _encode_16x16_8bpp(rows: list[str], char_map: dict[str, int]) -> bytes:
    """Encode a 16x16 8bpp grid into 4 consecutive 8x8 NDS tiles (TL, TR, BL, BR)."""
    assert len(rows) == 16 and all(len(r) == 16 for r in rows)
    out = bytearray(ENERGY_ICON_BYTE_SIZE)
    ti = 0
    for ty in range(2):
        for tx in range(2):
            base = ti * 64
            for py in range(8):
                row = rows[ty * 8 + py]
                for px in range(8):
                    out[base + py * 8 + px] = char_map[row[tx * 8 + px]]
            ti += 1
    return bytes(out)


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


def _center_pattern_16x16(pattern: list[str], cx: int, cy: int, char_map: dict[str, int]) -> bytes:
    """Center an odd `d x d` pixel-art pattern at `(cx, cy)` inside a 16x16 8bpp sprite."""
    h = len(pattern)
    w = len(pattern[0])
    top = cy - h // 2
    left = cx - w // 2
    rows = [['.'] * 16 for _ in range(16)]
    for r, line in enumerate(pattern):
        for c, ch in enumerate(line):
            rows[top + r][left + c] = ch
    return _encode_16x16_8bpp([''.join(row) for row in rows], char_map)


# Handcrafted centered pixel-art patterns for enemy dot diameters 1..8 px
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

# Handcrafted symmetric pixel-art patterns for Energy Point minimap icon (Cell 6, center (7, 8))
ENERGY_ICON_PATTERNS_16X16: dict[int, list[str]] = {
    7: [
        '..333..',
        '.35553.',
        '35aKa53',
        '35K5K53',
        '35aKa53',
        '.35553.',
        '..333..',
    ],
    9: [
        '...333...',
        '.3355533.',
        '.35GGG53.',
        '35GaKaG53',
        '35GK5KG53',
        '35GaKaG53',
        '.35GGG53.',
        '.3355533.',
        '...333...',
    ],
    11: [
        '...33333...',
        '..3555553..',
        '.35GGGGG53.',
        '35GaaKaaG53',
        '35GaKaKaG53',
        '35GKa5aKG53',
        '35GaKaKaG53',
        '35GaaKaaG53',
        '.35GGGGG53.',
        '..3555553..',
        '...33333...',
    ],
    13: [
        '....33333....',
        '...3555553...',
        '..35GGGGG53..',
        '.35GaaGaaG53.',
        '35Gaa5K5aaG53',
        '35Ga5KaK5aG53',
        '35GGKa5aKGG53',
        '35Ga5KaK5aG53',
        '35Gaa5K5aaG53',
        '.35GaaGaaG53.',
        '..35GGGGG53..',
        '...3555553...',
        '....33333....',
    ],
}

VANILLA_ENEMY_DOT_8X8 = _center_pattern_8x8(DOT_PATTERNS_8X8[VANILLA_ENEMY_DOT_SIZE])
VANILLA_ENERGY_ICON_16X16 = _center_pattern_16x16(
    ENERGY_ICON_PATTERNS_16X16[VANILLA_ENERGY_ICON_SIZE],
    ENERGY_ICON_CENTER_X,
    ENERGY_ICON_CENTER_Y,
    _ENERGY_PALETTE_CHAR,
)


def build_enemy_dot_tile(radius_px: int | float) -> bytes:
    """Return the 64-byte 8x8 8bpp tile for the given enemy dot radius (0.5..4.0 px)."""
    diameter_px = radius_to_diameter_px(radius_px)
    return _center_pattern_8x8(DOT_PATTERNS_8X8[diameter_px])


def build_energy_icon_tiles(size_px: int) -> bytes:
    """Return the 256-byte 16x16 8bpp tile block for the Energy Point icon (7, 9, 11, or 13 px)."""
    size = validate_energy_icon_size(size_px)
    return _center_pattern_16x16(
        ENERGY_ICON_PATTERNS_16X16[size],
        ENERGY_ICON_CENTER_X,
        ENERGY_ICON_CENTER_Y,
        _ENERGY_PALETTE_CHAR,
    )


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


def patch_minimap_energy_icon(ncgr_bytes: bytes, size_px: int) -> bytes:
    """Replace Cell 6 in `data/menu/cel/mark.NCGR` with a centered Energy icon of `size_px` px."""
    actual = ncgr_bytes[ENERGY_ICON_TILE_OFFSET : ENERGY_ICON_TILE_OFFSET + ENERGY_ICON_BYTE_SIZE]
    if actual != VANILLA_ENERGY_ICON_16X16:
        raise ValueError(
            f'Unexpected vanilla bytes at {MINIMAP_MARK_FILE}+{ENERGY_ICON_TILE_OFFSET:#x}: '
            f'got {actual[:16].hex()}...'
        )
    buf = bytearray(ncgr_bytes)
    buf[ENERGY_ICON_TILE_OFFSET : ENERGY_ICON_TILE_OFFSET + ENERGY_ICON_BYTE_SIZE] = build_energy_icon_tiles(size_px)
    return bytes(buf)


def patch_minimap_icons(
    ncgr_bytes: bytes,
    *,
    enemy_dot_radius: int | float = VANILLA_ENEMY_DOT_RADIUS,
    energy_icon_size: int = VANILLA_ENERGY_ICON_SIZE,
) -> bytes:
    """Apply all enabled minimap icon patches to `data/menu/cel/mark.NCGR`."""
    out = ncgr_bytes
    if radius_to_diameter_px(enemy_dot_radius) < VANILLA_ENEMY_DOT_SIZE:
        out = patch_minimap_enemy_dot(out, enemy_dot_radius)
    if validate_energy_icon_size(energy_icon_size) < VANILLA_ENERGY_ICON_SIZE:
        out = patch_minimap_energy_icon(out, energy_icon_size)
    return out
