# AGENTS.md — NeoticaEmoji (`neotica-systems/NeoticaEmoji`)

**NeoticaEmoji** builds the official dual-mode emoji font (`NeoticaEmoji.ttf`) and machine-readable picker catalog (`emoji-catalog.json`) for the **Neotica Retro Ecosystem** (`NeoticaOS` Donut 1.6 / Froyo 2.2 / Gingerbread 2.3+ and `NeoticaKeyboard`).

Large binary `.ttf` build outputs are **never committed to git**; instead, GitHub Actions builds and publishes versioned release artifacts (`NeoticaEmoji-vX.Y.Z.ttf`, `emoji-catalog-vX.Y.Z.json`, `SHA256SUMS.txt`) consumed by `NeoticaOS` and `NeoticaKeyboard`.

---

## Font Architecture & Invariants (CRITICAL)

`NeoticaEmoji.ttf` is a **single dual-mode TrueType font** designed specifically for Android 1.6–2.3 Skia + FreeType 2.3:

1. **Color Mode (`CBLC` + `CBDT`, format 17 PNG strike, `51×48` @ `41 ppem`):**
   - Sourced from Google **`NotoColorEmoji`** (Unicode Emoji 18.0, `136×128` scaled exactly `3/8` → `51×48`) plus any custom Neotica overrides in `overrides/color/<hex_seq>.png`.
   - Quantized to 256-color indexed RGBA PNG (`FASTOCTREE`, `optimize=True`) for fast `libpng` decode on software ARM926EJ-S and small ROM footprint (~4.5–5 MB).
   - All color glyphs live contiguously at `gid 2 .. numGlyphs - 1` inside a single `CBLC` `indexFormat=1` subtable (`imageFormat=17`).
2. **Monochrome Mode (`glyf` simple TrueType outlines, `upm=2048`, `adv=2550`):**
   - Decomposed, simple-contour outlines scaled `2×` from **`OpenMoji-Black`** (17.0) with identical `hmtx` advance (`2550`) to Color mode so live Color ↔ Monochrome toggling never causes text reflow.
   - Zero composite glyphs, zero variable-font tables (`fvar`/`gvar`/`avar`/`STAT`), zero `GSUB`/`GPOS`/`GDEF`/`COLR`/`CPAL`.
3. **Custom Sequence Table (`NEMO` SFNT table, big-endian v1):**
   - Enables **all ~270 flags (`🇮🇩`, `🇺🇸`, `🏴󠁧󠁢󠁥󠁮󠁧󠁿`, …)**, **~675 single-base skin tones (`👍🏻`–`👍🏿`)**, **12 keycaps (`0️⃣`–`9️⃣`, `#️⃣`, `*️⃣`)**, and **~249 default-tone ZWJ sequences (`❤️‍🔥`, `🐦‍🔥`, `👩‍💻`, …)** on Android 1.6/2.2 Skia without HarfBuzz.
   - Binary layout:
     ```text
     Header (16 bytes, big-endian):
       uint16 version    = 1
       uint16 flags      = 0
       uint32 numEntries = E
       uint32 poolOffset = 16 + E * 12
       uint32 poolLength = M (count of uint32 codepoints)

     Entry[E] (12 bytes each, sorted by firstCp ASC, seqLen DESC, rest ASC):
       uint32 firstCp    (first codepoint — O(log E) binary search)
       uint32 poolIndex  (start index in uint32 codepoint pool)
       uint16 seqLen     (2..12, normalized with U+FE0F stripped)
       uint16 glyphID    (glyph index inside NeoticaEmoji.ttf, 2..numGlyphs-1)

     CodepointPool[M] (4 bytes each, big-endian uint32):
       flat array of Unicode scalar values
     ```
4. **Hard Compatibility Invariants (enforced by `scripts/verify-neotica-emoji.py`):**
   - **Skia 16-bit glyph ceiling (`<= 65,535`):** Froyo stock + non-emoji `NeoticaUI` fallbacks use `57,059` glyphs; `NeoticaEmoji.ttf` MUST stay `<= 3,500` glyphs (currently ~`2,631`, leaving ~`5,845` glyphs of Froyo headroom).
   - **Zero BMP PUA (`U+E000..U+F8FF`):** Never map BMP PUA codepoints in `cmap` so `FHLTR-Regular.ttf` (`U+E000..U+E041`) never collides.
   - **Zero ASCII (`< 0x80`) in `cmap`:** `#`, `*`, `0`–`9` must remain owned by `DroidSans.ttf` and only resolve to keycap emojis via `NEMO` when followed by `U+20E3`.
   - **Zero-width format controls (`gid 1`, advance `0`):** `U+200B`, `U+200C`, `U+200D`, `U+2060`, `U+FE0E`, `U+FE0F`, `U+E0020..U+E007F`.

---

## Commands

```bash
# Build NeoticaEmoji.ttf + emoji-catalog.json into dist/
python3 scripts/build-neotica-emoji.py --version 0.1.0 --out-dir dist

# Verify all tables, glyph budget, PNG decoding, NEMO lookup, and catalog integrity
python3 scripts/verify-neotica-emoji.py --ttf dist/NeoticaEmoji.ttf --catalog dist/emoji-catalog.json
```

---

## Git & Release Workflow

- Develop changes on feature branches and open Pull Requests against `main` (never push directly to `main` after initial bootstrap; never merge PRs autonomously).
- `.github/workflows/ci.yml` builds and validates `NeoticaEmoji.ttf` + `emoji-catalog.json` on every PR.
- `.github/workflows/release.yml` builds and publishes `NeoticaEmoji-vX.Y.Z.ttf`, `emoji-catalog-vX.Y.Z.json`, and `SHA256SUMS.txt` when a `v*` tag is pushed. **Never push a `v*` release tag without explicit user approval.**
