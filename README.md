# Clinic Scribe: Rencontre Notée sur Place

![Clinic Scribe: Rencontre Notée sur Place](docs/banner.svg)

An on-premise structuring and register layer for clinical
encounter notes. Transcript text goes in; a structured draft note
and a dated register come out. The build runs entirely on local
hardware with the Python standard library alone: no audio leaves
the building because no audio enters the build at all, and no
network call is made anywhere.

## What it does

- Reads an encounters CSV, one template pack per specialty, and
  the transcript text file named by each row.
- Refuses any encounter whose row records no consent. The refusal
  happens before the transcript file is opened, and the register
  names the refused encounter.
- Structures each transcript into the template pack's sections
  (history, examination, assessment, plan, or the pack's own set)
  using the pack's heading and keyword rules, in French and
  English, accents included.
- Traces every draft statement to the transcript line that
  supports it. A passage no rule can place is flagged as
  unsupported and kept out of the note. A template field with no
  supporting line is listed as missing. Flagged, never filled in.
- Drafts the companion documents the pack calls for (referral
  letter, prescription renewal summary, patient instructions),
  and only from supported content. A companion with no supported
  content is recorded as not generated, with the reason.
- Stages a signature chase for every unsigned draft against the
  run date: same-day reminder, next-day reminder, escalation.
- Writes a dated register per clinic, in Markdown and JSON:
  encounters recorded, refusals, drafts produced, minutes from
  encounter end to signature where both times exist, flagged
  passages, missing fields, and the same-day signature rate.

## How to run

```bash
cd clinic-scribe
python -m clinic_scribe samples/encounters-sample.csv \
    --packs samples/packs \
    --transcripts samples/transcripts \
    --out out --today 2026-12-13
python -m unittest discover -s tests -v
```

`--packs` takes one pack JSON file or a directory of them, keyed
by specialty. `--today` fixes the reference date for the chase
staging; without it, the real current date is used.

## Inputs

Encounters CSV columns: `encounter_id, clinic, clinician,
specialty, date, end_time, consent_recorded, transcript_ref,
signed_time`. Consent reads as recorded only for yes, oui, true,
1, y or o. `signed_time` stays blank while a note is unsigned, then
holds a datetime (`2026-12-12 11:08`) or a bare time read against
the encounter date.

A template pack is a JSON file naming its specialty, its sections
with headings and keywords in any mix of French and English, the
fields each section must hold with their own keywords and a
required flag, and the companion documents the pack calls for.
Two fictional packs ship in `samples/packs/` (general medicine,
physiotherapy). All sample clinics, clinicians and transcripts
are fictional.

## Honest limits

- Transcript text is the input. This build captures no audio and
  transcribes nothing. Transcription is the named later layer:
  local speech recognition on the clinic's own hardware, with
  GPU acceleration where the clinic has it. Nothing in this
  build fakes that step.
- Structuring is rule-based, on the pack's own headings and
  keywords. No clinical model is involved. A heading-started run
  holds until the next heading; a keyword-started run yields to
  a line that scores strictly higher for another section.
  Dictation that follows neither pattern lands in the flagged
  list for a human to place.
- Field support is keyword evidence, not clinical judgement. A
  field can read as supported on a thin line, and a real finding
  phrased outside the pack's keywords reads as missing. The pack
  is per-clinic configuration, tuned at onboarding.
- The clinician reviews, edits and signs every note. Diagnosis
  and treatment stay with the clinician, never with the machine.
  An unsigned draft is a draft, not a record.
- One CSV, local files, a single run. No accounts, no scheduling,
  no live feed from any clinic system.
