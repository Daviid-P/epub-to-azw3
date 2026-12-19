# epub-to-azw3

Dependency-free **EPUB → AZW3 (KF8)** converter written in pure Python.

No Calibre. No KindleGen. No third-party Python packages. Just the standard library.

## Features

- Pure Python KF8/MOBI v8 writer (PalmDB container, MOBI header, EXTH metadata).
- PalmDOC compression and 4096-byte text records with UTF-8 overlap and trailing byte sequences (TBS).
- Correct `INDX` tables for chunks, skeletons and NCX (TOC), including geometry, IDXT and CNCX records.
- Preserves the EPUB's own TOC hierarchy (including nested groups) by default.
- Optional TOC grouping (`--toc-group-size N`) to wrap leaf entries into ranges of N entries.
- Chapter content, title placement, images, cover + thumbnail resources, optional CSS flows and `kindle:pos` internal links are carried over from the source EPUB without editorial changes.
- Runs as a CLI or can be imported as a Python module.

## Requirements

- Python **3.10+** (tested on Python 3.12.3)
- No external packages

## Usage

### Standalone CLI

```bash
python epub_to_azw3.py book.epub
# -> book.azw3 (next to the input file)

python epub_to_azw3.py book.epub -o output/book.azw3
python epub_to_azw3.py book.epub --max-chapters 100
python epub_to_azw3.py book.epub --toc-group-size 100
```

`--toc-group-size 100` is optional: without it the source EPUB TOC is preserved as-is.

Show version:

```bash
python epub_to_azw3.py --version
```

Install it as a command with pip:

```bash
pip install .
epub-to-azw3 book.epub -o book.azw3
```

### As an import

```python
from epub_to_azw3 import convert_epub_to_azw3

info = convert_epub_to_azw3("book.epub", "book.azw3")

print(info["chapters"], "chapters,", info["size"], "bytes")
```

With options:

```python
from epub_to_azw3 import convert_epub_to_azw3

info = convert_epub_to_azw3(
    "book.epub",
    "book.azw3",
    max_chapters=100,
    toc_group_size=None,  # e.g. 100 to group TOC ranges
)
```

Calling the CLI from Python:

```python
from epub_to_azw3 import main

raise SystemExit(main(["book.epub", "-o", "book.azw3"]))
```

`convert_epub_to_azw3()` returns a dictionary with:

`title`, `chapters`, `toc_entries`, `flows`, `text_length`, `text_records`,
`records`, `images`, `cover`, `size`, `chunk_index`, `skeleton_index`,
`ncx_index`.

## Compatibility

| Target | Status | Notes |
|---|---|---|
| Python 3.12.3 (Linux/WSL) | ✅ Tested | Full conversion and round-trip |
| Python 3.10+ | ✅ Supported | Standard library only; 3.10–3.12 syntax |
| Windows / macOS | ⚠️ Expected | Pure Python, no OS-specific code; not separately tested |
| **Kindle firmware 5.14.1** | ✅ **Tested on device** | Generated AZW3 opens and navigates on device |
| Calibre 8.14.0 | ✅ Tested | `ebook-convert` round-trip AZW3 → EPUB works |
| Kindle Previewer 4.0.6 CLI | ⚠️ Not validated | Its CLI conversion failed during testing (also for a Calibre AZW3); test on a real Kindle |
| Reflowable EPUB 2 / EPUB 3 | ✅ Tested | Works with large multi-chapter EPUBs |
| Fixed-layout EPUB / comics | ❌ Not supported | Assumes reflowable text chapters |
| DRM-protected EPUB | ❌ Not supported | Input must be DRM-free |
| Output format | ✅ AZW3 / KF8 (MOBI v8) | Not KFX |

## How it works (short version)

1. Parses the EPUB container, OPF metadata, manifest, spine and NCX/nav TOC hierarchy.
2. Rewrites images/links and serializes each chapter body exactly as it appears in the EPUB.
3. Builds chunk, skeleton and NCX indices with CNCX string tables and geometry blocks ≤ 64 KiB, preserving the TOC hierarchy (or applying the optional flat grouping).
4. Packs the raw HTML/CSS flow into 4096-byte text records using PalmDOC compression, UTF-8 overlap and trailing byte sequences (TBS).
5. Writes the PalmDB/MOBI/EXTH container (including Kindle compatibility stamps, cover, thumbnail, FDST/FLIS/FCIS records).

## Project layout

```text
epub-to-azw3/
├── epub_to_azw3.py    # library + CLI (single file)
├── pyproject.toml     # packaging / console script
├── README.md
├── AGENTS.md
├── LICENSE
└── .gitignore
```

## Known limitations

- Always generates a fresh UUID/ASIN per conversion, so the same source produces a new book identity each run (useful to avoid stale Kindle caches, but not suitable if you need a stable ASIN).
- The thumbnail reuses the cover image bytes (no image resizing; no Pillow dependency).
- TOC grouping is opt-in and only groups flat leaf entries into simple ranges; EPUB TOC hierarchy is preserved by default.
- Kindle Previewer 4 CLI was not able to convert the generated AZW3 in testing; it was validated on a real Kindle 5.14.1 and with Calibre round-trip.
- Does not support fixed-layout EPUBs, DRM, or KFX output.

## Credits

KF8 writer design adapted from [leotaku/mobi](https://github.com/leotaku/mobi) (MIT), with a pure-Python implementation and Kindle compatibility fixes.

This project was made with AI: **DeepSeek V4.1 Flash 1214**.

## License

MIT — see [LICENSE](LICENSE). The original KF8 writer design attribution (leotaku/mobi, MIT) is preserved in the license notice.

In short: anyone can use, copy, modify, merge, publish, distribute, sublicense
or sell this software, including in closed-source projects. The only condition
is keeping the copyright and license notice; the software is provided “as is”,
without warranty, and the authors are not liable for damages.
