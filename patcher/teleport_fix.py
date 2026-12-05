"""Add a Final Boss ("The Lowest Floor") Teleport destination to SaGa 2 (NDS, EN v2.12).

Appends entry #18 to `data/field/MA_telep.bin` (a `BIN\\0` table dynamically queried by
`ARM9 @ 0x0205074C` `GetMATelepEntry` and `0x0205075C` `GetMATelepCount` across the
entire Teleport UI in `0x020A53C8..0x020A5D88` and `0x020AC490..0x020AC560`):

- **Destination map:** `map#388` (`w10d02a03`, display name `"The Lowest Floor"` from
  `data/field/field_help.bin[388]`), immediately outside the Final Boss door (`map#238`
  `w10d02a02`, Last Defense System) and right next to the Energy Point.
- **Coordinates & facing:** `x=-503, y=0, z=-2800, angle=180` — dead-center of the flat
  corridor (`x=-562..-447`, `y=0`, `z=-3035..-2690`), comfortably 151 units back from the
  boss door trigger (`z=-2951..-2987`) and facing directly toward the door.
- **Unlock flag:** `1071` — permanent event flag set unconditionally on entering
  `w10d02a01` at the bottom of Emergency Stairs (`w10d02a01.scripb @ 0x2E28`:
  `SYSCALL 0x15(1071, 1)`), never cleared anywhere in the game, and already set on any
  existing save that has reached The Lowest Floor.
- **Teleport usability:** `CheckCanUseTeleport` (`ARM9 @ 0x02032748`) already allows
  casting Teleport freely from both `map#237` (`w10d02a01`) and `map#388` (`w10d02a03`),
  so players can warp out to towns and back to the Final Boss door at will.
"""

from __future__ import annotations

import struct

TELEPORT_TABLE_FILE = 'data/field/MA_telep.bin'

EXPECTED_VANILLA_FILE_SIZE = 2360  # 0x938
EXPECTED_VANILLA_BIN_SIZE = 0x17C  # 380 bytes (20B header + 18*4B ptrs + 18*16B records)
EXPECTED_VANILLA_COUNT = 18
EXPECTED_HEADER_U3 = 0x0C
EXPECTED_HEADER_U4 = 0x14  # offset of pointer table
RECORD_FMT = '<HHHhhhHh'
RECORD_SIZE = struct.calcsize(RECORD_FMT)  # 16 bytes

# Entry #18: The Lowest Floor (w10d02a03, corridor facing the Final Boss door)
FINAL_BOSS_TELEPORT_ID = 18
FINAL_BOSS_MAP_ID = 388  # w10d02a03 ("The Lowest Floor")
FINAL_BOSS_POS = (-503, 0, -2800)  # centered in flat corridor (x=-562..-447, z=-3035..-2690)
FINAL_BOSS_ANGLE = 180  # facing north (-z) directly toward the boss door
FINAL_BOSS_UNLOCK_FLAG = 1071  # permanent "reached The Lowest Floor" flag

FINAL_BOSS_TELEPORT_RECORD = (
    1,
    FINAL_BOSS_TELEPORT_ID,
    FINAL_BOSS_MAP_ID,
    FINAL_BOSS_POS[0],
    FINAL_BOSS_POS[1],
    FINAL_BOSS_POS[2],
    FINAL_BOSS_ANGLE,
    FINAL_BOSS_UNLOCK_FLAG,
)


def parse_teleport_table(data: bytes) -> tuple[list[tuple[int, int, int, int, int, int, int, int]], int]:
    """Parse active `BIN\\0` records from `data/field/MA_telep.bin`."""
    if len(data) < 20:
        raise ValueError(f'{TELEPORT_TABLE_FILE} too short ({len(data)} bytes)')
    magic, bin_size, count, u3, u4 = struct.unpack_from('<4sIIII', data, 0)
    if magic != b'BIN\x00':
        raise ValueError(f'Unexpected magic in {TELEPORT_TABLE_FILE}: {magic!r}')
    if u3 != EXPECTED_HEADER_U3 or u4 != EXPECTED_HEADER_U4:
        raise ValueError(f'Unexpected BIN0 header fields in {TELEPORT_TABLE_FILE}: u3={u3:#x}, u4={u4:#x}')
    expected_bin_size = u4 + count * 4 + count * RECORD_SIZE
    if bin_size != expected_bin_size or bin_size > len(data):
        raise ValueError(
            f'Unexpected BIN0 size in {TELEPORT_TABLE_FILE}: {bin_size:#x} '
            f'(expected {expected_bin_size:#x}, file len {len(data):#x})'
        )
    records: list[tuple[int, int, int, int, int, int, int, int]] = []
    first_rec_off = u4 + count * 4
    for i in range(count):
        off = struct.unpack_from('<I', data, u4 + i * 4)[0]
        expected_off = first_rec_off + i * RECORD_SIZE
        if off != expected_off:
            raise ValueError(
                f'{TELEPORT_TABLE_FILE} entry #{i} offset mismatch: {off:#x} != {expected_off:#x}'
            )
        rec = struct.unpack_from(RECORD_FMT, data, off)
        records.append(rec)
    return records, bin_size


def patch_teleport_table(data: bytes) -> bytes:
    """Append the Final Boss ("The Lowest Floor") destination to `MA_telep.bin`."""
    if len(data) != EXPECTED_VANILLA_FILE_SIZE:
        raise ValueError(
            f'Unexpected {TELEPORT_TABLE_FILE} file size: {len(data)} (expected {EXPECTED_VANILLA_FILE_SIZE})'
        )
    records, bin_size = parse_teleport_table(data)
    if len(records) != EXPECTED_VANILLA_COUNT or bin_size != EXPECTED_VANILLA_BIN_SIZE:
        raise ValueError(
            f'Unexpected vanilla {TELEPORT_TABLE_FILE} count/size: count={len(records)}, size={bin_size:#x}'
        )
    for idx, rec in enumerate(records):
        if rec[0] != 1 or rec[1] != idx:
            raise ValueError(f'Unexpected vanilla {TELEPORT_TABLE_FILE} record #{idx}: {rec}')

    new_records = [*records, FINAL_BOSS_TELEPORT_RECORD]
    new_count = len(new_records)
    first_rec_off = EXPECTED_HEADER_U4 + new_count * 4
    new_bin_size = first_rec_off + new_count * RECORD_SIZE
    assert new_bin_size == 0x190 and new_bin_size <= len(data)

    out = bytearray(data)
    struct.pack_into(
        '<4sIIII',
        out,
        0,
        b'BIN\x00',
        new_bin_size,
        new_count,
        EXPECTED_HEADER_U3,
        EXPECTED_HEADER_U4,
    )
    for i, rec in enumerate(new_records):
        rec_off = first_rec_off + i * RECORD_SIZE
        struct.pack_into('<I', out, EXPECTED_HEADER_U4 + i * 4, rec_off)
        struct.pack_into(RECORD_FMT, out, rec_off, *rec)
    return bytes(out)


def verify_teleport_table(src_data: bytes, out_data: bytes, enabled: bool) -> dict[str, int]:
    """Verify `data/field/MA_telep.bin` matches the configured `final_boss_teleport` state."""
    if not enabled:
        assert out_data == src_data, (
            f'{TELEPORT_TABLE_FILE} was modified even though final_boss_teleport is disabled!'
        )
        records, bin_size = parse_teleport_table(out_data)
        assert len(records) == EXPECTED_VANILLA_COUNT
        return {'count': len(records), 'bin_size': bin_size}

    expected = patch_teleport_table(src_data)
    assert out_data == expected, f'{TELEPORT_TABLE_FILE} patched bytes mismatch!'

    src_records, _ = parse_teleport_table(src_data)
    out_records, out_bin_size = parse_teleport_table(out_data)
    assert len(out_records) == EXPECTED_VANILLA_COUNT + 1
    assert out_records[:EXPECTED_VANILLA_COUNT] == src_records, (
        f'Existing {TELEPORT_TABLE_FILE} entries were altered!'
    )
    assert out_records[FINAL_BOSS_TELEPORT_ID] == FINAL_BOSS_TELEPORT_RECORD, (
        f'Entry #{FINAL_BOSS_TELEPORT_ID} mismatch: {out_records[FINAL_BOSS_TELEPORT_ID]}'
    )
    return {'count': len(out_records), 'bin_size': out_bin_size}
