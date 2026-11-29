"""Compact 4 px minimap enemy marker patch for SaGa 2 (NDS, EN v2.12).

Patches Cell 15 (Anim 15, tile 60, 8x8 8bpp) in `data/menu/cel/mark.NCGR`,
which is the Eye of Truth / minimap enemy indicator sprite, from an 8 px
diameter circle down to a crisp centered 4 px diameter glowing dot using the
exact existing palette indices (3 = dark outline, 7 = red-orange, 8 = orange,
9 = yellow highlight).
"""

from __future__ import annotations

MINIMAP_MARK_FILE = 'data/menu/cel/mark.NCGR'
ENEMY_DOT_TILE_OFFSET = 0x0F30  # RAHC pixel data (0x30) + tile 60 * 64 B (8bpp)

# Vanilla 8x8 enemy marker (Cell 15, 8 px diameter)
VANILLA_ENEMY_DOT_8X8 = bytes(
    [
        0, 0, 3, 3, 3, 3, 0, 0,
        0, 3, 7, 7, 7, 7, 3, 0,
        3, 7, 7, 8, 8, 7, 7, 3,
        3, 7, 8, 9, 9, 8, 7, 3,
        3, 7, 8, 9, 9, 8, 7, 3,
        3, 7, 7, 8, 8, 7, 7, 3,
        0, 3, 7, 7, 7, 7, 3, 0,
        0, 0, 3, 3, 3, 3, 0, 0,
    ]
)

# Compact centered 4 px diameter enemy marker (cols 2..5, rows 2..5)
COMPACT_ENEMY_DOT_4PX = bytes(
    [
        0, 0, 0, 0, 0, 0, 0, 0,
        0, 0, 0, 0, 0, 0, 0, 0,
        0, 0, 0, 3, 3, 0, 0, 0,
        0, 0, 3, 7, 8, 3, 0, 0,
        0, 0, 3, 8, 9, 3, 0, 0,
        0, 0, 0, 3, 3, 0, 0, 0,
        0, 0, 0, 0, 0, 0, 0, 0,
        0, 0, 0, 0, 0, 0, 0, 0,
    ]
)


def patch_minimap_enemy_dot(ncgr_bytes: bytes) -> bytes:
    """Replace Cell 15 in `data/menu/cel/mark.NCGR` with the 4 px diameter dot."""
    actual = ncgr_bytes[ENEMY_DOT_TILE_OFFSET : ENEMY_DOT_TILE_OFFSET + 64]
    if actual != VANILLA_ENEMY_DOT_8X8:
        raise ValueError(
            f'Unexpected vanilla bytes at {MINIMAP_MARK_FILE}+{ENEMY_DOT_TILE_OFFSET:#x}: '
            f'got {actual[:16].hex()}...'
        )
    buf = bytearray(ncgr_bytes)
    buf[ENEMY_DOT_TILE_OFFSET : ENEMY_DOT_TILE_OFFSET + 64] = COMPACT_ENEMY_DOT_4PX
    return bytes(buf)
