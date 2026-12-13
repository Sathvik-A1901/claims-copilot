"""Split SFIP appendix XML into clauses.

Handles both eCFR versioner XML (DIV9 TYPE="APPENDIX" with HEAD, HD1.., P) and govinfo
annual-edition XML (APPENDIX with HD SOURCE=..., P). Structure is found from the text of
headings, not from tag names, because the two sources tag headings differently:

  article   "III. PROPERTY INSURED"           -> clause path "III"
  section   "A. Coverage A—Building Property" -> clause path "III.A"

Text before the first article (the policy preamble) is kept as clause "PREAMBLE".
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from ingest.derive import PolicyForm

APPENDIX_FORMS = {
    "A(1)": PolicyForm.DWELLING,
    "A(2)": PolicyForm.GENERAL_PROPERTY,
    "A(3)": PolicyForm.RCBAP,
}

ARTICLE_RE = re.compile(r"^(?P<num>[IVX]{1,5})\.\s+(?P<title>\S.{0,90})$")
SECTION_RE = re.compile(r"^(?P<num>[A-Z])\.\s+(?P<title>\S.{0,110})$")
APPENDIX_RE = re.compile(r"Appendix\s+(A\(\d\))\s+to\s+Part\s+61")
HEADING_TAGS = {"HEAD", "HD", "HD1", "HD2", "HD3", "HED"}


@dataclass(frozen=True)
class Clause:
    form: PolicyForm
    appendix: str
    path: str
    title: str
    text: str

    @property
    def citation(self) -> str:
        return f"44 CFR Part 61 App. {self.appendix}, {self.path}"


def _text(el: ET.Element) -> str:
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def _is_heading(el: ET.Element, text: str) -> bool:
    if el.tag in HEADING_TAGS:
        return True
    # Some editions set headings as an emphasised run filling a whole paragraph.
    emph = el.find("E")
    return el.tag == "P" and emph is not None and _text(emph) == text


def _appendices(root: ET.Element) -> list[tuple[str, ET.Element]]:
    found: list[tuple[str, ET.Element]] = []
    for el in root.iter():
        if el.tag not in {"DIV9", "APPENDIX"}:
            continue
        head = el.find("HEAD")
        if head is None:
            head = el.find("HD")
        label = _text(head) if head is not None else ""
        m = APPENDIX_RE.search(label)
        if m and m.group(1) in APPENDIX_FORMS:
            found.append((m.group(1), el))
    return found


def parse_appendix(appendix: str, el: ET.Element) -> list[Clause]:
    form = APPENDIX_FORMS[appendix]
    clauses: list[Clause] = []
    article, section = "PREAMBLE", ""
    title, buf = "Preamble", []

    def flush() -> None:
        if buf:
            path = f"{article}.{section}" if section else article
            clauses.append(Clause(form, appendix, path, title, " ".join(buf)))

    for child in el.iter():
        if child is el or child.tag in {"HEAD", "EAR"} or child.tag not in HEADING_TAGS | {"P"}:
            continue
        text = _text(child)
        if not text or APPENDIX_RE.search(text):
            continue
        heading = _is_heading(child, text)
        if heading and (m := ARTICLE_RE.match(text)):
            flush()
            article, section, title, buf = m["num"], "", m["title"].strip(), []
        elif heading and article != "PREAMBLE" and (m := SECTION_RE.match(text)):
            flush()
            section, title, buf = m["num"], m["title"].strip(), []
        else:
            buf.append(text)
    flush()
    return clauses


def parse(xml: str | bytes) -> list[Clause]:
    root = ET.fromstring(xml)
    out: list[Clause] = []
    for appendix, el in _appendices(root):
        out.extend(parse_appendix(appendix, el))
    return out
