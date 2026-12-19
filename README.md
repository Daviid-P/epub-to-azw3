# epub-to-azw3

Dependency-free **EPUB → AZW3 (KF8)** converter written in pure Python.

No Calibre. No KindleGen. No third-party Python packages. Just the standard library.

## Features

- Pure Python KF8/MOBI v8 writer (PalmDB container, MOBI header, EXTH metadata).
- PalmDOC compression and 4096-byte text records with UTF-8 overlap and trailing byte sequences (TBS).
- Correct `INDX` tables for chunks, skeletons and NCX (TOC), including geometry, IDXT and CNCX records.
- Grouped TOC by 100 chapters (`1 - 100`, `101 - 200`, …), with chapters as child entries.
- Chapter paragraphs, images, cover + thumbnail resources, optional CSS flows and `kindle:pos` internal links.
- Trailing chapter `<h1>` headings are placed in their own skeleton/page (no spoiler title at the bottom of the previous page).
- Cleans JSON-style escapes from some source EPUBs (`\&lt;` / `\&gt;`) so `<<...>>` renders normally.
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
```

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

Tested with real files in December 2026.

| Target | Status | Notes |
|---|---|---|
| Python 3.12.3 (Linux/WSL) | ✅ Tested | Full 2,237-chapter book and round-trip |
| Python 3.10+ | ✅ Supported | Standard library only; 3.10–3.12 syntax |
| Windows / macOS | ⚠️ Expected | Pure Python, no OS-specific code; not separately tested |
| **Kindle firmware 5.14.1** | ✅ **Tested on device** | Full book opens, grouped TOC works, chapter title pages render, `<<...>>` text renders correctly |
| Calibre 8.14.0 | ✅ Tested | `ebook-convert` round-trip AZW3 → EPUB produced all 2,237 chapters and grouped TOC |
| Kindle Previewer 4.0.6 CLI | ⚠️ Not validated | Its CLI conversion failed during testing (also for a Calibre AZW3); test on a real Kindle |
| Reflowable EPUB 2 / EPUB 3 | ✅ Tested | Tested with a 2,237-chapter, ~11.7 MB EPUB |
| Fixed-layout EPUB / comics | ❌ Not supported | Assumes reflowable text chapters |
| DRM-protected EPUB | ❌ Not supported | Input must be DRM-free |
| Output format | ✅ AZW3 / KF8 (MOBI v8) | Not KFX |

### Tested book (reference benchmark)

- Input: EPUB with **2,237 chapters** (11.7 MB EPUB, 29.5 MB uncompressed text)
- Output: AZW3 **~17.3 MB**, 7,213 records, 2,237 TOC chapters + 23 TOC groups, 4,474 skeletons
- Conversion time: **~20 seconds** (Python 3.12.3 on WSL2)

## How it works (short version)

1. Parses the EPUB container, OPF metadata, manifest, spine and NCX/nav TOC.
2. Rewrites images/links and serializes chapters into KF8 skeleton + chunk parts; trailing `<h1>` goes into its own title part.
3. Builds chunk, skeleton and grouped NCX indices with CNCX string tables and geometry blocks ≤ 64 KiB.
4. Packs the raw HTML/CSS flow into 4096-byte text records using PalmDOC compression, UTF-8 overlap and trailing byte sequences (TBS).
5. Writes the PalmDB/MOBI/EXTH container (including Kindle compatibility stamps, cover, thumbnail, FDST/FLIS/FCIS records).

## Project layout

```text
epub-to-azw3/
├── epub_to_azw3.py    # library + CLI (single file)
├── pyproject.toml     # packaging / console script
├── README.md
├── AGENTS.md
└── .gitignore
```

## Known limitations

- Always generates a fresh UUID/ASIN per conversion, so the same source produces a new book identity each run (useful to avoid stale Kindle caches, but not suitable if you need a stable ASIN).
- The thumbnail reuses the cover image bytes (no image resizing; no Pillow dependency).
- Grouped TOC is fixed to 100 chapters per group.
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
