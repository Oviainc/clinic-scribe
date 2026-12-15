import sys
import unittest
from datetime import date, datetime, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clinic_scribe.analyze import (analyze_clinic, analyze_encounter,
                                   structure_transcript)
from clinic_scribe.model import (Encounter, PackField, PackSection,
                                 TemplatePack, load_encounters, load_packs)
from clinic_scribe.report import draft_markdown, register_dict

TODAY = date(2026, 12, 13)
ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"


def make_pack(companions=("referral_letter", "renewal_summary",
                          "patient_instructions")) -> TemplatePack:
    return TemplatePack(
        name="test-pack",
        specialty="general medicine",
        sections=[
            PackSection(
                key="history", title="History",
                headings=("history", "histoire"),
                keywords=("reports", "se plaint", "since", "depuis"),
                fields=[
                    PackField("chief_complaint", "Chief complaint", True,
                              ("reports", "se plaint")),
                    PackField("allergies", "Allergies", True, ("allerg",)),
                ]),
            PackSection(
                key="assessment", title="Assessment",
                headings=("assessment", "évaluation"),
                keywords=("assessment", "probab"),
                fields=[
                    PackField("assessment_summary", "Assessment summary",
                              True, ("assessment", "probab")),
                ]),
            PackSection(
                key="plan", title="Plan",
                headings=("plan",),
                keywords=("prescribe", "ordonnance", "rest"),
                fields=[
                    PackField("treatment", "Treatment", True,
                              ("prescribe", "ordonnance")),
                ]),
        ],
        companions=list(companions),
    )


def make_encounter(**overrides) -> Encounter:
    base = dict(encounter_id="T-1", clinic="Clinic", clinician="Dr Test",
                specialty="general medicine", day=date(2026, 12, 12),
                end_time=time(10, 0), consent_recorded=True,
                transcript_ref="t.txt", signed_at=None)
    base.update(overrides)
    return Encounter(**base)


def dict_loader(mapping, calls=None):
    def loader(ref):
        if calls is not None:
            calls.append(ref)
        return mapping[ref]
    return loader


class StructuringTests(unittest.TestCase):

    def test_heading_structuring_french(self):
        lines = [
            "Histoire",
            "Le patient se plaint de toux depuis cinq jours.",
            "Aucune allergie connue.",
            "Évaluation",
            "Évaluation: bronchite probable.",
            "Plan",
            "Ordonnance: sirop le soir.",
        ]
        draft = structure_transcript(lines, make_pack())
        self.assertEqual([line.number for line in draft.sections["history"]],
                         [2, 3])
        self.assertEqual(draft.sections["assessment"][0].text,
                         "bronchite probable.")
        self.assertEqual(draft.sections["assessment"][0].number, 5)
        self.assertEqual(draft.sections["plan"][0].number, 7)
        self.assertEqual(draft.unsupported, [])
        self.assertEqual(draft.missing_fields(), [])

    def test_keyword_structuring_without_headings(self):
        lines = [
            "Reports knee pain since a fall last week.",
            "No known drug allergies.",
            "Probable strain, fracture unlikely.",
            "Prescribe gel for ten days and rest.",
        ]
        draft = structure_transcript(lines, make_pack())
        self.assertEqual([line.number for line in draft.sections["history"]],
                         [1, 2])
        self.assertEqual([line.number for line in
                          draft.sections["assessment"]], [3])
        self.assertEqual([line.number for line in draft.sections["plan"]],
                         [4])
        self.assertEqual(draft.unsupported, [])

    def test_missing_required_field_flagged_never_filled(self):
        lines = [
            "History",
            "Reports a headache since this morning.",
            "Assessment: probable tension headache.",
            "Plan",
            "Prescribe rest and fluids.",
        ]
        draft = structure_transcript(lines, make_pack())
        missing = {(s.section_key, s.pack_field.key)
                   for s in draft.missing_fields()}
        self.assertIn(("history", "allergies"), missing)
        rendered = draft_markdown(_bind(draft), make_pack())
        self.assertIn("Allergies", rendered)
        self.assertIn("MISSING", rendered)

    def test_unsupported_line_flagged_and_kept_out_of_sections(self):
        coffee = "The coffee machine in the waiting room works again."
        lines = [
            coffee,
            "Reports knee pain since a fall.",
            "No known drug allergies.",
            "Assessment: probable strain.",
            "Plan",
            "Prescribe rest.",
        ]
        draft = structure_transcript(lines, make_pack())
        self.assertEqual([line.text for line in draft.unsupported], [coffee])
        placed_texts = [line.text for line in draft.placed_lines()]
        self.assertNotIn(coffee, placed_texts)

    def test_draft_statements_trace_to_transcript_lines(self):
        lines = [
            "Histoire",
            "Le patient se plaint de toux depuis cinq jours.",
            "Aucune allergie connue.",
            "Évaluation: bronchite probable.",
            "Plan",
            "Ordonnance: sirop le soir.",
        ]
        draft = structure_transcript(lines, make_pack())
        for line in draft.placed_lines():
            self.assertGreaterEqual(line.number, 1)
            self.assertLessEqual(line.number, len(lines))
            self.assertIn(line.text, lines[line.number - 1])


class ConsentGateTests(unittest.TestCase):

    def test_no_consent_refused_and_transcript_never_opened(self):
        calls = []
        encounter = make_encounter(consent_recorded=False)
        outcome = analyze_encounter(
            encounter, {"general medicine": make_pack()},
            dict_loader({"t.txt": "History\nReports pain."}, calls))
        self.assertEqual(outcome.status, "refused")
        self.assertIsNone(outcome.draft)
        self.assertEqual(calls, [])

    def test_blank_consent_reads_as_no_consent(self):
        encounter = make_encounter(consent_recorded=False,
                                   encounter_id="T-blank")
        packs = {"general medicine": make_pack()}
        outcome = analyze_encounter(encounter, packs,
                                    dict_loader({"t.txt": "x"}))
        self.assertEqual(outcome.status, "refused")


class CompanionGatingTests(unittest.TestCase):

    TRANSCRIPT = "\n".join([
        "History",
        "Reports back pain since Monday.",
        "No known drug allergies.",
        "Assessment: probable lumbar strain.",
        "Plan",
        "Prescribe rest for one week.",
        "Refer to physiotherapy if pain persists.",
    ])

    def test_companions_generated_only_from_supported_content(self):
        outcome = analyze_encounter(
            make_encounter(), {"general medicine": make_pack()},
            dict_loader({"t.txt": self.TRANSCRIPT}))
        companions = {c.kind: c for c in outcome.draft.companions}
        self.assertTrue(companions["referral_letter"].generated)
        self.assertTrue(companions["patient_instructions"].generated)
        renewal = companions["renewal_summary"]
        self.assertFalse(renewal.generated)
        self.assertIn("no renewal statement", renewal.reason)

    def test_pack_without_referral_generates_no_referral_letter(self):
        pack = make_pack(companions=("patient_instructions",))
        outcome = analyze_encounter(
            make_encounter(), {"general medicine": pack},
            dict_loader({"t.txt": self.TRANSCRIPT}))
        kinds = [c.kind for c in outcome.draft.companions]
        self.assertEqual(kinds, ["patient_instructions"])
        self.assertTrue(outcome.draft.companions[0].generated)


class ChaseAndRegisterTests(unittest.TestCase):

    def _report(self, encounters, transcripts):
        packs = {"general medicine": make_pack()}
        return analyze_clinic("Clinic", encounters, packs,
                              dict_loader(transcripts), TODAY)

    def test_chase_stages_same_day_next_day_escalation(self):
        transcript = ("History\nReports pain since Monday.\n"
                      "No known drug allergies.\n"
                      "Assessment: probable strain.\n"
                      "Plan\nPrescribe rest.")
        encounters = [
            make_encounter(encounter_id="A", day=date(2026, 12, 13),
                           transcript_ref="a.txt"),
            make_encounter(encounter_id="B", day=date(2026, 12, 12),
                           transcript_ref="b.txt"),
            make_encounter(encounter_id="C", day=date(2026, 12, 10),
                           transcript_ref="c.txt"),
            make_encounter(encounter_id="D", day=date(2026, 12, 9),
                           transcript_ref="d.txt",
                           signed_at=datetime(2026, 12, 9, 12, 0)),
        ]
        mapping = {ref: transcript for ref in
                   ("a.txt", "b.txt", "c.txt", "d.txt")}
        report = self._report(encounters, mapping)
        stages = {c.encounter.encounter_id: c.stage for c in report.chases}
        self.assertEqual(stages, {"A": "same_day", "B": "next_day",
                                  "C": "escalation"})

    def test_register_totals(self):
        transcript = ("History\nReports pain since Monday.\n"
                      "Assessment: probable strain.\n"
                      "Plan\nPrescribe rest.")
        encounters = [
            make_encounter(encounter_id="S1", day=date(2026, 12, 12),
                           end_time=time(10, 0), transcript_ref="s1.txt",
                           signed_at=datetime(2026, 12, 12, 10, 30)),
            make_encounter(encounter_id="S2", day=date(2026, 12, 12),
                           end_time=time(11, 0), transcript_ref="s2.txt",
                           signed_at=datetime(2026, 12, 13, 11, 0)),
            make_encounter(encounter_id="R1", day=date(2026, 12, 13),
                           consent_recorded=False, transcript_ref="r1.txt"),
        ]
        mapping = {ref: transcript for ref in ("s1.txt", "s2.txt")}
        report = self._report(encounters, mapping)
        data = register_dict(report, TODAY)
        self.assertEqual(data["encounters_recorded"], 3)
        self.assertEqual(data["refused_no_consent"], 1)
        self.assertEqual(data["drafts_produced"], 2)
        self.assertEqual(data["signed"], 2)
        self.assertEqual(data["signed_same_day"], 1)
        self.assertEqual(data["same_day_signature_rate"], 0.5)
        self.assertEqual(data["minutes_to_signature"], [30, 1440])
        self.assertEqual(data["minutes_to_signature_average"], 735.0)
        # allergies never appears in the transcript: flagged missing twice
        self.assertEqual(data["missing_fields"], 2)
        self.assertEqual(data["signature_chases"], [])

    def test_fully_signed_clean_book_produces_zero_chases(self):
        transcript = ("History\nReports pain since Monday.\n"
                      "No known drug allergies.\n"
                      "Assessment: probable strain.\n"
                      "Plan\nPrescribe rest.")
        encounters = [
            make_encounter(encounter_id="F1", transcript_ref="f1.txt",
                           signed_at=datetime(2026, 12, 12, 10, 45)),
            make_encounter(encounter_id="F2", transcript_ref="f2.txt",
                           signed_at=datetime(2026, 12, 12, 11, 15)),
        ]
        report = self._report(encounters,
                              {"f1.txt": transcript, "f2.txt": transcript})
        self.assertEqual(report.chases, [])
        self.assertEqual(report.refused(), 0)
        self.assertEqual(report.same_day_rate(), 1.0)
        self.assertEqual(report.missing_total(), 0)
        self.assertEqual(report.unsupported_total(), 0)


class SampleBookTests(unittest.TestCase):
    """The shipped fictional demo book, end to end."""

    def setUp(self):
        self.encounters = load_encounters(SAMPLES / "encounters-sample.csv")
        self.packs = load_packs(SAMPLES / "packs")
        base = SAMPLES / "transcripts"

        def loader(ref):
            return (base / ref).read_text(encoding="utf-8-sig")

        self.loader = loader

    def _clinic(self, name):
        rows = [e for e in self.encounters if e.clinic == name]
        return analyze_clinic(name, rows, self.packs, self.loader, TODAY)

    def test_general_clinic_totals(self):
        report = self._clinic("Clinique Boréale Santé")
        self.assertEqual(report.recorded(), 6)
        self.assertEqual(report.refused(), 1)
        self.assertEqual(report.drafts_produced(), 5)
        self.assertEqual(report.signed(), 2)
        self.assertEqual(report.signed_same_day(), 1)
        self.assertEqual(report.same_day_rate(), 0.2)
        self.assertEqual(sorted(report.minutes_list()), [38, 2870])
        stages = sorted(c.stage for c in report.chases)
        self.assertEqual(stages, ["escalation", "next_day", "same_day"])
        self.assertEqual(report.unsupported_total(), 1)

    def test_physio_pack_gates_companions(self):
        report = self._clinic("Centre Physio Boréal")
        self.assertEqual(report.drafts_produced(), 1)
        draft = report.drafts()[0]
        kinds = [c.kind for c in draft.companions]
        self.assertEqual(kinds, ["patient_instructions"])
        self.assertTrue(draft.companions[0].generated)
        self.assertEqual(report.minutes_list(), [25])
        self.assertEqual(report.chases, [])


def _bind(draft):
    draft.encounter = make_encounter()
    return draft


if __name__ == "__main__":
    unittest.main()
