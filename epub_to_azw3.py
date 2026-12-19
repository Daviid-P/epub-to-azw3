#!/usr/bin/env python3
"""
Dependency-free EPUB -> AZW3 (KF8) converter.

Pure Python standard library: no Calibre, no KindleGen, no third-party packages.

Standalone usage:
    python epub_to_azw3.py book.epub [-o book.azw3] [--max-chapters N]

Import usage:
    from epub_to_azw3 import convert_epub_to_azw3
    info = convert_epub_to_azw3("book.epub", "book.azw3")

This is a Python port/adaptation of the KF8 writer design from
https://github.com/leotaku/mobi (MIT), with EPUB parsing and fixes for
skeleton/chunk geometry, trailing byte sequences, TOC hierarchy preservation,
internal links and Kindle compatibility.
"""

from __future__ import annotations

__version__ = "0.2.0"
__all__ = ["convert_epub_to_azw3", "main", "__version__"]

import argparse
import datetime as _dt
import html as htmlmod
import posixpath
import re
import struct
import sys
import urllib.parse
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import xml.etree.ElementTree as ET


NULL_INDEX = 0xFFFFFFFF
TEXT_RECORD_SIZE = 4096
BASE32_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUV"

TAG_END = 0x00000001

# 4-byte TAGX entries as used by KF8 INDX records.
TAG_ENTRY_POSITION = 0x01010100
TAG_ENTRY_LENGTH = 0x02010200
TAG_ENTRY_NAME_OFFSET = 0x03010400
TAG_ENTRY_DEPTH_LEVEL = 0x04010800
TAG_ENTRY_PARENT = 0x15011000
TAG_ENTRY_CHILD1 = 0x16012000
TAG_ENTRY_CHILDN = 0x17014000
TAG_ENTRY_POS_FID = 0x06028000

TAG_SKELETON_CHUNK_COUNT = 0x01010300
TAG_SKELETON_GEOMETRY = 0x06020C00
TAG_CHUNK_CNCX_OFFSET = 0x02010100
TAG_CHUNK_FILE_NUMBER = 0x03010200
TAG_CHUNK_SEQUENCE_NUMBER = 0x04010400
TAG_CHUNK_GEOMETRY = 0x06020800

TAGX_NCX = [
    TAG_ENTRY_POSITION,
    TAG_ENTRY_LENGTH,
    TAG_ENTRY_NAME_OFFSET,
    TAG_ENTRY_DEPTH_LEVEL,
    TAG_ENTRY_PARENT,
    TAG_ENTRY_CHILD1,
    TAG_ENTRY_CHILDN,
    TAG_ENTRY_POS_FID,
    TAG_END,
]
TAGX_SKELETON = [TAG_SKELETON_CHUNK_COUNT, TAG_SKELETON_GEOMETRY, TAG_END]
TAGX_CHUNK = [
    TAG_CHUNK_CNCX_OFFSET,
    TAG_CHUNK_FILE_NUMBER,
    TAG_CHUNK_SEQUENCE_NUMBER,
    TAG_CHUNK_GEOMETRY,
    TAG_END,
]

EXTH_CODES = {
    "creator": 100,
    "publisher": 101,
    "description": 103,
    "identifier": 104,
    "subject": 105,
    "pubdate": 106,
    "contributor": 108,
    "rights": 109,
    "source": 112,
    "asin": 113,
    "startreading": 116,
    "num_resources": 125,
    "cover_uri": 129,
    "cover_offset": 201,
    "thumb_offset": 202,
    "fake_cover": 203,
    "doc_type": 501,
    "updated_title": 503,
    "language": 524,
    "override_fonts": 528,
}

MOBI_LANG = {
    "ar": 1,
    "bg": 2,
    "ca": 3,
    "zh": 4,
    "cs": 5,
    "da": 6,
    "de": 7,
    "el": 8,
    "en": 9,
    "es": 10,
    "fi": 11,
    "fr": 12,
    "he": 13,
    "hu": 14,
    "is": 15,
    "it": 16,
    "ja": 17,
    "ko": 18,
    "nl": 19,
    "no": 20,
    "pl": 21,
    "pt": 22,
    "ro": 24,
    "ru": 25,
    "sr": 26,
    "hr": 26,
    "sk": 27,
    "sq": 28,
    "sv": 29,
    "th": 30,
    "tr": 31,
    "ur": 32,
    "id": 33,
    "uk": 34,
    "sl": 36,
    "et": 37,
    "lv": 38,
    "lt": 39,
    "fa": 41,
    "vi": 42,
    "hy": 43,
    "az": 44,
    "eu": 45,
    "mk": 47,
    "af": 54,
    "ka": 55,
    "hi": 57,
    "ms": 62,
    "sw": 65,
    "uz": 67,
    "bn": 69,
    "pa": 70,
    "gu": 71,
    "ta": 73,
    "te": 74,
    "kn": 75,
    "ml": 76,
    "mr": 78,
    "ne": 97,
}


# ---------------------------------------------------------------------------
# Small encoding helpers
# ---------------------------------------------------------------------------

def to_base32(number: int, min_digits: int = 4) -> str:
    if number < 0:
        raise ValueError("negative base32 value")
    if number == 0:
        return "0" * min_digits
    out = []
    while number:
        out.append(BASE32_DIGITS[number % 32])
        number //= 32
    if len(out) < min_digits:
        out.extend("0" * (min_digits - len(out)))
    return "".join(reversed(out))


def encode_vwi(value: int) -> bytes:
    """Forward variable-width integer (high bit set on the first byte)."""
    if value < 0:
        raise ValueError("negative vwi value")
    buf = bytearray()
    while True:
        buf.append(value & 0x7F)
        value >>= 7
        if value == 0:
            buf[0] |= 0x80
            break
    buf.reverse()
    return bytes(buf)


def palm_compress(data: bytes) -> bytes:
    """PalmDOC compression (valid subset using last-position match table)."""
    out = bytearray()
    n = len(data)
    i = 0
    last_pos: dict[bytes, int] = {}

    while i < n:
        matched = False
        if i > 10 and n - i > 10:
            key = data[i : i + 3]
            prev = last_pos.get(key)
            if prev is not None and i - prev <= 2047:
                max_len = min(10, n - i)
                length = 3
                while length < max_len and data[prev + length] == data[i + length]:
                    length += 1
                if length >= 3:
                    dist = i - prev
                    code = 0x8000 | ((dist << 3) & 0x3FF8) | (length - 3)
                    out.append((code >> 8) & 0xFF)
                    out.append(code & 0xFF)
                    # Keep the match table fresh for skipped positions.
                    for j in range(i, min(i + length, n - 2)):
                        last_pos[data[j : j + 3]] = j
                    i += length
                    matched = True
        if matched:
            continue

        ch = data[i]
        # space + printable 0x40..0x7F compression
        if ch == 0x20 and i + 1 < n and 0x40 <= data[i + 1] < 0x80:
            out.append(data[i + 1] ^ 0x80)
            if i + 1 < n - 2:
                last_pos[data[i : i + 3]] = i
            i += 2
            continue

        if ch == 0 or (8 < ch < 0x80):
            out.append(ch)
            if i < n - 2:
                last_pos[data[i : i + 3]] = i
            i += 1
        else:
            # binary run of up to 8 bytes (non-ASCII or control bytes)
            start = i
            run = bytearray([ch])
            i += 1
            while i < n and len(run) < 8:
                b = data[i]
                if b == 0 or (8 < b < 0x80):
                    break
                run.append(b)
                i += 1
            out.append(len(run))
            out.extend(run)
            for j in range(start, min(i, n - 2)):
                last_pos[data[j : j + 3]] = j
    return bytes(out)


# ---------------------------------------------------------------------------
# EPUB parsing
# ---------------------------------------------------------------------------

def local_name(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


VOID_HTML_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}
SELF_CLOSING_RE = re.compile(r"<([A-Za-z][A-Za-z0-9:-]*)((?:\s[^<>]*?)?)\s*/>")


def expand_self_closing_tags(markup: str) -> str:
    """Kindle treats self-closing non-void tags (e.g. <a/>) as open tags."""
    def repl(match: re.Match) -> str:
        tag = match.group(1)
        attrs = match.group(2) or ""
        if tag.lower() in VOID_HTML_TAGS:
            return match.group(0)
        return f"<{tag}{attrs}></{tag}>"
    return SELF_CLOSING_RE.sub(repl, markup)


def strip_namespaces(el: ET.Element) -> ET.Element:
    attrs = {}
    for k, v in el.attrib.items():
        if k.startswith("{"):
            ns, name = k[1:].split("}", 1)
            if name == "href" and ns.endswith("/xlink"):
                key = "href"
            elif ns.endswith("/XML/1998/namespace") or name == "lang":
                key = "lang"
            else:
                continue
        else:
            key = k
        key = key.lower()
        if key in attrs:
            continue
        attrs[key] = v
    new = ET.Element(local_name(el.tag).lower(), attrs)
    new.text = el.text
    new.tail = el.tail
    for child in list(el):
        if isinstance(child.tag, str):
            new.append(strip_namespaces(child))
    return new


def resolve_href(base_file: str, href: str) -> str:
    href = urllib.parse.unquote(href)
    if href.startswith("/"):
        return posixpath.normpath(href.lstrip("/"))
    base_dir = posixpath.dirname(base_file)
    return posixpath.normpath(posixpath.join(base_dir, href))


@dataclass
class ManifestItem:
    item_id: str
    href: str
    media_type: str
    properties: str = ""


@dataclass
class ChapterSource:
    index: int
    href: str
    path: str
    root: ET.Element
    body: ET.Element


@dataclass
class TocEntry:
    label: str
    chapter_index: int
    depth: int = 0
    parent: Optional[int] = None
    first_child: Optional[int] = None
    last_child: Optional[int] = None
    last_chapter_index: Optional[int] = None


@dataclass
class PreparedChapter:
    index: int
    href: str
    label: str
    content: bytes = b""
    skeleton: bytes = b""
    pre_start: int = 0
    pre_length: int = 0
    insertion_index: int = 0
    body_pos: int = 0
    content_start: int = 0
    content_length: int = 0
    ids: dict[str, int] = field(default_factory=dict)


@dataclass
class PreparedPart:
    chapter_index: int
    is_title: bool
    skeleton_index: int = 0
    chunks: list[bytes] = field(default_factory=list)
    chunk_sequences: list[int] = field(default_factory=list)
    skeleton: bytes = b""
    pre_start: int = 0
    pre_length: int = 0
    insertion_index: int = 0
    body_pos: int = 0
    id_offsets: dict[str, int] = field(default_factory=dict)


class EpubBook:
    def __init__(self, path: Path):
        self.path = path
        self.zf = zipfile.ZipFile(path, "r")
        self.opf_path = self._find_opf()
        self.opf_dir = posixpath.dirname(self.opf_path)
        self.metadata: dict[str, str] = {}
        self.authors: list[str] = []
        self.manifest: dict[str, ManifestItem] = {}
        self.manifest_by_href: dict[str, ManifestItem] = {}
        self.spine_ids: list[str] = []
        self.guide: dict[str, tuple[str, str]] = {}
        self.toc_id: Optional[str] = None
        self.cover_href: Optional[str] = None
        self._parse_opf()

    def _find_opf(self) -> str:
        container = ET.fromstring(self.zf.read("META-INF/container.xml"))
        for el in container.iter():
            if local_name(el.tag) == "rootfile":
                fp = el.attrib.get("full-path")
                if fp:
                    return urllib.parse.unquote(fp)
        raise ValueError("EPUB has no rootfile in container.xml")

    def _parse_opf(self) -> None:
        raw = self.zf.read(self.opf_path)
        root = ET.fromstring(raw)
        metadata_el = None
        manifest_el = None
        spine_el = None
        guide_el = None
        for el in list(root):
            tag = local_name(el.tag)
            if tag == "metadata":
                metadata_el = el
            elif tag == "manifest":
                manifest_el = el
            elif tag == "spine":
                spine_el = el
            elif tag == "guide":
                guide_el = el

        if metadata_el is not None:
            dc_meta = {}
            for el in metadata_el.iter():
                tag = local_name(el.tag).lower()
                text = "".join(el.itertext()).strip()
                if tag == "title" and text and "title" not in dc_meta:
                    dc_meta["title"] = text
                elif tag == "creator" and text:
                    self.authors.append(text)
                elif tag == "language" and text and "language" not in dc_meta:
                    dc_meta["language"] = text
                elif tag in ("description", "publisher", "date", "identifier") and text and tag not in dc_meta:
                    dc_meta[tag] = text
            self.metadata = dc_meta
        if "title" not in self.metadata:
            self.metadata["title"] = self.path.stem
        if "language" not in self.metadata:
            self.metadata["language"] = "en"

        if manifest_el is not None:
            for item in list(manifest_el):
                if local_name(item.tag) != "item":
                    continue
                item_id = item.attrib.get("id", "")
                href = item.attrib.get("href", "")
                media_type = item.attrib.get("media-type", "")
                props = item.attrib.get("properties", "")
                if not item_id or not href:
                    continue
                path = resolve_href(self.opf_path, href.split("#", 1)[0])
                mi = ManifestItem(item_id, href, media_type, props)
                self.manifest[item_id] = mi
                self.manifest_by_href[path] = mi

        if spine_el is not None:
            self.toc_id = spine_el.attrib.get("toc")
            for itemref in list(spine_el):
                if local_name(itemref.tag) != "itemref":
                    continue
                if itemref.attrib.get("linear", "yes").lower() == "no":
                    continue
                idref = itemref.attrib.get("idref")
                if idref:
                    self.spine_ids.append(idref)

        if guide_el is not None:
            for ref in list(guide_el):
                if local_name(ref.tag) != "reference":
                    continue
                typ = ref.attrib.get("type", "")
                href = ref.attrib.get("href", "")
                title = ref.attrib.get("title", "")
                if typ and href:
                    self.guide[typ] = (resolve_href(self.opf_path, href.split("#", 1)[0]), title)

        # Cover image detection.
        cover_id = None
        if metadata_el is not None:
            for el in metadata_el.iter():
                if local_name(el.tag) == "meta" and el.attrib.get("name", "").lower() == "cover":
                    cover_id = el.attrib.get("content")
                    break
        if cover_id and cover_id in self.manifest:
            mi = self.manifest[cover_id]
            if mi.media_type.startswith("image/"):
                self.cover_href = mi.href
        if not self.cover_href:
            for item in self.manifest.values():
                if item.media_type.startswith("image/") and "cover-image" in item.properties.split():
                    self.cover_href = item.href
                    break
        if not self.cover_href and "cover" in self.guide:
            ghref, _ = self.guide["cover"]
            if ghref in self.manifest_by_href and self.manifest_by_href[ghref].media_type.startswith("image/"):
                self.cover_href = self.manifest_by_href[ghref].href
            else:
                text = self.zf.read(ghref).decode("utf-8", "ignore")
                m = re.search(r'<img[^>]+src=["\']([^"\']+)', text, re.I)
                if not m:
                    m = re.search(r'(?:xlink:href|href)=["\']([^"\']+\.(?:jpe?g|png|gif))', text, re.I)
                if m:
                    cand = resolve_href(ghref, m.group(1))
                    if cand in self.manifest_by_href:
                        self.cover_href = self.manifest_by_href[cand].href
        if not self.cover_href:
            for path, item in self.manifest_by_href.items():
                base = posixpath.basename(path).lower()
                if item.media_type.startswith("image/") and base.startswith("cover"):
                    self.cover_href = path
                    break

    def close(self) -> None:
        self.zf.close()

    def read_bytes(self, path: str) -> bytes:
        return self.zf.read(path)


def is_cover_page(chapter: ChapterSource, book: EpubBook) -> bool:
    base = posixpath.basename(chapter.path).lower()
    if "cover" in book.guide and book.guide["cover"][0] == chapter.path and base not in {
        "chapter_1.xhtml"
    }:
        text = " ".join(chapter.body.itertext()).strip()
        if len(text) < 120:
            return True
    if base in {"cover.xhtml", "titlepage.xhtml", "cover.html", "titlepage.html"}:
        text = " ".join(chapter.body.itertext()).strip()
        if len(text) < 120:
            return True
    return False


def get_chapter_title_path(path: str) -> str:
    m = re.search(r"chapter[_-]?(\d+)", posixpath.basename(path), re.I)
    if m:
        return f"Chapter {int(m.group(1))}"
    return posixpath.splitext(posixpath.basename(path))[0]


def parse_ncx(book: EpubBook, ncx_path: str) -> list[dict]:
    """Return NCX entries in document order with their nesting depth."""
    raw = book.read_bytes(ncx_path)
    root = ET.fromstring(raw)
    entries: list[dict] = []

    def walk(np: ET.Element, depth: int) -> None:
        label = ""
        src = ""
        for child in list(np):
            tag = local_name(child.tag)
            if tag == "navLabel":
                label = " ".join(
                    "".join(x.itertext()) for x in child.iter() if local_name(x.tag) == "text"
                ).strip()
                label = re.sub(r"\s+", " ", label)
            elif tag == "content":
                src = child.attrib.get("src", "")
        path_part, _, frag = src.partition("#")
        target = resolve_href(ncx_path, path_part) if path_part else ncx_path
        if label or src:
            entries.append(
                {"label": label, "target": target if src else "", "frag": frag, "depth": depth}
            )
        for child in list(np):
            if local_name(child.tag) == "navPoint":
                walk(child, depth + 1)

    nav_map = None
    for el in root.iter():
        if local_name(el.tag) == "navMap":
            nav_map = el
            break
    if nav_map is not None:
        for child in list(nav_map):
            if local_name(child.tag) == "navPoint":
                walk(child, 0)
    return entries


def parse_nav(book: EpubBook, nav_path: str) -> list[dict]:
    """Return EPUB3 nav TOC entries in document order with their nesting depth."""
    raw = book.read_bytes(nav_path)
    root = ET.fromstring(raw)
    entries: list[dict] = []
    target_nav = None
    for el in root.iter():
        if local_name(el.tag).lower() == "nav":
            typ = ""
            for k, v in el.attrib.items():
                if local_name(k).lower() == "type":
                    typ = v.lower()
            if "toc" in typ:
                target_nav = el
                break
            if target_nav is None:
                target_nav = el
    if target_nav is None:
        return entries

    def add_link(a: ET.Element, depth: int) -> None:
        href = a.attrib.get("href", "")
        if not href:
            return
        label = re.sub(r"\s+", " ", "".join(a.itertext())).strip()
        path_part, _, frag = href.partition("#")
        target = resolve_href(nav_path, path_part) if path_part else nav_path
        entries.append({"label": label, "target": target, "frag": frag, "depth": depth})

    def walk_ol(ol: ET.Element, depth: int) -> None:
        for li in list(ol):
            if local_name(li.tag).lower() != "li":
                continue
            link = None
            label = ""
            for child in list(li):
                tag = local_name(child.tag).lower()
                if tag == "a" and link is None:
                    link = child
                elif tag == "span" and not label:
                    label = re.sub(r"\s+", " ", "".join(child.itertext())).strip()
            if link is not None:
                add_link(link, depth)
            elif label:
                entries.append({"label": label, "target": "", "frag": "", "depth": depth})
            for child in list(li):
                if local_name(child.tag).lower() == "ol":
                    walk_ol(child, depth + 1)

    walked = False
    for child in list(target_nav):
        if local_name(child.tag).lower() == "ol":
            walk_ol(child, 0)
            walked = True
    if not walked:
        # Fallback for non-standard nav documents: flatten anchor list.
        for a in target_nav.iter():
            if local_name(a.tag).lower() == "a":
                add_link(a, 0)
    return entries


def extract_toc(book: EpubBook, chapter_by_path: dict[str, int]) -> list[TocEntry]:
    raw_entries: list[dict] = []
    ncx_id = book.toc_id
    if not ncx_id:
        for iid, item in book.manifest.items():
            if "ncx" in item.media_type.lower() or item.media_type == "application/x-dtbncx+xml":
                ncx_id = iid
                break
    if ncx_id and ncx_id in book.manifest:
        ncx_path = resolve_href(book.opf_path, book.manifest[ncx_id].href)
        try:
            raw_entries = parse_ncx(book, ncx_path)
        except Exception:
            raw_entries = []
    if not raw_entries:
        nav_item = None
        for item in book.manifest.values():
            if "nav" in item.properties.split():
                nav_item = item
                break
        if nav_item:
            nav_path = resolve_href(book.opf_path, nav_item.href)
            try:
                raw_entries = parse_nav(book, nav_path)
            except Exception:
                raw_entries = []

    if not raw_entries:
        return [
            TocEntry(label=f"Chapter {idx + 1}", chapter_index=idx, last_chapter_index=idx)
            for idx in range(len(chapter_by_path))
        ]

    # Build the TOC tree from the document-order entries and nesting depths.
    nodes: list[dict] = []
    stack: list[tuple[int, int]] = []
    for raw in raw_entries:
        depth = int(raw.get("depth", 0))
        while stack and stack[-1][1] >= depth:
            stack.pop()
        parent = stack[-1][0] if stack else None
        ch_idx = chapter_by_path.get(raw.get("target", ""))
        nid = len(nodes)
        nodes.append(
            {
                "label": raw.get("label", ""),
                "chapter_index": ch_idx,
                "depth": depth,
                "parent": parent,
                "children": [],
            }
        )
        if parent is not None:
            nodes[parent]["children"].append(nid)
        stack.append((nid, depth))
    roots = [i for i, n in enumerate(nodes) if n["parent"] is None]

    def prepare(nid: int) -> Optional[tuple[int, int]]:
        node = nodes[nid]
        first_ch = node["chapter_index"]
        last_ch = node["chapter_index"]
        kept: list[int] = []
        for cid in node["children"]:
            info = prepare(cid)
            if info is None:
                continue
            kept.append(cid)
            if first_ch is None:
                first_ch = info[0]
            last_ch = info[1]
        node["children"] = kept
        if first_ch is None:
            return None
        node["first_chapter"] = first_ch
        node["last_chapter"] = last_ch
        return first_ch, last_ch

    kept_roots = [rid for rid in roots if prepare(rid) is not None]
    if not kept_roots:
        return [
            TocEntry(label=f"Chapter {idx + 1}", chapter_index=idx, last_chapter_index=idx)
            for idx in range(len(chapter_by_path))
        ]

    # Level-order (breadth-first) keeps each parent's children contiguous in
    # the KF8 NCX table while preserving sibling order.
    order: list[int] = []
    queue = list(kept_roots)
    while queue:
        nid = queue.pop(0)
        order.append(nid)
        queue.extend(nodes[nid]["children"])
    index_map = {nid: i for i, nid in enumerate(order)}

    toc: list[TocEntry] = []
    for nid in order:
        node = nodes[nid]
        kids = [index_map[c] for c in node["children"] if c in index_map]
        parent_idx = index_map.get(node["parent"]) if node["parent"] is not None else None
        first_ch = node["first_chapter"]
        toc.append(
            TocEntry(
                label=node["label"] or f"Chapter {first_ch + 1}",
                chapter_index=first_ch,
                depth=node["depth"],
                parent=parent_idx,
                first_child=kids[0] if kids else None,
                last_child=kids[-1] if kids else None,
                last_chapter_index=node["last_chapter"],
            )
        )
    return toc


def group_toc_entries(entries: list[TocEntry], group_size: int) -> list[TocEntry]:
    """Optionally wrap leaf TOC entries into groups of N entries."""
    if group_size <= 0 or not entries:
        return entries
    leaves = [
        te for te in entries if te.first_child is None and te.chapter_index is not None
    ]
    if not leaves:
        leaves = [te for te in entries if te.chapter_index is not None]
    if not leaves:
        return entries
    num_groups = (len(leaves) + group_size - 1) // group_size
    grouped: list[TocEntry] = []
    for g in range(num_groups):
        s = g * group_size
        e = min(s + group_size, len(leaves))
        first = leaves[s]
        last = leaves[e - 1]
        grouped.append(
            TocEntry(
                label=f"{s + 1} - {e}",
                chapter_index=first.chapter_index,
                depth=0,
                first_child=num_groups + s,
                last_child=num_groups + e - 1,
                last_chapter_index=(
                    last.last_chapter_index
                    if last.last_chapter_index is not None
                    else last.chapter_index
                ),
            )
        )
    for i, leaf in enumerate(leaves):
        grouped.append(
            TocEntry(
                label=leaf.label,
                chapter_index=leaf.chapter_index,
                depth=1,
                parent=i // group_size,
                last_chapter_index=(
                    leaf.last_chapter_index
                    if leaf.last_chapter_index is not None
                    else leaf.chapter_index
                ),
            )
        )
    return grouped


# ---------------------------------------------------------------------------
# KF8 / AZW3 writer
# ---------------------------------------------------------------------------

def tag_bytes(tag_value: int) -> bytes:
    return struct.pack(">I", tag_value)


def tag_parts(tag_value: int) -> tuple[int, int, int, int]:
    b = tag_bytes(tag_value)
    return b[0], b[1], b[2], b[3]


MASK_SHIFT = {1: 0, 2: 1, 3: 0, 4: 2, 8: 3, 12: 2, 16: 4, 32: 5, 48: 4, 64: 6, 128: 7, 192: 6}


def encode_index_entry(label: str, tagx: list[int], values_by_tag: dict[int, list[int]]) -> bytes:
    label_bytes = label.encode("utf-8")
    control = 0
    ordered_values: list[int] = []
    for tag_value in tagx:
        if tag_value == TAG_END:
            continue
        tag, vpe, mask, endflag = tag_parts(tag_value)
        vals = values_by_tag.get(tag_value)
        if not vals:
            continue
        # values count must be divisible by vpe
        nentries = len(vals) // vpe
        shifts = MASK_SHIFT[mask]
        control |= mask & (nentries << shifts)
        ordered_values.extend(vals)
    out = bytearray()
    if len(label_bytes) > 255:
        raise ValueError("index label too long")
    out.append(len(label_bytes))
    out.extend(label_bytes)
    out.append(control & 0xFF)
    for v in ordered_values:
        out.extend(encode_vwi(v))
    return bytes(out)


def build_index_record(
    tagx: Optional[list[int]],
    header_type: int,
    index_type: int,
    idxt_entries: list[bytes],
    sub_entry_count: int = 0,
    cncx_count: int = 0,
) -> bytes:
    header = bytearray(192)
    header[0:4] = b"INDX"
    struct.pack_into(">I", header, 4, 192)  # header length
    struct.pack_into(">I", header, 12, header_type)
    struct.pack_into(">I", header, 16, index_type)
    struct.pack_into(">I", header, 24, len(idxt_entries))  # index record count
    struct.pack_into(">I", header, 28, 65001 if header_type == 0 else NULL_INDEX)  # utf-8 only on main header
    struct.pack_into(">I", header, 32, NULL_INDEX)  # language
    struct.pack_into(">I", header, 36, sub_entry_count)
    struct.pack_into(">I", header, 52, cncx_count)

    tagx_bytes = b""
    offset = 192
    if tagx:
        struct.pack_into(">I", header, 180, 192)
        tagx_bytes = (
            b"TAGX"
            + struct.pack(">II", 12 + len(tagx) * 4, 1)
            + b"".join(tag_bytes(t) for t in tagx)
        )
        offset += len(tagx_bytes)
    else:
        struct.pack_into(">I", header, 180, 0)

    idxt_offsets: list[int] = []
    entry_offset = offset
    idxt_len = 0
    for entry in idxt_entries:
        idxt_offsets.append(entry_offset)
        entry_offset += len(entry)
        idxt_len += len(entry)

    pad = (-idxt_len) % 4
    struct.pack_into(">I", header, 20, entry_offset + pad)

    out = bytearray(header)
    out.extend(tagx_bytes)
    for entry in idxt_entries:
        out.extend(entry)
    out.extend(b"\x00" * pad)
    out.extend(b"IDXT")
    for off in idxt_offsets:
        if off > 0xFFFF:
            raise ValueError("IDXT offset overflow (index too large for one subrecord)")
        out.extend(struct.pack(">H", off))
    out.extend(b"\x00" * ((-len(out)) % 4))
    return bytes(out)


def encode_cncx_string(label: str) -> bytes:
    data = label.encode("utf-8")
    return encode_vwi(len(data)) + data


def align4_pad(data: bytes) -> bytes:
    rem = len(data) % 4
    return data + b"\x00" * ((4 - rem) % 4)


def make_cncx_records(entries: list[bytes]) -> tuple[list[bytes], list[int]]:
    """Build one or more CNCX records (max ~64 KiB each) and entry offsets."""
    offsets: list[int] = []
    records: list[bytes] = []
    body = bytearray()
    limit = 0x10000 - 1024
    base = 0
    for e in entries:
        if body and len(body) + len(e) > limit:
            records.append(bytes(body) + b"\x00" * ((-len(body)) % 4))
            body = bytearray()
            base = len(records) * 0x10000
        offsets.append(base + len(body))
        body.extend(e)
    if body:
        records.append(bytes(body) + b"\x00" * ((-len(body)) % 4))
    return records, offsets


def geometry_entry(label: str, count: int) -> bytes:
    lb = label.encode("utf-8")
    return bytes([len(lb)]) + lb + struct.pack(">H", count)


def build_index_records(
    tagx: list[int],
    entries: list[bytes],
    sub_entry_count: int,
    cncx_records: Optional[list[bytes]] = None,
) -> list[bytes]:
    """Build main INDX + one or more subrecords + optional CNCX records."""
    # Split entries so each INDX subrecord stays within the 64 KiB record limit.
    blocks: list[list[bytes]] = []
    current: list[bytes] = []
    current_size = 0
    for entry in entries:
        projected = 192 + current_size + len(entry) + 4 + 2 * (len(current) + 1) + 8
        if current and projected > 0x10000:
            blocks.append(current)
            current = []
            current_size = 0
        current.append(entry)
        current_size += len(entry)
    if current or not blocks:
        blocks.append(current)

    def entry_label(entry: bytes) -> str:
        ln = entry[0]
        return entry[1 : 1 + ln].decode("utf-8")

    geom_entries = [
        geometry_entry(entry_label(block[-1]), len(block))
        for block in blocks
    ]
    cncx_count = len(cncx_records) if cncx_records else 0
    main_header = build_index_record(
        tagx=tagx,
        header_type=0,
        index_type=2,
        idxt_entries=geom_entries,
        sub_entry_count=sub_entry_count,
        cncx_count=cncx_count,
    )
    records = [main_header]
    for block in blocks:
        records.append(
            build_index_record(
                tagx=None,
                header_type=1,
                index_type=0,
                idxt_entries=block,
                sub_entry_count=0,
                cncx_count=0,
            )
        )
    if cncx_records:
        records.extend(cncx_records)
    return records


def build_exth(entries: list[tuple[int, bytes]]) -> bytes:
    body = bytearray()
    for code, data in entries:
        body.extend(struct.pack(">II", code, len(data) + 8))
        body.extend(data)
    total_len = 12 + len(body)
    header = b"EXTH" + struct.pack(">II", total_len, len(entries))
    out = header + bytes(body)
    # Calibre pads with at least one zero byte.
    pad = 4 - (len(out) % 4)
    if pad == 0:
        pad = 4
    out += b"\x00" * pad
    return out


def build_mobi_header(
    *,
    text_length: int,
    text_record_count: int,
    first_non_text: int,
    title_offset: int,
    title_length: int,
    language_code: int,
    first_resource_record: int,
    exth_flags: int,
    fdst_record: int,
    fdst_count: int,
    fcis_record: int,
    flis_record: int,
    ncx_index: int,
    chunk_index: int,
    skeleton_index: int,
    guide_index: int,
    unique_id: int,
    trail_flags: int,
    compression: int,
) -> bytes:
    # Offsets are relative to the MOBI header start (record 0 offset 16).
    h = bytearray(264)
    h[0x00:0x04] = b"MOBI"
    struct.pack_into(">I", h, 0x04, 264)      # header length
    struct.pack_into(">I", h, 0x08, 2)        # book type
    struct.pack_into(">I", h, 0x0C, 65001)    # utf-8
    struct.pack_into(">I", h, 0x10, unique_id)
    struct.pack_into(">I", h, 0x14, 8)        # KF8 file version
    # meta ortho, meta infl, names, keys, extra indexes 0..5 (10 slots)
    for off in range(0x18, 0x40, 4):
        struct.pack_into(">I", h, off, NULL_INDEX)
    struct.pack_into(">I", h, 0x40, first_non_text)
    struct.pack_into(">I", h, 0x44, title_offset)
    struct.pack_into(">I", h, 0x48, title_length)
    struct.pack_into(">I", h, 0x4C, language_code)
    struct.pack_into(">I", h, 0x50, 0)  # input language
    struct.pack_into(">I", h, 0x54, 0)  # output language
    struct.pack_into(">I", h, 0x58, 8)  # min version
    struct.pack_into(">I", h, 0x5C, first_resource_record)
    struct.pack_into(">I", h, 0x60, 0)  # huff offset
    struct.pack_into(">I", h, 0x64, 0)  # huff count
    struct.pack_into(">I", h, 0x68, 0)  # huff table offset
    struct.pack_into(">I", h, 0x6C, 0)  # huff table length
    struct.pack_into(">I", h, 0x70, exth_flags)
    # 0x74..0x93: 32 zero bytes (unknown)
    struct.pack_into(">I", h, 0x94, NULL_INDEX)  # unknown0
    struct.pack_into(">I", h, 0x98, NULL_INDEX)  # DRM offset
    struct.pack_into(">I", h, 0x9C, 0)           # DRM count
    struct.pack_into(">I", h, 0xA0, 0)           # DRM size
    struct.pack_into(">I", h, 0xA4, 0)           # DRM flags
    # 0xA8..0xAF: 8 zero bytes
    struct.pack_into(">I", h, 0xB0, fdst_record)
    struct.pack_into(">I", h, 0xB4, fdst_count)
    struct.pack_into(">I", h, 0xB8, fcis_record)
    struct.pack_into(">I", h, 0xBC, 1)  # fcis count
    struct.pack_into(">I", h, 0xC0, flis_record)
    struct.pack_into(">I", h, 0xC4, 1)  # flis count
    struct.pack_into(">I", h, 0xC8, 0)
    struct.pack_into(">I", h, 0xCC, 0)
    struct.pack_into(">I", h, 0xD0, NULL_INDEX)  # srcs offset
    struct.pack_into(">I", h, 0xD4, 0)           # srcs count
    struct.pack_into(">I", h, 0xD8, NULL_INDEX)
    struct.pack_into(">I", h, 0xDC, NULL_INDEX)
    struct.pack_into(">H", h, 0xE0, 0)  # fill5
    struct.pack_into(">H", h, 0xE2, trail_flags)
    struct.pack_into(">I", h, 0xE4, ncx_index)
    struct.pack_into(">I", h, 0xE8, chunk_index)
    struct.pack_into(">I", h, 0xEC, skeleton_index)
    struct.pack_into(">I", h, 0xF0, NULL_INDEX)  # datp
    struct.pack_into(">I", h, 0xF4, guide_index)
    # Final 16 header bytes match kindlegen/Calibre layout.
    struct.pack_into(">I", h, 0xF8, NULL_INDEX)
    struct.pack_into(">I", h, 0xFC, 0)
    struct.pack_into(">I", h, 0x100, NULL_INDEX)
    struct.pack_into(">I", h, 0x104, 0)
    return bytes(h)


# ---------------------------------------------------------------------------
# Text record splitting, overlap and TBS (trailing byte sequences)
# ---------------------------------------------------------------------------

def encint_backward(value: int) -> bytes:
    byts = bytearray()
    while True:
        byts.append(value & 0x7F)
        value >>= 7
        if value == 0:
            break
    byts[-1] |= 0x80
    byts.reverse()
    return bytes(byts)


def split_text_records(data: bytes) -> list[tuple[bytes, bytes]]:
    """Return (4096-byte payload, overlap) pairs like Calibre's writer."""
    out: list[tuple[bytes, bytes]] = []
    n = len(data)
    pos = 0
    while pos < n:
        npos = min(pos + TEXT_RECORD_SIZE, n)
        payload = data[pos:npos]
        overlap = b""
        if npos < n:
            # Determine if payload ends in the middle of a UTF-8 char.
            start = max(0, len(payload) - 3)
            need = 0
            have = 0
            for idx in range(len(payload) - 1, start - 1, -1):
                b = payload[idx]
                if (b & 0xC0) != 0x80:
                    if b < 0x80:
                        total = 1
                    elif (b & 0xE0) == 0xC0:
                        total = 2
                    elif (b & 0xF0) == 0xE0:
                        total = 3
                    elif (b & 0xF8) == 0xF0:
                        total = 4
                    else:
                        total = 1
                    have = len(payload) - idx
                    need = total - have
                    break
            if need > 0:
                overlap = data[npos : npos + need]
        out.append((payload, overlap))
        pos = npos
    return out


@dataclass
class TBSEntry:
    index: int
    start: int
    length: int
    depth: int
    parent: Optional[int]
    first_child: Optional[int]
    last_child: Optional[int]
    title: object = None
    action: Optional[str] = None
    start_offset: Optional[int] = None
    length_offset: Optional[int] = None
    text_record_length: Optional[int] = None


class NegativeStrandIndex(Exception):
    pass


def _tbs_fill_entry(entry: TBSEntry, start_offset: int, text_record_length: int) -> TBSEntry:
    length_offset = start_offset + entry.length
    if start_offset < 0:
        action = "spans" if length_offset > text_record_length else "ends"
    else:
        action = "starts" if length_offset > text_record_length else "completes"
    copied = TBSEntry(**entry.__dict__)
    copied.action = action
    copied.start_offset = start_offset
    copied.length_offset = length_offset
    copied.text_record_length = text_record_length
    return copied


def _tbs_populate_strand(parent: TBSEntry, entries: list[TBSEntry]) -> list[TBSEntry]:
    ans = [parent]
    children = [c for c in entries if c.parent == parent.index]
    if children:
        child = children[0]
        entries.remove(child)
        ans += _tbs_populate_strand(child, entries)
    else:
        current_index = parent.index
        siblings = []
        for entry in list(entries):
            if entry.depth == parent.depth and entry.parent == parent.parent and entry.index == current_index + 1:
                current_index += 1
                entries.remove(entry)
                children = [c for c in entries if c.parent == entry.index]
                if children:
                    siblings += _tbs_populate_strand(entry, entries)
                    break
                else:
                    siblings.append(entry)
        ans += siblings
    return ans


def _tbs_separate_strands(entries: list[TBSEntry]) -> list[dict[int, list[TBSEntry]]]:
    ans = []
    while entries:
        top, entries = entries[0], entries[1:]
        strand = _tbs_populate_strand(top, entries)
        layers: dict[int, list[TBSEntry]] = {}
        for entry in strand:
            layers.setdefault(entry.depth, []).append(entry)
        ans.append(layers)
    return ans


def _tbs_collect_indexing_data(entries: list[TBSEntry], text_record_lengths: list[int]):
    entries = sorted(entries, key=lambda e: e.start)
    data = []
    record_start = 0
    for rec_length in text_record_lengths:
        next_record_start = record_start + rec_length
        local_entries = []
        for entry in entries:
            if entry.start >= next_record_start:
                break
            if entry.start + entry.length <= record_start:
                continue
            local_entries.append(_tbs_fill_entry(entry, entry.start - record_start, rec_length))
        data.append(_tbs_separate_strands(local_entries))
        record_start = next_record_start
    return data


def _tbs_encode_fvwi(val: int, flags: int, flag_size: int = 4) -> bytes:
    ans = val << flag_size
    for i in range(flag_size):
        ans |= flags & (1 << i)
    return encode_vwi(ans)


def _tbs_encode_tbs(val: int, extra: dict[int, int], flag_size: int = 4) -> bytes:
    flags = 0
    for flag in extra:
        flags |= flag
    ans = _tbs_encode_fvwi(val, flags, flag_size)
    if 0b0010 in extra:
        ans += encode_vwi(extra[0b0010])
    if 0b0100 in extra:
        ans += bytes([extra[0b0100]])
    if 0b0001 in extra:
        ans += encode_vwi(extra[0b0001])
    return ans


def _tbs_encode_strands(strands: list[dict[int, list[TBSEntry]]], tbs_type: int = 8):
    ans = []
    last_index = None
    max_length_offset = 0
    first_entry = None
    for strand in strands:
        for entries in strand.values():
            for entry in entries:
                if first_entry is None:
                    first_entry = entry
                max_length_offset = max(max_length_offset, entry.length_offset or 0)
    for strand in strands:
        strand_seqs = []
        for depth, entries in strand.items():
            extra = {}
            if entries[-1].action == "spans":
                extra[0b1] = 0
            if entries[0] is first_entry:
                extra[0b10] = tbs_type
            if len(entries) > 1:
                extra[0b100] = len(entries)
            index = entries[0].index - (entries[0].parent or 0)
            if ans and not strand_seqs:
                assert last_index is not None
                index = last_index - entries[0].index
                if index < 0:
                    if tbs_type == 5:
                        index = -index
                    else:
                        raise NegativeStrandIndex()
                else:
                    extra[0b1000] = True
            last_index = entries[-1].index
            strand_seqs.append((index, extra))
        for i, seq in enumerate(strand_seqs):
            if i + 1 < len(strand_seqs):
                if 0b1 in seq[1] and 0b1 in strand_seqs[i + 1][1]:
                    del seq[1][0b1]
        ans.extend(strand_seqs)
    return ans


def _tbs_sequences_to_bytes(sequences) -> bytes:
    ans = []
    flag_size = 3
    for val, extra in sequences:
        ans.append(_tbs_encode_tbs(val, extra, flag_size))
        flag_size = 4
    return b"".join(ans)


def encode_trailing_data(raw: bytes) -> bytes:
    lsize = 1
    while True:
        encoded = encint_backward(len(raw) + lsize)
        if len(encoded) == lsize:
            break
        lsize += 1
    return raw + encoded


def build_tbs_trailers(entries: list[dict], text_record_lengths: list[int]) -> dict[int, bytes]:
    tbs_entries = [
        TBSEntry(
            index=e["index"],
            start=e["offset"],
            length=e["length"],
            depth=e.get("depth", 0),
            parent=e.get("parent"),
            first_child=e.get("first_child"),
            last_child=e.get("last_child"),
            title=e.get("label"),
        )
        for e in entries
    ]
    indexing_data = _tbs_collect_indexing_data(tbs_entries, text_record_lengths)
    try:
        rmap = {}
        for i, strands in enumerate(indexing_data):
            rmap[i + 1] = _tbs_sequences_to_bytes(_tbs_encode_strands(strands, tbs_type=8))
    except NegativeStrandIndex:
        rmap = {}
        for i, strands in enumerate(indexing_data):
            rmap[i + 1] = _tbs_sequences_to_bytes(_tbs_encode_strands(strands, tbs_type=5))
    return {i: encode_trailing_data(tbs) for i, tbs in rmap.items()}


def split_html_chunks(data: bytes, max_size: int = 8192) -> list[bytes]:
    chunks: list[bytes] = []
    n = len(data)
    pos = 0
    while pos < n:
        end = min(pos + max_size, n)
        if end < n:
            # keep UTF-8 chars intact
            while end > pos and (data[end] & 0xC0) == 0x80:
                end -= 1
            # prefer not to cut through an HTML tag
            lt = data.rfind(b"<", pos, end)
            gt = data.rfind(b">", pos, end)
            if lt > gt and lt > pos:
                end = lt
        chunks.append(data[pos:end])
        pos = end
    return chunks


# ---------------------------------------------------------------------------
# Main conversion
# ---------------------------------------------------------------------------

def convert_epub_to_azw3(
    epub_path: Path | str,
    out_path: Path | str,
    max_chapters: Optional[int] = None,
    toc_group_size: Optional[int] = None,
) -> dict:
    """Convert an EPUB file to an AZW3 (KF8) file.

    Args:
        epub_path: Input EPUB path (``str`` or ``os.PathLike``).
        out_path: Output AZW3 path. Parent directories are created if needed.
        max_chapters: Optional limit for converting only the first N spine
            chapters (useful for quick tests).
        toc_group_size: Optional grouping size for the TOC (e.g. ``100`` to
            wrap leaf entries into groups of 100). By default the EPUB's own
            TOC hierarchy is preserved unchanged.

    Returns:
        A dictionary with summary metadata: ``title``, ``chapters``,
        ``toc_entries``, ``flows``, ``text_length``, ``text_records``,
        ``records``, ``images``, ``cover``, ``size`` and the index record
        positions.
    """
    epub_path = Path(epub_path)
    out_path = Path(out_path)
    book = EpubBook(epub_path)
    try:
        # ---- load spine documents ----
        chapter_sources: list[ChapterSource] = []
        for idref in book.spine_ids:
            item = book.manifest.get(idref)
            if not item:
                continue
            path = resolve_href(book.opf_path, item.href)
            if path not in book.zf.namelist():
                continue
            raw = book.read_bytes(path)
            try:
                root = ET.fromstring(raw)
            except ET.ParseError:
                # fallback: try html parser style unescape named entities
                text = raw.decode("utf-8", "ignore")
                root = ET.fromstring(text)
            root = strip_namespaces(root)
            body = None
            for el in root.iter():
                if local_name(el.tag).lower() == "body":
                    body = el
                    break
            if body is None:
                continue
            src = ChapterSource(len(chapter_sources), item.href, path, root, body)
            if is_cover_page(src, book):
                continue
            chapter_sources.append(src)
            if max_chapters and len(chapter_sources) >= max_chapters:
                break

        if not chapter_sources:
            raise ValueError("EPUB has no readable spine chapters")

        chapter_by_path = {c.path: c.index for c in chapter_sources}
        toc_entries = extract_toc(book, chapter_by_path)
        if toc_group_size:
            toc_entries = group_toc_entries(toc_entries, toc_group_size)

        # ---- CSS flows ----
        css_flows: list[bytes] = []
        css_paths = []
        for item in book.manifest.values():
            if not item.media_type.lower().startswith("text/css"):
                continue
            path = resolve_href(book.opf_path, item.href)
            if path in book.zf.namelist():
                css_data = book.read_bytes(path)
                if css_data.strip():
                    css_flows.append(css_data)
                    css_paths.append(path)

        # ---- gather images referenced in chapters + cover ----
        image_paths: list[str] = []
        image_seen: set[str] = set()

        def register_image(path: str) -> Optional[int]:
            if path not in book.manifest_by_href:
                return None
            item = book.manifest_by_href[path]
            if not item.media_type.startswith("image/"):
                return None
            if path not in image_seen:
                image_seen.add(path)
                image_paths.append(path)
            return image_paths.index(path) + 1  # 1-based kindle:embed ordinal

        # We need image paths first, before rewriting HTML.
        for ch in chapter_sources:
            base = ch.path
            for el in ch.body.iter():
                tag = local_name(el.tag).lower()
                if tag in {"img", "image"}:
                    for attr in ("src", "href"):
                        val = el.attrib.get(attr)
                        if val and not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", val):
                            path = resolve_href(base, val.split("#")[0])
                            register_image(path)
        cover_path = None
        if book.cover_href:
            cover_path = resolve_href(book.opf_path, book.cover_href)
            if cover_path in book.zf.namelist():
                cover_ordinal = register_image(cover_path)
            else:
                cover_path = None

        # ---- process chapter trees: rewrite links/images, extract content ----
        # First pass: placeholders for internal links.
        placeholder_counter = 0
        link_targets: dict[str, tuple[int, str]] = {}

        def placeholder_for(target_idx: int, frag: str) -> str:
            nonlocal placeholder_counter
            token = f"kindle:pos:fid:0000:off:{to_base32(placeholder_counter, 10)}"
            placeholder_counter += 1
            link_targets[token] = (target_idx, frag)
            return token

        for ch in chapter_sources:
            base = ch.path
            # remove script tags
            for parent in list(ch.body.iter()):
                for child in list(parent):
                    if local_name(child.tag).lower() in {"script"}:
                        parent.remove(child)
            # rewrite elements
            for el in list(ch.body.iter()):
                tag = local_name(el.tag).lower()
                if tag == "img" or tag == "image":
                    for attr in ("src", "href"):
                        val = el.attrib.get(attr)
                        if not val:
                            continue
                        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", val):
                            continue
                        path = resolve_href(base, val.split("#")[0])
                        ordinal = register_image(path)
                        if ordinal is not None:
                            mi = book.manifest_by_href[path]
                            el.attrib[attr] = (
                                f"kindle:embed:{to_base32(ordinal)}?mime={mi.media_type}"
                            )
                elif tag == "a":
                    href = el.attrib.get("href")
                    if not href:
                        continue
                    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", href):
                        continue
                    path_part, sep, frag = href.partition("#")
                    if path_part:
                        target_path = resolve_href(base, path_part)
                    else:
                        target_path = base
                    target_idx = chapter_by_path.get(target_path)
                    if target_idx is not None:
                        el.attrib["href"] = placeholder_for(target_idx, frag if sep else "")
                    else:
                        # try without fragment / relative to unquoted name
                        el.attrib["href"] = href

        # Serialize each chapter body exactly as it appears in the EPUB.
        for ch in chapter_sources:
            out_parts = []
            if ch.body.text and ch.body.text.strip():
                out_parts.append(htmlmod.escape(ch.body.text))
            for child in list(ch.body):
                out_parts.append(expand_self_closing_tags(ET.tostring(child, encoding="unicode")))
            content = "".join(out_parts).encode("utf-8")
            ch._parts = [(False, content)]  # type: ignore[attr-defined]

        # Locate ids inside each part.
        chapter_part_ids: list[list[dict[str, int]]] = []
        for ch in chapter_sources:
            ids_per_part: list[dict[str, int]] = []
            for _is_title, data in ch._parts:  # type: ignore[attr-defined]
                ids: dict[str, int] = {}
                for el in ch.body.iter():
                    idv = el.attrib.get("id")
                    if not idv:
                        idv = el.attrib.get("name") if local_name(el.tag).lower() == "a" else None
                    if not idv or idv in ids:
                        continue
                    escaped = idv.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
                    pattern = re.compile(
                        rb"<[^>]*\s(?:id|name)=\"" + re.escape(escaped.encode("utf-8")) + rb"\"",
                        re.DOTALL,
                    )
                    m = pattern.search(data)
                    if m:
                        ids[idv] = m.start()
                ids_per_part.append(ids)
            chapter_part_ids.append(ids_per_part)

        book_title = book.metadata.get("title", epub_path.stem)
        css_links = "".join(
            f'    <link rel="stylesheet" type="text/css" '
            f'href="kindle:flow:{to_base32(i + 1)}?mime=text/css"/>\n'
            for i in range(len(css_flows))
        )

        # Build skeleton/chunk layout using placeholder bytes (lengths are final).
        all_parts: list[PreparedPart] = []
        chapter_parts: list[list[PreparedPart]] = []
        skeleton_index = 0
        chunk_seq_counter = 0
        raw_cursor = 0
        for ch in chapter_sources:
            idx = ch.index
            label = get_chapter_title_path(ch.path)
            ch_parts: list[PreparedPart] = []
            for part_i, (is_title, data_ph) in enumerate(ch._parts):  # type: ignore[attr-defined]
                aid = to_base32(skeleton_index)
                prefix_str = (
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<html xmlns="http://www.w3.org/1999/xhtml">\n'
                    "  <head>\n"
                    f"    <title>{htmlmod.escape(label)}</title>\n"
                    '    <meta http-equiv="Content-Type" content="text/html; charset=utf-8"/>\n'
                    f"{css_links}"
                    "  </head>\n"
                    f'  <body aid="{aid}">\n'
                )
                suffix_str = "  </body>\n</html>\n"
                prefix_bytes = prefix_str.encode("utf-8")
                suffix_bytes = suffix_str.encode("utf-8")
                skeleton = prefix_bytes + suffix_bytes
                chunks = split_html_chunks(data_ph)
                if not chunks:
                    chunks = [b""]
                seqs = list(range(chunk_seq_counter, chunk_seq_counter + len(chunks)))
                chunk_seq_counter += len(chunks)
                part = PreparedPart(
                    chapter_index=idx,
                    is_title=is_title,
                    skeleton_index=skeleton_index,
                    chunks=chunks,
                    chunk_sequences=seqs,
                    skeleton=skeleton,
                    pre_start=raw_cursor,
                    pre_length=len(skeleton),
                    insertion_index=len(prefix_bytes),
                    body_pos=skeleton.find(b"<body"),
                    id_offsets=chapter_part_ids[idx][part_i],
                )
                raw_cursor += len(skeleton) + sum(len(c) for c in chunks)
                ch_parts.append(part)
                all_parts.append(part)
                skeleton_index += 1
            chapter_parts.append(ch_parts)

        # Map chapter ids to (chunk sequence, offset inside chunk).
        chapter_id_targets: list[dict[str, tuple[int, int]]] = []
        for ch_parts in chapter_parts:
            mapping: dict[str, tuple[int, int]] = {}
            for part in ch_parts:
                cumulative = 0
                for seq, chunk in zip(part.chunk_sequences, part.chunks):
                    end = cumulative + len(chunk)
                    for idv, local_off in part.id_offsets.items():
                        if cumulative <= local_off < end and idv not in mapping:
                            mapping[idv] = (seq, local_off - cumulative)
                    cumulative = end
            chapter_id_targets.append(mapping)

        replacements: dict[bytes, bytes] = {}
        for token, (target_idx, frag) in link_targets.items():
            seq, off = 0, 0
            if frag and frag in chapter_id_targets[target_idx]:
                seq, off = chapter_id_targets[target_idx][frag]
            else:
                body_parts = [p for p in chapter_parts[target_idx] if not p.is_title] or chapter_parts[target_idx]
                seq = body_parts[0].chunk_sequences[0]
                off = 0
            repl = (
                f"kindle:pos:fid:{to_base32(seq, 4)}"
                f":off:{to_base32(off, 10)}"
            ).encode("ascii")
            replacements[token.encode("ascii")] = repl

        # Apply same-length link replacements to chunks.
        for part in all_parts:
            data = b"".join(part.chunks)
            for old, new in replacements.items():
                if old in data:
                    data = data.replace(old, new)
            rebuilt_chunks = []
            pos = 0
            for chunk in part.chunks:
                size = len(chunk)
                rebuilt_chunks.append(data[pos : pos + size])
                pos += size
            if pos != len(data):
                raise ValueError("internal chunking length mismatch")
            part.chunks = rebuilt_chunks

        # ---- assemble raw flow from prepared skeleton/chunk parts ----
        raw_flow = bytearray()
        for part in all_parts:
            if len(raw_flow) != part.pre_start:
                raise ValueError("internal skeleton layout mismatch")
            raw_flow.extend(part.skeleton)
            for chunk in part.chunks:
                raw_flow.extend(chunk)
        flow0 = bytes(raw_flow)
        flows = [flow0] + css_flows
        main_text = b"".join(flows)
        text_length = len(main_text)

        # ---- chunk index ----
        chunk_entries: list[bytes] = []
        chunk_cncx_entries: list[bytes] = []
        for part in all_parts:
            selector = f"P-//*[@aid='{to_base32(part.skeleton_index)}']"
            chunk_cncx_entries.append(encode_cncx_string(selector))
        chunk_cncx_records, chunk_cncx_offsets = make_cncx_records(chunk_cncx_entries)
        for part, sel_offset in zip(all_parts, chunk_cncx_offsets):
            cumulative = 0
            for seq, chunk in zip(part.chunk_sequences, part.chunks):
                label = f"{part.pre_start + part.insertion_index + cumulative:010d}"
                entry = encode_index_entry(
                    label,
                    TAGX_CHUNK,
                    {
                        TAG_CHUNK_CNCX_OFFSET: [sel_offset],
                        TAG_CHUNK_FILE_NUMBER: [part.skeleton_index],
                        TAG_CHUNK_SEQUENCE_NUMBER: [seq],
                        TAG_CHUNK_GEOMETRY: [cumulative, len(chunk)],
                    },
                )
                chunk_entries.append(entry)
                cumulative += len(chunk)

        # ---- skeleton index ----
        skel_entries: list[bytes] = []
        for part in all_parts:
            label = f"SKEL{part.skeleton_index:010d}"
            count = len(part.chunks)
            entry = encode_index_entry(
                label,
                TAGX_SKELETON,
                {
                    TAG_SKELETON_CHUNK_COUNT: [count, count],
                    TAG_SKELETON_GEOMETRY: [
                        part.pre_start,
                        part.pre_length,
                        part.pre_start,
                        part.pre_length,
                    ],
                },
            )
            skel_entries.append(entry)

        # ---- NCX index ----
        def chapter_body_part(idx: int) -> PreparedPart:
            for p in chapter_parts[idx]:
                if not p.is_title:
                    return p
            return chapter_parts[idx][0]

        def chapter_body_offset(idx: int) -> int:
            part = chapter_body_part(idx)
            return part.pre_start + (part.body_pos if part.body_pos >= 0 else 0)

        ncx_cncx_entries = [encode_cncx_string(te.label) for te in toc_entries]
        ncx_cncx_records, ncx_cncx_offsets = make_cncx_records(ncx_cncx_entries)
        ncx_entries: list[bytes] = []
        ncx_meta: list[dict] = []
        n_parts = len(chapter_parts)
        for i, (te, name_offset) in enumerate(zip(toc_entries, ncx_cncx_offsets)):
            idx = max(0, min(te.chapter_index, n_parts - 1))
            part = chapter_body_part(idx)
            offset = chapter_body_offset(idx)
            last_idx = te.last_chapter_index if te.last_chapter_index is not None else idx
            last_idx = max(0, min(last_idx, n_parts - 1))
            if last_idx + 1 < n_parts:
                next_off = chapter_body_offset(last_idx + 1)
            else:
                next_off = len(flow0)
            length = max(1, next_off - offset)
            values = {
                TAG_ENTRY_POSITION: [offset],
                TAG_ENTRY_LENGTH: [length],
                TAG_ENTRY_NAME_OFFSET: [name_offset],
                TAG_ENTRY_DEPTH_LEVEL: [te.depth],
                TAG_ENTRY_POS_FID: [part.chunk_sequences[0], 0],
            }
            if te.parent is not None:
                values[TAG_ENTRY_PARENT] = [te.parent]
            if te.first_child is not None:
                values[TAG_ENTRY_CHILD1] = [te.first_child]
                if te.last_child is not None:
                    values[TAG_ENTRY_CHILDN] = [te.last_child]
            entry = encode_index_entry(f"{i:03X}", TAGX_NCX, values)
            ncx_entries.append(entry)
            ncx_meta.append(
                {
                    "index": i,
                    "offset": offset,
                    "length": length,
                    "depth": te.depth,
                    "label": te.label,
                    "parent": te.parent,
                    "first_child": te.first_child,
                    "last_child": te.last_child,
                }
            )

        # ---- text records with exact 4096-byte payloads, overlap and TBS ----
        payload_pairs = split_text_records(main_text)
        record_lengths = [len(p) for p, _ in payload_pairs]
        tbs_trailers = build_tbs_trailers(ncx_meta, record_lengths)
        records: list[bytes] = []
        for rec_no, (payload, overlap) in enumerate(payload_pairs, 1):
            comp = palm_compress(payload)
            rec = bytearray(comp)
            rec.extend(overlap)
            rec.append(len(overlap))
            rec.extend(tbs_trailers.get(rec_no, encode_trailing_data(b"")))
            records.append(bytes(rec))
        text_record_count = len(records)

        # ---- resource records (images) ----
        resource_records: list[bytes] = []
        cover_offset_0based: Optional[int] = None
        thumb_offset_0based: Optional[int] = None
        cover_data: Optional[bytes] = None
        # image_paths order defines 1-based kindle:embed ordinal and 0-based resource offset.
        for path in image_paths:
            data = book.read_bytes(path)
            if path == cover_path:
                cover_offset_0based = len(resource_records)
                cover_data = data
            resource_records.append(data)
        # Kindle expects a thumbnail resource; reuse the cover bytes when no resizer is needed.
        if cover_data is not None:
            thumb_offset_0based = len(resource_records)
            resource_records.append(cover_data)

        # ---- assemble records and calculate indices ----
        all_records: list[Optional[bytes]] = []
        # record 0 placeholder
        all_records.append(None)
        # text records
        for rec in records:
            all_records.append(rec)
        first_non_text_index = len(all_records)

        # Chunk index
        chunk_index_record = len(all_records)
        chunk_records = build_index_records(
            tagx=TAGX_CHUNK,
            entries=chunk_entries,
            sub_entry_count=len(chunk_entries),
            cncx_records=chunk_cncx_records,
        )
        all_records.extend(chunk_records)

        # Skeleton index
        skeleton_index_record = len(all_records)
        skeleton_records = build_index_records(
            tagx=TAGX_SKELETON,
            entries=skel_entries,
            sub_entry_count=len(skel_entries),
            cncx_records=None,
        )
        all_records.extend(skeleton_records)

        # NCX index
        ncx_index_record = len(all_records)
        ncx_records = build_index_records(
            tagx=TAGX_NCX,
            entries=ncx_entries,
            sub_entry_count=len(ncx_entries),
            cncx_records=ncx_cncx_records,
        )
        all_records.extend(ncx_records)

        # image resources
        first_resource_record = NULL_INDEX
        if resource_records:
            first_resource_record = len(all_records)
            all_records.extend(resource_records)

        # FDST
        fdst_entries = []
        offset = 0
        for flow in flows:
            fdst_entries.append((offset, offset + len(flow)))
            offset += len(flow)
        fdst_record_bytes = (
            b"FDST"
            + struct.pack(">II", 12, len(flows))
            + b"".join(struct.pack(">II", s, e) for s, e in fdst_entries)
        )
        fdst_record_index = len(all_records)
        all_records.append(fdst_record_bytes)

        # FLIS
        flis_bytes = (
            b"FLIS\x00\x00\x00\x08\x00\x41\x00\x00\x00\x00\x00\x00"
            b"\xff\xff\xff\xff\x00\x01\x00\x03\x00\x00\x00\x03\x00\x00\x00\x01"
            b"\xff\xff\xff\xff"
        )
        flis_record_index = len(all_records)
        all_records.append(flis_bytes)

        # FCIS
        fcis_bytes = (
            b"FCIS"
            + struct.pack(">IIIII", 20, 16, 2, 0, text_length)
            + struct.pack(">IIIII", 0, 40, 0, 40, 8)
            + struct.pack(">HHI", 1, 1, 0)
        )
        fcis_record_index = len(all_records)
        all_records.append(fcis_bytes)

        # EOF
        all_records.append(b"\xe9\x8e\r\n")

        # ---- EXTH metadata ----
        exth_entries: list[tuple[int, bytes]] = []
        title = book_title
        lower_lang = book.metadata.get("language", "en").split("-")[0].split("_")[0].lower()
        lang_code = MOBI_LANG.get(lower_lang, 0)

        def add_str(code: int, val: str) -> None:
            if val:
                exth_entries.append((code, val.encode("utf-8")))

        add_str(EXTH_CODES["updated_title"], title)
        for author in book.authors or []:
            add_str(EXTH_CODES["creator"], author)
        if book.metadata.get("publisher"):
            add_str(EXTH_CODES["publisher"], book.metadata["publisher"])
        if book.metadata.get("description"):
            add_str(EXTH_CODES["description"], re.sub(r"<[^>]+>", "", book.metadata["description"]))
        pubdate = book.metadata.get("date")
        if not pubdate:
            pubdate = _dt.datetime.now(_dt.timezone.utc).isoformat()
        add_str(EXTH_CODES["pubdate"], pubdate)
        add_str(EXTH_CODES["contributor"], "epub_to_azw3.py")
        exth_entries.append((EXTH_CODES["doc_type"], b"EBOK"))
        add_str(EXTH_CODES["language"], lower_lang or "en")
        uid = str(uuid.uuid4())
        add_str(EXTH_CODES["asin"], uid)
        add_str(EXTH_CODES["source"], "epub_to_azw3.py:" + uid)
        if resource_records:
            exth_entries.append((EXTH_CODES["num_resources"], struct.pack(">I", len(resource_records))))
            exth_entries.append((131, struct.pack(">I", 0)))  # KF8 unknown count
        if cover_offset_0based is not None:
            exth_entries.append((EXTH_CODES["cover_offset"], struct.pack(">I", cover_offset_0based)))
            exth_entries.append((EXTH_CODES["fake_cover"], struct.pack(">I", 0)))
            cover_uri = f"kindle:embed:{to_base32(cover_offset_0based + 1)}"
            add_str(EXTH_CODES["cover_uri"], cover_uri)
        if thumb_offset_0based is not None:
            exth_entries.append((EXTH_CODES["thumb_offset"], struct.pack(">I", thumb_offset_0based)))
        # Kindle Previewer / KindleGen 2 compatibility stamps (same values Calibre uses).
        exth_entries.append((204, struct.pack(">I", 200)))  # CreatorSoftware
        exth_entries.append((205, struct.pack(">I", 2)))    # CreatorMajorVersion
        exth_entries.append((206, struct.pack(">I", 9)))    # CreatorMinorVersion
        exth_entries.append((207, struct.pack(">I", 0)))    # CreatorBuildNumber
        add_str(535, "0730-890adc2")                       # CreatorBuildRev (accepted by Kindle devices)
        exth_entries.append((EXTH_CODES["override_fonts"], b"true"))
        exth_bytes = build_exth(exth_entries)

        # ---- record 0: PalmDOC + MOBI + EXTH + full name + padding ----
        unique_id = int(uid[:8], 16) or 1
        full_name = title.encode("utf-8")
        title_offset = 16 + 264 + len(exth_bytes)
        trail_flags = 3  # multibyte overlap + trailing byte sequences (TBS)
        mobi_header = build_mobi_header(
            text_length=text_length,
            text_record_count=text_record_count,
            first_non_text=first_non_text_index,
            title_offset=title_offset,
            title_length=len(full_name),
            language_code=lang_code,
            first_resource_record=first_resource_record,
            exth_flags=0x50,
            fdst_record=fdst_record_index,
            fdst_count=len(flows),
            fcis_record=fcis_record_index,
            flis_record=flis_record_index,
            ncx_index=ncx_index_record,
            chunk_index=chunk_index_record,
            skeleton_index=skeleton_index_record,
            guide_index=NULL_INDEX,
            unique_id=unique_id,
            trail_flags=trail_flags,
            compression=2,
        )
        palm_header = struct.pack(">HHIHHHH", 2, 0, text_length, text_record_count, TEXT_RECORD_SIZE, 0, 0)
        record0 = palm_header + mobi_header + exth_bytes + full_name + (b"\x00" * 8192)
        all_records[0] = record0

        # ---- write PalmDB ----
        records_final: list[bytes] = [r if r is not None else b"" for r in all_records]
        nrecords = len(records_final)
        pdb_name = re.sub(r"[^A-Za-z0-9 _-]+", "", title.encode("ascii", "ignore").decode()).strip()
        pdb_name = re.sub(r"\s+", "_", pdb_name)[:31] or "book"
        now = _dt.datetime.now(_dt.timezone.utc)
        palm_epoch = _dt.datetime(1904, 1, 1, tzinfo=_dt.timezone.utc)
        palm_time = int((now - palm_epoch).total_seconds()) & 0xFFFFFFFF

        out = bytearray()
        out.extend(pdb_name.encode("ascii").ljust(32, b"\x00"))
        out.extend(struct.pack(">HHIIIIII", 0, 0, palm_time, palm_time, palm_time, 0, 0, 0))
        out.extend(b"BOOKMOBI")
        out.extend(struct.pack(">IIH", nrecords * 2 - 1, 0, nrecords))
        # offsets computed after header
        header_len = 78 + nrecords * 8 + 2
        offsets = []
        cursor = header_len
        for rec in records_final:
            offsets.append(cursor)
            cursor += len(rec)
        for i, off in enumerate(offsets):
            out.extend(struct.pack(">I", off))
            out.append(0)  # attribute
            out.extend(struct.pack(">I", i * 2)[1:])  # 3-byte unique ID
        out.extend(b"\x00\x00")
        for rec in records_final:
            out.extend(rec)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(bytes(out))

        return {
            "title": title,
            "chapters": len(chapter_sources),
            "toc_entries": len(toc_entries),
            "flows": len(flows),
            "text_length": text_length,
            "text_records": text_record_count,
            "records": nrecords,
            "images": len(resource_records),
            "cover": bool(cover_path),
            "size": len(out),
            "chunk_index": chunk_index_record,
            "skeleton_index": skeleton_index_record,
            "ncx_index": ncx_index_record,
        }
    finally:
        book.close()


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Convert EPUB to AZW3/KF8 without Calibre or KindleGen.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("epub", help="input EPUB path")
    parser.add_argument("-o", "--output", help="output AZW3 path (default: alongside input)")
    parser.add_argument("--max-chapters", type=int, help="only convert the first N spine chapters")
    parser.add_argument(
        "--toc-group-size",
        type=int,
        default=None,
        metavar="N",
        help="optionally group TOC entries into ranges of N entries (e.g. 100); default preserves the EPUB TOC",
    )
    args = parser.parse_args(argv)

    inp = Path(args.epub)
    if not inp.is_file():
        print(f"ERROR: EPUB not found: {inp}", file=sys.stderr)
        return 2
    out = Path(args.output) if args.output else inp.with_suffix(".azw3")
    try:
        info = convert_epub_to_azw3(
            inp,
            out,
            max_chapters=args.max_chapters,
            toc_group_size=args.toc_group_size,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {out}")
    for k, v in info.items():
        print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
