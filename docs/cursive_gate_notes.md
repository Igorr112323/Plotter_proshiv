# Stage 4.6: preliminary cursive gate observations

These are observations, not approvals for automatic use. The final gate must inspect complete rendered words, every required character and digits, and the actual skeletons at document scale.

- **propis**: replaced the ambiguous donor `3` and `5` with hand-drawn open monoline forms; a preliminary digit strip was inspected. Other donor digits still show extra overlapping segments, especially `0`, `1`, `2`, `4`, `6`, `7` and `9`. The base has not passed the gate: its Cyrillic word rendering and donor-filled characters still need inspection and cleanup.
- **scan_student**: the sampled skeleton has doubled strokes and small spurs, particularly in `д`, `в` and `0`. It needs cleaning and table/spacing inspection before it can pass.
- **Miama** (Google Fonts, OFL): the downloaded font lacks all tested Cyrillic lowercase letters, so cannot pass the Russian cursive gate without another source.
- **Marck Script** (Google Fonts, OFL): the original font has Russian cursive letterforms, but its automatically imported skeleton shows loops and extra internal lines. It is not approved as an automatically generated pack without skeleton cleanup and another visual gate.
- **Pecita** (googlefonts/pecita, OFL): the original font has cursive forms and distinctive overbars, but the imported skeleton shows extra internal lines. Not approved without cleanup and another visual gate.
- **Chancery Cursive** (vonglurt/chancerycursive, font OFL): the sampled original Cyrillic includes print-like `г` and `д`; it does not pass the Russian cursive gate. The downloaded default branch has not been verified as version 1.5.0.
- **Russian_Cursive_Cyrillic.svg / shapes.json** (malcolm15/cyrillic-learner PR #24, commit `9e8872448eb97a6b1e9f41a7551b97a6d8caffa5`): the source notes identify the SVG redraw as public domain, with the underlying raster's origin unknown. Visual inspection of the SVG shows Russian cursive forms, but the extracted paths have not been imported or assessed as a complete pack. It lacks digits and Latin in the shown Cyrillic alphabet; any donor-fill and final licensing assessment remain to be performed.

Candidate downloads and preliminary inspection images are local, ignored working data, not shipped fonts or approved packs.
