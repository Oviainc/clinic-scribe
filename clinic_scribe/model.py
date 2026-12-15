"""Encounter records and template packs: CSV and JSON in, typed
objects out. Pure stdlib.

Encounters CSV columns (header row required):

    encounter_id, clinic, clinician, specialty, date, end_time,
    consent_recorded, transcript_ref, signed_time

- date is YYYY-MM-DD and end_time is HH:MM (24-hour clock).
- consent_recorded reads as consent on file only for yes, oui,
  true or 1 (case-insensitive). Anything else, blank included,
  reads as no consent on file, and the encounter is refused.
- signed_time stays blank while the note is unsigned. Once signed
  it holds a full datetime (YYYY-MM-DD HH:MM) or a bare time
  (HH:MM) read against the encounter date.
- transcript_ref names a text file inside the transcripts
  directory handed to the CLI.

No-invention rule, same discipline as the other register tools:
a field the CSV leaves blank stays None on the record. The
transcript text itself is never loaded here. Analysis asks for
it through a loader callable, so the consent gate can refuse an
encounter before its transcript file is ever opened.

A template pack is a JSON file:

    {"pack": "general-medicine", "specialty": "general medicine",
     "sections": [{"key": "history", "title": "History",
                   "headings": ["history", "histoire"],
                   "keywords": ["reports", "depuis"],
                   "fields": [{"key": "allergies",
                               "label": "Allergies",
                               "required": true,
                               "keywords": ["allerg"]}]}],
     "companions": ["referral_letter", "patient_instructions"]}

Headings and keywords are the pack's own structuring rules.
Matching is case-insensitive and accent-insensitive, so a French
heading matches an English keyword list and the reverse.
"""

from __future__ import annotations

import csv
import json
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path

REQUIRED_COLUMNS = [
    "encounter_id", "clinic", "clinician", "specialty", "date",
    "end_time", "consent_recorded", "transcript_ref", "signed_time",
]

CONSENT_YES = {"yes", "oui", "true", "1", "y", "o"}


def _clean(value: str | None) -> str:
    return (value or "").strip()


def normalize(text: str | None) -> str:
    """Lowercase, accent-stripped form used for every match."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in decomposed
                       if not unicodedata.combining(ch))
    return stripped.lower()


# --- template packs -------------------------------------------------------

@dataclass
class PackField:
    key: str
    label: str
    required: bool = False
    keywords: tuple[str, ...] = ()


@dataclass
class PackSection:
    key: str
    title: str
    headings: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    fields: list[PackField] = field(default_factory=list)


@dataclass
class TemplatePack:
    name: str
    specialty: str
    sections: list[PackSection] = field(default_factory=list)
    companions: list[str] = field(default_factory=list)

    def section(self, key: str) -> PackSection | None:
        for section in self.sections:
            if section.key == key:
                return section
        return None


def _pack_field(raw: dict) -> PackField:
    return PackField(
        key=_clean(raw.get("key")),
        label=_clean(raw.get("label")) or _clean(raw.get("key")),
        required=bool(raw.get("required", False)),
        keywords=tuple(_clean(k) for k in raw.get("keywords", []) if _clean(k)),
    )


def _pack_section(raw: dict) -> PackSection:
    return PackSection(
        key=_clean(raw.get("key")),
        title=_clean(raw.get("title")) or _clean(raw.get("key")),
        headings=tuple(_clean(h) for h in raw.get("headings", []) if _clean(h)),
        keywords=tuple(_clean(k) for k in raw.get("keywords", []) if _clean(k)),
        fields=[_pack_field(f) for f in raw.get("fields", [])],
    )


def load_pack(path: Path) -> TemplatePack:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    pack = TemplatePack(
        name=_clean(data.get("pack")) or path.stem,
        specialty=_clean(data.get("specialty")),
        sections=[_pack_section(s) for s in data.get("sections", [])],
        companions=[_clean(c) for c in data.get("companions", []) if _clean(c)],
    )
    if not pack.specialty or not pack.sections:
        raise ValueError(
            f"{path.name}: a pack needs a specialty and at least one section")
    return pack


def load_packs(path: Path) -> dict[str, TemplatePack]:
    """One pack file, or every .json pack in a directory, keyed by
    the pack's specialty in lowercase."""
    files = [path] if path.is_file() else sorted(path.glob("*.json"))
    packs: dict[str, TemplatePack] = {}
    for file in files:
        pack = load_pack(file)
        packs[pack.specialty.strip().lower()] = pack
    if not packs:
        raise ValueError(f"no template pack found at {path}")
    return packs


# --- encounters -----------------------------------------------------------

@dataclass
class Encounter:
    encounter_id: str
    clinic: str
    clinician: str
    specialty: str
    day: date | None = None
    end_time: time | None = None
    consent_recorded: bool = False
    transcript_ref: str = ""
    signed_at: datetime | None = None

    @property
    def end_at(self) -> datetime | None:
        if self.day is None or self.end_time is None:
            return None
        return datetime.combine(self.day, self.end_time)

    @property
    def signed_same_day(self) -> bool:
        return (self.signed_at is not None and self.day is not None
                and self.signed_at.date() == self.day)

    def minutes_to_signature(self) -> int | None:
        """Minutes from encounter end to signature, or None when
        either time is missing from the input."""
        end = self.end_at
        if end is None or self.signed_at is None:
            return None
        return int((self.signed_at - end).total_seconds() // 60)


def _date_or_none(value: str | None) -> date | None:
    raw = _clean(value)
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _time_or_none(value: str | None) -> time | None:
    raw = _clean(value)
    if not raw:
        return None
    try:
        return time.fromisoformat(raw)
    except ValueError:
        return None


def _signed_or_none(value: str | None, day: date | None) -> datetime | None:
    raw = _clean(value)
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        pass
    bare = _time_or_none(raw)
    if bare is not None and day is not None:
        return datetime.combine(day, bare)
    return None


def encounter_from_row(row: dict) -> Encounter:
    day = _date_or_none(row.get("date"))
    return Encounter(
        encounter_id=_clean(row.get("encounter_id")),
        clinic=_clean(row.get("clinic")),
        clinician=_clean(row.get("clinician")),
        specialty=_clean(row.get("specialty")),
        day=day,
        end_time=_time_or_none(row.get("end_time")),
        consent_recorded=_clean(row.get("consent_recorded")).lower()
        in CONSENT_YES,
        transcript_ref=_clean(row.get("transcript_ref")),
        signed_at=_signed_or_none(row.get("signed_time"), day),
    )


def load_encounters(path: Path) -> list[Encounter]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in REQUIRED_COLUMNS
                   if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(
                f"{path.name}: missing required column(s): "
                f"{', '.join(missing)}")
        return [encounter_from_row(row) for row in reader
                if any(row.values())]
