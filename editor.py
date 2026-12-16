import io
import re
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


def edit_docx(file_bytes, changes):
    doc = Document(io.BytesIO(file_bytes))
    # Longest first, whole words only, and all names in ONE pass
    names = "|".join(re.escape(n) for n in sorted(changes, key=len, reverse=True))
    pattern = re.compile(rf"(?<!\w)(?:{names})(?!\w)")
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
