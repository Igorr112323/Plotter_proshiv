# Stage 4.6: preliminary cursive gate observations

These are observations, not approvals for automatic use. The final gate must inspect complete rendered words, every required character and digits, and the actual skeletons at document scale.

- **propis**: replaced all ten noisy donor digits with hand-drawn monoline forms, including open `3` and `5`; the digit strip was inspected and is legible. The base has not passed the gate: its Cyrillic word rendering and donor-filled characters still need inspection and cleanup.
- **scan_student**: rebuilt after correcting traversal direction, junction tangent pairing, and removal of internal junction edges. The inspected first-allograph strip and all four key-letter variants show substantially fewer double passes; visually broken `б` variant 1 and `4` variant 3 were removed. The full text audit still shows cramped joins and overlapping capitals, and table-size text has not yet been validated. This is not a final gate pass.
- **Miama** (Google Fonts, OFL): the downloaded font lacks all tested Cyrillic lowercase letters, so cannot pass the Russian cursive gate without another source.
- **Marck Script** (Google Fonts, OFL): the original font has Russian cursive letterforms, but its automatically imported skeleton shows loops and extra internal lines. It is not approved as an automatically generated pack without skeleton cleanup and another visual gate.
- **Pecita** (googlefonts/pecita, OFL): the original font has cursive forms and distinctive overbars, but the imported skeleton shows extra internal lines. Not approved without cleanup and another visual gate.
- **Chancery Cursive** (vonglurt/chancerycursive, font OFL): the sampled original Cyrillic includes print-like `г` and `д`; it does not pass the Russian cursive gate. The downloaded default branch has not been verified as version 1.5.0.
- **Russian_Cursive_Cyrillic.svg / shapes.json** (malcolm15/cyrillic-learner PR #24, commit `9e8872448eb97a6b1e9f41a7551b97a6d8caffa5`): rejected for this short pass. The source notes identify the SVG redraw as public domain, with the underlying raster's origin unknown. Its alphabet visually resembles Russian cursive, but the extracted chains explicitly do not encode stroke order or direction, three capitals are absent, and conversion requires per-glyph anchor and multi-path reconstruction plus donor filling and a complete visual gate. No extracted data are shipped.

Candidate downloads and preliminary inspection images are local, ignored working data, not shipped fonts or approved packs.

## Layout work in progress

Cursive lowercase layout now measures line segments clipped to the −0.9..−0.1 x-height body belt and prevents backwards planned ligatures. A sampled KRN sentence at connectivity 0.85 plans 65/90 joins for propis and 58/90 for scan_student; these are planned joins, not proof of visually correct connected strokes. The refreshed base sheet was inspected: tight strokes remain, especially in propis. The 2×2 table, emitted-join percentage, long-gap guarantee, wrist pauses and final four-sheet gate remain unverified; do not treat this as approval.

## Four preliminary sheets (body-layout iteration)

The base sheet, five-profile sheet, four-column comparison and full page were regenerated with 0.225 mm / #28429C / α 0.88 and inspected. The comparison includes both separate bases and the table; the full-page sample reports 28 blocks and zero pipeline warnings. Those warnings do not detect letter-level overlaps. The hybrid examples still exhibit inconsistent lowercase height / capital-like forms, cramped joins and poor readability in the small table; the five-person visual gate has **not** passed. The current samples are diagnostics, not final acceptance images. The full-page sample reports median float +0.119 mm, not the earlier +0.131 mm baseline, so baseline preservation needs investigation as well. Actual rendered connection continuity and the ≤0.35 x-height gap guarantee remain to be measured; clipping the body bounds alone does not establish either.
