"""Offline acceptance and fail-closed mutations for the OMS inventory."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import oms_coverage as oms
import oms_coverage_evidence as evidence
import render_oms_coverage as renderer

ROOT = oms.REPO / "tests/fixtures/service-check/root.xsd"
GENERATOR = dict(commit="1" * 40, tree="2" * 40, executable_sha256="3" * 64)
BLOCKER = dict(kind="unsupported_construct", location="Example.Role", diagnostic="unsupported Choice alternatives")
ARCHIVED_INVENTORY = oms.REPO / "docs/evidence/oms-coverage/inventory.json.gz"


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.release = oms.inventory(ROOT, "synthetic", True)
        rows = []
        for message, world, (lang, runtime, mode) in oms.evaluations(self.release):
            plain = mode == "model-api"
            unsupported = world == "open-extensions" or (lang == "rust" and message == self.release["messages"][0])
            codec = "NOT_MEASURED" if plain else "NOT_READY" if unsupported else "READY"
            details = dict(model=dict(state="READY", blocker=None), api=dict(state="READY", blocker=None),
                           codec=dict(state=codec, blocker=BLOCKER if codec == "NOT_READY" else None),
                           selected=1, renderable_selected=1, support=0, renderable_support=0,
                           codec_emitted=None if plain else 1, codec_renderable=None if plain else int(codec == "READY"),
                           unsupported_selected=[], unsupported_support=[])
            rows.append(dict(release="synthetic", message=message, world=world, language=lang,
                             runtime=runtime, mode=mode, exit_code=int(codec == "NOT_READY"), error=None, details=details))
        self.data = oms.package([self.release], rows, GENERATOR)
        oms.validate(self.data, [self.release])

    def reject(self, change, error):
        data = deepcopy(self.data)
        change(data)
        with self.assertRaisesRegex(ValueError, error):
            oms.validate(data, [self.release])

    def test_missing_duplicate_and_denominator(self):
        self.reject(lambda d: d["releases"][0]["messages"].pop(), "inventory")
        self.reject(lambda d: d["evaluations"].insert(0, d["evaluations"][0]), "duplicate")
        self.reject(lambda d: d["releases"][0].update(denominator=722), "denominator")
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / ROOT.name
            text = ROOT.read_text()
            element = next(line for line in text.splitlines() if 'name="SelectedReport"' in line)
            root.write_text(text.replace(element, f"{element}\n{element}"))
            with self.assertRaisesRegex(ValueError, "duplicate"):
                oms.inventory(root, "synthetic", True)

    def test_missing_language_and_world(self):
        for field, value in (("language", "python"), ("world", "open-extensions")):
            self.reject(lambda d: d.update(configurations=[cfg for cfg in d["configurations"] if cfg[field] != value]),
                        "configuration")

    def test_failure_is_not_ready(self):
        self.reject(lambda d: d["evaluations"][0].update(exit_code=1), "failed evaluation")
        self.reject(lambda d: d["evaluations"][0].update(error={"stage": "analysis", "diagnostic": "failed"}),
                    "evaluation error")

    def test_admitted_evidence_never_derived_from_readiness(self):
        for capability in ("compilation", "live_reception", "verified_wss"):
            self.reject(lambda d: d["qualification"].update(default="READY", capability=capability), "qualification")
            self.reject(lambda d: d["evaluations"][0].update({capability: "DEMONSTRATED"}), "fields")
        self.reject(lambda d: d["qualification"].update(receipts=[{"id": "service-check READY"}]), "historical|mismatch")

    def test_summary_math_and_first_blockers(self):
        self.assertEqual(oms.percent(1, 32), "3.13%")
        self.assertEqual(oms.percent(676, 722), "93.63%")
        self.reject(lambda d: d["summary"]["matrices"][0].update(ready_percent="99.99%"), "percentage")
        self.reject(lambda d: next(m for m in d["summary"]["matrices"] if m["first_blockers"])["first_blockers"]
                    ["choice_occurrence"].update(count=10), "first-blocker")

    def test_incomplete_campaign_fails_even_if_summary_rebuilt(self):
        self.reject(lambda d: d["evaluations"].pop(), "complete")
        incomplete = oms.package([self.release], deepcopy(self.data["evaluations"][:-1]), GENERATOR)
        self.assertFalse(incomplete["completeness"]["complete"])
        with self.assertRaisesRegex(ValueError, "missing evaluations"):
            oms.validate(incomplete, [self.release])

    def test_opt_in_cannot_replace_portable(self):
        def mutate(d):
            row = next(r for r in d["evaluations"] if r["language"] == "ada" and r["runtime"] == "portable")
            row["runtime"] = oms.ADA_RUNTIMES[0]
            d["evaluations"].sort(key=oms.key)
        self.reject(mutate, "duplicate")

    def test_only_the_archived_baseline_may_omit_the_cpp_backed_profile(self):
        def omit(d, commit):
            rows = [r for r in d["evaluations"] if r["runtime"] != "cpp17-charconv-v1"]
            d.update(oms.package([self.release], rows, dict(GENERATOR, commit=commit)),
                     configurations=oms.configurations(oms.BASELINE_CONFIGS))
            d["completeness"] = oms.completeness(len(rows), rows)
        self.reject(lambda d: omit(d, GENERATOR["commit"]), "configuration")
        data = deepcopy(self.data)
        omit(data, oms.BASELINE_COMMIT)
        oms.validate(data, [self.release])
        self.reject(lambda d: d["generator"].update(commit=oms.BASELINE_COMMIT), "configuration")

    def test_cpp_backed_ada_is_labelled_apart_from_portable_ada(self):
        text = renderer.markdown(self.data, False, [])
        self.assertIn("Ada (portable, pure Ada)", text)
        self.assertIn("| `cpp17-charconv-v1` | C++17 `<charconv>` (libstdc++ 12+)", text)
        page = renderer.html(self.data).decode()
        self.assertIn('"cpp17-charconv-v1": "cpp17-charconv-v1 (C++-backed)"', page)
        self.assertIn('portable: "portable (pure Ada)"', page)

    def test_publication_refuses_mutations_without_writing_any_output(self):
        def rust_row(data, status):
            return next(i for i, r in enumerate(data["evaluations"]) if r["world"] == "closed-schema"
                        and r["language"] == "rust" and r["mode"] == "codec" and oms.state(r, "codec") == status)

        changes = (
            ("missing NOT_READY", lambda d: d["evaluations"].pop(rust_row(d, "NOT_READY"))),
            ("missing READY", lambda d: d["evaluations"].pop(rust_row(d, "READY"))),
            ("duplicate", lambda d: d["evaluations"].insert(0, d["evaluations"][0])),
            ("unknown evaluation", lambda d: d["evaluations"][0].update(message="{urn:unknown}Bogus")),
            ("percentage", lambda d: d["summary"]["matrices"][0].update(ready_percent="1000.00%")),
            ("denominator", lambda d: d["summary"]["matrices"][0].update(denominator=2)),
            ("parity", lambda d: d["summary"]["parity"][0]["exactly"].reverse()),
            ("receipt", lambda d: d["qualification"]["receipts"].append({"id": "fabricated"})),
        )
        for name, mutate in changes:
            with self.subTest(name=name), TemporaryDirectory() as tmp:
                directory = Path(tmp)
                source, page, compact = (directory / n for n in ("inventory.json", "index.html", "compact"))
                data = deepcopy(self.data)
                mutate(data)
                self.assertTrue(data["completeness"]["complete"])
                source.write_bytes(oms.canonical(data))
                args = [sys.executable, "-B", Path(renderer.__file__), source, "--output", page, "--compact", compact]
                result = subprocess.run(args, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("publication refused", result.stderr)
                self.assertFalse(page.exists())
                self.assertFalse(compact.exists())

    def test_html_and_markdown_share_validated_totals(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            source, page, compact = (directory / n for n in ("inventory.json", "index.html", "compact"))
            source.write_bytes(oms.canonical(self.data))
            argv = [renderer.__file__, str(source), "--output", str(page), "--compact", str(compact)]
            # Simulate a renderer regression dropping a NOT_READY row after
            # validation. The Markdown input is still complete and correct.
            def omit(row):
                if (row["language"] == "rust" and row["world"] == "closed-schema" and row["mode"] == "codec"
                        and oms.state(row, "codec") == "NOT_READY"):
                    return ()
                return oms.selected_capabilities(row)
            with patch.object(sys, "argv", argv), patch.object(renderer, "selected_capabilities", side_effect=omit):
                with self.assertRaisesRegex(ValueError, "HTML/Markdown totals mismatch"):
                    renderer.main()
            self.assertFalse(page.exists())
            self.assertFalse(compact.exists())
            subprocess.run([sys.executable, "-B", *argv], check=True)
            payload = json.loads(page.read_text().split('id="inventory">', 1)[1].split("</script>", 1)[0])
            self.assertEqual(payload["totals"]["synthetic|closed-schema|rust|default|codec"], [2, 3, "66.67%"])
            self.assertIn("| JSON codec | 3/3 (100.00%) | 2/3 (66.67%) |", (compact / "matrices.md").read_text())


class TransportInventoryTests(unittest.TestCase):
    def record(self, report, *, language="python", model="READY", api="READY", codec="NOT_MEASURED", exit_code=1):
        def verdict(state):
            return dict(state=state, blocker=BLOCKER if state == "NOT_READY" else None)

        return dict(request=dict(language=language, world="closed-schema", message="{urn:test}Message",
                                 ada_codec_runtime=None, with_codec=codec != "NOT_MEASURED"),
                    stdout="service contract valid\n" + report, stderr="", exit_code=exit_code,
                    details=dict(model=verdict(model), api=verdict(api), codec=verdict(codec),
                                 selected=1, renderable_selected=int(model == "READY"), support=0, renderable_support=0,
                                 codec_emitted=1 if codec in ("READY", "NOT_READY") else None,
                                 codec_renderable=int(codec == "READY") if codec in ("READY", "NOT_READY") else None,
                                 unsupported_selected=[], unsupported_support=[]))

    def test_python_individual_verdicts_even_when_aggregate_and_exit_match(self):
        diag = BLOCKER["diagnostic"]
        report = (f"model status: NOT READY\nservice api status: NOT READY\nstatus: NOT READY\nselected type closure: 1\n"
                  f"model boundary: {diag}\nservice api boundary: {diag}\n")
        record = self.record(report, model="NOT_READY", api="NOT_READY")
        oms.normalize("synthetic", record)
        changes = (
            ("model", report, "READY", "NOT_READY"),
            ("API verdict", report.replace("service api status: NOT READY", "service api status: READY"), "NOT_READY", "NOT_READY"),
            ("api", report, "NOT_READY", "BLOCKED_BY_MODEL"),
            ("aggregate", report.replace("\nstatus: NOT READY", "\nstatus: READY"), "NOT_READY", "NOT_READY"),
        )
        for error, stdout, model, api in changes:
            with self.subTest(error=error):
                with self.assertRaisesRegex(ValueError, error):
                    oms.normalize("synthetic", self.record(stdout, model=model, api=api))

    def test_python_api_text_ready_can_be_blocked_by_model(self):
        report = ("model status: NOT READY\nservice api status: READY\nstatus: NOT READY\nselected type closure: 1\n"
                  f"model boundary: {BLOCKER['diagnostic']}\ncodec: not measured (selected model or service API is NOT READY)\n")
        row = oms.normalize("synthetic", self.record(report, model="NOT_READY", api="BLOCKED_BY_MODEL", codec="BLOCKED_BY_MODEL"))
        self.assertEqual(oms.state(row, "api"), "BLOCKED_BY_MODEL")
        with self.assertRaisesRegex(ValueError, "API verdict"):
            oms.normalize("synthetic", self.record(report.replace("service api status: READY", "service api status: NOT READY"),
                                                  model="NOT_READY", api="BLOCKED_BY_MODEL", codec="BLOCKED_BY_MODEL"))

    def test_codec_aggregate_and_exit_for_both_report_formats(self):
        for language, prefix, aggregate in (("python", "model status: READY\nservice api status: READY\nselected type closure: 1\n", "NOT READY"),
                                             ("rust", "", "READY")):
            report = prefix + f"status: {aggregate}\ncodec status: NOT READY\nservice codec boundary: {BLOCKER['diagnostic']}\n"
            record = self.record(report, language=language, codec="NOT_READY")
            oms.normalize("synthetic", record)
            for change, error in ((dict(stdout=record["stdout"].replace("codec status: NOT READY", "codec status: READY")), "codec"),
                                  (dict(stdout=record["stdout"].replace(f"\nstatus: {aggregate}", "\nstatus: WRONG")), "verdict"),
                                  (dict(stdout=record["stdout"] + "codec status: READY\n"), "duplicate"),
                                  (dict(exit_code=0), "exit")):
                with self.subTest(language=language, change=change):
                    with self.assertRaisesRegex(ValueError, error):
                        oms.normalize("synthetic", dict(record, **change))

    def test_native_api_only_failure_does_not_block_model(self):
        report = (f"status: NOT READY\nservice api boundary: {BLOCKER['diagnostic']}\n"
                  "codec: not measured (selected model is NOT READY)\n")
        row = oms.normalize("synthetic", self.record(report, language="cpp", api="NOT_READY", codec="BLOCKED_BY_DEPENDENCY"))
        self.assertEqual(oms.state(row, "model"), "READY")
        self.assertEqual(oms.state(row, "codec"), "BLOCKED_BY_DEPENDENCY")
        with self.assertRaisesRegex(ValueError, "codec dependency"):
            oms.normalize("synthetic", self.record(report.split("codec:")[0], language="cpp", api="NOT_READY", codec="BLOCKED_BY_DEPENDENCY"))

    def test_known_short_projection_boundary_preserves_dependencies(self):
        diagnostic = ("selected-service projection failed while measuring readiness: projected service schema cannot "
                      "be planned for generation: cyclic type declaration dependencies are unsupported: A -> B -> A")
        record = self.record(f"model boundary: {diagnostic}\n", language="ada", model="NOT_READY",
                             api="BLOCKED_BY_MODEL", codec="BLOCKED_BY_MODEL")
        record["details"].update(renderable_selected=None, renderable_support=None)
        record["details"]["model"]["blocker"] = dict(BLOCKER, kind="cyclic_type_dependency", diagnostic=diagnostic)
        record["stderr"] = f"error: {diagnostic}\n"
        oms.normalize("synthetic", record)
        for mutation in (dict(stdout=record["stdout"] + "status: NOT READY\n"), dict(stderr="error: missing declaration\n")):
            with self.assertRaisesRegex(ValueError, "projection-boundary"):
                oms.normalize("synthetic", dict(record, **mutation))
        record["details"]["api"] = dict(state="NOT_READY", blocker=BLOCKER)
        with self.assertRaisesRegex(ValueError, "api verdict"):
            oms.normalize("synthetic", record)


class QualificationInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = oms.read_json(ARCHIVED_INVENTORY)
        scopes = {oms.evidence_key(r) for r in data["qualification"]["receipts"]}
        cls.data = dict(data, evaluations=[r for r in data["evaluations"] if r["mode"] == "codec" and oms.evidence_key(r) in scopes])

    def test_static_validation_does_not_regenerate(self):
        self.assertEqual(len(self.data["qualification"]["receipts"]), 10)
        with patch.object(evidence, "regenerate", side_effect=AssertionError("static validation started regeneration")):
            oms.validate_evidence(self.data)

    def test_regeneration_refuses_a_different_executable(self):
        with TemporaryDirectory() as tmp, patch.object(evidence.subprocess, "run", side_effect=AssertionError("unexpected generation")):
            directory = Path(tmp)
            roots = [directory / r["root"] for r in self.data["releases"]]
            with self.assertRaisesRegex(ValueError, "executable identity mismatch"):
                evidence.regenerate(self.data, Path(sys.executable), roots, directory)
            self.assertEqual(list(directory.iterdir()), [])

    def test_receipt_admission_mutations(self):
        def reject(data, reason):
            with self.assertRaisesRegex(ValueError, reason):
                oms.validate_evidence(data)

        data = deepcopy(self.data)
        data["evaluations"][0]["details"]["codec"] = dict(state="NOT_READY", blocker=BLOCKER)
        reject(data, "codec-ready evaluation")
        data = deepcopy(self.data)
        data["generator"]["executable_sha256"] = "0" * 64
        reject(data, "stale current revalidation generator identity")
        data = deepcopy(self.data)
        data["generator"]["tree"] = "0" * 40
        reject(data, "generator source identity mismatch")
        data = deepcopy(self.data)
        data["qualification"]["receipts"][0].pop("current_revalidation")
        reject(data, "missing current artifact revalidation")
        data = deepcopy(self.data)
        data["qualification"]["receipts"][0]["current_revalidation"]["generated_sha256"]["oam.hpp"] = "0" * 64
        reject(data, "artifact revalidation contract, hashes or receipt identity mismatch")
        data = deepcopy(self.data)
        data["qualification"]["receipts"][0]["world"] = "open-extensions"
        reject(data, "historical qualification receipt identity or scope mismatch")
        data = deepcopy(self.data)
        data["qualification"]["receipts"].append(data["qualification"]["receipts"][0])
        reject(data, "duplicate qualification receipts")
        data = deepcopy(self.data)
        data["evaluations"].append(data["evaluations"][0])
        reject(data, "duplicate qualification evaluation scope")


@unittest.skipUnless(os.environ.get("OMS_COVERAGE_CLI"), "requires a built production CLI")
class ProductionControls(unittest.TestCase):
    def run_twice(self, fixture, tmp):
        outputs = []
        for index in (1, 2):
            scratch = tmp / str(index)
            subprocess.run([sys.executable, "-B", oms.REPO / "scripts/oms_coverage.py", "--synthetic", fixture,
                            "--cli", os.environ["OMS_COVERAGE_CLI"], "--scratch", scratch,
                            "--workers", str(index), "--shard-messages", str(index)], check=True)
            outputs.append(((scratch / "inventory.json").read_bytes(), (scratch / "inventory.tsv").read_bytes()))
        self.assertEqual(*outputs)
        return json.loads(outputs[0][0])

    def test_deterministic_ready_and_negative_controls(self):
        with TemporaryDirectory() as directory:
            data = self.run_twice(ROOT, Path(directory))
        states = {oms.state(row, capability) for row in data["evaluations"] for capability in oms.selected_capabilities(row)}
        self.assertIn("READY", states)
        self.assertIn("NOT_READY", states)
        self.assertIn("BLOCKED_BY_MODEL", states)

    def test_real_portable_opt_in_separation(self):
        fixture = oms.REPO / "tests/fixtures/service-generate/codec-ada-float32.xsd"
        with TemporaryDirectory() as directory:
            tmp = Path(directory)
            root = tmp / fixture.name
            root.write_text(fixture.read_text().replace("<xs:schema ", '<xs:schema version="000.1.0" ', 1))
            data = self.run_twice(root, tmp)
        rows = [r for r in data["evaluations"] if r["language"] == "ada" and r["mode"] == "codec"]
        self.assertTrue(any(oms.state(r, "codec") == "READY" and r["runtime"] in oms.ADA_RUNTIMES for r in rows))
        self.assertTrue(all(oms.state(r, "codec") != "READY" for r in rows if r["runtime"] == "portable"))

    def test_known_projection_boundary_is_not_infrastructure_failure(self):
        fixture = oms.REPO / "tests/fixtures/service-generate/uninhabited.xsd"
        with TemporaryDirectory() as directory:
            tmp = Path(directory)
            root = tmp / fixture.name
            root.write_text(fixture.read_text().replace('type="t:SidecarPoint" minOccurs="0"', 'type="t:SidecarPoint"'))
            data = self.run_twice(root, tmp)
        for row in data["evaluations"]:
            model = row["details"]["model"]
            self.assertIsNone(row["error"])
            self.assertEqual(model["state"], "NOT_READY")
            self.assertEqual(model["blocker"]["kind"], "no_concrete_descendants" if row["world"] == "closed-schema"
                             else "open_abstract_value")
            self.assertEqual(model["blocker"]["location"], "{urn:test}SidecarPoint")

    def test_html_embeds_searchable_data_without_network_dependencies(self):
        from render_oms_coverage import html
        with TemporaryDirectory() as directory:
            data = self.run_twice(ROOT, Path(directory))
        page = html(data).decode()
        payload = page.split('id="inventory">', 1)[1].split("</script>", 1)[0]
        self.assertNotIn("<", payload)
        parsed = json.loads(payload)
        self.assertEqual(parsed["messages"], data["releases"][0]["messages"])
        self.assertEqual(len(parsed["groups"]), 30)
        self.assertTrue(all(len(group) == 3 for group in parsed["groups"].values()))
        self.assertNotIn('<script src=', page)


if __name__ == "__main__":
    unittest.main()