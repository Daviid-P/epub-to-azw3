#!/usr/bin/env python3
"""Create small, medium, big and very-big rich-content EPUB templates for benchmark tests.

Each book includes CSS, tables, lists, blockquotes, inline images, a cover,
inline formatting and footnote links so formatting loss can be checked visually.

Usage:
    python test/make_lorem_epubs.py
    python test/make_lorem_epubs.py --out test/books
    python test/make_lorem_epubs.py --medium-chapters 100 --very-big-chapters 2000
"""

from __future__ import annotations

import argparse
import random
import struct
import uuid
import zipfile
import zlib
from pathlib import Path

LOREM_WORDS = (
    "lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod "
    "tempor incididunt ut labore et dolore magna aliqua enim ad minim veniam "
    "quis nostrud exercitation ullamco laboris nisi aliquip ex ea commodo "
    "consequat duis aute irure in reprehenderit voluptate velit esse cillum "
    "fugiat nulla pariatur excepteur sint occaecat cupidatat non proident sunt "
    "culpa qui officia deserunt mollit anim id est laborum curabitur pretium "
    "tincidunt lacus vestibulum arcu dictum varius egestas maecenas pharetra "
    "convallis posuere diam facilisis consequat nunc ullamcorper pulvinar"
).split()

STYLE = """\
body {
  font-family: serif;
  line-height: 1.45;
  margin: 1em;
  color: #222;
}
h1 {
  font-size: 1.45em;
  color: #1f3a5f;
  border-bottom: 2px solid #1f3a5f;
  padding-bottom: 0.25em;
  margin-bottom: 0.8em;
}
p {
  margin: 0 0 0.7em 0;
  text-align: justify;
}
p.lead {
  font-weight: bold;
  color: #333;
}
span.highlight {
  background-color: #fff3b0;
  padding: 0 2px;
}
blockquote {
  margin: 1em 0;
  padding: 0.4em 0.8em;
  border-left: 4px solid #8a9bb0;
  background-color: #f3f6fa;
  font-style: italic;
  color: #333;
}
ul, ol {
  margin: 0.6em 0 0.9em 1.5em;
  padding: 0;
}
li {
  margin-bottom: 0.25em;
}
table.data-table {
  border-collapse: collapse;
  width: 100%;
  margin: 1em 0;
  font-size: 0.92em;
}
table.data-table caption {
  caption-side: top;
  font-weight: bold;
  margin-bottom: 0.35em;
  text-align: left;
}
table.data-table th,
table.data-table td {
  border: 1px solid #8a9bb0;
  padding: 4px 8px;
  vertical-align: top;
}
table.data-table th {
  background-color: #dce6f2;
  text-align: left;
}
table.data-table tr.alt {
  background-color: #f5f7fa;
}
.figure {
  text-align: center;
  margin: 1em 0;
}
.figure img {
  border: 1px solid #b0b8c4;
  padding: 2px;
  background-color: #fff;
}
.caption {
  font-size: 0.85em;
  font-style: italic;
  color: #555;
  margin-top: 0.25em;
}
.footnote {
  font-size: 0.85em;
  border-top: 1px solid #b0b8c4;
  margin-top: 1.5em;
  padding-top: 0.5em;
  color: #333;
}
"""


def make_png(width: int, height: int, pixel) -> bytes:
    """Create a valid RGB PNG using only the standard library."""
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # filter type: None
        for x in range(width):
            r, g, b = pixel(x, y, width, height)
            raw.extend((max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b))))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(raw), 9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
    )


def make_images() -> dict[str, bytes]:
    def cover_pixel(x, y, w, h):
        band = (x * 180 // w) + (y * 60 // h)
        return (20 + band // 2, 50 + band // 3, 90 + band // 4)

    def diagram_pixel(x, y, w, h):
        if x == 0 or y == 0 or x == w - 1 or y == h - 1:
            return (40, 67, 101)
        if abs(x - w // 2) < 4 or abs(y - h // 2) < 3:
            return (220, 70, 50)
        if (x // 16 + y // 16) % 2:
            return (225, 235, 245)
        return (190, 210, 230)

    def map_pixel(x, y, w, h):
        if x == 0 or y == 0 or x == w - 1 or y == h - 1:
            return (60, 90, 60)
        if 20 <= x <= 55 and 15 <= y <= 40:
            return (160, 205, 140)
        if 65 <= x <= 100 and 35 <= y <= 65:
            return (240, 215, 130)
        return (135, 185, 210)

    return {
        "cover.png": make_png(240, 320, cover_pixel),
        "diagram.png": make_png(160, 64, diagram_pixel),
        "map.png": make_png(120, 80, map_pixel),
    }


def lorem_paragraph(rng: random.Random, words: int) -> str:
    count = rng.randint(max(8, words - 12), words + 12)
    text = " ".join(rng.choice(LOREM_WORDS) for _ in range(count))
    return text[0].upper() + text[1:] + "."


def inline_text(rng: random.Random, words: int) -> str:
    a = lorem_paragraph(rng, max(15, words // 2))
    b = lorem_paragraph(rng, max(12, words // 3))
    c = lorem_paragraph(rng, max(12, words // 3))
    return f'{a} <em>{b}</em> <strong>{c}</strong>'


def chapter_xhtml(number: int, paragraphs: list[str], rng: random.Random) -> str:
    body = []
    for index, paragraph in enumerate(paragraphs):
        cls = "lead" if index == 0 else "normal"
        body.append(f'<p class="{cls}">{paragraph}</p>')
        if index == 1:
            body.append(
                f'<p>{inline_text(rng, 35)} '
                f'<span class="highlight">Highlighted lorem ipsum phrase.</span></p>'
            )

    quote = lorem_paragraph(rng, 28)
    items = [lorem_paragraph(rng, 10) for _ in range(3)]
    table_rows = []
    for i in range(1, 4):
        row_class = ' class="alt"' if i % 2 == 0 else ""
        table_rows.append(
            f'<tr{row_class}><td>Item {number}.{i}</td>'
            f'<td>{i * 17 + number}</td>'
            f'<td>Lorem &amp; ipsum dolor {i}</td></tr>'
        )

    return f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN"
  "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
<html xmlns="http://www.w3.org/1999/xhtml">
<head>
  <title>Chapter {number}</title>
  <link rel="stylesheet" type="text/css" href="style.css"/>
</head>
<body>
<h1>Chapter {number}</h1>
{chr(10).join(body)}
<blockquote>
  <p>{quote}</p>
</blockquote>
<ul>
{chr(10).join(f"  <li>{item}</li>" for item in items)}
</ul>
<ol>
  <li>First ordered item for chapter {number}.</li>
  <li>Second ordered item with <em>emphasis</em> and <strong>strong text</strong>.</li>
  <li>Third ordered item with a <a href="#fn-{number}">footnote reference</a>.</li>
</ol>
<table class="data-table">
  <caption>Table {number}: Lorem ipsum values</caption>
  <thead>
    <tr><th>Name</th><th>Value</th><th>Notes</th></tr>
  </thead>
  <tbody>
    {chr(10).join("    " + row for row in table_rows)}
  </tbody>
</table>
<div class="figure">
  <img src="images/diagram.png" alt="Diagram for chapter {number}" width="160" height="64"/>
  <img src="images/map.png" alt="Map for chapter {number}" width="120" height="80"/>
  <p class="caption">Figure {number}. Lorem ipsum diagram and map.</p>
</div>
<hr/>
<div class="footnote" id="fn-{number}">
  <p>[{number}] Lorem ipsum footnote text for chapter {number}. <a href="#top-{number}">Back</a></p>
</div>
<p id="top-{number}">Chapter {number} end.</p>
</body>
</html>
"""


def build_epub(
    path: Path,
    *,
    chapters: int,
    paragraphs: int,
    words: int,
    seed: int,
    title: str,
) -> None:
    rng = random.Random(seed)
    book_id = f"urn:uuid:{uuid.UUID(int=seed)}"
    images = make_images()

    chapter_files: list[tuple[str, str]] = []
    for number in range(1, chapters + 1):
        paragraphs_text = [lorem_paragraph(rng, words) for _ in range(paragraphs)]
        filename = f"chapter_{number}.xhtml"
        chapter_files.append((filename, chapter_xhtml(number, paragraphs_text, rng)))

    manifest_items = [
        '    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
        '    <item id="css" href="style.css" media-type="text/css"/>',
        '    <item id="cover-image" href="images/cover.png" media-type="image/png"/>',
        '    <item id="diagram" href="images/diagram.png" media-type="image/png"/>',
        '    <item id="map" href="images/map.png" media-type="image/png"/>',
    ]
    spine_items = []
    nav_points = []
    for idx, (filename, _) in enumerate(chapter_files, 1):
        manifest_items.append(
            f'    <item id="ch{idx}" href="{filename}" media-type="application/xhtml+xml"/>'
        )
        spine_items.append(f'    <itemref idref="ch{idx}"/>')
        nav_points.append(
            f"""    <navPoint id="navPoint-{idx}" playOrder="{idx}">
      <navLabel><text>Chapter {idx}</text></navLabel>
      <content src="{filename}"/>
    </navPoint>"""
        )

    opf = f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="bookid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>{title}</dc:title>
    <dc:language>en</dc:language>
    <dc:creator>Lorem Ipsum Generator</dc:creator>
    <dc:identifier id="bookid">{book_id}</dc:identifier>
    <meta name="cover" content="cover-image"/>
  </metadata>
  <manifest>
{chr(10).join(manifest_items)}
  </manifest>
  <spine toc="ncx">
{chr(10).join(spine_items)}
  </spine>
  <guide>
    <reference type="cover" title="Cover" href="images/cover.png"/>
    <reference type="text" title="Start" href="chapter_1.xhtml"/>
  </guide>
</package>
"""

    ncx = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN"
  "http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head>
    <meta name="dtb:uid" content="{book_id}"/>
    <meta name="dtb:depth" content="1"/>
    <meta name="dtb:totalPageCount" content="0"/>
    <meta name="dtb:maxPageNumber" content="0"/>
  </head>
  <docTitle><text>{title}</text></docTitle>
  <navMap>
{chr(10).join(nav_points)}
  </navMap>
</ncx>
"""

    container = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""

    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        # EPUB requires the mimetype entry first and stored uncompressed.
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", container, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/content.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/toc.ncx", ncx, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/style.css", STYLE, compress_type=zipfile.ZIP_DEFLATED)
        for image_name, image_data in images.items():
            zf.writestr(
                f"OEBPS/images/{image_name}",
                image_data,
                compress_type=zipfile.ZIP_STORED,
            )
        for filename, content in chapter_files:
            zf.writestr(
                f"OEBPS/{filename}",
                content,
                compress_type=zipfile.ZIP_DEFLATED,
            )


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate small, medium, big and very-big lorem-ipsum EPUB test books.")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parent / "books",
        help="output directory (default: test/books)",
    )
    parser.add_argument("--small-chapters", type=int, default=10)
    parser.add_argument("--medium-chapters", type=int, default=100)
    parser.add_argument("--big-chapters", type=int, default=500)
    parser.add_argument("--very-big-chapters", type=int, default=2000)
    parser.add_argument("--paragraphs", type=int, default=20, help="paragraphs per chapter")
    parser.add_argument("--words", type=int, default=45, help="average words per paragraph")
    parser.add_argument("--seed", type=int, default=20261219)
    args = parser.parse_args()

    specs = [
        ("small.epub", "Lorem Ipsum - Small Book", args.small_chapters, args.seed),
        ("medium.epub", "Lorem Ipsum - Medium Book", args.medium_chapters, args.seed + 1),
        ("big.epub", "Lorem Ipsum - Big Book", args.big_chapters, args.seed + 2),
        ("very_big.epub", "Lorem Ipsum - Very Big Book", args.very_big_chapters, args.seed + 3),
    ]
    for filename, title, chapters, seed in specs:
        out_path = args.out / filename
        build_epub(
            out_path,
            chapters=chapters,
            paragraphs=args.paragraphs,
            words=args.words,
            seed=seed,
            title=title,
        )
        size = out_path.stat().st_size
        print(f"Wrote {out_path} ({chapters} chapters, {size:,} bytes)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
