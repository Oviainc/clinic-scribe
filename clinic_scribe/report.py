"""Outputs: the dated encounter register (Markdown + JSON) and one
draft file per structured encounter, for one clinic.

Every statement in a draft file carries its transcript line
number. A passage the structuring rules could not place is
listed under flagged passages in the register and in the draft
file, and is never written into the note body. A template field
with no supporting line is listed as missing. Nothing in these
files is estimated or filled in.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from .analyze import ClinicReport, Draft, Outcome
from .model import TemplatePack


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "clinic"


def _when(encounter) -> str:
    if encounter.day is None:
        return "unknown date"
    if encounter.end_time is None:
        return encounter.day.isoformat()
    return f"{encounter.day.isoformat()} {encounter.end_time.strftime('%H:%M')}"


def _signed(encounter) -> str:
    if encounter.signed_at is None:
        return "unsigned"
    return encounter.signed_at.strftime("%Y-%m-%d %H:%M")


def _minutes(encounter) -> str:
    minutes = encounter.minutes_to_signature()
    return f"{minutes} min" if minutes is not None else "unknown"


# --- register -------------------------------------------------------------

def register_dict(report: ClinicReport, run_date: date) -> dict:
    encounters = []
    for outcome in report.outcomes:
        encounter = outcome.encounter
        entry = {
            "encounter_id": encounter.encounter_id,
            "clinician": encounter.clinician,
            "specialty": encounter.specialty,
            "date": encounter.day.isoformat() if encounter.day else None,
            "status": outcome.status,
            "reason": outcome.reason or None,
            "signed_at": (encounter.signed_at.strftime("%Y-%m-%d %H:%M")
                          if encounter.signed_at else None),
            "signed_same_day": encounter.signed_same_day,
            "minutes_to_signature": encounter.minutes_to_signature(),
            "missing_fields": [],
            "unsupported": [],
            "companions": [],
        }
        if outcome.draft is not None:
            entry["missing_fields"] = [
                {"section": s.section_key, "field": s.pack_field.key,
                 "label": s.pack_field.label,
                 "required": s.pack_field.required}
                for s in outcome.draft.missing_fields()
            ]
            entry["unsupported"] = [
                {"line": line.number, "text": line.text}
                for line in outcome.draft.unsupported
            ]
            entry["companions"] = [
                {"kind": c.kind, "generated": c.generated,
                 "reason": c.reason or None}
                for c in outcome.draft.companions
            ]
        encounters.append(entry)
    average = report.minutes_average()
    return {
        "clinic": report.clinic,
        "register_date": run_date.isoformat(),
        "encounters_recorded": report.recorded(),
        "refused_no_consent": report.refused(),
        "drafts_produced": report.drafts_produced(),
        "signed": report.signed(),
        "signed_same_day": report.signed_same_day(),
        "same_day_signature_rate": report.same_day_rate(),
        "minutes_to_signature": report.minutes_list(),
        "minutes_to_signature_average": average,
        "flagged_passages": report.unsupported_total(),
        "missing_fields": report.missing_total(),
        "encounters": encounters,
        "signature_chases": [
            {"encounter_id": c.encounter.encounter_id,
             "clinician": c.encounter.clinician,
             "stage": c.stage, "stage_label": c.stage_label,
             "days_open": c.days_open}
            for c in report.chases
        ],
    }


def register_markdown(report: ClinicReport, run_date: date) -> str:
    data = register_dict(report, run_date)
    lines = [
        f"# Encounter register: {report.clinic}",
        f"Dated: {run_date.isoformat()} · Encounters recorded: "
        f"{data['encounters_recorded']} · Drafts produced: "
        f"{data['drafts_produced']} · Refused (no consent): "
        f"{data['refused_no_consent']}",
        "",
        "## Summary",
        f"- Signed: {data['signed']} of {data['drafts_produced']} "
        f"draft(s); signed on the encounter date: "
        f"{data['signed_same_day']} "
        f"(same-day signature rate {data['same_day_signature_rate']:.0%} "
        f"of drafts produced)",
    ]
    if data["minutes_to_signature"]:
        lines.append(
            f"- Minutes from encounter end to signature: "
            f"{', '.join(str(m) for m in data['minutes_to_signature'])} "
            f"(average {data['minutes_to_signature_average']})")
    lines.append(
        f"- Flagged passages (unsupported by the structuring rules): "
        f"{data['flagged_passages']} · Template fields missing: "
        f"{data['missing_fields']}")
    lines += ["", "## Encounters",
              "| Encounter | Clinician | Specialty | Date | Status | "
              "Signed | End to signature |",
              "|---|---|---|---|---|---|---|"]
    for outcome in report.outcomes:
        encounter = outcome.encounter
        lines.append(
            f"| {encounter.encounter_id} | {encounter.clinician} | "
            f"{encounter.specialty} | {_when(encounter)} | "
            f"{outcome.status} | {_signed(encounter)} | "
            f"{_minutes(encounter)} |")
    refused = report.outcomes_of("refused")
    if refused:
        lines += ["", "## Refused: no consent recorded"]
        lines += [
            f"- {o.encounter.encounter_id} "
            f"({o.encounter.clinician}, {_when(o.encounter)}): "
            f"{o.reason}. The encounter was not structured."
            for o in refused
        ]
    other = [o for o in report.outcomes
             if o.status in ("no_pack", "transcript_unavailable")]
    if other:
        lines += ["", "## Not structured"]
        lines += [f"- {o.encounter.encounter_id}: {o.reason}"
                  for o in other]
    flagged = [(o, line) for o in report.outcomes if o.draft is not None
               for line in o.draft.unsupported]
    if flagged:
        lines += ["", "## Flagged passages"]
        lines += [
            f"- {o.encounter.encounter_id}, transcript line "
            f"{line.number}: \"{line.text}\" could not be placed in "
            f"any template section and stays out of the draft."
            for o, line in flagged
        ]
    missing = [(o, s) for o in report.outcomes if o.draft is not None
               for s in o.draft.missing_fields()]
    if missing:
        lines += ["", "## Missing template fields"]
        lines += [
            f"- {o.encounter.encounter_id}, section {s.section_key}: "
            f"{s.pack_field.label}"
            f"{' (required)' if s.pack_field.required else ''} has no "
            f"supporting line in the transcript."
            for o, s in missing
        ]
    if report.chases:
        lines += ["", "## Signature chases",
                  "| Encounter | Clinician | Days open | Stage |",
                  "|---|---|---|---|"]
        for chase in report.chases:
            days = (f"{chase.days_open}" if chase.days_open is not None
                    else "unknown")
            lines.append(
                f"| {chase.encounter.encounter_id} | "
                f"{chase.encounter.clinician} | {days} | "
                f"{chase.stage_label} |")
    lines += ["",
              "Register rule: every statement in a draft traces to a "
              "numbered transcript line. A passage the rules cannot "
              "place is flagged, never written into the note. A field "
              "with no supporting line is listed as missing, never "
              "filled in. An encounter with no consent recorded is "
              "refused before its transcript is opened. The clinician "
              "reviews, edits and signs every note; diagnosis and "
              "treatment stay with the clinician."]
    return "\n".join(lines) + "\n"


# --- draft files ----------------------------------------------------------

def draft_markdown(draft: Draft, pack: TemplatePack | None) -> str:
    encounter = draft.encounter
    lines = [
        f"# Draft note: {encounter.encounter_id}",
        f"Clinic: {encounter.clinic} · Clinician: "
        f"{encounter.clinician} · Specialty: {encounter.specialty} · "
        f"Encounter: {_when(encounter)} · Status: "
        f"{_signed(encounter)} · Template pack: {draft.pack_name}",
        "",
        "Draft for clinician review. Every statement carries the "
        "number of the transcript line that supports it. The "
        "clinician reviews, edits and signs the note; nothing here "
        "is a signed record until that signature lands.",
    ]
    section_order = ([s.key for s in pack.sections] if pack is not None
                     else list(draft.sections))
    titles = ({s.key: s.title for s in pack.sections} if pack is not None
              else {})
    for key in section_order:
        placed = draft.sections.get(key, [])
        lines += ["", f"## {titles.get(key, key)}"]
        if placed:
            lines += [f"- {line.text} (line {line.number})"
                      for line in placed]
        else:
            lines.append("- No supported statement in the transcript.")
    lines += ["", "## Template fields"]
    for status in draft.field_status:
        if status.missing:
            lines.append(
                f"- {status.pack_field.label} "
                f"({status.section_key}): MISSING, flagged for the "
                f"clinician, never filled in")
        else:
            refs = ", ".join(str(n) for n in status.supported_by)
            lines.append(
                f"- {status.pack_field.label} "
                f"({status.section_key}): supported by line(s) {refs}")
    if draft.unsupported:
        lines += ["", "## Flagged passages, kept out of the note"]
        lines += [
            f"- Line {line.number}: \"{line.text}\" could not be "
            f"placed by the pack rules."
            for line in draft.unsupported
        ]
    generated = [c for c in draft.companions if c.generated]
    skipped = [c for c in draft.companions if not c.generated]
    if generated:
        lines += ["", "## Companion drafts"]
        for companion in generated:
            lines += ["", f"### {companion.title} (draft)"]
            lines += [f"- {line.text} (line {line.number})"
                      for line in companion.lines]
    if skipped:
        lines += ["", "## Companion documents not generated"]
        lines += [f"- {c.title}: {c.reason}" for c in skipped]
    return "\n".join(lines) + "\n"


def write_outputs(report: ClinicReport, packs: dict[str, TemplatePack],
                  out_dir: Path, run_date: date) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = slugify(report.clinic)
    stamp = run_date.isoformat()
    paths = []
    md = out_dir / f"register-{slug}-{stamp}.md"
    md.write_text(register_markdown(report, run_date), encoding="utf-8")
    paths.append(md)
    js = out_dir / f"register-{slug}-{stamp}.json"
    js.write_text(json.dumps(register_dict(report, run_date), indent=2,
                             ensure_ascii=False), encoding="utf-8")
    paths.append(js)
    for outcome in report.outcomes:
        if outcome.draft is None:
            continue
        pack = packs.get(outcome.encounter.specialty.strip().lower())
        draft_path = out_dir / (
            f"draft-{slugify(outcome.encounter.encounter_id)}-{stamp}.md")
        draft_path.write_text(draft_markdown(outcome.draft, pack),
                              encoding="utf-8")
        paths.append(draft_path)
    return paths
