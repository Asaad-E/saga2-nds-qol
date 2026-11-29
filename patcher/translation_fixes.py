"""Exhaustive translation bug fixes for SaGa 2 (NDS, Crimson Nocturnal EN v2.12).

Fixes every confirmed issue found in the full binary/text audit across ARM9, OV9_1,
DCPB scripts (.scripb), DMST dialogue archives (.mst), DNGC tables (.bin), and
static UI tables (.msb):

  1. Critical script corruption & wrong-Relic mistranslation:
     - data/script/symbol/jamp1.scripb (table shifted by 2 slots, overwriting 'in'/'out')
     - data/script/field/2ta.scripb (table shifted by 1 slot, overwriting MUESE2.mst path)
     - data/msg/world_002.mst #45 ('Flame Magi' -> 'Ice Crystal', JP was 氷のマギ)
  2. Untranslated live text, broken escapes/tags & binary UI bugs:
     - ARM9 @ 0x02101C30 (untranslated Japanese Arena fight #2 message)
     - ARM9 @ 0x02116160 (untranslated '非表示' UI fallback -> 'Hidden')
     - ARM9 @ 0x020B78A4, 0x020B78C6 (battle Thread of Fate popup text window
       widened 40 px -> 48 px so Family/Friend/Strife/Loner Lv1-9 never clip)
     - OV9_1 @ 0x02174A0C (double leading apostrophe "''%s' learned!")
     - data/script/field/2rp.scripb str#5 (untranslated '５００ＭＰを手に入れた！')
     - data/msg/MUESE1.mst #217 (broken fullwidth closing paren in '(主人公名）')
     - data/msg/MUESE1.mst #265 (broken '\\So' escape instead of '\\nSo')
     - data/msg/camp_static_msg.msb #126 (missing space in '%s⇔%sRelationship')
  3. Non-tutorial DMST dialogue box pixel overflows (> 232 px in iwa_min.NFTR, hSpace=1).
  4. All 44+ confirmed spelling typos, doubled words, missing spaces & stray punctuation.
  5. Relic/item obtain-popup terminology unification against canonical legend_name.bin /
     item_help.bin names, quest title fix, Excel auto-date repair, and '..' -> '...' polish.
"""

from __future__ import annotations

import re

from .nitrofs import (
    build_dcpb,
    build_dmst_full,
    build_dngc,
    build_msb,
    measure_px,
    parse_dcpb,
    parse_dmst_full,
    parse_dngc,
    parse_msb,
)

# ---------------------------------------------------------------------------
# 1. In-place binary string patches (ARM9 & OV9_1) — exact byte budgets
# ---------------------------------------------------------------------------

# (vaddr, expected_bytes, patched_bytes) — all strictly equal length!
ARM9_TEXT_PATCHES: dict[str, tuple[int, bytes, bytes]] = {
    # Arena 5-fight gauntlet round 2 (between round 1 @ 0x20FC034 and round 3 @ 0x20FC050)
    'arena_fight2_jp': (
        0x02101C30,
        'なかなかやるな。\\n次は、第２戦目だ！'.encode('cp932') + b'\x00\x00\x00\x00',
        b'Not bad.\\nNext is fight number 2!' + b'\x00' * 7,
    ),
    # UI row fallback label right next to 'Ｎｏｔｈｉｎｇ' (0x020A0D58/0x020A0D5C)
    'ui_hidden_jp': (
        0x02116160,
        '非表示'.encode('cp932') + b'\x00\x00',
        b'Hidden\x00\x00',
    ),
    # Battle Thread of Fate popup (renkei6.NCGR on BG2, text on BG3 @ X=+32):
    # Vanilla allocates W=0x28 (40 px = 5 tiles, X=32..71), clipping Family Lv1-9 (41-44 px),
    # Friend Lv2-9 (43 px), Strife Lv2-9 (42 px), and Loner Lv2-9 (41 px) in system.NFTR (hSpace=1).
    # Widening to W=0x30 (48 px = 6 tiles, X=32..79) uses the free BG3 tile before the count
    # widget at X=+80 (0x50); all 72 Fate names (max 44 px -> X=32..75) stay inside the cream
    # area (X=30..76) before the dark box border at X=77.
    'battle_fate_popup_width': (
        0x020B78A4,
        b'\x28\x20',  # movs r0, #0x28 (40 px; also spilled to [sp, #0x38])
        b'\x30\x20',  # movs r0, #0x30 (48 px)
    ),
    # Compensate [sp, #0x38] reuse when computing InitTextWindow vtable offset (0x11C):
    # vanilla 0x28 + 0xF4 = 0x11C -> patched 0x30 + 0xEC = 0x11C.
    'battle_fate_popup_vtable_comp': (
        0x020B78C6,
        b'\xf4\x35',  # adds r5, #0xf4
        b'\xec\x35',  # adds r5, #0xec
    ),
}

# (ov_id, vaddr, expected_bytes, patched_bytes)
OV9_TEXT_PATCHES: dict[str, tuple[int, int, bytes, bytes]] = {
    # Esper learned-ability battle popup had a double leading apostrophe
    'ov1_learned_quote': (
        1,
        0x02174A0C,
        b"''%s' learned!\x00\x00",
        b"'%s' learned!\x00\x00\x00",
    ),
}

# ---------------------------------------------------------------------------
# 2. DCPB (.scripb) fixes — exact slot verification before replacement
# ---------------------------------------------------------------------------

# Map: nitrofs_path -> {slot_idx: (expected_en_str, fixed_en_str)}
DCPB_SLOT_FIXES: dict[str, dict[int, tuple[str, str]]] = {
    # Critical: entire 13-slot table shifted up by 2 slots!
    'data/script/symbol/jamp1.scripb': {
        0: ('Go where?', 'in'),
        1: ('In front of weapon shop/tool shop #1', 'out'),
        2: ('In front of weapon shop #2', 'Go where?'),
        3: ('In front of tool shop #2', 'In front of weapon shop/tool shop #1'),
        4: ('Exit/entrance', 'In front of weapon shop #2'),
        5: ("Don't go anywhere", 'In front of tool shop #2'),
        6: ("All right, I'll send you there!", 'Exit/entrance'),
        7: ("All right, I'll send you there!", "Don't go anywhere"),
        8: ("All right, I'll send you there!", "All right, I'll send you there!"),
        9: ("All right, I'll send you there!", "All right, I'll send you there!"),
        10: (
            'Is that so?\\pWhen you want to go to another shop,\\ntalk to me.',
            "All right, I'll send you there!",
        ),
        11: ('', "All right, I'll send you there!"),
        12: ('', 'Is that so?\\pWhen you want to go to another shop,\\ntalk to me.'),
    },
    # Critical: slots 4..6 shifted up by 1, overwriting MUESE2.mst filepath!
    'data/script/field/2ta.scripb': {
        4: ('../data/msg/MUESE2.mst', ' バトルかいし'),
        5: ('500 MP obtained!', '../data/msg/MUESE2.mst'),
        6: ('', '500 MP obtained!'),
    },
    # High: untranslated Muse MP reward
    'data/script/field/2rp.scripb': {
        5: ('５００ＭＰを手に入れた！', '500 MP obtained!'),
    },
    # Medium: typos & double space
    'data/script/scene/tanren.scripb': {
        0: (
            'Because of Discipline, abilties are going down',
            'Because of Discipline, abilities are going down',
        ),
    },
    'data/script/scene/scn_meuse.scripb': {
        11: ('Lio gave an evluation', 'Lio gave an evaluation'),
        12: ('Erato gave an evluation', 'Erato gave an evaluation'),
        13: ('Urania gave an evluation', 'Urania gave an evaluation'),
    },
    'data/script/field/m32.scripb': {
        19: ('"Barrier  Jacket" obtained!', '"Barrier Jacket" obtained!'),
    },
    # Low: Excel auto-date corruption on debug step strings
    'data/script/field/w01t01a09.scripb': {
        21: ('1-Apr', '4-1'),
        22: ('2-Apr', '4-2'),
        23: ('3-Apr', '4-3'),
        24: ('4-Apr', '4-4'),
        41: ('1-May', '5-1'),
        42: ('2-May', '5-2'),
        43: ('3-May', '5-3'),
    },
    # Low: Relic & item obtain-popup terminology unification against legend_name.bin / item_help.bin
    'data/script/field/k05.scripb': {
        7: ('"Giant Clan\'s Drops" obtained!', '"Giants\' Drops" obtained!'),
    },
    'data/script/field/ta1.scripb': {
        7: ('"Giant Clan\'s Drops" obtained!', '"Giants\' Drops" obtained!'),
    },
    'data/script/field/m08.scripb': {
        15: ('"Genji\'s Kote" obtained!', '"Genji Gloves" obtained!'),
        19: ('"Kong Ming\'s Shoes" obtained!', '"Kongming\'s Shoes" obtained!'),
    },
    'data/script/field/m24.scripb': {
        23: ('"Dragon Scale Shoes" obtained!', '"Dragon Scale Boots" obtained!'),
    },
    'data/script/field/w03d02a02.scripb': {
        2: ('Relic "Flame Crystal" obtained!', 'Relic "Fire Crystal" obtained!'),
    },
    'data/script/field/w03d02a03.scripb': {
        2: ('Relic "Flame Crystal" obtained!', 'Relic "Fire Crystal" obtained!'),
    },
    'data/script/field/w03d02a04.scripb': {
        2: ('Relic "Flame Crystal" obtained!', 'Relic "Fire Crystal" obtained!'),
    },
    'data/script/field/w03d02a05.scripb': {
        2: ('Relic "Flame Crystal" obtained!', 'Relic "Fire Crystal" obtained!'),
    },
    'data/script/field/w03d02a06.scripb': {
        2: ('Relic "Flame Crystal" obtained!', 'Relic "Fire Crystal" obtained!'),
    },
    'data/script/field/w03d02a07.scripb': {
        2: ('Relic "Flame Crystal" obtained!', 'Relic "Fire Crystal" obtained!'),
    },
    'data/script/field/w05f01a01.scripb': {
        14: ('Relic "Flame Crystal" obtained!', 'Relic "Fire Crystal" obtained!'),
    },
    'data/script/field/w08d01a15.scripb': {
        38: ('Relic "Flame Crystal" obtained!', 'Relic "Fire Crystal" obtained!'),
        47: ('Relic "Flame Crystal" obtained!', 'Relic "Fire Crystal" obtained!'),
    },
    'data/script/field/w12d01a03.scripb': {
        9: ('Relic "Flame Crystal" obtained!', 'Relic "Fire Crystal" obtained!'),
    },
    'data/script/field/w12d01a04.scripb': {
        10: ('Relic "Flame Crystal" obtained!', 'Relic "Fire Crystal" obtained!'),
        12: ('Relic "Dragon\'s Horn" obtained!', 'Relic "Dragon Horn" obtained!'),
    },
    'data/script/symbol/apollon.scripb': {
        6: ('Relic "Solar Torch" obtained!', 'Relic "Sun Torch" obtained!'),
    },
    'data/script/symbol/kai.scripb': {
        21: ('Relic "Defense Magi" obtained!', 'Relic "Defense Crystal" obtained!'),
    },
    'data/script/symbol/m10_01.scripb': {
        15: ('"Flare Book" obtained!', '"Flare Tome" obtained!'),
    },
    'data/script/symbol/town101.scripb': {
        14: ('"Scarlet Hairpin" obtained!', '"Scarlet Kanzashi" obtained!'),
    },
}

# ---------------------------------------------------------------------------
# 3. Static .msb UI string fixes
# ---------------------------------------------------------------------------

MSB_SLOT_FIXES: dict[str, dict[int, tuple[str, str]]] = {
    'data/msg/camp_static_msg.msb': {
        126: (
            '%s⇔%sRelationship『%s%d』\u3000\u3000\u3000',
            '%s⇔%s Relationship『%s%d』\u3000\u3000',
        ),
    },
    # Shorten overflowing item-effect stat labels so every label fits inside the
    # native JP 69 px stat-box limit (prevents 'SPRT RECOVERY×' / 'PERCENT RECOVERY' clipping).
    'data/msg/btl_static_msg.msb': {
        112: ('RECOVERY %3d', 'HEAL %3d'),
        113: ('SPRT RECOVERY×%3d', 'SPRT HEAL×%3d'),
        114: ('PERCENT RECOVERY %3d%', 'HEAL %3d%'),
        115: ('EVASION %3d%', 'EVADE %3d%'),
        116: ('AGL EVASION', 'AGL EVADE'),
    },
}

# ---------------------------------------------------------------------------
# 4. DNGC (.bin) string-pair fixes (substring replacements verified per entry)
# ---------------------------------------------------------------------------

# Map: nitrofs_path -> list of (entry_idx, field_idx [0=s1, 1=s2], old_substr, new_substr)
DNGC_FIXES: dict[str, list[tuple[int, int, str, str]]] = {
    'data/item/item_help.bin': [
        (397, 0, 'Ｃｉｃｕｉｔ', 'Ｃｉｒｃｕｉｔ'),
        (72, 1, 'ｒｅｃｏｉｌｅｓｓ', 'ｒｅｃｏｉｌｌｅｓｓ'),
        (120, 1, 'Ｓｈｉｎｅｙ', 'Ｓｈｉｎｙ'),
        (140, 1, 'ｉｉｆｅ', 'ｌｉｆｅ'),
        (248, 1, 'ｍａｇｉｃｉｃａｌ', 'ｍａｇｉｃａｌ'),
        (387, 1, 'ｈｉｇｌｙ', 'ｈｉｇｈｌｙ'),
    ],
    'data/item/chain_help.bin': [
        (213, 0, 'Ａｔａｃｋ', 'Ａｔｔａｃｋ'),
    ],
    'data/chara/chara_help.bin': [
        (9, 1, 'moderate srength', 'moderate strength'),
        (244, 1, 'Right Shachichoko', 'Right Shachihoko'),
    ],
    'data/event/memo_message.bin': [
        (116, 1, 'goods..', 'goods...'),
        (142, 1, 'anceint', 'ancient'),
    ],
    'data/event/mainevent_message.bin': [
        (101, 1, 'theTenchヴ-Gumi,  ran', 'the Tenchヴ-Gumi, ran'),
    ],
    'data/event/subevent_message.bin': [
        (5, 1, 'Respira', 'Repsira'),
        (13, 1, 'powerfull', 'powerful'),
        (32, 1, 'excaped', 'escaped'),
        (46, 0, 'Contents of the Treasure Quest', 'Contents of the Treasure Chest'),
    ],
}

# ---------------------------------------------------------------------------
# 5. DMST (.mst) non-tutorial text fixes
# ---------------------------------------------------------------------------

# Map: nitrofs_path -> list of (entry_idx, slot_spec [int or None=all dialogue slots], old_substr, new_substr)
DMST_TEXT_FIXES: dict[str, list[tuple[int, int | None, str, str]]] = {
    'data/msg/MUESE1.mst': [
        # High: broken fullwidth closing paren prevents name substitution
        (217, 0, '(主人公名）', '(主人公名)'),
        # Medium: stray leading question mark
        (261, 0, '?What?', 'What?'),
        # High: broken \So escape instead of \nSo (+ causes 263 px overflow)
        (265, 0, '\\So soon', '\\nSo soon'),
    ],
    'data/msg/MUESE2.mst': [
        (20, 0, '"Fairy Glass Bottle"', '"Fairies\' Glass Bottle"'),
        (107, 0, 'way to to do it.', 'way to do it.'),
        (124, 0, 'uselss', 'useless'),
    ],
    'data/msg/MUESE3.mst': [
        (171, 0, 'catastropic', 'catastrophic'),
    ],
    'data/msg/NPC_msg.mst': [
        (12, 0, 'apperciate', 'appreciate'),
        (29, 0, 'aquire', 'acquire'),
    ],
    'data/msg/Sraim.mst': [
        (50, 0, 'WirelessTransmission', 'Wireless Transmission'),
        (
            50,
            0,
            "If you're still in one piece at the end of the \\nbattle, your team name will go back to what it was.",
            "If you're still in one piece after battle,\\nyour team name will go back to what it was.",
        ),
        (67, 0, 'WirelessTransmission', 'Wireless Transmission'),
        (
            67,
            0,
            "If you're still in one piece at the end of the \\nbattle, your team name will go back to what it was.",
            "If you're still in one piece after battle,\\nyour team name will go back to what it was.",
        ),
    ],
    'data/msg/System_msg.mst': [
        (17, 0, '"Solar Torch"', '"Sun Torch"'),
        (23, 0, '"Strength Magi"', '"Power Crystal"'),
        (24, 0, '"Agility Magi"', '"Speed Crystal"'),
        (25, 0, '"Magic Power Magi"', '"Magic Crystal"'),
        (26, 0, '"Lightning Magi"', '"Lightning Crystal"'),
        (27, 0, '"Poison Magi"', '"Poison Crystal"'),
        (28, 0, '"Ice Magi"', '"Ice Crystal"'),
        (29, 0, '"Flame Magi"', '"Fire Crystal"'),
    ],
    'data/msg/SUBEVENT1.mst': [
        (43, None, 'somethingn', 'something'),
    ],
    'data/msg/SUBEVENT2.mst': [
        (
            61,
            None,
            "Alright, when the next earthquake occurs, we'll \\nhave a contest to see who can run the farthest!",
            "Alright, when the next earthquake hits,\\nwe'll see who can run the farthest!",
        ),
    ],
    'data/msg/SUBEVENT3.mst': [
        (9, 4, 'shiney', 'shiny'),
        (
            26,
            0,
            'That was the plan, but a lot of people come here,\\nand before I knew it, all this commotion started...',
            'That was the plan, but lots of people came\\nand before I knew it, this commotion started...',
        ),
        (37, 4, 'afterall...', 'after all...'),
        (54, 4, 'forlove', 'for love'),
        (
            58,
            None,
            "This is where that person lives that is waiting for\\nthe Guardian secrets we've been holding onto.",
            "This is where the person waiting for the\\nGuardian secrets we've held onto lives.",
        ),
        (
            58,
            2,
            'This is where that person lives that is waiting for\\nthe Guardian secrets we have been holding onto.',
            'This is where the person waiting for the\\nGuardian secrets we have held onto lives.',
        ),
        (89, 0, '"Flare Book"', '"Flare Tome"'),
    ],
    'data/msg/SUBEVENT4.mst': [
        (69, None, 'oveheard', 'overheard'),
        (79, 4, 'Noworry', 'No worry'),
        (82, None, 'hanwas', 'haniwas'),
        (107, None, 'defintely', 'definitely'),
        (109, None, 'anwyays', 'anyways'),
        (109, 2, 'anwyay', 'anyway'),
    ],
    'data/msg/SUBEVENT7.mst': [
        (35, 0, '.Wait a minute', 'Wait a minute'),
        (106, 2, 'goinvestigate', 'go investigate'),
    ],
    'data/msg/SUBEVENT8.mst': [
        (66, None, 'are distract \\neach other ', 'are distracting\\neach other. '),
        (155, 4, 'attackeing', 'attacking'),
    ],
    'data/msg/SUBEVENT9.mst': [
        (4, 2, 'willl', 'will'),
        (8, None, 'seperately', 'separately'),
        (117, 0, 'momento', 'memento'),
        (122, 0, 'hasnt', "hasn't"),
    ],
    'data/msg/SUBEVENT10.mst': [
        # Grammar fix ('does exists' -> 'does exist') + concise wording prevents 1-word orphan page
        (
            2,
            0,
            '... but there is a recent rumor among the villagers\\nthat such a thing does exists in this world.',
            '...but a recent rumor among the villagers\\nsays such a thing does exist in this world.',
        ),
        (
            8,
            0,
            '... but there is a recent rumor among the villagers\\nthat such a thing does exists in this world.',
            '...but a recent rumor among the villagers\\nsays such a thing does exist in this world.',
        ),
        (
            14,
            0,
            '... but there is a recent rumor among the villagers\\nthat such a thing does exists in this world.',
            '...but a recent rumor among the villagers\\nsays such a thing does exist in this world.',
        ),
        (
            21,
            0,
            '... but there is a recent rumor among the villagers\\nthat such a thing does exists in this world.',
            '...but a recent rumor among the villagers\\nsays such a thing does exist in this world.',
        ),
    ],
    'data/msg/SUBEVENT12.mst': [
        (30, 0, 'tranformed', 'transformed'),
    ],
    'data/msg/world_001.mst': [
        (60, 0, 'existance', 'existence'),
    ],
    'data/msg/world_002.mst': [
        (43, 0, '"Agility Magi"', '"Speed Crystal"'),
        (44, 0, '"Magic Power Magi"', '"Magic Crystal"'),
        # Critical wrong-Relic mistranslation: JP is 秘宝『氷のマギ』 (Ice Crystal)!
        (45, 0, '"Flame Magi"', '"Ice Crystal"'),
        (46, 0, '"Lightning Magi"', '"Lightning Crystal"'),
        (47, 0, '"Poison Magi"', '"Poison Crystal"'),
        (49, 0, '"Defense Magi"', '"Defense Crystal"'),
    ],
    'data/msg/world_004.mst': [
        (27, 0, 'apperciate', 'appreciate'),
        (30, 0, 'Wahhh,I', 'Wahhh, I'),
        (35, 2, 'cannnot', 'cannot'),
    ],
    'data/msg/world_008.mst': [
        (11, 0, "you'll  ride", "you'll ride"),
    ],
    'data/msg/world_009.mst': [
        (85, 0, 'last weeks pay', "last week's pay"),
        (101, 0, 'that  everything', 'that everything'),
    ],
    'data/msg/world_011.mst': [
        (44, 0, '"Strength Magi"', '"Power Crystal"'),
        (45, 0, '"Magic Power Magi"', '"Magic Crystal"'),
        (46, 0, '"Defense Magi" obtained!\'', '"Defense Crystal" obtained!'),
        (47, 0, '"Flame Magi"', '"Fire Crystal"'),
        (48, 0, '"Lightning Magi"', '"Lightning Crystal"'),
        (50, 0, '"Strength Magi"', '"Power Crystal"'),
        (51, 0, '"Magic Power Magi"', '"Magic Crystal"'),
        (52, 0, '"Defense Magi" obtained!\'', '"Defense Crystal" obtained!'),
        (53, 0, '"Flame Magi"', '"Fire Crystal"'),
        (54, 0, '"Lightning Magi"', '"Lightning Crystal"'),
    ],
}

VALID_NAME_TAGS = ('(主人公名)', '(仲間名１)', '(仲間名２)', '(仲間名３)')
DOUBLE_DOT_RE = re.compile(r'(?<!\.)\.\.(?!\.)')
MAX_DMST_LINE_PX = 232


def _dialogue_slots(sub_cnt: int) -> list[int]:
    """Return user-visible dialogue sub-entry indices (excluding speaker/dev-note slots)."""
    if sub_cnt in (1, 2, 3):
        return [0]
    if sub_cnt in (6, 7, 8):
        return [0, 1, 2, 3, 4, 5]
    return list(range(sub_cnt))


def measure_dialogue_line_px(
    line: str,
    iwa_font: tuple[dict[int, tuple[int, int, int]], dict[int, int]],
    tag_sample: str = 'Hero',
    hspace: int = 1,
) -> int:
    """Measure visible pixel width of one dialogue line (ignoring trailing spaces)."""
    vis = line.rstrip(' \u3000')
    for tag in VALID_NAME_TAGS:
        vis = vis.replace(tag, tag_sample)
    if not vis:
        return 0
    return measure_px(vis, iwa_font, hspace) - hspace


def _rewrap_dialogue_page(
    page_text: str,
    iwa_font: tuple[dict[int, tuple[int, int, int]], dict[int, int]],
    prefer_max_px: int = 224,
    hard_max_px: int = 230,
) -> list[str]:
    """Re-wrap an overflowing dialogue page into balanced <=2-line pages <= hard_max_px.

    First attempts a clean, globally balanced 2-line split (preferring <= prefer_max_px,
    falling back to <= hard_max_px to avoid awkward 1-word orphan page breaks).
    Only splits across multiple \\p pages if the text genuinely exceeds 2 lines.
    """
    clean = re.sub(r'[ \t]+', ' ', page_text.replace('\\n', ' ')).strip()
    if not clean:
        return ['']
    if measure_dialogue_line_px(clean, iwa_font) <= prefer_max_px:
        return [clean]

    words = clean.split(' ')
    # Try optimal balanced 2-line split within prefer_max_px, then within hard_max_px
    for limit in (prefer_max_px, hard_max_px):
        best: tuple[int, str, str] | None = None
        for k in range(1, len(words)):
            l1 = ' '.join(words[:k])
            l2 = ' '.join(words[k:])
            w1 = measure_dialogue_line_px(l1, iwa_font)
            w2 = measure_dialogue_line_px(l2, iwa_font)
            if w1 <= limit and w2 <= limit:
                diff = abs(w1 - w2)
                if best is None or diff < best[0]:
                    best = (diff, l1, l2)
        if best is not None:
            return [best[1] + '\\n' + best[2]]

    # Multi-page fallback: greedy wrap <= prefer_max_px, grouped into <=2-line \p pages
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        cand = cur + ' ' + w
        if measure_dialogue_line_px(cand, iwa_font) <= prefer_max_px:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)

    pages: list[str] = []
    for i in range(0, len(lines), 2):
        chunk = lines[i : i + 2]
        if len(chunk) == 2:
            pages.append(chunk[0] + '\\n' + chunk[1])
        else:
            pages.append(chunk[0])
    return pages


def _replace_raw_str(orig_raw: bytes, new_str: str) -> bytes:
    """Encode new_str in CP932, preserving original NUL-termination convention."""
    had_nul = orig_raw.endswith(b'\x00')
    enc = new_str.encode('cp932')
    return enc + b'\x00' if had_nul else enc


def fix_translation_bugs(
    rom: bytes,
    files: dict[str, tuple[int, int, int]],
    iwa_font: tuple[dict[int, tuple[int, int, int]], dict[int, int]],
) -> tuple[dict[str, bytes], dict[str, int]]:
    """Patch all verified EN v2.12 translation bugs across NitroFS text containers.

    Tutorial files (tutorial_main_help.bin, tutorial_sub_help.bin, tutorial_sub_msg.bin,
    data/msg/tutorial.mst) are handled separately by patcher.tutorial_fix.

    Returns:
        (patched_files_map, stats_dict)
    """

    def get_raw(name: str) -> bytes:
        _, off, sz = files[name]
        return rom[off : off + sz]

    patched: dict[str, bytes] = {}
    stats = {
        'dcpb_files': 0,
        'dcpb_slots': 0,
        'msb_files': 0,
        'dngc_files': 0,
        'dngc_edits': 0,
        'dmst_files': 0,
        'dmst_text_edits': 0,
        'dmst_ellipsis_edits': 0,
        'dmst_pages_rewrapped': 0,
    }

    # --- A. DCPB (.scripb) fixes ---
    for fname, slot_map in DCPB_SLOT_FIXES.items():
        prefix, strs, tail = parse_dcpb(get_raw(fname))
        new_strs = list(strs)
        for slot_idx, (expected, fixed) in slot_map.items():
            actual = new_strs[slot_idx].rstrip(b'\x00').decode('cp932')
            assert actual == expected, (
                f'DCPB mismatch in {fname} str#{slot_idx}: got {actual!r}, expected {expected!r}'
            )
            new_strs[slot_idx] = _replace_raw_str(new_strs[slot_idx], fixed)
            stats['dcpb_slots'] += 1
        patched[fname] = build_dcpb(prefix, new_strs, tail)
        stats['dcpb_files'] += 1

    # --- B. MSB (.msb) fixes ---
    for fname, slot_map in MSB_SLOT_FIXES.items():
        strs, tail = parse_msb(get_raw(fname))
        new_strs = list(strs)
        for slot_idx, (expected, fixed) in slot_map.items():
            actual = new_strs[slot_idx].rstrip(b'\x00').decode('cp932')
            assert actual == expected, (
                f'MSB mismatch in {fname} #{slot_idx}: got {actual!r}, expected {expected!r}'
            )
            new_strs[slot_idx] = _replace_raw_str(new_strs[slot_idx], fixed)
        patched[fname] = build_msb(new_strs, tail)
        stats['msb_files'] += 1

    # --- C. DNGC (.bin) fixes ---
    for fname, edits in DNGC_FIXES.items():
        ents = parse_dngc(get_raw(fname))
        for entry_idx, field_idx, old_sub, new_sub in edits:
            s1, s2 = ents[entry_idx]
            target = s1 if field_idx == 0 else s2
            assert old_sub in target, (
                f'DNGC expected substring {old_sub!r} not found in {fname} #{entry_idx}.s{field_idx + 1}: {target!r}'
            )
            updated = target.replace(old_sub, new_sub, 1)
            ents[entry_idx] = (updated, s2) if field_idx == 0 else (s1, updated)
            stats['dngc_edits'] += 1
        patched[fname] = build_dngc(ents)
        stats['dngc_files'] += 1

    # --- D. Non-tutorial DMST (.mst) fixes (targeted edits + '..' -> '...' + pixel overflow wrap) ---
    for fname in sorted(files):
        if not fname.endswith('.mst') or fname == 'data/msg/tutorial.mst':
            continue
        raw = get_raw(fname)
        entries = parse_dmst_full(raw)
        modified = False

        # D1. Apply targeted text fixes with strict verification
        for entry_idx, slot_spec, old_sub, new_sub in DMST_TEXT_FIXES.get(fname, []):
            subs = entries[entry_idx]
            target_slots = (
                [slot_spec] if slot_spec is not None else _dialogue_slots(len(subs))
            )
            hit_any = False
            for s_i in target_slots:
                txt = subs[s_i].rstrip(b'\x00').decode('cp932')
                if old_sub in txt:
                    new_txt = txt.replace(old_sub, new_sub)
                    subs[s_i] = _replace_raw_str(subs[s_i], new_txt)
                    hit_any = True
                    modified = True
                    stats['dmst_text_edits'] += 1
            assert hit_any, (
                f'DMST expected substring {old_sub!r} not found in {fname} #{entry_idx} (slots={target_slots})'
            )

        # D2. Normalize informal two-dot ellipses '..' -> '...' & re-wrap any line > 232 px
        for entry_idx, subs in enumerate(entries):
            for s_i in _dialogue_slots(len(subs)):
                txt = subs[s_i].rstrip(b'\x00').decode('cp932')
                if not txt or txt == 'deleted message':
                    continue

                new_txt = txt
                if DOUBLE_DOT_RE.search(new_txt):
                    new_txt = DOUBLE_DOT_RE.sub('...', new_txt)
                    stats['dmst_ellipsis_edits'] += 1

                # Check every \p page for lines exceeding MAX_DMST_LINE_PX (232 px)
                out_pages: list[str] = []
                page_changed = False
                for pg in new_txt.split('\\p'):
                    lines = pg.split('\\n')
                    max_w = max(measure_dialogue_line_px(ln, iwa_font) for ln in lines)
                    if max_w > MAX_DMST_LINE_PX:
                        out_pages.extend(_rewrap_dialogue_page(pg, iwa_font))
                        page_changed = True
                        stats['dmst_pages_rewrapped'] += 1
                    else:
                        out_pages.append(pg)
                if page_changed:
                    new_txt = '\\p'.join(out_pages)

                # Strict post-check: every line <= 232 px and every page <= 2 lines!
                for pg_i, pg in enumerate(new_txt.split('\\p')):
                    lines = pg.split('\\n')
                    assert len(lines) <= 2, (
                        f'{fname} #{entry_idx}.sub{s_i} p{pg_i} has {len(lines)} lines: {pg!r}'
                    )
                    for ln in lines:
                        w = measure_dialogue_line_px(ln, iwa_font)
                        assert w <= MAX_DMST_LINE_PX, (
                            f'{fname} #{entry_idx}.sub{s_i} p{pg_i} still overflows ({w}px): {ln!r}'
                        )

                if new_txt != txt:
                    subs[s_i] = _replace_raw_str(subs[s_i], new_txt)
                    modified = True

        if modified:
            patched[fname] = build_dmst_full(entries)
            stats['dmst_files'] += 1

    return patched, stats
