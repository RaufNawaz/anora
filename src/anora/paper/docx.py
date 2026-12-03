"""A Word document written by hand with the standard library (Rauf, 2 December 2026: no python-docx).

The smallest WordprocessingML package Word and LibreOffice open: [Content_Types].xml, _rels/.rels,
word/document.xml (paragraphs and real w:tbl tables), word/styles.xml and word/_rels/document.xml.rels
(which links the styles to the document; without it the styles are ignored). Every zip entry has a
fixed timestamp, so the same content gives the same bytes.

    docx(blocks, landscape=False) -> bytes
    blocks: ("title" | "heading" | "para" | "note", text)
            ("table", rows, head)     rows: lists of cell text, the first `head` of them the header;
                                      a row that is None draws a rule under the row before it
"""
from __future__ import annotations

import io
import re
import zipfile
from xml.sax.saxutils import escape

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
DOC_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
STYLES_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
# A4 with 2.54 cm margins, in twentieths of a point.
PAGE = {False: (11906, 16838), True: (16838, 11906)}
MARGIN = 1440
RULE = '<w:{0} w:val="single" w:sz="8" w:space="0" w:color="000000"/>'

CONTENT_TYPES = (HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                 '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                 '<Default Extension="xml" ContentType="application/xml"/>'
                 f'<Override PartName="/word/document.xml" ContentType="{DOC_TYPE}"/>'
                 f'<Override PartName="/word/styles.xml" ContentType="{STYLES_TYPE}"/></Types>')
RELS = (HEAD + f'<Relationships xmlns="{PKG}"><Relationship Id="rId1" Type="{R}/officeDocument" '
        'Target="word/document.xml"/></Relationships>')
DOC_RELS = (HEAD + f'<Relationships xmlns="{PKG}"><Relationship Id="rId1" Type="{R}/styles" '
            'Target="styles.xml"/></Relationships>')


def _style(sid: str, name: str, size: int, bold: bool = False, after: int = 120, based: str = "Normal") -> str:
    """A paragraph style; `size` in half-points (22 = 11 pt), `after` the space below in twentieths of a point."""
    b = "<w:b/>" if bold else ""
    return (f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/><w:basedOn w:val="{based}"/>'
            f'<w:qFormat/><w:pPr><w:spacing w:before="0" w:after="{after}"/></w:pPr>'
            f'<w:rPr>{b}<w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr></w:style>')


STYLES = (HEAD + f'<w:styles xmlns:w="{W}"><w:docDefaults><w:rPrDefault><w:rPr>'
          '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>'
          '<w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-GB"/></w:rPr></w:rPrDefault>'
          '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="240" w:lineRule="auto"/></w:pPr></w:pPrDefault>'
          '</w:docDefaults>'
          '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
          + _style("Title", "Title", 28, True, 240) + _style("Heading1", "heading 1", 24, True, 120)
          + _style("Note", "Note", 18) + _style("TableText", "Table Text", 18, after=0)
          + '<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/>'
          '<w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar><w:top w:w="0" w:type="dxa"/>'
          '<w:left w:w="80" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/><w:right w:w="80" w:type="dxa"/>'
          '</w:tblCellMar></w:tblPr></w:style></w:styles>')


def _run(text: str) -> str:
    """One run of plain text, spaces kept (xml:space="preserve")."""
    # XML 1.0 has no place for most control characters, even escaped; a user's statement could hold one.
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(text))
    return f'<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def _para(text: str, style: str, jc: str | None = None) -> str:
    """A paragraph of one run in `style`; `jc` its justification ("center"), None for the style's."""
    j = f'<w:jc w:val="{jc}"/>' if jc else ""
    return f'<w:p><w:pPr><w:pStyle w:val="{style}"/>{j}</w:pPr>{_run(text)}</w:p>'


def _table(rows: list, head: int, width: int) -> str:
    """A table drawn as booktabs draws one: a rule above, below, under the header and where asked."""
    body, rule_after = [], set()
    for r in rows:
        if r is None:
            rule_after.add(len(body) - 1)
        else:
            body.append([str(c) for c in r])
    rule_after.add(head - 1)
    k = max(len(r) for r in body)
    first = width * 2 // (k + 2) if k > 2 else width // 2       # the label column, twice the others
    rest = (width - first) // max(k - 1, 1)
    cols = [first] + [rest] * (k - 1)
    out = [f'<w:tbl><w:tblPr><w:tblW w:w="{sum(cols)}" w:type="dxa"/><w:tblBorders>{RULE.format("top")}'
           f'{RULE.format("bottom")}</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>'
           + "".join(f'<w:gridCol w:w="{c}"/>' for c in cols) + "</w:tblGrid>"]
    for i, r in enumerate(body):
        r = r + [""] * (k - len(r))
        hdr = "<w:trPr><w:tblHeader/></w:trPr>" if i < head else ""
        out.append(f"<w:tr>{hdr}")
        for j, c in enumerate(r):
            border = f"<w:tcBorders>{RULE.format('bottom')}</w:tcBorders>" if i in rule_after else ""
            out.append(f'<w:tc><w:tcPr><w:tcW w:w="{cols[j]}" w:type="dxa"/>{border}</w:tcPr>'
                       + _para(c, "TableText", None if j == 0 else "center") + "</w:tc>")
        out.append("</w:tr>")
    out.append("</w:tbl>")
    return "".join(out)


def document_xml(blocks: list, landscape: bool = False) -> str:
    """word/document.xml for the blocks (the module docstring's shapes), on A4."""
    w, h = PAGE[landscape]
    style = {"title": "Title", "heading": "Heading1", "para": "Normal", "note": "Note"}
    parts = []
    for b in blocks:
        if b[0] == "table":
            parts.append(_table(b[1], b[2], w - 2 * MARGIN))
            parts.append(_para("", "Note"))         # Word needs a paragraph after a table before the section end
        else:
            parts.append(_para(b[1], style[b[0]]))
    orient = ' w:orient="landscape"' if landscape else ""
    sect = (f'<w:sectPr><w:pgSz w:w="{w}" w:h="{h}"{orient}/><w:pgMar w:top="{MARGIN}" w:right="{MARGIN}" '
            f'w:bottom="{MARGIN}" w:left="{MARGIN}" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>')
    return HEAD + f'<w:document xmlns:w="{W}" xmlns:r="{R}"><w:body>{"".join(parts)}{sect}</w:body></w:document>'


def docx(blocks: list, landscape: bool = False) -> bytes:
    """The .docx file's bytes; the same blocks always give the same bytes."""
    parts = {"[Content_Types].xml": CONTENT_TYPES, "_rels/.rels": RELS,
             "word/_rels/document.xml.rels": DOC_RELS, "word/document.xml": document_xml(blocks, landscape),
             "word/styles.xml": STYLES}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path, text in parts.items():
            # 1980-01-01, zip's earliest date: a fixed timestamp keeps the bytes reproducible.
            z.writestr(zipfile.ZipInfo(path, (1980, 1, 1, 0, 0, 0)), text.encode("utf-8"),
                       compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()
