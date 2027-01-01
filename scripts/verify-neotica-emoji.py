#!/usr/bin/env python3
"""Validate a built NeoticaEmoji.ttf and emoji-catalog.json against all
NeoticaOS (Android 1.6 Donut / 2.2 Froyo Skia + FreeType 2.3) invariants."""

import argparse
import io
import json
import os
import struct
import sys

from PIL import Image
from fontTools.ttLib import TTFont

FROYO_OTHER_GLYPHS = 52012 + 5047  # stock Froyo + NotoSans/Symbols/Symbols2/FHLTR
SKIA_MAX_GLYPHS = 65535
MAX_EMOJI_GLYPHS = 3500


def parse_nemo(data: bytes):
    assert len(data) >= 16, "NEMO table truncated (<16 bytes)"
    version, flags, num_entries, pool_off, pool_len = struct.unpack_from(">HHIII", data, 0)
    assert version == 1, f"Unexpected NEMO version {version}"
    assert flags == 0, f"Unexpected NEMO flags {flags}"
    assert pool_off == 16 + num_entries * 12, "NEMO poolOffset mismatch"
    assert len(data) == pool_off + pool_len * 4, "NEMO total size mismatch"

    pool = struct.unpack_from(f">{pool_len}I", data, pool_off)
    entries = []
    seq_map = {}
    prev_key = None
    for i in range(num_entries):
        first_cp, pool_idx, seq_len, gid = struct.unpack_from(">IIHH", data, 16 + i * 12)
        assert seq_len >= 2, f"Invalid NEMO seqLen {seq_len}"
        assert pool_idx + seq_len <= pool_len, "NEMO pool index out of bounds"
        seq = pool[pool_idx : pool_idx + seq_len]
        assert seq[0] == first_cp, "NEMO firstCp mismatch"
        sort_key = (first_cp, -seq_len, seq[1:])
        if prev_key is not None:
            assert sort_key > prev_key, f"NEMO table not strictly sorted at entry {i}"
        prev_key = sort_key
        entries.append((seq, gid))
        seq_map[seq] = gid
    return entries, seq_map


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ttf", required=True, help="Path to NeoticaEmoji.ttf")
    parser.add_argument("--catalog", required=True, help="Path to emoji-catalog.json")
    args = parser.parse_args()

    f = TTFont(args.ttf)
    tables = set(f.keys())
    required = {"head", "hhea", "maxp", "OS/2", "hmtx", "cmap", "loca", "glyf", "name", "post", "CBLC", "CBDT", "NEMO"}
    missing = required - tables
    assert not missing, f"Missing required SFNT tables: {missing}"
    forbidden = {"fvar", "gvar", "avar", "STAT", "COLR", "CPAL", "GSUB", "GPOS", "GDEF"}
    present_bad = forbidden & tables
    assert not present_bad, f"Unexpected tables incompatible with FreeType 2.3 target: {present_bad}"

    num_glyphs = f["maxp"].numGlyphs
    assert num_glyphs <= MAX_EMOJI_GLYPHS, f"numGlyphs {num_glyphs} > {MAX_EMOJI_GLYPHS}"
    froyo_total = FROYO_OTHER_GLYPHS + num_glyphs
    assert froyo_total < SKIA_MAX_GLYPHS, f"Froyo chain {froyo_total} exceeds 65535!"

    cmap = f.getBestCmap() or {}
    # Verify 0 BMP PUA (protect FHLTR-Regular.ttf) and 0 ASCII collisions
    pua_hits = [cp for cp in cmap if 0xE000 <= cp <= 0xF8FF]
    assert not pua_hits, f"BMP PUA collision found in cmap: {pua_hits[:10]}"
    ascii_hits = [cp for cp in cmap if cp < 0x80]
    assert not ascii_hits, f"ASCII collision found in cmap: {ascii_hits[:10]}"

    # Verify zero-width controls
    for ctrl in (0x200B, 0x200C, 0x200D, 0x2060, 0xFE0E, 0xFE0F, 0xE007F):
        gname = cmap.get(ctrl)
        assert gname is not None, f"Missing zero-width control U+{ctrl:04X}"
        adv, _ = f["hmtx"][gname]
        assert adv == 0, f"Control U+{ctrl:04X} advance={adv} (expected 0)"

    # Verify all glyphs in glyf are simple (non-composite)
    glyf = f["glyf"]
    composites = [g for g in f.getGlyphOrder() if glyf[g].isComposite()]
    assert not composites, f"Found {len(composites)} composite glyphs (must be decomposed)"

    # Verify every color glyph in CBDT decodes as a valid 51x48 RGBA PNG
    sd = f["CBDT"].strikeData[0]
    gorder = f.getGlyphOrder()
    assert len(sd) == num_glyphs - 2, f"Expected {num_glyphs - 2} CBDT strikes, found {len(sd)}"
    for gname in gorder[2:]:
        bm = sd[gname]
        assert bm.imageData[:8] == b"\x89PNG\r\n\x1a\n", f"Invalid PNG header for {gname}"
        im = Image.open(io.BytesIO(bm.imageData))
        assert im.size == (51, 48), f"Unexpected PNG size {im.size} for {gname}"
        im.load()

    # Verify NEMO table structure and key test sequences
    nemo_entries, seq_map = parse_nemo(f["NEMO"].data)
    test_sequences = {
        "flag: Indonesia (ID)": (0x1F1EE, 0x1F1E9),
        "flag: United States (US)": (0x1F1FA, 0x1F1F8),
        "flag: Japan (JP)": (0x1F1EF, 0x1F1F5),
        "flag: England": (0x1F3F4, 0xE0067, 0xE0062, 0xE0065, 0xE006E, 0xE0067, 0xE007F),
        "thumbs up medium skin": (0x1F44D, 0x1F3FD),
        "waving hand dark skin": (0x1F44B, 0x1F3FF),
        "keycap 1": (0x0031, 0x20E3),
        "heart on fire (ZWJ)": (0x2764, 0x200D, 0x1F525),
        "phoenix (ZWJ E15.1)": (0x1F426, 0x200D, 0x1F525),
    }
    for label, seq in test_sequences.items():
        gid = seq_map.get(seq)
        assert gid is not None and 2 <= gid < num_glyphs, f"Missing NEMO sequence: {label} ({seq})"

    # Verify base single-codepoint Emoji 16/17/18 coverage in cmap
    test_single = {
        "grinning face": 0x1F600,
        "red heart": 0x2764,
        "face with bags under eyes (E16)": 0x1FAE9,
        "distorted face (E17)": 0x1FAEA,
        "fight cloud (E17)": 0x1FAEF,
        "cracking face (E18)": 0x1FAEB,
        "leftwards thumb (E18)": 0x1FAF9,
        "pickle (E18)": 0x1FADD,
    }
    for label, cp in test_single.items():
        assert cp in cmap, f"Missing single-codepoint emoji: {label} (U+{cp:04X})"

    # Verify emoji-catalog.json matches font
    with open(args.catalog, encoding="utf-8") as cf:
        cat = json.load(cf)
    assert cat["glyphCount"] == num_glyphs
    assert cat["sequenceCount"] == len(nemo_entries)
    cat_ids = [c["id"] for c in cat["categories"]]
    assert "flags" in cat_ids and "smileys_emotion" in cat_ids and "people_body" in cat_ids
    flags_cat = next(c for c in cat["categories"] if c["id"] == "flags")
    assert len(flags_cat["emojis"]) >= 250, f"Too few flags in catalog: {len(flags_cat['emojis'])}"
    skin_bases = sum(
        1 for c in cat["categories"] for e in c["emojis"] if "skinTones" in e and len(e["skinTones"]) == 5
    )
    assert skin_bases >= 100, f"Too few skin-tone base emojis in catalog: {skin_bases}"

    print(
        f"VERIFIED OK: {os.path.basename(args.ttf)} ({os.path.getsize(args.ttf) / (1024 * 1024):.2f} MB) | "
        f"glyphs={num_glyphs} (Froyo chain {froyo_total}/{SKIA_MAX_GLYPHS}, headroom={SKIA_MAX_GLYPHS - froyo_total}) | "
        f"cmap={len(cmap)} | NEMO={len(nemo_entries)} seqs ({len(f['NEMO'].data) // 1024} KB) | "
        f"flags={len(flags_cat['emojis'])} | skinToneBases={skin_bases}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
