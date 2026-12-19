# AGENTS.md — epub-to-azw3

## What it is
A dependency-free Python converter that turns a reflowable EPUB into an AZW3 (KF8) file without Calibre or KindleGen.

## What it does
- Parses EPUB OPF/spine/manifest, images, NCX/nav TOC hierarchy and optional stylesheets.
- Writes a MOBI/KF8 container: PalmDB, MOBI header, EXTH metadata, PalmDOC text records with 4096-byte payloads, multibyte overlap and trailing byte sequences (TBS).
- Builds chunk, skeleton and NCX indices preserving the EPUB's own TOC hierarchy; emits cover/thumbnail/image resources and `kindle:pos` internal links.
- Carries over chapter content and title placement unchanged. Optional `--toc-group-size N` groups leaf TOC entries into ranges.

## Entry points / layout
- `epub_to_azw3.py` — single-file library and CLI.
  - CLI: `python epub_to_azw3.py book.epub [-o book.azw3] [--max-chapters N] [--toc-group-size N]`
  - Import: `from epub_to_azw3 import convert_epub_to_azw3`
- `pyproject.toml` — setuptools packaging and `epub-to-azw3` console script.
- `README.md` — usage, API and compatibility table.

## Notes
- Standard library only; no runtime dependencies.
- Tested on a Kindle with firmware 5.14.1 and with Calibre round-trip.
- Do not add Calibre/KindleGen as a runtime dependency; the point is a self-contained KF8 writer.
- Do not add content rewriting or EPUB-editing behavior to the converter; that belongs to EPUB authoring tools.
- KF8 writer design is adapted from leotaku/mobi (MIT).
