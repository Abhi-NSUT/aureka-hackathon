"""Turn raw HTML or PDF into clean, structured sections: headings, paragraphs, lists and tables.
Navigation, footers, cookie banners and scripts are dropped so they never reach the index."""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, Tag

from ..lang import detect_language

DROP_TAGS = ["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "iframe", "svg", "button"]
NOISE_RX = re.compile(r"(cookie|consent|breadcrumb|menu|navbar|nav-|footer|header|social|share|popup|modal|banner-ad|newsletter|skip-link)", re.I)
BLOCK_TAGS = {"p", "li", "td", "th", "dd", "dt", "blockquote", "pre"}
HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4}


@dataclass
class Block:
    kind: str  # text | table
    text: str


@dataclass
class Section:
    heading: str
    blocks: list[Block] = field(default_factory=list)


@dataclass
class ExtractedPage:
    title: str
    canonical: str | None
    sections: list[Section]
    lang: str
    noindex: bool = False

    @property
    def text(self) -> str:
        out = []
        for s in self.sections:
            if s.heading:
                out.append(s.heading)
            out.extend(b.text for b in s.blocks)
        return "\n".join(out)

    @property
    def content_hash(self) -> str:
        norm = re.sub(r"\s+", " ", self.text).strip().lower()
        return hashlib.sha256(norm.encode()).hexdigest()[:32]


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _table_to_text(table: Tag) -> str:
    """Each row becomes a self-contained line 'Header: value | Header: value' so a chunk
    holding one row still says what each number means."""
    rows = table.find_all("tr")
    if not rows:
        return ""
    header_cells = rows[0].find_all(["th", "td"])
    headers = [_clean(c.get_text(" ")) for c in header_cells]
    has_header = bool(rows[0].find("th")) or (table.find("thead") is not None)
    lines = []
    caption = table.find("caption")
    if caption:
        lines.append(_clean(caption.get_text(" ")))
    for r in rows[1:] if has_header else rows:
        cells = [_clean(c.get_text(" ")) for c in r.find_all(["th", "td"])]
        if not any(cells):
            continue
        if has_header and len(headers) == len(cells):
            lines.append(" | ".join(f"{h}: {v}" for h, v in zip(headers, cells) if v))
        else:
            lines.append(" | ".join(c for c in cells if c))
    return "\n".join(lines)


def extract_html(html: str | bytes) -> ExtractedPage:
    soup = BeautifulSoup(html, "lxml")
    robots = soup.find("meta", attrs={"name": re.compile("^robots$", re.I)})
    noindex = bool(robots and "noindex" in (robots.get("content") or "").lower())
    canon_tag = soup.find("link", rel=lambda v: v and "canonical" in v)
    canonical = canon_tag.get("href") if canon_tag else None
    if not canonical:
        og = soup.find("meta", property="og:url")
        canonical = og.get("content") if og else None
    title = _clean(soup.title.get_text()) if soup.title else ""

    for t in soup(DROP_TAGS):
        t.decompose()
    for t in soup.find_all(True):
        if t.attrs is None:
            continue
        ident = " ".join(t.get("class") or []) + " " + (t.get("id") or "")
        if NOISE_RX.search(ident) and t.name not in ("body", "main", "html"):
            t.decompose()

    root = soup.find("main") or soup.find("article") or soup.body or soup
    h1 = root.find("h1")
    if h1 and _clean(h1.get_text()):
        title = _clean(h1.get_text())

    sections: list[Section] = [Section(heading="")]
    seen: set[str] = set()

    def walk(node: Tag) -> None:
        for child in node.children:
            if not isinstance(child, Tag):
                continue
            name = child.name
            if name in HEADINGS:
                txt = _clean(child.get_text(" "))
                if txt:
                    sections.append(Section(heading=txt))
            elif name == "table":
                txt = _table_to_text(child)
                if txt and txt not in seen:
                    seen.add(txt)
                    sections[-1].blocks.append(Block("table", txt))
            elif name in ("ul", "ol") and not child.find(["table", "ul", "ol"]):
                items = [_clean(li.get_text(" ")) for li in child.find_all("li")]
                items = [i for i in items if i and i not in seen]
                if items and sum(len(i.split()) for i in items) / len(items) <= 6:
                    joined = "; ".join(items)
                    seen.update(items)
                    sections[-1].blocks.append(Block("text", joined))
                else:
                    for i in items:
                        seen.add(i)
                        sections[-1].blocks.append(Block("text", i))
            elif name in BLOCK_TAGS:
                txt = _clean(child.get_text(" "))
                if len(txt) > 2 and txt not in seen:
                    seen.add(txt)
                    sections[-1].blocks.append(Block("text", txt))
            else:
                # div/section/ul etc: descend; but capture bare text in leaf divs
                if not child.find(list(BLOCK_TAGS) + list(HEADINGS) + ["table", "div", "section", "ul", "ol"]):
                    txt = _clean(child.get_text(" "))
                    if len(txt) > 20 and txt not in seen:
                        seen.add(txt)
                        sections[-1].blocks.append(Block("text", txt))
                else:
                    walk(child)

    walk(root)
    sections = [s for s in sections if s.blocks]
    page = ExtractedPage(title=title, canonical=canonical, sections=sections, lang="en", noindex=noindex)
    page.lang = detect_language(page.text[:3000])
    return page


_CONTINUES = re.compile(r"(,|[a-z]-|\b(of|the|and|or|to|by|a|an|in|on|for|with|from|at|as|is|are|be|will|shall|per|than))$", re.I)


def _unwrap(lines: list[str]) -> list[str]:
    """PDF text breaks lines where the page did, mid-sentence. Join a line to the previous one when the sentence
    clearly continues (next line starts in lower case, or the previous ends with a comma or a joining word);
    table rows and headings, which start in upper case after a complete line, stay separate."""
    out: list[str] = []
    for line in lines:
        if out and (line[:1].islower() or _CONTINUES.search(out[-1])) and not re.match(r"^([•\-–]|\d+[.)]\s)", line):
            out[-1] = f"{out[-1]} {line}"
        else:
            out.append(line)
    return out


def _rows_to_lines(rows: list[list[str | None]], caption: str = "") -> list[str]:
    """PDF table rows as self-contained lines, like HTML tables: 'Header: value | Header: value'. Cells merged
    across rows come back empty; the first column carries its value down (e.g. a fee category over its rows)."""
    rows = [[_clean((c or "").replace("\n", " ")) for c in r] for r in rows if r and any(c for c in r)]
    if len(rows) < 2:
        return []
    header = rows[0]
    has_header = all(header) and not any(re.search(r"\d{2,}", h) for h in header)
    body = rows[1:] if has_header else rows
    lines, carry = ([caption] if caption else []), ""
    for r in body:
        if r and not r[0] and carry and any(r[1:]):
            r = [carry] + r[1:]
        carry = r[0] or carry
        if has_header and len(r) == len(header):
            line = " | ".join(f"{h}: {v}" for h, v in zip(header, r) if v and v != h)
        else:
            line = " | ".join(c for c in r if c)
        if line:
            lines.append(line)
    return lines


def _pdf_tables(data: bytes) -> dict[int, list[list[str]]]:
    """Table rows per page (1-based), each table as self-contained lines."""
    import pdfplumber

    out: dict[int, list[list[str]]] = {}
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for i, page in enumerate(pdf.pages, 1):
            for t in page.find_tables():
                lines = _rows_to_lines(t.extract())
                if lines:
                    out.setdefault(i, []).append(lines)
    return out


def extract_markdown(md: str, title: str = "") -> ExtractedPage:
    """Markdown from a PDF layout model (Docling): '#' headings become sections, '|' tables become self-contained
    rows like HTML tables, other lines stay as text. Picture placeholders and page furniture are dropped."""
    sections: list[Section] = [Section(heading=title or "")]
    table: list[list[str]] = []

    def flush_table():
        if table:
            lines = _rows_to_lines(table)
            if lines:
                sections[-1].blocks.append(Block("table", "\n".join(lines)))
            table.clear()

    for raw in md.split("\n"):
        line = raw.strip()
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            cells = [c for i, c in enumerate(cells) if i == 0 or c != cells[i - 1]]   # merged cells repeat their text
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):   # the |---| separator row
                table.append(cells)
            continue
        flush_table()
        if not line or line == "<!-- image -->":
            continue
        m = re.match(r"#{1,6}\s+(.*)", line)
        if m:
            sections.append(Section(heading=_clean(m.group(1))))
            continue
        line = re.sub(r"^[-*]\s+", "", line)
        if _clean(line):
            sections[-1].blocks.append(Block("text", _clean(line)))
    flush_table()
    sections = [s for s in sections if s.blocks]
    page = ExtractedPage(title=_clean(title or "PDF document"), canonical=None, sections=sections, lang="en")
    page.lang = detect_language(page.text[:3000])
    return page


def extract_pdf(data: bytes, title_hint: str = "", title: str = "") -> ExtractedPage:
    """`title` (e.g. the link text that pointed to the PDF) wins over the file's own metadata, which is often
    junk such as "Microsoft Word - doc1"; `title_hint` (the file name) is the last resort."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    try:
        tables = _pdf_tables(data)
    except Exception:  # an unusual file: plain text alone is still fine
        tables = {}
    sections = []
    for i, p in enumerate(reader.pages, 1):
        txt = (p.extract_text() or "").strip()
        blocks = [Block("text", line) for line in _unwrap([_clean(x) for x in txt.splitlines() if _clean(x)])]
        # pypdf keeps reading order on multi-column pages; pdfplumber keeps table rows together. A table is added
        # only when its words also appear in pypdf's text, so a table read across mixed-up columns is left out.
        page_words = set(re.findall(r"[a-z]{3,}", txt.lower()))
        for lines in tables.get(i, []):
            words = re.findall(r"[a-z]{3,}", " ".join(lines).lower())
            if words and sum(w in page_words for w in words) / len(words) >= 0.9:
                blocks.append(Block("table", "\n".join(lines)))
        if blocks:
            sections.append(Section(heading=f"Page {i}", blocks=blocks))
    meta_title = (reader.metadata.title if reader.metadata else None) or ""
    if re.search(r"microsoft|\.docx?$|^untitled|^document\d*$", meta_title, re.I):
        meta_title = ""
    page = ExtractedPage(title=_clean(title or meta_title or title_hint or "PDF document"), canonical=None,
                         sections=sections, lang="en")
    page.lang = detect_language(page.text[:3000])
    return page
