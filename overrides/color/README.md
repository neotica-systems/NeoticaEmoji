# Custom Color Emoji Overrides

Place PNG artwork in this directory named by normalized lowercase hex codepoint
sequence (with `U+FE0F` stripped, underscore-separated) to override the upstream
Noto Color Emoji strike during `scripts/build-neotica-emoji.py`:

- Single codepoint: `1f600.png` (`😀`)
- Flag sequence: `1f1ee_1f1e9.png` (`🇮🇩`)
- Skin-tone sequence: `1f44d_1f3fd.png` (`👍🏽`)
- ZWJ sequence: `2764_200d_1f525.png` (`❤️‍🔥`)

Source PNGs may be square (e.g. `128x128`, `512x512`) or `136x128` RGBA; the
builder automatically centers and downscales them to the `51x48` `CBDT` strike
using Lanczos resampling.
