"""Structuring engine: transcript text in, a draft note, flags and
signature chases out.

Consent gate first: an encounter whose row records no consent is
refused before its transcript file is opened. The refusal is
named in the register and nothing from that encounter is ever
structured.

Structuring is rule-based, on the template pack's own rules:

  heading rule: a line that is a pack heading, or opens with a
      pack heading followed by a colon, belongs to that section,
      and so does every line after it until the next heading.
  keyword rule: a line outside any heading run is scored against
      each section's keywords and placed in the best-scoring
      section when at least one keyword matches. A keyword-started
      run is provisional: a later line that scores strictly higher
      for another section moves the run there. A heading-started
      run is authoritative and holds until the next heading.
  no support, no statement: a line no rule can place is flagged
      unsupported and kept out of the draft. Every line placed in
      the draft keeps its transcript line number, so each draft
      statement traces back to the exact line that supports it.

Template fields are checked the same way: a field is supported
only when a placed line in its section carries one of the
field's keywords. A field with no supporting line is listed as
missing. Missing is flagged, never filled in.

Companion documents are drafted only where the pack calls for
them, and only from supported content:

  referral_letter: needs at least one plan line carrying a
      referral keyword; the letter body is that line plus the
      assessment lines as context.
  renewal_summary: needs at least one plan line carrying a
      renewal keyword.
  patient_instructions: needs at least one plan line.

A companion the pack calls for but the transcript cannot support
is recorded as not generated, with the reason, never padded out.

Signature chase staging, counted from the encounter date against
the run date: same_day (the encounter date itself), next_day
(one day open), escalation (two or more days open). Only drafted
and still unsigned encounters are chased.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from .model import Encounter, PackField, TemplatePack, normalize

_HEADING_RE = re.compile(r"^\s*([^:]{2,48}):\s*(.*)$")

COMPANION_TITLES = {
    "referral_letter": "Referral letter",
    "renewal_summary": "Prescription renewal summary",
    "patient_instructions": "Patient instructions",
}
REFERRAL_KEYWORDS = ("refer", "specialist")
RENEWAL_KEYWORDS = ("renew", "renouvel", "refill")

CHASE_LABELS = {
    "same_day": "Same-day reminder",
    "next_day": "Next-day reminder",
    "escalation": "Escalation",
    "undated": "Undated, chase at once",
}


@dataclass
class PlacedLine:
    number: int  # 1-based line number in the transcript file
    text: str  # what the draft prints (the part after any heading)
    source: str = ""  # the full transcript line, used for matching

    def match_text(self) -> str:
        return self.source or self.text


@dataclass
class FieldStatus:
    section_key: str
    pack_field: PackField
    supported_by: list[int] = field(default_factory=list)

    @property
    def missing(self) -> bool:
        return not self.supported_by


@dataclass
class CompanionDraft:
    kind: str
    title: str
    generated: bool
    lines: list[PlacedLine] = field(default_factory=list)
    reason: str = ""  # why not generated, when generated is False


@dataclass
class Draft:
    encounter: Encounter
    pack_name: str
    sections: dict[str, list[PlacedLine]] = field(default_factory=dict)
    field_status: list[FieldStatus] = field(default_factory=list)
    unsupported: list[PlacedLine] = field(default_factory=list)
    companions: list[CompanionDraft] = field(default_factory=list)

    def missing_fields(self) -> list[FieldStatus]:
        return [s for s in self.field_status if s.missing]

    def placed_lines(self) -> list[PlacedLine]:
        out: list[PlacedLine] = []
        for lines in self.sections.values():
            out.extend(lines)
        return out


@dataclass
class Outcome:
    encounter: Encounter
    status: str  # drafted / refused / no_pack / transcript_unavailable
    draft: Draft | None = None
    reason: str = ""


@dataclass
class Chase:
    encounter: Encounter
    stage: str
    stage_label: str
    days_open: int | None


@dataclass
class ClinicReport:
    clinic: str
    outcomes: list[Outcome] = field(default_factory=list)
    chases: list[Chase] = field(default_factory=list)

    def outcomes_of(self, status: str) -> list[Outcome]:
        return [o for o in self.outcomes if o.status == status]

    def drafts(self) -> list[Draft]:
        return [o.draft for o in self.outcomes if o.draft is not None]

    def recorded(self) -> int:
        return len(self.outcomes)

    def refused(self) -> int:
        return len(self.outcomes_of("refused"))

    def drafts_produced(self) -> int:
        return len(self.drafts())

    def signed(self) -> int:
        return sum(1 for d in self.drafts()
                   if d.encounter.signed_at is not None)

    def signed_same_day(self) -> int:
        return sum(1 for d in self.drafts()
                   if d.encounter.signed_same_day)

    def same_day_rate(self) -> float:
        """Share of produced drafts signed on the encounter date."""
        produced = self.drafts_produced()
        if not produced:
            return 0.0
        return round(self.signed_same_day() / produced, 3)

    def minutes_list(self) -> list[int]:
        return [m for m in (d.encounter.minutes_to_signature()
                            for d in self.drafts()) if m is not None]

    def minutes_average(self) -> float | None:
        values = self.minutes_list()
        if not values:
            return None
        return round(sum(values) / len(values), 1)

    def unsupported_total(self) -> int:
        return sum(len(d.unsupported) for d in self.drafts())

    def missing_total(self) -> int:
        return sum(len(d.missing_fields()) for d in self.drafts())


# --- structuring ----------------------------------------------------------

def _alias_map(pack: TemplatePack) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for section in pack.sections:
        for alias in (*section.headings, section.title, section.key):
            aliases.setdefault(normalize(alias), section.key)
    return aliases


def _heading_match(text: str, aliases: dict[str, str]) -> tuple[str, str] | None:
    """(section key, remainder) when the line is a heading or opens
    with one; the remainder is the content after the colon, in the
    line's own words."""
    match = _HEADING_RE.match(text)
    if match and normalize(match.group(1)) in aliases:
        return aliases[normalize(match.group(1))], match.group(2).strip()
    if normalize(text).rstrip(":").strip() in aliases:
        return aliases[normalize(text).rstrip(":").strip()], ""
    return None


def _looks_like_heading(text: str) -> bool:
    """A short line ending in a colon reads as a heading the pack
    does not know; its run cannot be trusted to a section."""
    match = _HEADING_RE.match(text)
    return bool(match and not match.group(2).strip()
                and len(match.group(1).split()) <= 5)


def _section_scores(text: str, pack: TemplatePack) -> dict[str, int]:
    norm = normalize(text)
    return {
        section.key: sum(1 for kw in section.keywords
                         if normalize(kw) and normalize(kw) in norm)
        for section in pack.sections
    }


def _keyword_section(text: str, pack: TemplatePack) -> str | None:
    scores = _section_scores(text, pack)
    best_key, best_score = None, 0
    for section in pack.sections:
        if scores[section.key] > best_score:
            best_key, best_score = section.key, scores[section.key]
    return best_key


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    norm = normalize(text)
    return any(normalize(kw) and normalize(kw) in norm for kw in keywords)


def structure_transcript(lines: list[str], pack: TemplatePack) -> Draft:
    """Place every transcript line, or flag it unsupported. The
    returned draft has encounter set to None; the caller binds it."""
    aliases = _alias_map(pack)
    sections: dict[str, list[PlacedLine]] = {s.key: [] for s in pack.sections}
    unsupported: list[PlacedLine] = []
    current: str | None = None
    current_from_heading = False

    for number, raw in enumerate(lines, start=1):
        text = raw.strip()
        if not text:
            continue
        heading = _heading_match(text, aliases)
        if heading is not None:
            current, remainder = heading
            current_from_heading = True
            if remainder:
                sections[current].append(
                    PlacedLine(number, remainder, source=text))
            continue
        if _looks_like_heading(text):
            unsupported.append(PlacedLine(number, text))
            current = None
            current_from_heading = False
            continue
        if current is not None and current_from_heading:
            sections[current].append(PlacedLine(number, text))
            continue
        if current is not None:
            # Keyword-started run: a line scoring strictly higher
            # for another section moves the run; anything else
            # continues the run, keyword hit or not.
            scores = _section_scores(text, pack)
            challenger = max(scores, key=lambda k: scores[k])
            if (scores[challenger] > scores[current]
                    and scores[challenger] > 0):
                current = challenger
            sections[current].append(PlacedLine(number, text))
            continue
        placed = _keyword_section(text, pack)
        if placed is not None:
            current = placed
            current_from_heading = False
            sections[placed].append(PlacedLine(number, text))
            continue
        unsupported.append(PlacedLine(number, text))

    draft = Draft(encounter=None, pack_name=pack.name, sections=sections,
                  unsupported=unsupported)
    draft.field_status = _field_status(draft, pack)
    draft.companions = _companions(draft, pack)
    return draft


def _field_status(draft: Draft, pack: TemplatePack) -> list[FieldStatus]:
    out: list[FieldStatus] = []
    for section in pack.sections:
        placed = draft.sections.get(section.key, [])
        for pack_field in section.fields:
            supported = [line.number for line in placed
                         if _contains_any(line.match_text(),
                                          pack_field.keywords)]
            out.append(FieldStatus(section.key, pack_field, supported))
    return out


def _companions(draft: Draft, pack: TemplatePack) -> list[CompanionDraft]:
    plan = draft.sections.get("plan", [])
    assessment = draft.sections.get("assessment", [])
    out: list[CompanionDraft] = []
    for kind in pack.companions:
        title = COMPANION_TITLES.get(kind, kind)
        if kind == "referral_letter":
            referral = [line for line in plan
                        if _contains_any(line.match_text(),
                                         REFERRAL_KEYWORDS)]
            if referral:
                out.append(CompanionDraft(
                    kind, title, True, lines=assessment + referral))
            else:
                out.append(CompanionDraft(
                    kind, title, False,
                    reason="no referral statement is supported by the "
                           "transcript"))
        elif kind == "renewal_summary":
            renewal = [line for line in plan
                       if _contains_any(line.match_text(),
                                        RENEWAL_KEYWORDS)]
            if renewal:
                out.append(CompanionDraft(kind, title, True, lines=renewal))
            else:
                out.append(CompanionDraft(
                    kind, title, False,
                    reason="no renewal statement is supported by the "
                           "transcript"))
        elif kind == "patient_instructions":
            if plan:
                out.append(CompanionDraft(kind, title, True, lines=list(plan)))
            else:
                out.append(CompanionDraft(
                    kind, title, False,
                    reason="the plan section holds no supported statement"))
        else:
            out.append(CompanionDraft(
                kind, title, False,
                reason="companion kind not known to this build"))
    return out


# --- per-encounter and per-clinic analysis --------------------------------

def analyze_encounter(encounter: Encounter,
                      packs: dict[str, TemplatePack],
                      loader: Callable[[str], str]) -> Outcome:
    if not encounter.consent_recorded:
        return Outcome(
            encounter, "refused",
            reason="no consent recorded; the transcript was never opened")
    pack = packs.get(encounter.specialty.strip().lower())
    if pack is None:
        return Outcome(
            encounter, "no_pack",
            reason=f"no template pack for specialty "
                   f"'{encounter.specialty}'")
    try:
        text = loader(encounter.transcript_ref)
    except OSError:
        return Outcome(
            encounter, "transcript_unavailable",
            reason=f"transcript file '{encounter.transcript_ref}' "
                   f"could not be read")
    draft = structure_transcript(text.splitlines(), pack)
    draft.encounter = encounter
    return Outcome(encounter, "drafted", draft=draft)


def chase_stage(days_open: int | None) -> tuple[str, str]:
    if days_open is None:
        return "undated", CHASE_LABELS["undated"]
    if days_open <= 0:
        return "same_day", CHASE_LABELS["same_day"]
    if days_open == 1:
        return "next_day", CHASE_LABELS["next_day"]
    return "escalation", CHASE_LABELS["escalation"]


def analyze_clinic(clinic: str, encounters: list[Encounter],
                   packs: dict[str, TemplatePack],
                   loader: Callable[[str], str],
                   today: date) -> ClinicReport:
    report = ClinicReport(clinic=clinic)
    for encounter in encounters:
        report.outcomes.append(analyze_encounter(encounter, packs, loader))
    for outcome in report.outcomes:
        encounter = outcome.encounter
        if outcome.draft is None or encounter.signed_at is not None:
            continue
        days_open = ((today - encounter.day).days
                     if encounter.day is not None else None)
        stage, label = chase_stage(days_open)
        report.chases.append(Chase(encounter, stage, label, days_open))
    report.chases.sort(key=lambda c: (c.encounter.day or date.min,
                                      c.encounter.encounter_id))
    return report
