"""Tutorial / Explanation NPC text overflow fixes with exact NFTR pixel verification."""

from __future__ import annotations

import re

from .nitrofs import (
    build_dmst,
    build_dngc,
    measure_px,
    parse_dmst,
    parse_dngc,
)

# Shortened sub-menu titles (S1) so every title is <= 148 px in system.NFTR (hSpace=1),
# leaving generous room inside the 184 px w_07.NSCR box even with the unread prefix.
S1_OVERRIDES: dict[int, str] = {
    1: 'Learn about weapon proficiency',
    8: 'About the Goddesses of Destiny',
    31: 'Where is buried treasure located?',
    34: 'About the Area Opaca of Souls',
}

# Shortened bottom help-bar descriptions (S2 of tutorial_sub_help.bin) so every entry
# fits cleanly on a single line (<= 215 px in system.NFTR, hSpace=1) in the native style.
SUB_HELP_S2_OVERRIDES: dict[int, str] = {
    1: 'Explanation of human-only "weapon proficiency".',
    3: 'Explanation of Esper-only "special abilities".',
    4: 'Explanation of Monster-only traits.',
    5: 'Explanation of Monster "meat eating" evolution.',
    7: 'Explanation of Mecha-only equipment.',
    8: 'Explanation of the Goddesses of Destiny.',
    9: 'Explanation of how to meet the Moirae.',
    13: 'Explanation of the Threads of Fate.',
    15: 'Explanation of where to find the Muses.',
    16: "Explanation of Calliope's battle evaluation.",
    17: "Explanation of Polynia's battle evaluation.",
    18: "Explanation of Melmene's battle evaluation.",
    19: "Explanation of Eutere's battle evaluation.",
    20: "Explanation of Thalia's battle evaluation.",
    21: "Explanation of Repsira's battle evaluation.",
    22: "Explanation of Lio's battle evaluation.",
    23: "Explanation of Erato's battle evaluation.",
    24: "Explanation of Urania's battle evaluation.",
    31: 'Explanation of finding buried treasure points.',
    33: 'Explanation of the Arena of the Dead.',
    34: 'Explanation of the Area Opaca of Souls.',
}

# Typo and spacing fixes applied to tutorial_sub_msg.bin before pixel-exact re-wrapping.
MSG_TYPO_FIXES: list[tuple[str, str]] = [
    ('and  items', 'and items'),
    ('and continuing to use the same type.', 'and keep using that same type.'),
    ("An Espers' growth", "an Esper's growth"),
    ('Be caseful,', 'Be careful,'),
    ("a defeated monsters'", "a defeated monster's"),
    ('transormation', 'transformation'),
    ('Mechas have a very proficiency with guns.', 'Mechas have high proficiency with guns.'),
    ('varities of Threads of Fates.', 'varieties of Threads of Fate.'),
    ('What away to get out of a pinch!', 'What a way to get out of a pinch!'),
    ('your  upper screen', 'your upper screen'),
]

# Pixel width limits verified against the original Japanese ROM (JP dialogue max = 232 px).
MAX_MAIN_S1_PX = 148
MAX_MAIN_S2_PX = 220
MAX_SUB_S1_PX = 148
MAX_SUB_HELP_PX = 215
MAX_DIALOGUE_LINE_PX = 220


def wrap_page_to_2line_pages(
    page_text: str,
    font: tuple[dict[int, tuple[int, int, int]], dict[int, int]],
    max_px: int = MAX_DIALOGUE_LINE_PX,
    hspace: int = 1,
) -> list[str]:
    r"""Re-wrap a single \p dialogue page into one or more <=2-line pages.

    Every output line is strictly <= max_px pixels wide in `font` with `hspace`.
    Two-line pages are lightly balanced for cleaner visual appearance.
    """
    clean = re.sub(r'\s+', ' ', page_text.replace('\\n', ' ')).strip()
    if not clean:
        return ['']

    words = clean.split(' ')
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        cand = cur + ' ' + w
        if measure_px(cand, font, hspace) <= max_px:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)

    pages: list[str] = []
    for i in range(0, len(lines), 2):
        chunk = lines[i : i + 2]
        if len(chunk) == 2:
            joined_words = (chunk[0] + ' ' + chunk[1]).split(' ')
            best = (
                abs(measure_px(chunk[0], font, hspace) - measure_px(chunk[1], font, hspace)),
                chunk[0],
                chunk[1],
            )
            for k in range(1, len(joined_words)):
                l1 = ' '.join(joined_words[:k])
                l2 = ' '.join(joined_words[k:])
                w1 = measure_px(l1, font, hspace)
                w2 = measure_px(l2, font, hspace)
                if w1 <= max_px and w2 <= max_px:
                    diff = abs(w1 - w2)
                    if diff < best[0]:
                        best = (diff, l1, l2)
            pages.append(best[1] + '\\n' + best[2])
        else:
            pages.append(chunk[0])
    return pages


def fix_tutorial_texts(
    rom: bytes,
    files: dict[str, tuple[int, int, int]],
    sys_font: tuple[dict[int, tuple[int, int, int]], dict[int, int]],
    iwa_font: tuple[dict[int, tuple[int, int, int]], dict[int, int]],
) -> tuple[dict[str, bytes], list[tuple[str, str]], list[tuple[str, str]]]:
    """Patch and pixel-verify all four tutorial text files in NitroFS."""

    def get_raw(name: str) -> bytes:
        _, off, sz = files[name]
        return rom[off : off + sz]

    main_help = parse_dngc(get_raw('data/event/tutorial_main_help.bin'))
    sub_help = parse_dngc(get_raw('data/event/tutorial_sub_help.bin'))
    sub_msg = parse_dngc(get_raw('data/event/tutorial_sub_msg.bin'))
    dmst = parse_dmst(get_raw('data/msg/tutorial.mst'))

    new_sub_help: list[tuple[str, str]] = []
    new_sub_msg: list[tuple[str, str]] = []

    for i in range(len(sub_help)):
        s1_h, s2_h = sub_help[i]
        _, s2_m = sub_msg[i]

        new_s1 = S1_OVERRIDES.get(i, s1_h)
        new_s2_h = SUB_HELP_S2_OVERRIDES.get(i, s2_h)

        if i == 35:
            # Keep placeholder entry ('？？？？？？？？') untouched.
            new_s2_m = s2_m
        else:
            txt = s2_m
            for old, rep in MSG_TYPO_FIXES:
                txt = txt.replace(old, rep)
            out_pages: list[str] = []
            for pg in txt.split('\\p'):
                out_pages.extend(
                    wrap_page_to_2line_pages(pg, iwa_font, max_px=MAX_DIALOGUE_LINE_PX, hspace=1)
                )
            new_s2_m = '\\p'.join(out_pages)

        new_sub_help.append((new_s1, new_s2_h))
        new_sub_msg.append((new_s1, new_s2_m))

    # Strict pixel-width assertions on every entry.
    for i, (s1, s2) in enumerate(main_help):
        w1 = measure_px(s1, sys_font, 1)
        w2 = measure_px(s2, sys_font, 1)
        assert w1 <= MAX_MAIN_S1_PX, f'main_help[{i}] S1 too wide: {w1}px: {s1!r}'
        assert w2 <= MAX_MAIN_S2_PX, f'main_help[{i}] S2 too wide: {w2}px: {s2!r}'

    for i, (s1, s2) in enumerate(new_sub_help):
        w1 = measure_px(s1, sys_font, 1)
        w2 = measure_px(s2, sys_font, 1)
        assert w1 <= MAX_SUB_S1_PX, f'sub_help[{i}] S1 too wide: {w1}px: {s1!r}'
        assert w2 <= MAX_SUB_HELP_PX, f'sub_help[{i}] S2 too wide: {w2}px: {s2!r}'

    for i, (s1, s2) in enumerate(new_sub_msg):
        w1 = measure_px(s1, sys_font, 1)
        assert w1 <= MAX_SUB_S1_PX, f'sub_msg[{i}] S1 too wide: {w1}px: {s1!r}'
        for pi, pg in enumerate(s2.split('\\p')):
            lines = pg.split('\\n')
            assert len(lines) <= 2, f'sub_msg[{i}] p{pi} has {len(lines)} lines: {pg!r}'
            for li, ln in enumerate(lines):
                w = measure_px(ln, iwa_font, 1)
                assert w <= MAX_DIALOGUE_LINE_PX, (
                    f'sub_msg[{i}] p{pi}L{li} too wide: {w}px: {ln!r}'
                )

    # Mirror all updated strings into data/msg/tutorial.mst.
    new_dmst = list(dmst)
    for i in range(12):
        new_dmst[i] = (dmst[i][0], dmst[i][1], main_help[i][0].encode('shift_jis'))
        new_dmst[12 + i] = (dmst[12 + i][0], dmst[12 + i][1], main_help[i][1].encode('shift_jis'))
    for i in range(36):
        new_dmst[24 + i] = (dmst[24 + i][0], dmst[24 + i][1], new_sub_help[i][0].encode('shift_jis'))
        new_dmst[60 + i] = (dmst[60 + i][0], dmst[60 + i][1], new_sub_help[i][1].encode('shift_jis'))
        if i < 35:
            new_dmst[96 + i] = (
                dmst[96 + i][0],
                dmst[96 + i][1],
                new_sub_msg[i][1].encode('shift_jis'),
            )

    patched_files: dict[str, bytes] = {}
    for path, new_data in (
        ('data/event/tutorial_main_help.bin', build_dngc(main_help)),
        ('data/event/tutorial_sub_help.bin', build_dngc(new_sub_help)),
        ('data/event/tutorial_sub_msg.bin', build_dngc(new_sub_msg)),
        ('data/msg/tutorial.mst', build_dmst(new_dmst)),
    ):
        if new_data != get_raw(path):
            patched_files[path] = new_data
    return patched_files, new_sub_help, new_sub_msg
