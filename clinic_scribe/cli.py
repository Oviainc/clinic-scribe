"""CLI: an encounters CSV, template packs and transcript files in,
one dated register plus one draft file per encounter out, per
clinic.

    python -m clinic_scribe encounters.csv --packs packs/ \
        --transcripts transcripts/ --out ./out --today 2026-12-13

--packs takes one pack JSON file or a directory of them.
--transcripts is the directory the CSV's transcript_ref column
points into. --today fixes the reference date for the signature
chase staging (default: the real current date). Local only:
nothing is sent anywhere, and no audio is captured or transcribed
by this build; transcript text is the input.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from .analyze import analyze_clinic
from .model import load_encounters, load_packs
from .report import write_outputs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="clinic_scribe")
    ap.add_argument("encounters_csv",
                    help="CSV of encounters (see README for format)")
    ap.add_argument("--packs", required=True,
                    help="template pack JSON file, or a directory of them")
    ap.add_argument("--transcripts", required=True,
                    help="directory holding the transcript text files")
    ap.add_argument("--out", default="clinic-scribe-out",
                    help="output directory for registers and drafts")
    ap.add_argument("--today", default=None,
                    help="reference date YYYY-MM-DD (default: today)")
    args = ap.parse_args(argv)

    if args.today:
        try:
            today = date.fromisoformat(args.today)
        except ValueError:
            print(f"invalid --today date: {args.today}", file=sys.stderr)
            return 2
    else:
        today = date.today()

    try:
        encounters = load_encounters(Path(args.encounters_csv))
        packs = load_packs(Path(args.packs))
    except (OSError, ValueError) as exc:
        print(f"cannot read input: {exc}", file=sys.stderr)
        return 2
    if not encounters:
        print("no encounters in input", file=sys.stderr)
        return 2

    base = Path(args.transcripts)

    def loader(ref: str) -> str:
        return (base / ref).read_text(encoding="utf-8-sig")

    by_clinic: dict[str, list] = {}
    for encounter in encounters:
        by_clinic.setdefault(encounter.clinic, []).append(encounter)

    out_dir = Path(args.out)
    for clinic, clinic_encounters in sorted(by_clinic.items()):
        report = analyze_clinic(clinic, clinic_encounters, packs,
                                loader, today)
        write_outputs(report, packs, out_dir, today)
        print(f"{clinic}: {report.recorded()} encounter(s) recorded, "
              f"{report.drafts_produced()} draft(s) produced, "
              f"{report.refused()} refused (no consent), "
              f"{len(report.chases)} signature chase(s) -> {out_dir}")
    return 0
