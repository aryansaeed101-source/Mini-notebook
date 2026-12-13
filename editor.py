import io
import re

import pymupdf
from docx import Document
from docx.oxml.ns import qn

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def parse_changes(text):
    """One change per line:  old = new"""
    changes = {}
    for line in text.splitlines():
        if "=" in line:
            old, new = (part.strip() for part in line.split("=", 1))
            if old:
                changes[old] = new
    return changes


def _edit_paragraph(paragraph, pattern, changes, counts):
    # Word often splits one name into several pieces, so join them first
    pieces, full = [], ""
    for el in paragraph.iter(qn("w:t"), qn("w:tab"), qn("w:br")):
        if next(el.iterancestors(qn("w:p"))) is not paragraph:
            continue  # belongs to a text box inside this paragraph
        if el.tag == qn("w:t"):
            text = el.text or ""
            pieces.append((el, len(full), len(full) + len(text)))
            full += text
        else:
            full += "\t"

    # Go from the end so earlier positions stay correct
    for match in reversed(list(pattern.finditer(full))):
        start, end = match.span()
        old = match.group()
        counts[old] += 1
        placed = False
        for el, a, b in pieces:
            if b <= start or a >= end:
                continue
            text = el.text
            left = text[:max(start - a, 0)]
            right = text[end - a:] if end < b else ""
            el.text = left + ("" if placed else changes[old]) + right
            el.set(XML_SPACE, "preserve")
            placed = True


def make_pattern(changes):
    # Longest first, whole words only, and all names in ONE pass
    names = "|".join(re.escape(n) for n in sorted(changes, key=len, reverse=True))
    return re.compile(rf"(?<!\w)(?:{names})(?!\w)")


def edit_docx(file_bytes, changes):
    doc = Document(io.BytesIO(file_bytes))
    pattern = make_pattern(changes)
    counts = {name: 0 for name in changes}

    parts = [doc.part] + [
        rel.target_part for rel in doc.part.rels.values()
        if rel.reltype.endswith(("/header", "/footer"))
    ]
    for part in parts:
        for paragraph in part.element.iter(qn("w:p")):
            _edit_paragraph(paragraph, pattern, changes, counts)

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue(), counts


def _pick_font(doc, fonts, span, text):
    """Use the PDF's own font if it has every letter, else the closest standard one."""
    for xref, *info in fonts:
        if info[2].split("+")[-1] == span["font"]:
            buffer = doc.extract_font(xref)[3]
            if buffer:
                font = pymupdf.Font(fontbuffer=buffer)
                if all(font.has_glyph(ord(c)) for c in text if c != " "):
                    return font, True
    flags = span["flags"]
    family = 2 if flags & 8 else 1 if flags & 4 else 0  # mono, serif, sans
    style = (1 if flags & 16 else 0) + (2 if flags & 2 else 0)  # bold, italic
    codes = [["helv", "hebo", "heit", "hebi"],
             ["tiro", "tibo", "tiit", "tibi"],
             ["cour", "cobo", "coit", "cobi"]]
    return pymupdf.Font(codes[family][style]), False


def edit_pdf(file_bytes, changes):
    doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    pattern = make_pattern(changes)
    counts = {name: 0 for name in changes}
    notes = []

    for number, page in enumerate(doc, 1):
        fonts = page.get_fonts()
        jobs = []
        for block in page.get_text("rawdict")["blocks"]:
            for line in block.get("lines", []):
                chars = [(c, span) for span in line["spans"] for c in span["chars"]]
                full = "".join(c["c"] for c, _ in chars)
                for m in pattern.finditer(full):
                    old, new = m.group(), changes[m.group()]
                    found = chars[m.start():m.end()]
                    span = found[0][1]
                    rect = pymupdf.Rect(found[0][0]["bbox"])
                    for c, _ in found:
                        rect |= pymupdf.Rect(c["bbox"])
                    font, original = _pick_font(doc, fonts, span, new)
                    size = span["size"]
                    width = font.text_length(new, size)
                    # Text follows on this line, so the new name must fit the old space
                    if full[m.end():].strip() and width > rect.width * 1.03:
                        size *= rect.width / width
                        notes.append(f"Page {number}: '{new}' was made smaller to fit")
                    if not original:
                        notes.append(f"Page {number}: a similar font was used for '{new}'")
                    jobs.append((rect, found[0][0]["origin"], new, font, size, span["color"]))
                    counts[old] += 1

        if not jobs:
            continue
        for rect, *_ in jobs:
            thin = rect + (0.2, rect.height * 0.2, -0.2, -rect.height * 0.2)
            page.add_redact_annot(thin, fill=False)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                              graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
        for _, origin, new, font, size, color in jobs:
            writer = pymupdf.TextWriter(page.rect)
            writer.append(origin, new, font=font, fontsize=size)
            writer.write_text(page, color=pymupdf.sRGB_to_pdf(color))

    return doc.tobytes(garbage=3, deflate=True), counts, sorted(set(notes))
