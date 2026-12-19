# Tests and benchmarks

This folder contains the lorem-ipsum EPUB generator and the converter benchmark harness. Generated books and converter artifacts are local-only and gitignored.

## Generate the test EPUBs

Requires only Python 3.10+ (standard library). Creates four rich-content books with CSS, tables, lists, blockquotes, inline PNG images, cover, formatting and footnote links:

```bash
python test/make_lorem_epubs.py
```

Default output in `test/books/`:

| Book | Chapters | Approximate size |
|---|---:|---:|
| `small.epub` | 10 | 35 KB |
| `medium.epub` | 100 | 299 KB |
| `big.epub` | 500 | 1.45 MB |
| `very_big.epub` | 2000 | 5.77 MB |

Custom sizes:

```bash
python test/make_lorem_epubs.py --out test/books \
  --small-chapters 10 --medium-chapters 100 \
  --big-chapters 500 --very-big-chapters 2000
```

## Run the benchmark

```bash
python test/benchmark.py
```

By default this runs **only like-for-like AZW3 comparisons**:

- `ours`: `epub_to_azw3.py`
- `calibre`: Calibre `ebook-convert` (auto-detects portable in `Downloads/Calibre` or the system install)

Opt-in reference tools (different output formats, apples-to-oranges):

```bash
python test/benchmark.py --tools ours,calibre,kindlegen,kindlepreviewer
python test/benchmark.py --tools kindlegen
python test/benchmark.py --tools kindlepreviewer --books small,medium,big
```

Options:

- `--books small,medium,big,very_big` — choose books
- `--timeout 900` — per-conversion timeout in seconds
- `--calibre PATH`, `--kindlegen PATH`, `--kindlepreviewer PATH` — override tool paths
- `--append` — merge new rows into existing `results.json` / `results.md` (replaces same tool+book rows)
- `--out-dir DIR` — override artifacts directory

## Outputs

- `test/results/results.md` — human-readable report with machine specs, direct AZW3 table, reference-only table, percentage gains/losses
- `test/results/results.json` — same data in JSON (includes environment specs and exact sizes/times)
- `test/results/artifacts/` — converted files (gitignored)

## Format caveats

- **AZW3 (ours vs Calibre)**: directly comparable KF8/AZW3 outputs.
- **MOBI (KindleGen 2.9)**: joint legacy MOBI7 + KF8 container, with source record by default; not AZW3, so size is not comparable.
- **KPF (Kindle Previewer CLI 4.0.6)**: Amazon Enhanced Typesetting/preview package (or MOBI fallback), not AZW3; use for preview/validation, not size comparison.

Positive percentage = ours is faster and/or produces a smaller file: `(competitor - ours) / competitor × 100`. Negative means ours loses.

PC specs in the results are collected automatically by `benchmark.py`. Windows `.exe` tools run through WSL2 interop here, so their timings include startup overhead.
