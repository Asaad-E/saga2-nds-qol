# Tutorial NPC Text Fixes — Summary & Pixel Budgets

## Root Cause
The SaGa 2 text renderer does not auto-wrap text and measures Shift-JIS strings using the glyph advance widths in `system.NFTR` and `iwa_min.NFTR` (`hSpace = 1 px`). In the Crimson Nocturnal EN v2.12 translation:
- Several sub-menu titles exceeded the **184 px** text area of `w_07.NSCR` once the left unread/cursor prefix is included (notably `[01]` *"Learn about weapon proficiency degrees"* at 172 px + prefix).
- Numerous bottom help-bar strings in `tutorial_sub_help.bin` were far too wide (up to **342 px**, exceeding even the 256 px NDS screen width).
- Several dialogue pages in `tutorial_sub_msg.bin` were missing `\n` line breaks completely (`[04]` = 423 px, `[05]` = 353 px, `[07]` = 440 px) or exceeded the native dialogue box width (**232 px** max in the original Japanese ROM).

---

## Verified Pixel Budgets (After Patching)

| UI Element | Font (`hSpace = 1`) | JP Native Max | EN v2.12 Max | Patched Max | Enforced Limit |
| --- | --- | --- | --- | --- | --- |
| Main Menu Titles (`main_help` S1) | `system.NFTR` | 144 px | 132 px | 132 px | <= 148 px |
| Sub-Menu Titles (`sub_help`/`sub_msg` S1) | `system.NFTR` | 161 px | **172 px** | **144 px** | <= 148 px |
| Bottom Help Bar (`sub_help` S2) | `system.NFTR` | 332 px | **342 px** | **209 px** | <= 215 px |
| Dialogue Lines (`sub_msg` S2) | `iwa_min.NFTR` | 232 px | **440 px** | **220 px** | <= 220 px |
| Lines per `\p` Dialogue Page | — | 2 | 2 | **2** | <= 2 |

---

## Modified Sub-Menu Titles (`S1`)

| Index | EN v2.12 Original | Patched | Width (`system.NFTR`) |
| --- | --- | --- | --- |
| `[01]` | `Learn about weapon proficiency degrees` (172 px) | `Learn about weapon proficiency` | 136 px |
| `[08]` | `Learn about the Goddesses of Destiny` (152 px) | `About the Goddesses of Destiny` | 142 px |
| `[31]` | `Where is the buried treasure located?` | `Where is buried treasure located?` | 143 px |
| `[34]` | `Learn about the Area Opaca of Souls` (153 px) | `About the Area Opaca of Souls` | 134 px |

---

## Shortened Help-Bar Descriptions (`sub_help` S2)
21 entries (`[01]`, `[03]`, `[04]`, `[05]`, `[07]`, `[08]`, `[09]`, `[13]`, `[15]`–`[24]`, `[31]`, `[33]`, `[34]`) were tightened into the native `"Explanation of ..."` format so every single description fits on one clean line (<= 209 px).

---

## Dialogue Corrections (`tutorial_sub_msg.bin`)
- **All 35 active entries (`[00]`–`[34]`)** are re-wrapped against `iwa_min.NFTR` (`hSpace = 1 px`) into balanced `<= 2`-line `\p` pages with every line strictly `<= 220 px`. Entry `[35]` (`？？？？？？？？`) is preserved untouched.
- **Typo & spacing fixes applied prior to wrapping:**
  - `and  items` -> `and items`
  - `your  upper screen` -> `your upper screen`
  - `An Espers' growth` -> `an Esper's growth`
  - `Be caseful,` -> `Be careful,`
  - `a defeated monsters'` -> `a defeated monster's`
  - `transormation` -> `transformation`
  - `Mechas have a very proficiency with guns.` -> `Mechas have high proficiency with guns.`
  - `varities of Threads of Fates.` -> `varieties of Threads of Fate.`
  - `What away to get out of a pinch!` -> `What a way to get out of a pinch!`
  - `and continuing to use the same type.` -> `and keep using that same type.`
