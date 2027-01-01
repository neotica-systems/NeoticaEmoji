# Integrating NeoticaEmoji into a Custom Android ROM

This guide is for custom AOSP/AOSP-based ROM developers who want to ship **NeoticaEmoji** —
dual-mode Color + Monochrome Emoji 18.0 with flags, skin tones, keycaps, and ZWJ sequences —
plus the related **NeoticaUI** fallback fonts, **FH-LTR 2016** script support, and the
**NeoticaKeyboard** IME.

[`neotica-systems/NeoticaOS`](https://github.com/neotica-systems/NeoticaOS) is the reference
implementation: every step below points to the exact files it uses for Android 1.6 (Donut) and
2.2 (Froyo).

---

## 1. Components

| Component | Source | What it provides |
|---|---|---|
| **`NeoticaEmoji.ttf`** | GitHub Release asset (`NeoticaEmoji-vX.Y.Z.ttf`, ~6.5 MB for v0.1.0) | `CBDT`/`CBLC` color strikes (51×48 PNG), `glyf` monochrome outlines, custom `NEMO` v1 sequence table (270 flags, 675 single-base skin-tone variants, 12 keycaps, 249 default-tone ZWJ sequences). **No `GSUB`/`GPOS`/`COLR`** — multi-codepoint sequences require a NEMO-aware shaper (see below). |
| **`emoji-catalog-vX.Y.Z.json`** | Same release (`142 KB` for v0.1.0) | Categorized picker catalog with `skinTones` grouped on each base emoji, `codepoints`, and a **Flags** category. Consumed by NeoticaKeyboard. |
| **NeoticaUI fallback fonts** | [`neotica-systems/NeoticaUI`](https://github.com/neotica-systems/NeoticaUI) `fonts/` | `NotoSansFallback-Regular.ttf`, `OpenMoji-Black.ttf`, `NotoSansSymbols-Regular.ttf`, `NotoSansSymbols2-Regular.ttf`, `FHLTR-Regular.ttf`. Static, FreeType 2.3-compatible, glyph-deduplicated for legacy Skia's 65,535 glyph ceiling. |
| **FH-LTR 2016** | [`neotica-systems/fh-ltr`](https://github.com/neotica-systems/fh-ltr) | Spec (`fh_ltr_2016_spec.json`), SVG glyphs, and `FHLTR-Regular.ttf` (`U+E000–U+E041`). |
| **NeoticaKeyboard APK** | [`neotica-systems/NeoticaKeyboard`](https://github.com/neotica-systems/NeoticaKeyboard) releases / HoloMarket | IME with Emoji picker (long-press skin-tone picker on supported OS), FH-LTR layout, Gboard-style symbols, Material You theme. |

Fonts are **not committed** to NeoticaEmoji or NeoticaUI git history — fetch pinned release assets
at build time and verify SHA-256 (see `NeoticaOS/targets/*/target.env` and
`scripts/fetch-neotica-ui.sh`, `scripts/fetch-prebuilt-apps.sh`).

---

## 2. Version support matrix

| Android base | Base color emoji (`CBDT`/`CBLC`) | `glyf` monochrome | Flags / skin tones / keycaps / ZWJ (`NEMO`) | FH-LTR (`U+E000–U+E041`) |
|---|---|---|---|---|
| **1.6 Donut / 2.2 Froyo (API 4–8)** | Needs NeoticaOS Skia patches | Yes, once registered as fallback | Needs `SkNeoticaColorEmoji` engine patches | Font fallback + Paint surrogate width patch |
| **4.4–6.x (API 19–23)** | Native (CBDT/CBLC supported) | Yes | **No** with NeoticaEmoji alone (NEMO ignored by stock HarfBuzz) | Font fallback in `fonts.xml` |
| **7.0+ / modern (API 24+)** | Native | Yes | Stock system emoji font already handles sequences; NeoticaEmoji's NEMO is not understood by HarfBuzz | Font fallback in `fonts.xml` / `font_fallback.xml` |

> **Key limitation:** `NEMO` is a NeoticaOS Skia extension, not a standard OpenType table.
> Standard Android/HarfBuzz ignores it. On modern ROMs, either keep the stock emoji font for
> full sequence support or add standard OpenType emoji tables (not part of NeoticaEmoji v0.1.0).

---

## 3. Legacy AOSP 1.6 / 2.2 — full parity (reference: NeoticaOS)

### 3.1 Install fonts into the system image

Copy `NeoticaUI/fonts/*.ttf` and `NeoticaEmoji.ttf` into `/system/fonts/` via your product
makefile, for example (`NeoticaOS/targets/donut-1.6/vendor/neotica/products/neotica_donut.mk`):

```make
PRODUCT_COPY_FILES += \
    vendor/neotica/fonts/NeoticaEmoji.ttf:system/fonts/NeoticaEmoji.ttf \
    vendor/neotica/fonts/NotoSansFallback-Regular.ttf:system/fonts/NotoSansFallback-Regular.ttf \
    vendor/neotica/fonts/NotoSansSymbols-Regular.ttf:system/fonts/NotoSansSymbols-Regular.ttf \
    vendor/neotica/fonts/NotoSansSymbols2-Regular.ttf:system/fonts/NotoSansSymbols2-Regular.ttf \
    vendor/neotica/fonts/FHLTR-Regular.ttf:system/fonts/FHLTR-Regular.ttf
```

(Keep `OpenMoji-Black.ttf` too if you want the legacy monochrome emoji font alongside
NeoticaEmoji, as NeoticaOS does.)

### 3.2 Register Skia fallback fonts + surrogate width fix

Apply/port:

- `NeoticaOS/targets/donut-1.6/patches/external/skia/0001-neotica-unicode-emoji-fallback-fonts.patch`
  (Froyo: same path under `targets/froyo-2.2/`)
  - adds the fonts to `gSystemFonts[]` in `external/skia/src/ports/SkFontHost_android.cpp`
  - adds surrogate guards in `external/skia/src/core/SkUtils.cpp`
- `NeoticaOS/targets/donut-1.6/patches/frameworks/base/0006-neotica-paint-surrogate-widths.patch`
  (Froyo: `0005-neotica-paint-surrogate-widths.patch`)
  - fixes `Paint.cpp` `dotextwidths()` UTF-16 surrogate-pair width so astral emoji align/wrap
    correctly in `TextView`/`StaticLayout`

Patch numbers/context differ per AOSP revision — check first with `git apply --check` and adapt
if your tree diverged. `NeoticaOS/scripts/apply-neotica.sh` shows the idempotent apply flow.

### 3.3 Color emoji + NEMO sequence engine (Skia)

Copy the overlay sources and apply the Skia patch:

- `NeoticaOS/targets/<target>/overlay/external/skia/src/core/SkNeoticaColorEmoji.h`
- `NeoticaOS/targets/<target>/overlay/external/skia/src/ports/SkNeoticaColorEmoji.cpp`
- `NeoticaOS/targets/<target>/patches/external/skia/0002-neotica-color-emoji.patch`

This adds:

- CBLC/CBDT format-17 PNG decoding via FreeType 2.3 + libpng
- `NEMO` v1 long-match shaping for flags, skin tones, keycaps, and default-tone ZWJ
- ARGB32 / RGB565 / ARGB4444 / A8 blitters
- `SkNeotica_IsColorEmojiEnabled()` reading system property
  `persist.neotica.emoji_style` (`color` default; anything starting with `m`/`0`/`f` → mono)

It is written in C++98 for GCC 4.4/AOSP 1.6 & 2.2. If your base is another legacy AOSP version
you must port the hooks in `SkMask`/`SkPaint`/`SkScalerContext`/`SkGlyphCache` and `Android.mk`.

### 3.4 Optional live Color ↔ Monochrome switch

- `NeoticaOS/targets/donut-1.6/patches/frameworks/base/0008-neotica-emoji-style-observer.patch`
  (Froyo: `0007-...`)
  + overlay
  `targets/donut-1.6/overlay/frameworks/base/services/java/com/android/server/status/NeoticaEmojiStyleObserver.java`
  mirrors `Settings.System["neotica_emoji_style"]` (`color` / `mono`) to
  `persist.neotica.emoji_style` and broadcasts `id.neotica.action.EMOJI_STYLE_CHANGED`.
- `NeoticaOS/targets/donut-1.6/patches/packages/apps/Settings/0003-neotica-color-emoji-setting.patch`
  + overlay
  `targets/donut-1.6/overlay/packages/apps/Settings/res/values/neotica_emoji_strings.xml`
  adds the Settings toggle.

Without this UI, set the default in your product properties:
`persist.neotica.emoji_style=color`.

### 3.5 Product properties (important for NeoticaKeyboard)

Add to your product `.mk` (mirroring `neotica_donut.mk` / `neotica_froyo.mk`):

```make
PRODUCT_PROPERTY_OVERRIDES += \
    ro.neotica.os=NeoticaOS \
    ro.neotica.color_emoji=1 \
    ro.neotica.emoji_sequences=1 \
    persist.neotica.emoji_style=color
```

`ro.neotica.os` is NeoticaOS branding and can be omitted on non-Neotica ROMs; the
`ro.neotica.emoji_sequences` / `ro.neotica.color_emoji` / `persist.neotica.emoji_style`
properties are the functional ones.

- `ro.neotica.emoji_sequences=1` is how **NeoticaKeyboard** detects skin-tone/emoji sequence
  support on API < 24 (via `EmojiSkinToneSupport`). On Android 7.0+ (API 24+) the keyboard
  enables its skin-tone picker from the API level alone. If you port NEMO to API 4–23 and set
  this property, the keyboard's long-press skin-tone picker works automatically.
- Include `NeoticaKeyboard.apk` in `/system/app/NeoticaKeyboard.apk` (and optionally apply
  `0007-neotica-default-ime.patch` / Froyo `0006-neotica-default-ime.patch` to make it the
  default IME) or let users install it from HoloMarket.

### 3.6 Verify the integrated build

- Run `NeoticaEmoji/scripts/verify-neotica-emoji.py` against the release TTF + catalog if you
  build the font yourself.
- Confirm `/system/fonts/` contains the non-empty font files (NeoticaOS `scripts/pack-firmware.sh`
  does this check).
- Manual checks in a text field and in NeoticaKeyboard:
  - base emoji 😀 (color and mono modes)
  - skin tones 👍🏻 👍🏽 👍🏿
  - flags 🇮🇩 🇺🇸 and subdivision flag 🏴󠁧󠁢󠁥󠁮󠁧󠁿
  - keycap 1️⃣
  - ZWJ sequence 👩‍💻
  - FH-LTR characters (`U+E000–U+E041`) render with `FHLTR-Regular.ttf`, wrap correctly, and type
    correctly with NeoticaKeyboard (`FH`/`EN` switcher or emoji popup fallback)

---

## 4. Android 4.4–6.x (API 19–23)

- **Base color emoji:** stock Android 4.4+ renders `CBDT`/`CBLC` color glyphs natively. You can
  add `NeoticaEmoji.ttf` as an emoji fallback (or replace `NotoColorEmoji.ttf`) via your ROM's
  font configuration (`fonts.xml` on 4.x+).
- **Sequences:** `NEMO` is ignored by stock Skia/HarfBuzz, so flags, skin tones, keycaps, and ZWJ
  will not shape correctly from NeoticaEmoji alone. Keep the stock emoji font for sequences, or
  generate standard GSUB/COLR tables from NeoticaEmoji's source (not provided in v0.1.0), or port
  the Skia engine.
- **FH-LTR:** add `FHLTR-Regular.ttf` as a fallback family in `fonts.xml`. Verify surrogate-pair
  text measurement on your base if astral emoji mis-measure (port the Paint patch if needed).
- **Keyboard:** NeoticaKeyboard's skin-tone picker is hidden below API 24 unless
  `ro.neotica.emoji_sequences=1` is set and a compatible shaper exists.

---

## 5. Modern Android (7.0+ / 12+)

- **Color, skin tones, flags, ZWJ:** nothing to port — the stock system emoji font and HarfBuzz
  already support these. Installing NeoticaKeyboard is enough; its skin-tone picker enables on
  API 24+ and commits standard Fitzpatrick sequences (`U+1F3FB–U+1F3FF`).
- **Optional NeoticaEmoji artwork:** copy `NeoticaEmoji.ttf` and reference it in `fonts.xml` /
  `font_fallback.xml` or replace `NotoColorEmoji.ttf`. Single-codepoint color emoji render
  natively, but **flags/skin/ZWJ sequences will not** because NeoticaEmoji relies on NEMO rather
  than standard GSUB/COLR emoji shaping. Keep stock emoji for sequences or add standard tables.
- **FH-LTR:** add `FHLTR-Regular.ttf` as a fallback font family in `fonts.xml` /
  `font_fallback.xml` (private-use range `U+E000–U+E041`). No Skia patches are needed on modern
  AOSP; use NeoticaKeyboard for typing/composition.
- **Live Color/Mono switch:** the `persist.neotica.emoji_style` observer is specific to the legacy
  Skia patch; modern ROMs would switch by swapping the font selected in font config.

---

## 6. NeoticaKeyboard integration notes

- NeoticaKeyboard checks skin-tone support via `Build.VERSION.SDK_INT >= 24` or, below that,
  `ro.neotica.emoji_sequences=1` (`id.neotica.keyboard.input.EmojiSkinToneSupport`).
- Skin-tone metadata (133 tone-capable bases in the current Emoji 17.0 catalog) is generated from
  the pinned `NeoticaEmoji` `emoji-catalog-v0.1.0.json` by
  `scripts/generate-emoji-skin-tones.py` in NeoticaKeyboard.
- Color vs Monochrome rendering is controlled by the OS (system emoji font on modern Android,
  `persist.neotica.emoji_style` on NeoticaOS) — the keyboard bundles no emoji fonts.
- FH-LTR typing is built into NeoticaKeyboard; ROMs only need `FHLTR-Regular.ttf` registered as
  a system fallback so FH-LTR text displays in apps.

---

## 7. Licensing & redistribution

| Asset | License | Requirements |
|---|---|---|
| `NeoticaEmoji.ttf` color strikes | OFL 1.1 (derived from Noto Color Emoji) — `LICENSES/OFL-NotoColorEmoji.txt` | Keep copyright + license notices; do not use reserved font names on modified versions. |
| `NeoticaEmoji.ttf` monochrome outlines | CC BY-SA 4.0 (derived from OpenMoji) — `LICENSES/CC-BY-SA-4.0-OpenMoji.txt` | Attribution + share-alike for adapted outlines; ship license text. |
| NeoticaEmoji build scripts | Apache-2.0 | Keep notices. |
| NeoticaUI fonts | OFL 1.1 + OpenMoji CC BY-SA 4.0 (`NeoticaUI/fonts/OFL.txt`, `LICENSE-OpenMoji.txt`) | Same as above. |
| `fh-ltr` (spec, SVG glyphs, build script, `FHLTR-Regular.ttf`) | GPL-2.0-only — `fh-ltr/LICENSE` | Keep the license notice and provide corresponding source (linking to the public repo is sufficient if unmodified); publish modified fh-ltr sources under GPL-2.0-only. |

Keep attribution and license files in your source tree and/or ROM notices screen. Pin font
versions and SHA-256 hashes like `NeoticaOS/targets/*/target.env`.

---

## 8. Reference links

- NeoticaOS product makefiles:
  [`donut-1.6`](https://github.com/neotica-systems/NeoticaOS/blob/main/targets/donut-1.6/vendor/neotica/products/neotica_donut.mk),
  [`froyo-2.2`](https://github.com/neotica-systems/NeoticaOS/blob/main/targets/froyo-2.2/vendor/neotica/products/neotica_froyo.mk)
- NeoticaOS Skia patches:
  [`0001`](https://github.com/neotica-systems/NeoticaOS/blob/main/targets/donut-1.6/patches/external/skia/0001-neotica-unicode-emoji-fallback-fonts.patch),
  [`0002`](https://github.com/neotica-systems/NeoticaOS/blob/main/targets/donut-1.6/patches/external/skia/0002-neotica-color-emoji.patch),
  [engine overlay](https://github.com/neotica-systems/NeoticaOS/tree/main/targets/donut-1.6/overlay/external/skia)
- NeoticaOS color-emoji setting/observer:
  [`observer`](https://github.com/neotica-systems/NeoticaOS/blob/main/targets/donut-1.6/overlay/frameworks/base/services/java/com/android/server/status/NeoticaEmojiStyleObserver.java),
  [`Settings patch`](https://github.com/neotica-systems/NeoticaOS/blob/main/targets/donut-1.6/patches/packages/apps/Settings/0003-neotica-color-emoji-setting.patch)
- NeoticaOS build scripts: [`apply-neotica.sh`](https://github.com/neotica-systems/NeoticaOS/blob/main/scripts/apply-neotica.sh),
  [`fetch-neotica-ui.sh`](https://github.com/neotica-systems/NeoticaOS/blob/main/scripts/fetch-neotica-ui.sh),
  [`pack-firmware.sh`](https://github.com/neotica-systems/NeoticaOS/blob/main/scripts/pack-firmware.sh)
- NeoticaUI fonts: https://github.com/neotica-systems/NeoticaUI/tree/main/fonts
- FH-LTR spec/font builder: https://github.com/neotica-systems/fh-ltr
- NeoticaKeyboard: https://github.com/neotica-systems/NeoticaKeyboard
