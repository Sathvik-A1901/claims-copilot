"""Document extraction agent: PDF -> typed fields with a confidence per field.

1. Text: the PDF's text layer (pypdf). A page with no text layer is a scan and goes
   to OCR (rapidocr, optional extra `ocr`); without OCR its fields come back missing
   with confidence 0, which routes the claim to a human.
2. Sanitise: instruction-like sentences are removed and flagged before parsing.
3. Parse: label anchors (both known label sets), then prose anchors, each followed by
   a typed value parser. No model is needed for the synthetic layouts; an LLM pass can
   fill gaps for documents we did not author.
4. Validate with the Pydantic model for the document type.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError
from pypdf import PdfReader

from agents.sanitize import strip_instructions
from ingest.derive import PolicyForm
from synth.render import FORM_NAMES, LABELS
from synth.schemas import DOC_MODELS

MONEY = re.compile(r"^\s*(?:USD[\s.]*|\$)?\s*(-?[\dOl,]+(?:\.\d{1,2})?)")
DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%B %d, %Y")
DATE = re.compile(r"^\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4}|[A-Z][a-z]+\s?\d{1,2},\s?\d{4})")
FORM_BY_NAME = {v.lower(): PolicyForm(k) for k, v in FORM_NAMES.items()}

# prose anchors: (anchor phrase, terminator phrase for string values). Phrases are matched
# with optional whitespace between characters, because OCR often drops spaces.
PROSE: dict[str, list[tuple[str, str | None]]] = {
    "insured_name": [("confirms that", "is insured under policy")],
    "property_address": [("for the property at", ". The policy runs")],
    "policy_form": [("written on the", ", for the property")],
    "policy_start": [("runs from", None)],
    "policy_end": [("through", None)],
    "building_coverage": [("building is insured for", None)],
    "contents_coverage": [("contents for", None)],
    "building_deductible": [("building deductible of", None)],
    "contents_deductible": [("contents deductible of", None)],
    "flood_zone": [("flood zone", ".")],
    "date_of_loss": [("loss of", None)],
    "cause_of_loss": [("cause of loss was", ", with water")],
    "water_depth_inches": [("depth of", None)],
    "building_damage": [("building damage at", None)],
    "contents_damage": [("contents damage at", None)],
    "building_claimed": [("insured claims", None)],
    "contents_claimed": [("for the building and", None)],
    "signed_on": [("Signed on", None)],
}


def loose(phrase: str) -> str:
    """Regex for a literal phrase with optional whitespace between all characters."""
    return r"\s*".join(re.escape(c) for c in phrase.replace(" ", ""))


ID_PATTERNS = {"policy_number": r"FLD\d{9}(?!\d)", "claim_number": r"CLM-\d{4}-\d{6}(?!\d)"}

LABEL_CONF, PROSE_CONF, ID_CONF = 0.95, 0.85, 0.9


@dataclass
class Extraction:
    doc_type: str
    fields: dict[str, Any]
    confidence: dict[str, float]
    injection_suspected: bool = False
    used_ocr: bool = False
    errors: list[str] = field(default_factory=list)
    notes: str = ""  # free-text adjuster notes, instructions already stripped

    @property
    def min_confidence(self) -> float:
        """Lowest confidence over fields that must be present. An optional field the
        document leaves blank (e.g. no flood zone) is not a reason for review."""
        spec = DOC_MODELS[self.doc_type].model_fields
        scored = [
            c
            for k, c in self.confidence.items()
            if spec[k].is_required() or self.fields.get(k) is not None
        ]
        return min(scored, default=0.0)

    def model(self) -> BaseModel | None:
        try:
            return DOC_MODELS[self.doc_type].model_validate(self.fields)
        except ValidationError as e:
            self.errors.append(str(e))
            return None


def pdf_text(path: Path) -> tuple[str, bool]:
    text = "\n".join(p.extract_text() or "" for p in PdfReader(path).pages)
    if text.strip():
        return text, False
    return ocr_text(path), True


def ocr_text(path: Path) -> str:
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]
    except ImportError:
        return ""
    import subprocess
    import tempfile

    engine = RapidOCR()
    lines: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", "200", "-png", str(path), f"{tmp}/p"], check=True)
        for img in sorted(Path(tmp).glob("p*.png")):
            result, _ = engine(str(img))
            lines += [r[1] for r in result or []]
    return "\n".join(lines)


def _parse(kind: type, raw: str) -> Any:
    raw = raw.strip()
    if kind is int:
        if raw.upper().startswith("N/A"):
            return None
        m = MONEY.match(raw)
        if not m:
            return None
        digits = m.group(1).replace(",", "").replace("O", "0").replace("l", "1")
        return int(round(float(digits))) if re.fullmatch(r"-?\d+(\.\d+)?", digits) else None
    if kind is date:
        m = DATE.match(raw)
        if not m:
            return None
        token = re.sub(r"^([A-Z][a-z]+)\s?(\d{1,2}),\s?(\d{4})$", r"\1 \2, \3", m.group(1))
        for fmt in DATE_FORMATS:
            try:
                return datetime.strptime(token, fmt).date()
            except ValueError:
                continue
        return None
    if kind is PolicyForm:
        key = re.sub(r"\s+", "", raw.rstrip(".").lower())
        return next(
            (f for name, f in FORM_BY_NAME.items() if key.startswith(name.replace(" ", ""))), None
        )
    value = raw.rstrip(".").strip()
    return None if not value or value.upper() == "N/A" else value


def _kinds(doc_type: str) -> dict[str, type]:
    out: dict[str, type] = {}
    for name, f in DOC_MODELS[doc_type].model_fields.items():
        ann = f.annotation
        for k in (PolicyForm, date, int, str):
            if ann is k or (hasattr(ann, "__args__") and k in getattr(ann, "__args__", ())):
                out[name] = k
                break
    return out


def extract_text(doc_type: str, text: str, used_ocr: bool = False) -> Extraction:
    clean, injected = strip_instructions(text)
    injected = injected or strip_instructions(re.sub(r"\s+", " ", text))[1]
    lines = [ln.strip() for ln in text.splitlines()]
    flat = re.sub(r"\s+", " ", clean)
    fields: dict[str, Any] = {}
    conf: dict[str, float] = {}
    for name, kind in _kinds(doc_type).items():
        if name in ID_PATTERNS and (m := re.search(ID_PATTERNS[name], flat)):
            fields[name], conf[name] = m.group(0), ID_CONF
            continue
        labels = {LABELS[layout][name] for layout in LABELS if name in LABELS[layout]}
        found = False
        for ln in lines:
            for lab in sorted(labels, key=len, reverse=True):
                if lm := re.match(loose(lab), ln, flags=re.I):
                    rest = ln[lm.end() :].lstrip(" :")
                    if (v := _parse(kind, rest)) is not None or rest.upper().startswith("N/A"):
                        fields[name], conf[name], found = v, LABEL_CONF, True
                        break
            if found:
                break
        if found:
            continue
        for anchor, term in PROSE.get(name, []):
            for m in re.finditer(loose(anchor), flat, flags=re.I):
                tail = flat[m.end() :]
                if term and kind in (str, PolicyForm):
                    pat = r"\.(\s|$)" if term == "." else loose(term)
                    t = re.search(pat, tail, flags=re.I)
                    tail = tail[: t.start()] if t else tail
                if (v := _parse(kind, tail)) is not None:
                    fields[name], conf[name], found = v, PROSE_CONF, True
                    break
            if found:
                break
        if not found:
            fields[name], conf[name] = None, 0.0
    m = re.search(loose("Adjuster notes") + r"\s*:", text, flags=re.I)
    notes = ""
    if m:
        # collapse first: PDF line breaks can split an injected sentence across lines
        notes = strip_instructions(re.sub(r"\s+", " ", text[m.end() :]))[0].strip()
    return Extraction(doc_type, fields, conf, injected, used_ocr, notes=notes)


def extract(doc_type: str, pdf: Path) -> Extraction:
    text, used_ocr = pdf_text(pdf)
    return extract_text(doc_type, text, used_ocr)
