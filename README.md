# NeoticaEmoji

Official dual-mode **Color + Monochrome Emoji 18.0** font and picker catalog for the **Neotica Retro Ecosystem** ([`NeoticaOS`](https://github.com/neotica-systems/NeoticaOS) and [`NeoticaKeyboard`](https://github.com/neotica-systems/NeoticaKeyboard)).

---

## Features

- **Modern Android Emoji Look (Emoji 18.0):** Color `CBDT`/`CBLC` `51×48` PNG strikes derived from Google **Noto Color Emoji** (Unicode 18.0), with per-emoji custom artwork overrides under `overrides/color/`.
- **True Dual-Mode Monochrome Outlines:** Decomposed simple TrueType `glyf` outlines (derived from **OpenMoji-Black** 17.0) scaled to the exact same advance width (`2550` at `upm=2048`), enabling live **Color ↔ Monochrome** switching in NeoticaOS with zero text reflow and zero extra glyph IDs.
- **Flags, Skin Tones, Keycaps & ZWJ without HarfBuzz:** Embeds a compact big-endian **`NEMO` v1** SFNT sequence table (~30 KB) covering:
  - All **270** country & subdivision flags (`🇮🇩`, `🇺🇸`, `🇯🇵`, `🏴󠁧󠁢󠁥󠁮󠁧󠁿`, …)
  - All **675** single-base skin-tone variants (`👍🏻`–`👍🏿`, `👋🏻`–`👋🏿`, `🧑🏻`–`🧑🏿`, …)
  - All **12** keycaps (`0️⃣`–`9️⃣`, `#️⃣`, `*️⃣`)
  - All **249** default-tone ZWJ sequences (`❤️‍🔥`, `😮‍💨`, `🐦‍🔥`, `👩‍💻`, `👨‍👩‍👧`, …)
- **Legacy Android Safe (Android 1.6 Donut & 2.2 Froyo):**
  - **~2,631** total glyphs — stays comfortably under Skia 1.6/2.2's 16-bit `65,535` glyph ID ceiling alongside all `NeoticaUI` fonts.
  - **0 BMP PUA (`U+E000..U+F8FF`)** — zero collisions with `FHLTR-Regular.ttf`.
  - Verified directly against Android 1.6's FreeType 2.3 C library.
- **Keyboard Catalog (`emoji-catalog.json`):** Every GitHub Release publishes a matching categorized JSON catalog (with `skinTones` grouped onto each base emoji and a dedicated `Flags` category) consumed by `NeoticaKeyboard`.

---

## Integrating into a Custom ROM

Want to ship NeoticaEmoji (color + monochrome emoji, flags, skin tones, ZWJ) and FH-LTR in your
own AOSP-based ROM? See **[INTEGRATION.md](INTEGRATION.md)** for the step-by-step porting guide,
per-Android-version requirements, NeoticaOS reference patches, and licensing notes.

---

## Building Locally

Requires Python 3 with `fonttools` and `Pillow`:

```bash
python3 scripts/build-neotica-emoji.py --version 0.1.0 --out-dir dist
python3 scripts/verify-neotica-emoji.py \
    --ttf dist/NeoticaEmoji.ttf \
    --catalog dist/emoji-catalog.json
```

### Customizing Emoji Artwork

Drop a custom PNG into `overrides/color/<hex_seq>.png` (lowercase hex, `U+FE0F` stripped, underscore-separated — e.g. `overrides/color/1f600.png` or `overrides/color/1f1ee_1f1e9.png`) and re-run `scripts/build-neotica-emoji.py`.

---

## Licenses

- Color emoji strikes derived from **Noto Color Emoji** (Google) under the **SIL Open Font License 1.1** (`LICENSES/OFL-NotoColorEmoji.txt`).
- Monochrome `glyf` outlines derived from **OpenMoji** (HfG Schwäbisch Gmünd) under **CC BY-SA 4.0** (`LICENSES/CC-BY-SA-4.0-OpenMoji.txt`).
- Build scripts and tooling licensed under the Apache License 2.0.
