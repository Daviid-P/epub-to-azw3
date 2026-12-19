# AGENTS.md — epub-to-azw3

## What it is
A dependency-free Python converter that turns a reflowable EPUB into an AZW3 (KF8) file without Calibre or KindleGen.

## What it does
- Parses EPUB OPF/spine/manifest, images, NCX/nav TOC and optional stylesheets.
- Writes a MOBI/KF8 container: PalmDB, MOBI header, EXTH metadata, PalmDOC text records with 4096-byte payloads, multibyte overlap and trailing byte sequences (TBS).
- Builds chunk, skeleton and NCX indices; groups the TOC by 100 chapters; emits cover/thumbnail/image resources and `kindle:pos` internal links.
- Keeps a trailing chapter `<h1>` in its own skeleton/page, and cleans source `\&lt;` / `\&gt;` escapes so `<<...>>` renders normally.

## Entry points / layout
- `epub_to_azw3.py` — single-file library and CLI.
  - CLI: `python epub_to_azw3.py book.epub [-o book.azw3] [--max-chapters N]`
  - Import: `from epub_to_azw3 import convert_epub_to_azw3`
- `pyproject.toml` — setuptools packaging and `epub-to-azw3` console script.
- `README.md` — usage, API and compatibility table.

## Notes
- Standard library only; no runtime dependencies.
- Tested with a 2,237-chapter EPUB and on a Kindle with firmware 5.14.1.
- Do not add Calibre/KindleGen as a runtime dependency; the point is a self-contained KF8 writer.
- KF8 writer design is adapted from leotaku/mobi (MIT).
