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

ROOT = oms.REPO / "tests/fixtures/service-check/root.xsd"
GENERATOR = dict(commit="1" * 40, tree="2" * 40, executable_sha256="3" * 64)


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.release = oms.inventory(ROOT, "synthetic", True)
        rows = []
        for message, world, (lang, runtime, mode) in oms.evaluations(self.release):
            plain = mode == "model-api"
            blocker = dict(kind="unsupported_construct", location="Example.Role", diagnostic="unsupported Choice alternatives")
            codec = "NOT_MEASURED" if plain else "NOT_READY" if world == "open-extensions" else "READY"
            details = dict(model=dict(state="READY", blocker=None), api=dict(state="READY", blocker=None),
                           codec=dict(state=codec, blocker=blocker if codec == "NOT_READY" else None),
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

    def test_stale_or_invalid_evidence(self):
        from oms_coverage_evidence import verify
        data = deepcopy(self.data)
        data["releases"] = [{"release": "2.5"}, {"release": "2.6"}]
        data["generator"] = dict(commit=oms.git("rev-parse", "HEAD"), tree="0" * 40, executable_sha256="3" * 64)
        with self.assertRaisesRegex(ValueError, "generator source identity mismatch"):
            verify(data)
        with patch("oms_coverage_evidence.read_json", return_value={"source": {"commit": "0" * 40}}):
            with self.assertRaisesRegex(ValueError, r"historical C\+\+ tree"):
                verify(data)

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
        self.assertEqual(len(parsed["groups"]), 28)
        self.assertTrue(all(len(group) == 3 for group in parsed["groups"].values()))
        self.assertNotIn('<script src=', page)


if __name__ == "__main__":
    unittest.main()