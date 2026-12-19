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

## Reproduce the published results

The published numbers in `results/results.md` were produced on:

- Python 3.12.3, WSL2 Linux 6.18, Intel Core i7-8700K (12 logical cores), 31.28 GiB visible RAM
- **ours**: `epub_to_azw3.py` 0.2.0
- **Calibre**: `ebook-convert.exe` (calibre **9.21.0**)
- **KindleGen**: `kindlegen.exe` **V2.9 build 1029-0897292** (optional reference)
- **Kindle Previewer CLI**: **4.0.6** (optional reference)

Steps:

1. Clone the repository and install Python 3.10+.
2. Install the tools you want to use:
   - Calibre (9.21.0 tested): download and install/portable extract; make sure `ebook-convert` is available, or pass `--calibre PATH`.
   - KindleGen 2.9 (optional): obtain `kindlegen.exe`, or pass `--kindlegen PATH`.
   - Kindle Previewer 4 (optional, Windows): install it; `KindlePreviewerCLI.exe` lives in its app package, or pass `--kindlepreviewer PATH`.
3. From the repository root, generate the exact deterministic fixtures:

   ```bash
   python test/make_lorem_epubs.py
   ```

4. Run the benchmark sequentially on an otherwise idle machine:

   ```bash
   # Like-for-like AZW3 only (published direct-comparison table):
   python test/benchmark.py --timeout 300

   # Optional reference rows for MOBI/KPF (apples-to-oranges):
   python test/benchmark.py --tools ours,calibre,kindlegen,kindlepreviewer --timeout 1800
   ```

   For a slow reference tool such as Previewer on `very_big`, you can add it later without replacing existing rows:

   ```bash
   python test/benchmark.py --append --books very_big --tools kindlepreviewer --timeout 1800
   ```

5. Compare with `results/results.md`. Every run rewrites `results/results.md` and `results/results.json` with the current machine specs, tool versions, timings, sizes and percentage gains/losses. Paths differ on other machines: use `--calibre`, `--kindlegen`, `--kindlepreviewer` or `--books-dir` / `--results-dir` as needed.

Timings vary with CPU, disk, WSL2 interop overhead and process startup (especially on small books). Output sizes should be stable for the same input EPUB and tool version.

## Outputs

- `test/results/results.md` — human-readable report with machine specs, direct AZW3 table, reference-only table, percentage gains/losses
- `test/results/results.json` — same data in JSON (includes environment specs and exact sizes/times)
- `test/results/artifacts/` — converted files (gitignored)

## Format caveats

- **AZW3 (ours vs Calibre)**: directly comparable KF8/AZW3 outputs.
- **MOBI (KindleGen 2.9)**: joint legacy MOBI7 + KF8 container, with source record by default; not AZW3, so size is not comparable.
- **KPF (Kindle Previewer CLI 4.0.6)**: Amazon Enhanced Typesetting/preview package (or MOBI fallback), not AZW3; use for preview/validation, not size comparison. **KPF is not readable on a Kindle device** — do not sideload it to the Kindle; it is for Kindle Previewer/desktop tooling. Use AZW3 or MOBI for real-device testing.

Positive percentage = ours is faster and/or produces a smaller file: `(competitor - ours) / competitor × 100`. Negative means ours loses.

PC specs in the results are collected automatically by `benchmark.py`. Windows `.exe` tools run through WSL2 interop here, so their timings include startup overhead.
