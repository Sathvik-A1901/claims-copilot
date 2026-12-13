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


def _heading_level(el: ET.Element) -> int | None:
    """1 = article, 2 = section, 3+ = lower; None if the tag carries no level."""
    tag = el.tag
    if tag == "HD":
        tag = el.get("SOURCE", "HD")
    if tag in {"HD1", "HD2", "HD3"}:
        return int(tag[-1])
    return None


def _inline_heading(el: ET.Element, text: str) -> tuple[str, str] | None:
    """A paragraph that is a heading: an emphasised run covering the whole paragraph
    (returns (heading, "")), or "J. <I>Requirements in Case of Loss.</I> body..."
    (returns ("J. Requirements in Case of Loss", "body..."))."""
    if el.tag != "P":
        return None
    emph = next((c for c in el if c.tag in {"E", "I"}), None)
    if emph is None:
        return None
    emph_text = _text(emph)
    if emph_text == text:
        return text, ""
    lead = re.sub(r"\s+", " ", el.text or "").strip()
    if re.fullmatch(r"[A-Z]\.", lead) and emph_text:
        rest = text[len(lead) :].strip()
        rest = rest[len(emph_text) :].strip() if rest.startswith(emph_text) else rest
        return f"{lead} {emph_text.rstrip('.')}", rest
    return None


def _emph_ends_sentence(el: ET.Element) -> bool:
    emph = next((c for c in el if c.tag in {"E", "I"}), None)
    return emph is not None and _text(emph).endswith(".")


def _next_letter(section: str) -> str:
    return "A" if not section else chr(ord(section) + 1)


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
        level = _heading_level(child)
        inline = None if level is not None or child.tag != "P" else _inline_heading(child, text)
        # "B. <I>Flood,</I> as used in this policy..." is a defined term, not a heading:
        # an inline heading must end in a period and continue the A, B, C... run.
        if (
            inline
            and inline[1]
            and not (inline[0][0] == _next_letter(section) and _emph_ends_sentence(child))
        ):
            inline = None
        is_heading = level is not None or child.tag in HEADING_TAGS or inline is not None
        head, body = inline if inline else (text, "")
        art = ARTICLE_RE.match(head) if is_heading else None
        sec = SECTION_RE.match(head) if is_heading and article != "PREAMBLE" else None
        # I, V and X read as both a roman article and a section letter. The tag level
        # decides when there is one; otherwise a letter that continues the current
        # article's A, B, C... run is a section.
        if art and sec:
            if level is not None:
                art, sec = (art, None) if level == 1 else (None, sec)
            elif sec["num"] == _next_letter(section):
                art = None
            else:
                sec = None
        if art:
            flush()
            article, section, title, buf = art["num"], "", art["title"].strip(), []
        elif sec:
            flush()
            section, title, buf = sec["num"], sec["title"].strip().rstrip("."), []
        else:
            buf.append(text)
            continue
        if body:
            buf.append(body)
    flush()
    return clauses


def parse(xml: str | bytes) -> list[Clause]:
    root = ET.fromstring(xml)
    out: list[Clause] = []
    for appendix, el in _appendices(root):
        out.extend(parse_appendix(appendix, el))
    return out
