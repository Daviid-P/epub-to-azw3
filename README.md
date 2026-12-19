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

## Benchmarks

Test setup and lorem-ipsum fixtures live in [`test/`](test/README.md); generated books and artifacts are ignored by git. Full results are in [`test/results/results.md`](test/results/results.md).

**Machine:** Intel Core i7-8700K @ 3.70 GHz (12 logical cores visible), 31.28 GiB RAM, WSL2 Linux 6.18, Python 3.12.3.
Windows `.exe` tools ran through WSL2 interop, so their times include process startup overhead.

### Direct comparison — AZW3 vs AZW3 (like-for-like)

| Book | Input | Ours | Ours time | Calibre 9.21.0 | Calibre time | Ours time gain | Ours size gain |
|---|---:|---:|---:|---:|---:|---:|---:|
| `small.epub` | 34.6 KB | 57.9 KB | 0.18 s | 61.0 KB | 0.71 s | +75.1% | +5.1% |
| `medium.epub` | 298.9 KB | 433.4 KB | 0.59 s | 457.7 KB | 1.50 s | +61.1% | +5.3% |
| `big.epub` | 1.45 MB | 2.07 MB | 2.57 s | 2.19 MB | 5.04 s | +49.1% | +5.3% |
| `very_big.epub` | 5.77 MB | 8.24 MB | 14.72 s | 8.71 MB | 19.27 s | +23.6% | +5.4% |

Positive gain = ours is faster / smaller. Formula: `(competitor - ours) / competitor × 100`.

### Reference only — other formats (apples to oranges, NOT AZW3)

KindleGen 2.9 outputs a joint legacy MOBI7 + KF8 `.mobi` (with source record by default), and Kindle Previewer CLI `--convert` outputs KPF (or MOBI), not AZW3. These rows are only a scale reference and should not be compared as equivalent formats.

**KPF is not a Kindle device format** — it is an Amazon Enhanced Typesetting/preview package for Kindle Previewer, so it will not appear as a book when copied to a Kindle. For real-device reading/sideloading use AZW3 or MOBI.

| Book | KindleGen 2.9 (MOBI) | Ours time gain* | Ours size gain* | Kindle Previewer 4.0.6 (KPF) | Ours time gain* | Ours size gain* |
|---|---:|---:|---:|---:|---:|---:|
| `small.epub` | 164.1 KB / 1.75 s | +89.9% | +64.7% | 143.5 KB / 30.62 s | +99.4% | +59.7% |
| `medium.epub` | 1.14 MB / 2.98 s | +80.3% | +62.9% | 1.10 MB / 55.55 s | +98.9% | +61.5% |
| `big.epub` | 5.54 MB / 9.02 s | +71.5% | +62.7% | 5.42 MB / 176.10 s | +98.5% | +61.8% |
| `very_big.epub` | 22.06 MB / 33.95 s | +56.6% | +62.6% | 22.00 MB / 885.38 s | +98.3% | +62.5% |

\* Apples-to-oranges format comparison, not like-for-like.

### Reproducing the benchmarks

```bash
# 1. Clone and enter the project; needs Python 3.10+
python test/make_lorem_epubs.py

# 2. Install the tools you want to compare (see test/README.md for paths/options)
#    - Calibre 9.21.0+ (ebook-convert)
#    - optional reference tools: KindleGen 2.9, Kindle Previewer 4 CLI

# 3. Run the like-for-like AZW3 benchmark (ours vs Calibre)
python test/benchmark.py

# 4. Optional: add reference-only MOBI/KPF rows
python test/benchmark.py --tools ours,calibre,kindlegen,kindlepreviewer --timeout 1800
```

`benchmark.py` auto-detects common install paths, records the CPU/RAM/OS/Python and tool versions into `test/results/results.md` and `results.json`, and accepts `--calibre`, `--kindlegen`, `--kindlepreviewer` overrides if your paths differ. Run tools sequentially on an otherwise idle machine; exact times will vary by hardware, especially for the Windows `.exe` tools when invoked through WSL2. The generated EPUB fixtures are deterministic, so output sizes should match closely for the same tool versions. Full step-by-step instructions and options are in [`test/README.md`](test/README.md).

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
├── .gitignore
└── test/
    ├── README.md              # how to generate fixtures and run benchmarks
    ├── make_lorem_epubs.py    # creates small/medium/big/very_big EPUBs
    ├── benchmark.py           # benchmarks ours vs other converters
    ├── books/                 # generated EPUBs (gitignored)
    └── results/               # results.md / results.json + artifacts (artifacts gitignored)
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
