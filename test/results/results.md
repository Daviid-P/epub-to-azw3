# Converter benchmark results

## Environment

- Collected: 2026-12-19T13:21:39+01:00
- OS / platform: Linux-6.18.58.1-microsoft-standard-WSL2-x86_64-with-glibc2.39
- Kernel: Linux 6.18.58.1-microsoft-standard-WSL2 x86_64
- WSL: yes (Windows executables run through WSL interop)
- CPU: Intel(R) Core(TM) i7-8700K CPU @ 3.70GHz (12 logical cores visible)
- Memory visible: 31.28 GiB
- Python: 3.12.3

## Direct comparison — AZW3 vs AZW3 (apples to apples)

| Book | Input | Converter | Version | Time (s) | Output size | Ratio | Status |
|---|---:|---|---|---:|---:|---:|---|
| small.epub | 34.6 KB | ours (epub-to-azw3) | epub_to_azw3.py 0.2.0 | 0.18 | 57.9 KB | 1.67x | OK |
| small.epub | 34.6 KB | Calibre ebook-convert | ebook-convert.exe (calibre 9.21.0) | 0.71 | 61.0 KB | 1.76x | OK |
| medium.epub | 298.9 KB | ours (epub-to-azw3) | epub_to_azw3.py 0.2.0 | 0.59 | 433.4 KB | 1.45x | OK |
| medium.epub | 298.9 KB | Calibre ebook-convert | ebook-convert.exe (calibre 9.21.0) | 1.50 | 457.7 KB | 1.53x | OK |
| big.epub | 1.45 MB | ours (epub-to-azw3) | epub_to_azw3.py 0.2.0 | 2.57 | 2.07 MB | 1.43x | OK |
| big.epub | 1.45 MB | Calibre ebook-convert | ebook-convert.exe (calibre 9.21.0) | 5.04 | 2.19 MB | 1.51x | OK |
| very_big.epub | 5.77 MB | ours (epub-to-azw3) | epub_to_azw3.py 0.2.0 | 14.72 | 8.24 MB | 1.43x | OK |
| very_big.epub | 5.77 MB | Calibre ebook-convert | ebook-convert.exe (calibre 9.21.0) | 19.27 | 8.71 MB | 1.51x | OK |

## Reference only — other formats (apples to oranges, NOT AZW3)

These are included to show scale, but the formats are not equivalent:
MOBI is a joint legacy MOBI7+KF8 container (often with source files),
and KPF is Amazon's Enhanced Typesetting/preview package, not AZW3.

| Book | Converter | Version | Format | Time (s) | Output size | Status | Ours time gain* | Ours size gain* |
|---|---|---|---|---:|---:|---|---:|---:|
| small.epub | KindleGen | Amazon kindlegen(Windows) V2.9 build 1029-0897292 | MOBI | 1.75 | 164.1 KB | OK (warnings) | +89.9% | +64.7% |
| medium.epub | KindleGen | Amazon kindlegen(Windows) V2.9 build 1029-0897292 | MOBI | 2.98 | 1.14 MB | OK (warnings) | +80.3% | +62.9% |
| big.epub | KindleGen | Amazon kindlegen(Windows) V2.9 build 1029-0897292 | MOBI | 9.02 | 5.54 MB | OK (warnings) | +71.5% | +62.7% |
| very_big.epub | KindleGen | Amazon kindlegen(Windows) V2.9 build 1029-0897292 | MOBI | 33.95 | 22.06 MB | OK (warnings) | +56.6% | +62.6% |
| small.epub | Kindle Previewer CLI 4 | Kindle Previewer 4.0.6 | KPF | 30.62 | 143.5 KB | OK (reference run) | +99.4% | +59.7% |
| medium.epub | Kindle Previewer CLI 4 | Kindle Previewer 4.0.6 | KPF | 55.55 | 1.10 MB | OK (reference run) | +98.9% | +61.5% |
| big.epub | Kindle Previewer CLI 4 | Kindle Previewer 4.0.6 | KPF | 176.10 | 5.42 MB | OK (reference run) | +98.5% | +61.8% |
| very_big.epub | Kindle Previewer CLI 4 | Kindle Previewer 4.0.6 | KPF | 885.38 | 22.00 MB | OK | +98.3% | +62.5% |

* `Ours time/size gain` is calculated only for reference and is NOT a like-for-like format comparison:
positive = ours is faster/smaller than the reference row, negative = ours is slower/larger.

## Percentage comparison vs ours

Positive = ours (epub-to-azw3) wins: less time and/or smaller file.
Negative = our program loses against that tool.

| Book | Comparator | Format | Ours time gain | Ours size gain | Like-for-like? |
|---|---|---|---:|---:|---|
| small.epub | Calibre ebook-convert | AZW3 | +75.1% | +5.1% | Yes (AZW3) |
| small.epub | KindleGen | MOBI | +89.9% | +64.7% | No (apples to oranges) |
| medium.epub | Calibre ebook-convert | AZW3 | +61.1% | +5.3% | Yes (AZW3) |
| medium.epub | KindleGen | MOBI | +80.3% | +62.9% | No (apples to oranges) |
| big.epub | Calibre ebook-convert | AZW3 | +49.1% | +5.3% | Yes (AZW3) |
| big.epub | KindleGen | MOBI | +71.5% | +62.7% | No (apples to oranges) |
| very_big.epub | Calibre ebook-convert | AZW3 | +23.6% | +5.4% | Yes (AZW3) |
| very_big.epub | KindleGen | MOBI | +56.6% | +62.6% | No (apples to oranges) |
| small.epub | Kindle Previewer CLI 4 | KPF | +99.4% | +59.7% | No (apples to oranges) |
| medium.epub | Kindle Previewer CLI 4 | KPF | +98.9% | +61.5% | No (apples to oranges) |
| big.epub | Kindle Previewer CLI 4 | KPF | +98.5% | +61.8% | No (apples to oranges) |
| very_big.epub | Kindle Previewer CLI 4 | KPF | +98.3% | +62.5% | No (apples to oranges) |

## Format notes

- **AZW3**: ours (epub-to-azw3) and Calibre `ebook-convert` both produce reflowable KF8/AZW3 files; these rows are directly comparable.
- **MOBI (KindleGen)**: KindleGen 2.9 writes a joint legacy MOBI7 + KF8 `.mobi` (and adds its source record by default). It is not an AZW3 output; its size is NOT comparable to AZW3. Treat as apples-to-oranges reference only.
- **KPF (Kindle Previewer CLI)**: `KindlePreviewerCLI --convert` produces Amazon's KPF package (or MOBI when Enhanced Typesetting is unsupported), not AZW3; use it for preview/validation, not for size comparison. Treat as apples-to-oranges reference only.
- Windows `.exe` tools run through WSL2 interop, so their wall times include process startup/interop overhead (noticeable on small books).

Generated outputs are in `test/results/artifacts/`.
