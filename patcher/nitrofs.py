"""NDS binary format helpers: Header CRC16, NitroFS, NFTR fonts, DNGC, and DMST."""

from __future__ import annotations

import struct


def crc16_nds(data: bytes) -> int:
    """Compute the standard Nintendo DS header CRC16 (Modbus poly 0xA001, init 0xFFFF)."""
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc


def parse_nitrofs(rom: bytes | bytearray) -> tuple[dict[str, tuple[int, int, int]], int, int]:
    """Parse NitroFS FNT and FAT tables.

    Returns:
        (files_map, fat_offset, fat_size) where files_map maps
        'path/to/file' -> (file_id, rom_offset, file_size).
    """
    fnt_off, fnt_size, fat_off, fat_size = struct.unpack_from('<IIII', rom, 0x40)
    fnt = rom[fnt_off : fnt_off + fnt_size]
    fat = rom[fat_off : fat_off + fat_size]
    files: dict[str, tuple[int, int, int]] = {}

    def walk(dir_id: int, prefix: str) -> None:
        idx = dir_id & 0xFFF
        sub_off, first_fid, _ = struct.unpack_from('<IHH', fnt, idx * 8)
        pos = sub_off
        fid = first_fid
        while True:
            b = fnt[pos]
            pos += 1
            if b == 0:
                break
            is_dir = bool(b & 0x80)
            nlen = b & 0x7F
            name = fnt[pos : pos + nlen].decode('shift_jis', errors='replace')
            pos += nlen
            if is_dir:
                sub_dir = struct.unpack_from('<H', fnt, pos)[0]
                pos += 2
                walk(sub_dir, prefix + name + '/')
            else:
                foff, fend = struct.unpack_from('<II', fat, fid * 8)
                files[prefix + name] = (fid, foff, fend - foff)
                fid += 1

    walk(0xF000, '')
    return files, fat_off, fat_size


def parse_nftr(data: bytes) -> tuple[dict[int, tuple[int, int, int]], dict[int, int]]:
    """Parse CWDH glyph advance widths and CMAP character mappings from an NFTR font."""
    _, _, _, hsize, blocks = struct.unpack_from('<HHIHH', data, 4)
    pos = hsize
    cwdh: dict[int, tuple[int, int, int]] = {}
    cmap: dict[int, int] = {}

    for _ in range(blocks):
        bmag = data[pos : pos + 4]
        bsz = struct.unpack_from('<I', data, pos + 4)[0]
        body = data[pos + 8 : pos + bsz]
        if bmag == b'HDWC':
            first, last, _ = struct.unpack_from('<HHI', body, 0)
            for idx in range(first, last + 1):
                o = 8 + (idx - first) * 3
                if o + 3 <= len(body):
                    cwdh[idx] = struct.unpack_from('<bBB', body, o)
        elif bmag == b'PAMC':
            cfirst, clast, ctype, _ = struct.unpack_from('<HHII', body, 0)
            if ctype == 0:
                g0 = struct.unpack_from('<H', body, 12)[0]
                for c in range(cfirst, clast + 1):
                    cmap[c] = g0 + (c - cfirst)
            elif ctype == 1:
                for i, c in enumerate(range(cfirst, clast + 1)):
                    g = struct.unpack_from('<H', body, 12 + i * 2)[0]
                    if g != 0xFFFF:
                        cmap[c] = g
            elif ctype == 2:
                cnt = struct.unpack_from('<H', body, 12)[0]
                for i in range(cnt):
                    c, g = struct.unpack_from('<HH', body, 14 + i * 4)
                    cmap[c] = g
        pos += bsz

    return cwdh, cmap


def measure_px(
    text: str,
    font: tuple[dict[int, tuple[int, int, int]], dict[int, int]],
    hspace: int = 1,
) -> int:
    """Measure the exact rendered pixel width of a Shift-JIS string using an NFTR font."""
    cwdh, cmap = font
    s_bytes = text.encode('shift_jis')
    px = 0
    i = 0
    while i < len(s_bytes):
        b = s_bytes[i]
        if b == 0:
            break
        if (0x81 <= b <= 0x9F) or (0xE0 <= b <= 0xFC):
            code = (b << 8) | s_bytes[i + 1]
            i += 2
        else:
            code = b
            i += 1
        g = cmap.get(code)
        w = cwdh[g][2] if (g is not None and g in cwdh) else 8
        px += w + hspace
    return px


def parse_dngc(data: bytes) -> list[tuple[str, str]]:
    """Parse a DNGC string-pair table (used by tutorial_main_help, sub_help, sub_msg)."""
    assert data[:4] == b'DNGC', f'Invalid DNGC magic: {data[:4]!r}'
    cnt = struct.unpack_from('<I', data, 4)[0]
    offs = struct.unpack_from(f'<{cnt}I', data, 8)
    ents: list[tuple[str, str]] = []
    for o in offs:
        l1 = struct.unpack_from('<H', data, o)[0]
        s1 = data[o + 2 : o + 2 + l1].rstrip(b'\x00').decode('shift_jis')
        p2 = o + 2 + l1
        if p2 % 2:
            p2 += 1
        l2 = struct.unpack_from('<H', data, p2)[0]
        s2 = data[p2 + 2 : p2 + 2 + l2].rstrip(b'\x00').decode('shift_jis')
        ents.append((s1, s2))
    return ents


def build_dngc(ents: list[tuple[str, str]]) -> bytes:
    """Serialize a list of (s1, s2) Shift-JIS string pairs into a DNGC container."""
    cnt = len(ents)
    hdr_sz = 8 + cnt * 4
    body = bytearray()
    offs: list[int] = []
    for s1, s2 in ents:
        b1 = s1.encode('shift_jis') + b'\x00'
        b2 = s2.encode('shift_jis') + b'\x00'
        offs.append(hdr_sz + len(body))
        body += struct.pack('<H', len(b1)) + b1
        if (hdr_sz + len(body)) % 2:
            body += b'\x00'
        body += struct.pack('<H', len(b2)) + b2
        if (hdr_sz + len(body)) % 2:
            body += b'\x00'
    out = bytearray(b'DNGC') + struct.pack('<I', cnt)
    for o in offs:
        out += struct.pack('<I', o)
    out += body
    return bytes(out)


def parse_dmst(data: bytes) -> list[tuple[int, int, bytes]]:
    """Parse a DMST message table (used by data/msg/tutorial.mst)."""
    assert data[:4] == b'DMST', f'Invalid DMST magic: {data[:4]!r}'
    cnt = struct.unpack_from('<I', data, 4)[0]
    offs = struct.unpack_from(f'<{cnt}I', data, 8)
    ents: list[tuple[int, int, bytes]] = []
    for o in offs:
        u1, u2, slen = struct.unpack_from('<III', data, o)
        s = data[o + 12 : o + 12 + slen]
        ents.append((u1, u2, s))
    return ents


def build_dmst(ents: list[tuple[int, int, bytes]]) -> bytes:
    """Serialize entries back into a DMST message table."""
    cnt = len(ents)
    hdr_sz = 8 + cnt * 4
    body = bytearray()
    offs: list[int] = []
    for u1, u2, s in ents:
        offs.append(hdr_sz + len(body))
        body += struct.pack('<III', u1, u2, len(s)) + s
    out = bytearray(b'DMST') + struct.pack('<I', cnt)
    for o in offs:
        out += struct.pack('<I', o)
    out += body
    return bytes(out)
