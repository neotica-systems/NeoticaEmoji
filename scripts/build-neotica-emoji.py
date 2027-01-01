#!/usr/bin/env python3
"""Build dual-mode NeoticaEmoji.ttf (Color CBDT/CBLC + Monochrome glyf + NEMO
sequence table) and emoji-catalog.json for NeoticaOS and NeoticaKeyboard.

Font architecture:
  - Color mode (CBDT/CBLC format 17 PNG strike, 51x48 @ 41 ppem):
      Google NotoColorEmoji (Unicode Emoji 18.0) + optional overrides/color/*.png.
  - Monochrome mode (decomposed TrueType glyf outlines, upm=2048, adv=2550):
      OpenMoji-Black 17.0 outlines scaled 2x to match Color advance widths 1:1
      so live Color <-> Monochrome toggling never causes text reflow.
  - Sequence table (custom SFNT 'NEMO' v1, big-endian):
      Sorted lookup table for all ~270 flags, ~675 single-base skin tones,
      12 keycaps, and ~249 default-tone ZWJ sequences — enabling full flag and
      skin-tone rendering on Android 1.6/2.2 Skia without HarfBuzz.
  - Zero BMP PUA (U+E000..U+F8FF) so FHLTR-Regular.ttf never collides.
  - FreeType 2.3 compatible (static glyf, maxp v1.0, OS/2 v4, cmap 4 + 12,
    post v3.0, zero variable/GSUB/GPOS/COLR tables).

Requires: python3-fonttools, Pillow (python3-pil)
"""

import argparse
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import urllib.request
import zipfile

from PIL import Image
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables.C_B_D_T_ import cbdt_bitmap_format_17
from fontTools.ttLib.tables.E_B_L_C_ import (
    BitmapSizeTable,
    SbitLineMetrics,
    SmallGlyphMetrics,
    Strike,
    eblc_index_sub_table_1,
)

UPSTREAM = {
    "noto_color_emoji": (
        "https://raw.githubusercontent.com/googlefonts/noto-emoji/"
        "v2026-09-24-unicode18_0/2D/fonts/NotoColorEmoji.ttf"
    ),
    "openmoji_zip": (
        "https://github.com/hfg-gmuend/openmoji/releases/download/17.0.0/"
        "openmoji-font.zip"
    ),
    "emoji_test": (
        "https://unicode.org/Public/emoji/latest/emoji-test.txt"
    ),
}

# Font metrics matching NotoColorEmoji.ttf (136:128 advance ratio at upm=2048)
UPM = 2048
ASCENT = 1900
DESCENT = -500
ADVANCE_WIDTH = 2550

# Exact 3/8 (0.375) downscale of NotoColorEmoji 136x128 @ 109 ppem
STRIKE_W = 51
STRIKE_H = 48
STRIKE_PPEM = 41
STRIKE_BEARING_X = 0
STRIKE_BEARING_Y = 38
STRIKE_ADVANCE = 51

SKIN_TONES = (0x1F3FB, 0x1F3FC, 0x1F3FD, 0x1F3FE, 0x1F3FF)
SKIN_TONE_SET = set(SKIN_TONES)
REGIONAL_INDICATORS = tuple(range(0x1F1E6, 0x1F200))

# Invisible emoji format controls mapped to gid 1 (zero-width empty glyph)
ZERO_WIDTH_CONTROLS = (
    [0x200B, 0x200C, 0x200D, 0x2060, 0xFE0E, 0xFE0F]
    + list(range(0xE0020, 0xE0080))
)

# Max glyph ceiling to guarantee safe Skia 16-bit headroom on Froyo 2.2
# (52,012 stock + 5,047 other NeoticaUI fallbacks + <= 3,500 NeoticaEmoji <= 60,559 / 65,535)
MAX_GLYPHS = 3500


def download_if_missing(url: str, dest: str) -> str:
    if os.path.isfile(dest) and os.path.getsize(dest) > 0:
        return dest
    print(f"Downloading {url} -> {dest}")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "NeoticaEmoji-Builder/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as out:
        shutil.copyfileobj(resp, out)
    return dest


def normalize_seq(cps):
    """Strip U+FE0F variation selector for canonical sequence matching."""
    return tuple(c for c in cps if c != 0xFE0F)


def seq_hex_id(cps):
    return "_".join(f"{c:x}" for c in cps)


def is_bmp_pua(cp):
    return 0xE000 <= cp <= 0xF8FF


def build_ligature_map(ttf: TTFont):
    """Extract all GSUB LookupType 4 (Ligature) rules into {glyph_tuple: ligGlyph}."""
    lig_map = {}
    if "GSUB" not in ttf:
        return lig_map
    for lookup in ttf["GSUB"].table.LookupList.Lookup:
        if lookup.LookupType == 4:
            for st in lookup.SubTable:
                for fg, ligs in st.ligatures.items():
                    for lig in ligs:
                        key = (fg,) + tuple(lig.Component)
                        lig_map.setdefault(key, lig.LigGlyph)
    return lig_map


def resolve_glyph(cps, cmap, lig_map, valid_set=None):
    """Resolve a codepoint tuple via cmap + GSUB ligatures (with/without FE0F)."""
    variants = [cps]
    stripped = normalize_seq(cps)
    if stripped != cps:
        variants.append(stripped)
    for v in variants:
        if len(v) == 1:
            g = cmap.get(v[0])
            if g and (valid_set is None or g in valid_set):
                return g
        elif len(v) > 1:
            gs = tuple(cmap.get(c) for c in v)
            if all(gs):
                g = lig_map.get(gs)
                if g and (valid_set is None or g in valid_set):
                    return g
    return None


def make_notdef_glyph():
    """Hollow rectangle .notdef glyph."""
    pen = TTGlyphPen(None)
    # Outer clockwise contour
    pen.moveTo((200, -100))
    pen.lineTo((200, 1600))
    pen.lineTo((2350, 1600))
    pen.lineTo((2350, -100))
    pen.closePath()
    # Inner counter-clockwise hole
    pen.moveTo((360, 60))
    pen.lineTo((2190, 60))
    pen.lineTo((2190, 1440))
    pen.lineTo((360, 1440))
    pen.closePath()
    return pen.glyph()


def make_empty_glyph():
    return TTGlyphPen(None).glyph()


def make_fallback_mono_glyph():
    """Clean rounded octagon outline for the ~9 brand-new Emoji 18.0 codepoints
    not yet present in OpenMoji-Black 17.0 (still full-color in Color mode)."""
    pen = TTGlyphPen(None)
    # Outer octagon
    pts_out = [
        (725, -50), (1825, -50), (2200, 325), (2200, 1425),
        (1825, 1800), (725, 1800), (350, 1425), (350, 325),
    ]
    pen.moveTo(pts_out[0])
    for p in pts_out[1:]:
        pen.lineTo(p)
    pen.closePath()
    # Inner cutout (reversed winding)
    pts_in = [
        (800, 110), (510, 400), (510, 1350), (800, 1640),
        (1750, 1640), (2040, 1350), (2040, 400), (1750, 110),
    ]
    pen.moveTo(pts_in[0])
    for p in pts_in[1:]:
        pen.lineTo(p)
    pen.closePath()
    return pen.glyph()


def copy_openmoji_glyph(om_glyph_set, gname):
    """Decompose OpenMoji glyph and scale 2x into upm=2048 centered in advance 2550."""
    rec = DecomposingRecordingPen(om_glyph_set)
    om_glyph_set[gname].draw(rec)
    tt_pen = TTGlyphPen(None)
    # OpenMoji upm=1024, adv=1320 -> 2x = 2640; center inside 2550 => dx = -45, dy = -60
    t_pen = TransformPen(tt_pen, (2, 0, 0, 2, -45, -60))
    rec.replay(t_pen)
    return tt_pen.glyph()


def encode_strike_png(raw_png_bytes: bytes, quantize_colors: int = 256) -> bytes:
    """Resize source emoji PNG to 51x48 and optimize as paletted RGBA PNG."""
    im = Image.open(io.BytesIO(raw_png_bytes)).convert("RGBA")
    if im.size != (STRIKE_W, STRIKE_H):
        # Preserve aspect ratio centered inside 51x48 canvas if custom override is square
        if abs((im.width / float(im.height)) - (STRIKE_W / float(STRIKE_H))) > 0.03:
            im.thumbnail((STRIKE_H, STRIKE_H), Image.LANCZOS)
            canvas = Image.new("RGBA", (STRIKE_W, STRIKE_H), (0, 0, 0, 0))
            canvas.paste(im, ((STRIKE_W - im.width) // 2, (STRIKE_H - im.height) // 2))
            im = canvas
        else:
            im = im.resize((STRIKE_W, STRIKE_H), Image.LANCZOS)

    if quantize_colors and quantize_colors <= 256:
        im_out = im.quantize(
            colors=quantize_colors,
            method=Image.Quantize.FASTOCTREE,
            dither=Image.Dither.NONE,
        )
    else:
        im_out = im

    buf = io.BytesIO()
    im_out.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def parse_emoji_test(path: str):
    """Parse Unicode emoji-test.txt into ordered fully-qualified entries."""
    entries = []
    cur_group = None
    cur_subgroup = None
    emoji_version = "18.0"

    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("# Version: "):
                emoji_version = line.split(": ", 1)[1].strip()
            elif line.startswith("# group: "):
                cur_group = line.split(": ", 1)[1].strip()
            elif line.startswith("# subgroup: "):
                cur_subgroup = line.split(": ", 1)[1].strip()
            elif ";" in line and not line.startswith("#"):
                left, right = line.split(";", 1)
                status = right.split("#", 1)[0].strip()
                if status != "fully-qualified":
                    continue
                cps = tuple(int(x, 16) for x in left.strip().split())
                comment = right.split("#", 1)[1].strip()
                # Format: "<emoji> E15.0 <name>"
                parts = comment.split(None, 2)
                name = parts[2] if len(parts) >= 3 else comment
                entries.append({
                    "group": cur_group,
                    "subgroup": cur_subgroup,
                    "cps": cps,
                    "norm": normalize_seq(cps),
                    "name": name,
                })
    return emoji_version, entries


def build_nemo_table(seq_entries):
    """Pack custom 'NEMO' v1 binary sequence table (big-endian).

    Header (16 bytes):
      uint16 version    = 1
      uint16 flags      = 0
      uint32 numEntries = E
      uint32 poolOffset = 16 + E * 12
      uint32 poolLength = M (count of uint32 codepoints)

    Entry[E] (12 bytes each), sorted by (firstCp ASC, seqLen DESC, rest ASC):
      uint32 firstCp
      uint32 poolIndex
      uint16 seqLen
      uint16 glyphID

    CodepointPool[M] (4 bytes each, big-endian uint32).
    """
    # Sort for O(log N) binary search on firstCp and greedy longest-match scan
    sorted_entries = sorted(
        seq_entries,
        key=lambda item: (item[0][0], -len(item[0]), item[0][1:]),
    )
    pool = []
    entry_bytes = bytearray()
    for norm_cps, gid in sorted_entries:
        pool_idx = len(pool)
        pool.extend(norm_cps)
        entry_bytes += struct.pack(">IIHH", norm_cps[0], pool_idx, len(norm_cps), gid)

    pool_offset = 16 + len(entry_bytes)
    header = struct.pack(">HHIII", 1, 0, len(sorted_entries), pool_offset, len(pool))
    pool_bytes = struct.pack(f">{len(pool)}I", *pool) if pool else b""
    return bytes(header + entry_bytes + pool_bytes)


def build_cblc_cbdt(glyph_order, png_by_gname):
    """Create standard OpenType CBLC (indexFormat=1) + CBDT (imageFormat=17) tables."""
    cblc = newTable("CBLC")
    cblc.version = 3.0
    cblc.strikes = []

    cbdt = newTable("CBDT")
    cbdt.version = 3.0
    cbdt.strikeData = []

    strike = Strike()
    bst = BitmapSizeTable()
    bst.indexSubTableArrayOffset = 0
    bst.indexTablesSize = 0
    bst.numberOfIndexSubTables = 1
    bst.colorRef = 0

    hori = SbitLineMetrics()
    hori.ascender = STRIKE_BEARING_Y
    hori.descender = -(STRIKE_H - STRIKE_BEARING_Y)
    hori.widthMax = STRIKE_W
    hori.caretSlopeNumerator = 0
    hori.caretSlopeDenominator = 0
    hori.caretOffset = 0
    hori.minOriginSB = 0
    hori.minAdvanceSB = 0
    hori.maxBeforeBL = STRIKE_BEARING_Y
    hori.minAfterBL = -(STRIKE_H - STRIKE_BEARING_Y)
    hori.pad1 = 0
    hori.pad2 = 0
    bst.hori = hori

    vert = SbitLineMetrics()
    for attr in vars(hori):
        setattr(vert, attr, 0)
    bst.vert = vert

    first_gid = 2
    last_gid = len(glyph_order) - 1
    bst.startGlyphIndex = first_gid
    bst.endGlyphIndex = last_gid
    bst.ppemX = STRIKE_PPEM
    bst.ppemY = STRIKE_PPEM
    bst.bitDepth = 32
    bst.flags = 1  # horizontal metrics
    strike.bitmapSizeTable = bst

    sub = eblc_index_sub_table_1(b"", None)
    sub.indexFormat = 1
    sub.imageFormat = 17
    sub.firstGlyphIndex = first_gid
    sub.lastGlyphIndex = last_gid
    sub.names = list(glyph_order[first_gid:])
    strike.indexSubTables = [sub]
    cblc.strikes.append(strike)

    strike_data = {}
    for gname in glyph_order[first_gid:]:
        bm = cbdt_bitmap_format_17(b"", None)
        m = SmallGlyphMetrics()
        m.height = STRIKE_H
        m.width = STRIKE_W
        m.BearingX = STRIKE_BEARING_X
        m.BearingY = STRIKE_BEARING_Y
        m.Advance = STRIKE_ADVANCE
        bm.metrics = m
        bm.imageData = png_by_gname[gname]
        strike_data[gname] = bm

    cbdt.strikeData.append(strike_data)
    return cblc, cbdt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default="0.1.0", help="Semantic version for font metadata & catalog")
    parser.add_argument(
        "--cache-dir",
        default=os.path.join(tempfile.gettempdir(), "neotica-emoji-src"),
        help="Cache directory for upstream NotoColorEmoji, OpenMoji, and emoji-test.txt",
    )
    parser.add_argument(
        "--overrides-dir",
        default=os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "overrides")),
        help="Optional directory containing overrides/color/<hex_seq>.png custom artwork",
    )
    parser.add_argument(
        "--out-dir",
        default=os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "dist")),
        help="Output directory for NeoticaEmoji.ttf and emoji-catalog.json",
    )
    parser.add_argument(
        "--quantize-colors",
        type=int,
        default=256,
        help="Max PNG palette colors (256 for compact indexed RGBA; 0 for full 32-bit RGBA)",
    )
    args = parser.parse_args()

    os.makedirs(args.cache_dir, exist_ok=True)
    os.makedirs(args.out_dir, exist_ok=True)

    # 1. Fetch upstream inputs
    noto_path = download_if_missing(
        UPSTREAM["noto_color_emoji"], os.path.join(args.cache_dir, "NotoColorEmoji.ttf")
    )
    emoji_test_path = download_if_missing(
        UPSTREAM["emoji_test"], os.path.join(args.cache_dir, "emoji-test.txt")
    )
    om_ttf = os.path.join(args.cache_dir, "OpenMoji-black-glyf.ttf")
    if not os.path.isfile(om_ttf):
        # Reuse existing cached copy if available, else download openmoji-font.zip
        alt_om = "/tmp/noto-fonts/OpenMoji-black-glyf.ttf"
        if os.path.isfile(alt_om):
            shutil.copy2(alt_om, om_ttf)
        else:
            om_zip = download_if_missing(
                UPSTREAM["openmoji_zip"], os.path.join(args.cache_dir, "openmoji-font.zip")
            )
            with zipfile.ZipFile(om_zip) as zf:
                with zf.open("OpenMoji-black-glyf/OpenMoji-black-glyf.ttf") as src, open(om_ttf, "wb") as dst:
                    shutil.copyfileobj(src, dst)

    # 2. Load upstream fonts & parse Unicode emoji-test.txt
    print("Loading upstream NotoColorEmoji & OpenMoji-Black...")
    noto = TTFont(noto_path)
    noto_cmap = noto.getBestCmap() or {}
    noto_ligs = build_ligature_map(noto)
    noto_cbdt = noto["CBDT"].strikeData[0]

    om = TTFont(om_ttf)
    om_cmap = om.getBestCmap() or {}
    om_ligs = build_ligature_map(om)
    om_gset = om.getGlyphSet()

    emoji_std_ver, all_entries = parse_emoji_test(emoji_test_path)
    print(f"Parsed Unicode emoji-test.txt v{emoji_std_ver}: {len(all_entries)} fully-qualified entries")

    # 3. Filter target emoji set:
    #    - All single-codepoint base emojis
    #    - All Flags (270 country + subdivision + pride/pirate/UN)
    #    - All 12 Keycaps
    #    - All non-ZWJ single-base skin tones (5 tones x ~135 hands/people)
    #    - All default-tone ZWJ sequences (no skin-tone combinatorial bloat)
    selected_records = []
    seen_norm = set()

    for entry in all_entries:
        cps = entry["cps"]
        norm = entry["norm"]
        if norm in seen_norm:
            continue
        is_zwj = 0x200D in norm
        skin_cnt = sum(1 for c in norm if c in SKIN_TONE_SET)
        if is_zwj and skin_cnt > 0:
            continue
        # Reject any BMP PUA codepoint so FHLTR-Regular.ttf never collides
        if any(is_bmp_pua(c) for c in norm):
            continue
        noto_g = resolve_glyph(cps, noto_cmap, noto_ligs, noto_cbdt)
        if not noto_g:
            continue
        seen_norm.add(norm)
        selected_records.append((entry, noto_g))

    # Also include standalone Regional Indicators (U+1F1E6..U+1F1FF) and
    # standalone Skin-Tone modifiers (U+1F3FB..U+1F3FF) so unpaired chars never draw tofu
    for cp in list(REGIONAL_INDICATORS) + list(SKIN_TONES):
        norm = (cp,)
        if norm not in seen_norm:
            noto_g = resolve_glyph(norm, noto_cmap, noto_ligs, noto_cbdt)
            if noto_g:
                seen_norm.add(norm)
                selected_records.append((
                    {"group": None, "subgroup": "component", "cps": norm, "norm": norm, "name": f"U+{cp:04X}"},
                    noto_g,
                ))

    print(f"Selected {len(selected_records)} unique color+monochrome emoji glyphs")

    # 4. Build glyph arrays, cmap, NEMO sequences, CBDT PNGs, and monochrome glyf outlines
    glyph_order = [".notdef", "zw"]
    glyf_map = {
        ".notdef": make_notdef_glyph(),
        "zw": make_empty_glyph(),
    }
    hmtx_map = {
        ".notdef": (ADVANCE_WIDTH, 200),
        "zw": (0, 0),
    }
    cmap_out = {}
    for ctrl in ZERO_WIDTH_CONTROLS:
        cmap_out[ctrl] = "zw"

    png_by_gname = {}
    nemo_sequences = []
    overrides_color_dir = os.path.join(args.overrides_dir, "color")
    override_hits = 0
    mono_exact_hits = 0
    mono_base_fallbacks = 0
    mono_generic_fallbacks = 0

    for idx, (entry, noto_g) in enumerate(selected_records):
        norm = entry["norm"]
        cps = entry["cps"]
        gname = f"e_{seq_hex_id(norm)}"
        gid = len(glyph_order)
        glyph_order.append(gname)

        # Color PNG (check local overrides/color/<hex>.png first)
        override_path = os.path.join(overrides_color_dir, f"{seq_hex_id(norm)}.png")
        if os.path.isfile(override_path):
            with open(override_path, "rb") as ovf:
                raw_png = ovf.read()
            override_hits += 1
        else:
            raw_png = noto_cbdt[noto_g].imageData
        png_by_gname[gname] = encode_strike_png(raw_png, quantize_colors=args.quantize_colors)

        # Monochrome glyf outline (from OpenMoji-Black 17.0)
        om_g = resolve_glyph(cps, om_cmap, om_ligs)
        if om_g and om_g in om_gset:
            glyf_map[gname] = copy_openmoji_glyph(om_gset, om_g)
            mono_exact_hits += 1
        else:
            # Try base without skin-tone modifier
            no_skin = tuple(c for c in norm if c not in SKIN_TONE_SET)
            om_base = resolve_glyph(no_skin, om_cmap, om_ligs) if no_skin else None
            if om_base and om_base in om_gset:
                glyf_map[gname] = copy_openmoji_glyph(om_gset, om_base)
                mono_base_fallbacks += 1
            else:
                glyf_map[gname] = make_fallback_mono_glyph()
                mono_generic_fallbacks += 1

        gl = glyf_map[gname]
        lsb = gl.xMin if hasattr(gl, "xMin") and gl.numberOfContours > 0 else 0
        hmtx_map[gname] = (ADVANCE_WIDTH, lsb)

        # Map single codepoints (>= 0x80, non-PUA) in cmap; multi-codepoints in NEMO
        if len(norm) == 1:
            cp = norm[0]
            if cp >= 0x80 and not is_bmp_pua(cp):
                cmap_out[cp] = gname
        else:
            nemo_sequences.append((norm, gid))

    total_glyphs = len(glyph_order)
    print(
        f"Glyph summary: total={total_glyphs} (cmap={len(cmap_out)}, NEMO_seqs={len(nemo_sequences)}, "
        f"overrides={override_hits}, mono_exact={mono_exact_hits}, mono_base={mono_base_fallbacks}, "
        f"mono_generic={mono_generic_fallbacks})"
    )
    if total_glyphs > MAX_GLYPHS:
        print(f"ERROR: Glyph count {total_glyphs} exceeds MAX_GLYPHS ({MAX_GLYPHS})!", file=sys.stderr)
        return 1

    # 5. Assemble TrueType font using FontBuilder
    fb = FontBuilder(UPM, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap_out)
    fb.setupGlyf(glyf_map)
    fb.setupHorizontalMetrics(hmtx_map)
    fb.setupHorizontalHeader(ascent=ASCENT, descent=DESCENT, lineGap=0)
    fb.setupNameTable({
        "familyName": "Neotica Emoji",
        "styleName": "Regular",
        "uniqueFontIdentifier": f"NeoticaSystems-NeoticaEmoji-{args.version}",
        "fullName": "Neotica Emoji",
        "version": f"Version {args.version}",
        "psName": "NeoticaEmoji-Regular",
        "manufacturer": "Neotica Systems",
        "designer": "Neotica Systems (derived from Noto Color Emoji & OpenMoji)",
        "licenseDescription": "SIL Open Font License 1.1 (Noto Color Emoji) / CC BY-SA 4.0 (OpenMoji monochrome outlines)",
    })
    fb.setupOS2(
        version=4,
        sTypoAscender=ASCENT,
        sTypoDescender=DESCENT,
        sTypoLineGap=0,
        usWinAscent=ASCENT,
        usWinDescent=abs(DESCENT),
        fsSelection=0x0040,  # REGULAR
        usWeightClass=400,
        usWidthClass=5,
    )
    fb.setupPost(keepGlyphNames=False)
    fb.setupMaxp()

    out_font = fb.font
    # Ensure head flags and unitsPerEm are clean for FreeType 2.3
    out_font["head"].flags = 0x0003

    # Attach CBLC + CBDT color PNG strike tables
    cblc, cbdt = build_cblc_cbdt(glyph_order, png_by_gname)
    out_font["CBLC"] = cblc
    out_font["CBDT"] = cbdt

    # Attach custom NEMO v1 binary sequence table
    nemo = newTable("NEMO")
    nemo.data = build_nemo_table(nemo_sequences)
    out_font["NEMO"] = nemo

    ttf_out_path = os.path.join(args.out_dir, "NeoticaEmoji.ttf")
    out_font.save(ttf_out_path)
    ttf_size = os.path.getsize(ttf_out_path)
    print(f"Saved {ttf_out_path} ({ttf_size / (1024 * 1024):.2f} MB, NEMO={len(nemo.data) // 1024} KB)")

    # 6. Build emoji-catalog.json for NeoticaKeyboard (deduplicating skin tones onto base entries)
    categories_order = [
        "Smileys & Emotion",
        "People & Body",
        "Animals & Nature",
        "Food & Drink",
        "Travel & Places",
        "Activities",
        "Objects",
        "Symbols",
        "Flags",
    ]
    cat_entries = {c: [] for c in categories_order}
    skin_map = {}  # base_norm -> list of (tone_cp, text)

    # First pass: collect skin-tone variants by base_norm
    for entry, _ in selected_records:
        if entry["group"] is None:
            continue
        norm = entry["norm"]
        tones = [c for c in norm if c in SKIN_TONE_SET]
        if len(tones) == 1 and 0x200D not in norm:
            base_norm = tuple(c for c in norm if c not in SKIN_TONE_SET)
            text = "".join(chr(c) for c in entry["cps"])
            skin_map.setdefault(base_norm, []).append((tones[0], text))

    # Second pass: build base items per category (preserving Unicode order)
    for entry, _ in selected_records:
        grp = entry["group"]
        if grp not in cat_entries:
            continue
        norm = entry["norm"]
        if any(c in SKIN_TONE_SET for c in norm):
            continue
        text = "".join(chr(c) for c in entry["cps"])
        item = {
            "text": text,
            "name": entry["name"],
            "codepoints": [f"{c:X}" for c in entry["cps"]],
        }
        if norm in skin_map:
            ordered_tones = [t for _, t in sorted(skin_map[norm], key=lambda x: x[0])]
            item["skinTones"] = ordered_tones
        cat_entries[grp].append(item)

    catalog = {
        "version": args.version,
        "emojiStandard": emoji_std_ver,
        "glyphCount": total_glyphs,
        "sequenceCount": len(nemo_sequences),
        "strikeSize": [STRIKE_W, STRIKE_H],
        "categories": [
            {"id": grp.lower().replace(" & ", "_").replace(" ", "_"), "name": grp, "emojis": cat_entries[grp]}
            for grp in categories_order
        ],
    }

    catalog_path = os.path.join(args.out_dir, "emoji-catalog.json")
    with open(catalog_path, "w", encoding="utf-8") as cf:
        json.dump(catalog, cf, ensure_ascii=False, separators=(",", ":"))
    print(f"Saved {catalog_path} ({os.path.getsize(catalog_path) // 1024} KB)")

    noto.close()
    om.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
