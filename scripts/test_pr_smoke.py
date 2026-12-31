"""Diff routing, exact execution, and failure propagation; no compiler required."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import pr_smoke as smoke
from workflow_text import blocks


class Routing(unittest.TestCase):
    def assert_execution(self, paths, expected, workflows=False):
        calls = []
        selected, syntax = smoke.classify(paths)
        smoke.execute(selected, syntax, calls.append, lambda: calls.append("workflows"))
        self.assertEqual(calls, (["workflows"] if workflows else []) + expected)

    def test_python_only(self):
        for path in ("crates/backend-python/src/lib.rs", "python/qualification/fast/test_new.py",
                     "tests/fixtures/python-codec/new.json", "crates/cli/tests/python_codec.rs"):
            self.assert_execution([path], ["python"])

    def test_python_uci_client_only_and_boundaries(self):
        for path in ("examples/python-uci-client/python_uci_client.py",
                     "examples/python-uci-client/contracts/uci26-service.yaml",
                     "examples/python-uci-client/tests/test_real_sleet.py",
                     "examples/python-uci-client/README.md"):
            self.assert_execution([path], ["python"])
        for path in ("examples/python-uci-client-other/main.py", "examples/python-uci-client.py"):
            self.assert_execution([path], list(smoke.BACKENDS))

    def test_rust_only(self):
        for path in ("crates/backend-rust/src/lib.rs", "crates/runtime-rust/src/lib.rs",
                     "crates/runtime-api-rust/src/lib.rs", "crates/runtime-rust-facade-tests/tests/a.rs"):
            self.assert_execution([path], ["rust"])

    def test_ada_only(self):
        for path in ("crates/backend-ada/src/lib.rs", "ada/oms-json-support/src/a.adb",
                     "qualification/ada/fast/new/consumer.adb", "tests/ada-generated-codec/codec_consumer.adb",
                     "tests/fixtures/service-generate/codec-ada-minimal.xsd"):
            self.assert_execution([path], ["ada"])

    def test_task109_ada_only_and_boundaries(self):
        for path in ("scripts/task109/qualify.py", "scripts/task109/relay.py",
                     "scripts/task109/test_qualification.py", "scripts/task109/nested/new.py"):
            self.assert_execution([path], ["ada"])
        for path in ("scripts/task109_other.py", "scripts/task1090/new.py", "scripts/task109-other/new.py"):
            self.assert_execution([path], list(smoke.BACKENDS))

    def test_task115_ada_only_and_boundaries(self):
        for path in ("scripts/task115/build.py", "scripts/task115/qualify.py",
                     "scripts/task115/verify.py", "scripts/task115/test_qualification.py",
                     "examples/ada-uci-client/src/ada_uci_client.adb",
                     "examples/ada-uci-client/contracts/uci26-service.yaml"):
            self.assert_execution([path], ["ada"])
        for path in ("scripts/task115_other.py", "scripts/task1150/new.py",
                     "examples/ada-uci-client-other/src/main.adb"):
            self.assert_execution([path], list(smoke.BACKENDS))

    def test_task116_ada_only_and_boundaries(self):
        for path in ("scripts/task116/qualify.py", "scripts/task116/peer.py",
                     "scripts/task116/verify.py", "scripts/task116/test_deadline.py",
                     "tests/ada-wss-deadline/deadline_probe.adb"):
            self.assert_execution([path], ["ada"])
        for path in ("scripts/task1160/new.py", "scripts/task116_other.py"):
            self.assert_execution([path], list(smoke.BACKENDS))

    def test_task112_ada_only_and_boundaries(self):
        for path in ("scripts/task112/qualify.py", "scripts/task112/recovery.py",
                     "scripts/task112/test_recovery.py", "scripts/task112/nested/new.py",
                     "tests/ada-wss-session-recovery/recovery_consumer.adb"):
            self.assert_execution([path], ["ada"])
        for path in ("scripts/task112_other.py", "scripts/task1120/new.py", "scripts/task112-other/new.py"):
            self.assert_execution([path], list(smoke.BACKENDS))

    def test_task113_ada_only_and_boundaries(self):
        for path in ("scripts/task113/qualify.py", "scripts/task113/recovery.py",
                     "scripts/task113/verify.py", "scripts/task113/test_recovery.py",
                     "scripts/task113/nested/new.py",
                     "tests/ada-wss-subscription-recovery/recovery_consumer.adb"):
            self.assert_execution([path], ["ada"])
        for path in ("scripts/task113_other.py", "scripts/task1130/new.py", "scripts/task113-other/new.py"):
            self.assert_execution([path], list(smoke.BACKENDS))

    def test_task114_ada_only_and_boundaries(self):
        for path in ("scripts/task114/qualify.py", "scripts/task114/recovery.py",
                     "scripts/task114/verify.py", "scripts/task114/framing.py",
                     "scripts/task114/test_recovery.py", "scripts/task114/nested/new.py",
                     "tests/ada-wss-prebroker-recovery/recovery_consumer.adb"):
            self.assert_execution([path], ["ada"])
        for path in ("scripts/task114_other.py", "scripts/task1140/new.py", "scripts/task114-other/new.py"):
            self.assert_execution([path], list(smoke.BACKENDS))

    def test_task104_ada_only(self):
        paths = ("scripts/task104/admission.py", "scripts/task104/cases.py",
                 "scripts/task104/inventory.py", "scripts/task104/qualify.py",
                 "scripts/task104/sleet.py", "scripts/task104/nested/new.py",
                 "scripts/task104_evidence.py", "scripts/test_task104.py",
                 "scripts/test_task104_evidence.py", "scripts/test_task104_new.py",
                 "tests/ada-real-uci-survivability/survivability_consumer.adb",
                 "tests/ada-real-uci-survivability/codec_probe.adb",
                 "tests/fixtures/task104/uci25-service.yaml")
        for path in paths:
            with self.subTest(path=path):
                self.assert_execution([path], ["ada"])
        self.assert_execution(paths, ["ada"])
        self.assert_execution([paths[0], "docs/task-104-ada-real-uci-survivability-sleet.md"], ["ada"])
        self.assert_execution([paths[0], "crates/backend-rust/src/lib.rs"], ["rust", "ada"])

    def test_task104_ownership_boundaries(self):
        for path in ("scripts/task104_other.py", "scripts/task104_evidence.py.bak",
                     "scripts/task104-other/new.py", "scripts/test_task104_evidence.txt",
                     "scripts/test_task104/nested.py", "scripts/test_task104.py.bak",
                     "tests/fixtures/task104-other/new.yaml", "tests/fixtures/task1040/new.yaml"):
            with self.subTest(path=path):
                self.assert_execution([path], list(smoke.BACKENDS))
        # The existing broad tests/ada-* rule also owns similarly named Ada tests;
        # they must not be mistaken for an unknown shared path.
        self.assert_execution(["tests/ada-real-uci-survivability-other/probe.adb"], ["ada"])

    def test_task104_reconciliation_runs_all_smoke_and_syntax(self):
        self.assert_execution(["scripts/task104/qualify.py", "scripts/pr_smoke.py",
                               ".github/workflows/deep-ci.yml"], list(smoke.BACKENDS), workflows=True)

    def test_task105_ada_only(self):
        paths = ("scripts/task105/admission.py", "scripts/task105/cases.py",
                 "scripts/task105/qualify.py", "scripts/task105/schema.py",
                 "scripts/task105/sleet.py", "scripts/task105/nested/new.py",
                 "scripts/task105_evidence.py", "scripts/test_task105.py",
                 "scripts/test_task105_evidence.py", "scripts/test_task105_new.py",
                 "tests/ada-real-uci-survivability26/survivability_consumer.adb",
                 "tests/ada-real-uci-survivability26/codec_consumer.adb",
                 "tests/ada-real-uci-survivability26/codec_probe.adb",
                 "tests/fixtures/task105/uci26-service.yaml",
                 "tests/fixtures/task105/nested/new.json")
        for path in paths:
            with self.subTest(path=path):
                self.assert_execution([path], ["ada"])
        self.assert_execution(paths, ["ada"])
        self.assert_execution([paths[0], "docs/task-105-ada-survivability-uci26-sleet.md"], ["ada"])
        self.assert_execution([paths[0], "crates/backend-rust/src/lib.rs"], ["rust", "ada"])

    def test_task105_ownership_boundaries(self):
        for path in ("scripts/task105_other.py", "scripts/task105_evidence.py.bak",
                     "scripts/task105-other/new.py", "scripts/task1050/new.py",
                     "scripts/test_task105_evidence.txt", "scripts/test_task105/nested.py",
                     "scripts/test_task105.py.bak", "tests/fixtures/task105-other/new.yaml",
                     "tests/fixtures/task1050/new.yaml"):
            with self.subTest(path=path):
                self.assert_execution([path], list(smoke.BACKENDS))
        # Preserve main's broader tests/ada-* ownership, including similar names.
        self.assert_execution(["tests/ada-real-uci-survivability26-other/probe.adb"], ["ada"])

    def test_task105_reconciliation_runs_all_smoke_and_syntax(self):
        self.assert_execution(["scripts/task105/qualify.py", "scripts/pr_smoke.py",
                               "scripts/test_pr_smoke.py", ".github/workflows/deep-ci.yml"],
                              list(smoke.BACKENDS), workflows=True)

    def test_task106_ada_only(self):
        paths = ("scripts/task106/admission.py", "scripts/task106/cases.py",
                 "scripts/task106/qualify.py", "scripts/task106/sleet.py",
                 "scripts/task106/nested/new.py", "scripts/task106_evidence.py",
                 "scripts/test_task106.py", "scripts/test_task106_evidence.py",
                 "scripts/test_task106_new.py",
                 "tests/ada-real-uci-multimessage/multimessage_consumer.adb",
                 "tests/ada-real-uci-multimessage/nested/probe.adb",
                 "tests/fixtures/task106/uci25-service.yaml",
                 "tests/fixtures/task106/nested/new.json")
        for path in paths:
            with self.subTest(path=path):
                self.assert_execution([path], ["ada"])
        self.assert_execution(paths, ["ada"])
        self.assert_execution([paths[0], "docs/task-106-ada-multimessage-sleet.md"], ["ada"])
        self.assert_execution([paths[0], "crates/backend-rust/src/lib.rs"], ["rust", "ada"])

    def test_task106_ownership_boundaries(self):
        for path in ("scripts/task106_other.py", "scripts/task106_evidence.py.bak",
                     "scripts/task106-other/new.py", "scripts/task1060/new.py",
                     "scripts/test_task106_evidence.txt", "scripts/test_task106/nested.py",
                     "scripts/test_task106.py.bak", "tests/fixtures/task106-other/new.yaml",
                     "tests/fixtures/task1060/new.yaml"):
            with self.subTest(path=path):
                self.assert_execution([path], list(smoke.BACKENDS))
        # Preserve main's broader tests/ada-* ownership, including similar names.
        self.assert_execution(["tests/ada-real-uci-multimessage-other/probe.adb"], ["ada"])

    def test_task106_reconciliation_runs_all_smoke_and_syntax(self):
        self.assert_execution(["scripts/task106/qualify.py", "scripts/pr_smoke.py",
                               "scripts/test_pr_smoke.py", ".github/workflows/deep-ci.yml"],
                              list(smoke.BACKENDS), workflows=True)

    def test_task110_ada_only_and_boundaries(self):
        for path in ("scripts/task110/admission.py", "scripts/task110/cases.py",
                     "scripts/task110/qualify.py", "scripts/task110/sleet.py",
                     "scripts/task110/verify.py", "scripts/task110/test_qualification.py",
                     "tests/fixtures/task110/uci26-service.yaml",
                     "tests/ada-real-uci-multimessage26/multimessage_consumer.adb"):
            self.assert_execution([path], ["ada"])
        for path in ("scripts/task110_other.py", "scripts/task1100/probe.py",
                     "scripts/task110-other/probe.py", "tests/fixtures/task1100/probe.yaml"):
            self.assert_execution([path], list(smoke.BACKENDS))
        self.assert_execution(["scripts/task110/qualify.py", "scripts/pr_smoke.py"], list(smoke.BACKENDS))

    def test_shared_and_dependencies(self):
        for path in ("crates/ir/src/lib.rs", "crates/xsd-frontend/src/lib.rs",
                     "crates/codegen-core/src/lib.rs", "crates/cli/src/main.rs", "Cargo.lock",
                     "Cargo.toml", "rust-toolchain.toml", "scripts/pr_smoke.py", "tests/pr-smoke/ada_consumer.adb"):
            self.assert_execution([path], list(smoke.BACKENDS))
        self.assert_execution(["crates/backend-python/Cargo.toml"], list(smoke.BACKENDS))

    def test_task102_ada_only(self):
        paths = ("scripts/task102/admission.py", "scripts/task102/cases.py",
                 "scripts/task102/constrained.py", "scripts/task102/qualify.py",
                 "scripts/task102/sleet.py", "scripts/task102/nested/new.py",
                 "scripts/task102_evidence.py", "scripts/test_task102.py",
                 "scripts/test_task102_evidence.py", "scripts/test_task102_new.py",
                 "tests/ada-real-uci-log/log_consumer.adb",
                 "tests/ada-real-uci-log/hash_probe.adb",
                 "tests/fixtures/task102/uci25-service.yaml",
                 "tests/fixtures/task102/uci26-service.yaml")
        for path in paths:
            with self.subTest(path=path):
                self.assert_execution([path], ["ada"])
        self.assert_execution(paths, ["ada"])
        self.assert_execution([paths[0], "docs/task-102-ada-real-uci-log-sleet.md"], ["ada"])
        self.assert_execution([paths[0], "crates/backend-rust/src/lib.rs"], ["rust", "ada"])

    def test_task102_ownership_boundaries(self):
        for path in ("scripts/task102_other.py", "scripts/task102_evidence.py.bak",
                     "scripts/test_task102_evidence.txt", "tests/fixtures/task102-other/new.yaml"):
            with self.subTest(path=path):
                self.assert_execution([path], list(smoke.BACKENDS))

    def test_task103_ada_only(self):
        paths = ("scripts/task103/admission.py", "scripts/task103/cases.py",
                 "scripts/task103/qualify.py", "scripts/task103/sleet.py",
                 "scripts/task103/nested/new.py", "scripts/task103_evidence.py",
                 "scripts/test_task103.py", "scripts/test_task103_evidence.py",
                 "scripts/test_task103_new.py", "tests/ada-real-uci-rdma/rdma_consumer.adb",
                 "tests/ada-real-uci-rdma/codec_probe.adb",
                 "tests/fixtures/task103/uci25-service.yaml",
                 "tests/fixtures/task103/uci26-service.yaml")
        for path in paths:
            with self.subTest(path=path):
                self.assert_execution([path], ["ada"])
        self.assert_execution(paths, ["ada"])
        self.assert_execution([paths[0], "docs/task-103-ada-real-uci-rdma-sleet.md"], ["ada"])
        self.assert_execution([paths[0], "crates/backend-rust/src/lib.rs"], ["rust", "ada"])
        self.assert_execution([paths[0], "scripts/pr_smoke.py"], list(smoke.BACKENDS))

    def test_task103_ownership_boundaries(self):
        for path in ("scripts/task103_other.py", "scripts/task1030/qualify.py",
                     "scripts/task103_evidence.py.bak", "scripts/task103_evidence_extra.py",
                     "scripts/test_task103_evidence.txt", "scripts/test_task103_evidence.py.bak",
                     "tests/fixtures/task103-other/new.yaml", "tests/fixtures/task1030/new.yaml"):
            with self.subTest(path=path):
                self.assert_execution([path], list(smoke.BACKENDS))
        # The existing broad tests/ada- rule remains Ada-owned independently.
        self.assert_execution(["tests/ada-real-uci-rdma-other/probe.adb"], ["ada"])

    def test_cpp_only(self):
        for path in ("crates/backend-cpp/src/lib.rs", "crates/backend-cpp/src/service_codec.rs",
                     "crates/backend-cpp/src/codec_runtime.hpp", "crates/backend-cpp/tests/temporal.rs",
                     "tests/cpp-codec/consumer.cpp", "tests/cpp-codec/new.cpp",
                     "tests/cpp-codec/log_consumer.cpp", "tests/cpp-codec/shapes_consumer.cpp",
                     "scripts/check-cpp-oms-002-real-log.sh",
                     "tests/fixtures/cpp-codec/oam.xsd", "tests/fixtures/cpp-codec/expected/service_codec.hpp",
                     "crates/cli/tests/cpp_codec.rs", "scripts/check-cpp-oms-001.sh",
                     "scripts/check-cpp-oms-001-parity.sh",
                     # CPP-OMS-003: the handwritten LA-CAL runtime and its tests/scripts.
                     "cpp/oms-lacal-runtime/src/runtime.cpp", "cpp/oms-lacal-runtime/src/owp.cpp",
                     "cpp/oms-lacal-runtime/include/ams_gra/lacal/runtime.hpp",
                     "tests/cpp-lacal/runtime_mock_test.cpp", "tests/cpp-lacal/mock_peer.hpp",
                     "tests/cpp-lacal/runtime_shutdown_test.cpp",
                     "tests/cpp-lacal/real_log_sleet.cpp", "scripts/check-cpp-oms-003-runtime.sh",
                     "scripts/check-cpp-oms-003-real-log-sleet.sh",
                     "crates/backend-cpp/src/codec_float.hpp", "tests/cpp-codec/float64_consumer.cpp",
                     "tests/cpp-codec/float32_consumer.cpp", "tests/cpp-codec/float32_oracle.py",
                     "scripts/check-cpp-oms-010-float32.py",
                     "scripts/check-cpp-oms-012-choice-occurrence.py",
                     "tests/fixtures/cpp-codec/choice-occurrence/choice-occurrence.xsd",
                     "tests/cpp-codec/choice_occurrence_consumer.cpp",
                     "tests/cpp-codec/authentic_choice_occurrence_consumer.cpp",
                     "scripts/check-cpp-oms-013-time-zulu.py", "tests/cpp-codec/time_zulu_consumer.cpp",
                     "tests/fixtures/cpp-codec/time-zulu/time-zulu.xsd",
                     "crates/backend-cpp/src/codec_polymorphic.hpp",
                     "tests/cpp-codec/polymorphic_consumer.cpp",
                     "tests/fixtures/cpp-codec/polymorphic/polymorphic.xsd",
                     "scripts/check-cpp-oms-014-polymorphic.py",
                     "tests/cpp-codec/uninhabited_consumer.cpp",
                     "tests/fixtures/cpp-codec/uninhabited/uninhabited.xsd",
                     "scripts/check-cpp-oms-015-uninhabited.py",
                     "tests/cpp-codec/unicode31_consumer.cpp", "tests/cpp-codec/unicode31_oracle.py",
                     "tests/fixtures/cpp-codec/unicode31/unicode31.xsd",
                     "scripts/check-cpp-oms-016-unicode31.py",
                     "scripts/check-cpp-oms-016-coverage.py",
                     "tests/cpp-codec/float64_oracle.py", "tests/cpp-codec/position_report_consumer.cpp",
                     "tests/cpp-codec/position_report_documents.hpp",
                     "tests/fixtures/cpp-codec/float64/float64.xsd",
                     "tests/cpp-lacal/real_position_report_sleet.cpp",
                     "scripts/check-cpp-oms-004-position-report.sh",
                     "tests/cpp-codec/bounded_ascii_consumer.cpp", "tests/cpp-codec/bounded_ascii_mutations.py",
                     "tests/cpp-codec/amti_settings_consumer.cpp", "tests/cpp-codec/amti_settings_documents.hpp",
                     "tests/fixtures/cpp-codec/bounded-ascii/bounded-ascii.xsd",
                     "tests/cpp-lacal/real_amti_settings_sleet.cpp",
                     "scripts/check-cpp-oms-005-amti-settings.sh",
                     "tests/cpp-codec/structured_ascii_consumer.cpp",
                     "tests/cpp-codec/structured_ascii_rows_consumer.cpp",
                     "tests/cpp-codec/structured_ascii_mutations.py",
                     "tests/fixtures/cpp-codec/structured-ascii/structured-ascii.xsd",
                     "scripts/check-cpp-oms-006-file-metadata.sh",
                     "tests/cpp-codec/constrained_hex_consumer.cpp",
                     "tests/cpp-codec/constrained_hex_mutations.py",
                     "tests/cpp-codec/file_metadata_consumer.cpp",
                     "tests/fixtures/cpp-codec/constrained-hex/constrained-hex.xsd",
                     "scripts/check-cpp-oms-006-codec-sweep.py"):
            with self.subTest(path=path):
                self.assert_execution([path], ["cpp"])
        self.assert_execution(["tests/cpp-codec/consumer.cpp", "crates/backend-cpp/src/lib.rs",
                               "docs/task-cpp-oms-001-cpp-oms-json-codecs.md"], ["cpp"])
        self.assert_execution(["crates/backend-cpp/src/lib.rs", ".github/workflows/pr-smoke.yml"], ["cpp"], True)

    def test_cpp_uci_client_only_and_boundaries(self):
        for path in ("examples/cpp-uci-client/src/main.cpp", "examples/cpp-uci-client/src/client.hpp",
                     "examples/cpp-uci-client/build.sh", "examples/cpp-uci-client/README.md",
                     "examples/cpp-uci-client/contracts/uci26-service.yaml",
                     "examples/cpp-uci-client/tests/unit_test.cpp", "examples/cpp-uci-client/tests/wire_peer.cpp",
                     "scripts/check-cpp-oms-008-log-client.sh"):
            with self.subTest(path=path):
                self.assert_execution([path], ["cpp"])
        for path in ("examples/cpp-uci-client-other/main.cpp", "examples/cpp-uci-client.cpp",
                     "scripts/check-cpp-oms-008.sh", "scripts/check-cpp-oms-008-log-client.sh.bak"):
            with self.subTest(path=path):
                self.assert_execution([path], list(smoke.BACKENDS))

    def test_cpp_ownership_boundaries(self):
        for path in ("crates/backend-cpp-other/src/lib.rs", "crates/backend-cppx/a.rs",
                     "tests/cpp-codec-other/a.cpp", "tests/cpp-codecs/a.cpp",
                     "tests/fixtures/cpp-codec-other/a.xsd", "scripts/check-cpp-oms-001.sh.bak",
                     "scripts/check-cpp-oms-002.sh", "crates/cli/tests/cpp_codec_extra.rs",
                     "crates/cli/tests/cpp_codec.rs.bak", "crates/cli/tests/service_codec.rs",
                     "cpp/oms-lacal-runtime-other/a.cpp", "cpp/other/a.cpp", "cpp/oms-lacal-runtime",
                     "tests/cpp-lacal-other/a.cpp", "tests/cpp-lacalx/a.cpp",
                     "scripts/check-cpp-oms-003.sh", "scripts/check-cpp-oms-003-runtime.sh.bak",
                     "scripts/check-cpp-oms-004.sh", "scripts/check-cpp-oms-004-position-report.sh.bak",
                     "tests/fixtures/service-generate/runtime-test.yaml"):
            with self.subTest(path=path):
                self.assert_execution([path], list(smoke.BACKENDS))

    def test_shared_float_core_runs_both_consumers(self):
        self.assertTrue((smoke.ROOT / smoke.SHARED_FLOAT_CORE).is_file())
        self.assert_execution([smoke.SHARED_FLOAT_CORE], ["ada", "cpp"])
        self.assert_execution(["ada/oms-json-support/cpp17/ams_gra_oms_charconv_bridge.cpp"], ["ada"])

    def test_cpp_mixed_shared_and_unknown(self):
        self.assert_execution(["tests/cpp-codec/consumer.cpp", "crates/backend-python/src/lib.rs"],
                              ["python", "cpp"])
        self.assert_execution(["crates/backend-cpp/src/lib.rs", "crates/backend-rust/src/lib.rs"],
                              ["rust", "cpp"])
        self.assert_execution(["crates/backend-cpp/src/lib.rs", "ada/new.ads"], ["ada", "cpp"])
        self.assert_execution(["crates/backend-cpp/src/lib.rs", "python/new.py", "ada/new.ads",
                               "crates/backend-rust/src/lib.rs"], list(smoke.BACKENDS))
        # Shared inputs run every suite, C++ included.
        for shared in ("crates/codegen-core/src/service_codec.rs", "crates/cli/src/lib.rs",
                       "crates/ir/src/lib.rs", "Cargo.lock"):
            self.assert_execution(["crates/backend-cpp/src/lib.rs", shared], list(smoke.BACKENDS))
        self.assert_execution(["new/implementation.xyz", "tests/cpp-codec/consumer.cpp"], list(smoke.BACKENDS))
        # Previous routes are unchanged by the C++ route.
        self.assert_execution(["crates/backend-python/src/lib.rs"], ["python"])
        self.assert_execution(["crates/backend-rust/src/lib.rs"], ["rust"])
        self.assert_execution(["crates/backend-ada/src/lib.rs"], ["ada"])

    def test_mixed(self):
        self.assert_execution(["crates/backend-python/src/lib.rs", "ada/new.ads"], ["python", "ada"])
        self.assert_execution(["crates/backend-rust/src/lib.rs", "python/new.py"], ["python", "rust"])

    def test_docs(self):
        self.assert_execution(["README.md", "docs/ci-reset.md", "LICENSE"], [])
        # An implementation named .md is not automatically documentation.
        self.assert_execution(["crates/ir/implementation.md"], list(smoke.BACKENDS))

    def test_workflows(self):
        self.assert_execution([".github/workflows/ci.yml"], [], True)
        self.assert_execution([".github/workflows/ci.yml", "scripts/pr_smoke.py"], list(smoke.BACKENDS), True)

    def test_unknown_ambiguous_and_unclassifiable(self):
        self.assert_execution(["new/implementation.xyz"], list(smoke.BACKENDS))
        for path in ("", "../python/a.py", "/python/a.py", "python//a.py", "python/./a.py",
                     "python/a\nb.py", "python/evil\\name.py", "python/\udcff.py", None):
            self.assert_execution([path], list(smoke.BACKENDS), True)
        self.assert_execution([], list(smoke.BACKENDS), True)

    def test_actual_added_deleted_and_renamed_diff(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root, stderr=subprocess.STDOUT).decode().strip()
            git("init", "-q")
            git("config", "user.email", "smoke@example.test")
            git("config", "user.name", "Smoke Test")
            (root / "python").mkdir()
            (root / "python/deleted.py").write_text("same bytes\n")
            git("add", ".")
            git("commit", "-qm", "base")
            base = git("rev-parse", "HEAD")
            (root / "ada").mkdir()
            git("mv", "python/deleted.py", "ada/renamed.adb")
            git("commit", "-qm", "rename")
            with patch.object(smoke, "ROOT", root):
                calls = []
                smoke.execute(*smoke.route(base, git("rev-parse", "HEAD")), calls.append)
                self.assertEqual(calls, ["python", "ada"])
            base = git("rev-parse", "HEAD")
            git("rm", "ada/renamed.adb")
            git("commit", "-qm", "delete")
            with patch.object(smoke, "ROOT", root):
                calls = []
                smoke.execute(*smoke.route(base, git("rev-parse", "HEAD")), calls.append)
                self.assertEqual(calls, ["ada"])

    def test_diff_errors_run_every_suite(self):
        for error in (OSError("git absent"), subprocess.CalledProcessError(128, "git")):
            with patch.object(smoke.subprocess, "check_output", side_effect=error):
                calls = []
                smoke.execute(*smoke.route("a" * 40, "b" * 40), calls.append, lambda: calls.append("syntax"))
                self.assertEqual(calls, ["syntax", *smoke.BACKENDS])
        with patch.object(smoke.subprocess, "check_output", return_value=b"python/\xff.py\0"):
            self.assertEqual(smoke.route("a" * 40, "b" * 40), (set(smoke.BACKENDS), True))


def float64_key(command):
    """Which CPP-OMS-004 Float64 smoke step a command is (a CPP_FLOAT64_MARKERS key), or None."""
    args = [str(part) for part in command]
    if Path(args[0]).name == "float64-consumer":
        return args[1] if len(args) > 1 else "edge"
    script = next((i for i, part in enumerate(args) if part.endswith(smoke.CPP_FLOAT64_ORACLE)), None)
    if script is not None:
        return "focused" if args[script + 1] == "corpus" else args[script + 1]
    return None


def float64_output(command):
    """Mocked exact Float64 smoke output, or None for other commands."""
    key = float64_key(command)
    return None if key is None else smoke.CPP_FLOAT64_MARKERS[key] + "\n"


class Execution(unittest.TestCase):
    def test_deliberate_failure_is_red(self):
        with self.assertRaises(subprocess.CalledProcessError):
            smoke.execute({"python"}, False,
                          lambda backend: smoke.checked([sys.executable, "-c", "raise SystemExit(7)"]))

    def test_missing_executable_marker_tests_and_skip_are_red(self):
        with self.assertRaises(FileNotFoundError):
            smoke.checked(["/nonexistent/pr-smoke-executable"])
        with self.assertRaises(RuntimeError):
            smoke.checked([sys.executable, "-c", "print('not executed')"], marker="PASSED")
        for text in ("", "test result: ok. 0 passed; 0 failed; 0 ignored",
                     "test result: ok. 2 passed; 0 failed; 1 ignored",
                     "skipping required probe\ntest result: ok. 1 passed; 0 failed; 0 ignored"):
            with self.subTest(text=text), self.assertRaises(RuntimeError):
                smoke.checked([sys.executable, "-c", f"print({text!r})"], tests=True)

    def test_actual_suites_never_invoke_unrelated_backend(self):
        for backend in smoke.BACKENDS:
            commands = []
            def checked(command, **kwargs):
                commands.append(" ".join(map(str, command)))
                if "--output" in command:
                    out = Path(command[command.index("--output") + 1])
                    out.mkdir()
                    for name in ("oam.hpp", "service_api.hpp", "service_codec.hpp"):
                        (out / name).write_text("")
                if Path(str(command[0])).name == "consumer":
                    return "6313 checks, 0 failures\n"
                if float64_output(command) is not None:
                    return float64_output(command)
                if Path(str(command[0])).name == "bounded-ascii-consumer":
                    return smoke.CPP_BOUNDED_ASCII_MARKER + "\n"
                if Path(str(command[0])).name == "structured-ascii-consumer":
                    return smoke.CPP_STRUCTURED_ASCII_MARKER + "\n"
                if Path(str(command[0])).name == "constrained-hex-consumer":
                    return smoke.CPP_HEX_MARKER + "\n"
                if Path(str(command[0])).name == "float32-consumer":
                    return smoke.CPP_FLOAT32_MARKER + "\n"
                if Path(str(command[0])).name == "choice-occurrence-consumer":
                    return smoke.CPP_CHOICE_OCCURRENCE_MARKER + "\n"
                if Path(str(command[0])).name == "time-zulu-consumer":
                    return smoke.CPP_TIME_ZULU_MARKER + "\n"
                if Path(str(command[0])).name == "polymorphic-consumer":
                    return smoke.CPP_POLYMORPHIC_MARKER + "\n"
                if any(str(part).endswith(smoke.CPP_UNICODE31_ORACLE) for part in command):
                    return smoke.CPP_UNICODE31_ORACLE_MARKER + "\n"
                if Path(str(command[0])).name == "unicode31-consumer":
                    return smoke.CPP_UNICODE31_MARKER + "\n"
                if Path(str(command[0])).name.startswith("shapes-"):
                    return "".join(smoke.cpp_shape_marker(*row[1:]) + "\n" for row in smoke.CPP_SHAPES)
                for binary, _, _, marker in smoke.CPP_RUNTIME_SUITES:
                    if Path(str(command[0])).name == binary:
                        return marker + "\n"
                if Path(str(command[0])).name == "cpp-uci-client-unit":
                    return smoke.CPP_CLIENT_UNIT_MARKER + "\n"
                if "--smoke" in command:
                    return smoke.CPP_WSS_SMOKE_MARKER + "\n"
                return ""
            with patch.object(smoke, "checked", side_effect=checked):
                smoke.execute({backend}, False)
            joined = "\n".join(commands)
            self.assertIn("cargo test --locked -p ams-gra-oms-backend-" + backend, joined)
            self.assertIn("cargo build --locked -p ams-gra-codegen-oms --bin", joined)
            for other in set(smoke.BACKENDS) - {backend}:
                self.assertNotIn("-p ams-gra-oms-backend-" + other, joined)
                self.assertNotIn("--language " + other, joined)
            self.assertNotIn("--workspace", joined)
            self.assertNotIn("deep-ci", joined)
            if backend == "python":
                self.assertIn("codec_runtime.py", joined)
            elif backend == "rust":
                self.assertIn("rustc --edition=2024 main.rs", joined)
            elif backend == "ada":
                self.assertIn("scripts/check-ada-oms-codec-001.py bridge", joined)
            elif backend == "cpp":
                self.assertIn("--language cpp", joined)
                self.assertIn("--with-codec", joined)
                self.assertIn("--test cpp_codec", joined)
                for flag in ("-std=c++17", "-Werror", "-Wconversion", "-Wold-style-cast"):
                    self.assertIn(flag, joined)
                self.assertIn("tests/cpp-codec/consumer.cpp", joined)
                self.assertIn("tests/cpp-codec/shapes_consumer.cpp", joined)
                for _, shape, _, _ in smoke.CPP_SHAPES:
                    self.assertIn(f"-DSHAPE_{shape}", joined)
                for _, source, _, _ in smoke.CPP_RUNTIME_SUITES:
                    self.assertIn(source, joined)
                self.assertIn(smoke.CPP_CLIENT_UNIT_SOURCE, joined)
                self.assertIn("cpp/oms-lacal-runtime/src/runtime.cpp", joined)
                self.assertIn("tests/fixtures/service-generate/runtime-test.xsd", joined)
                self.assertIn("tests/fixtures/cpp-codec/float64/float64.xsd", joined)
                self.assertIn("tests/cpp-codec/float64_consumer.cpp", joined)
                self.assertIn("float64_oracle.py corpus", joined)
                self.assertIn("float64_oracle.py check-encoding", joined)
                self.assertIn("tests/fixtures/cpp-codec/bounded-ascii/bounded-ascii.xsd", joined)
                self.assertIn("tests/cpp-codec/bounded_ascii_consumer.cpp", joined)
                self.assertIn("tests/fixtures/service-generate/codec-structured-ascii.xsd", joined)
                self.assertIn("tests/cpp-codec/structured_ascii_consumer.cpp", joined)
                self.assertIn("tests/cpp-codec/constrained_hex_consumer.cpp", joined)
                self.assertIn("tests/cpp-codec/float32_consumer.cpp", joined)
                self.assertNotIn("float32_oracle.py", joined)
                self.assertIn("tests/cpp-codec/choice_occurrence_consumer.cpp", joined)
                self.assertIn("tests/cpp-codec/time_zulu_consumer.cpp", joined)
                self.assertIn("tests/cpp-codec/polymorphic_consumer.cpp", joined)
                self.assertIn("tests/cpp-codec/unicode31_consumer.cpp", joined)
                self.assertIn("tests/cpp-codec/unicode31_oracle.py", joined)
                self.assertNotIn("authentic_choice_occurrence_consumer.cpp", joined)
                # Offline: the C++ smoke never fetches or reads authentic UCI
                # schemas and never starts Sleet.
                for forbidden in ("fetch-pinned-uci", "UCI_MessageDefinitions", "check-cpp-oms-002-real-log",
                                  "check-cpp-oms-003", "check-cpp-oms-004", "real_log_sleet",
                                  "real_position_report", "position_report", "sleet", "Sleet",
                                  "check-cpp-oms-005", "amti", "AMTI", "bounded_ascii_mutations",
                                  "check-cpp-oms-006", "structured_ascii_mutations", "structured_ascii_rows",
                                  "FileMetadata", "file_metadata", "constrained_hex_mutations"):
                    self.assertNotIn(forbidden, joined)
                self.assertNotIn("-fsanitize", joined)
                self.assertNotIn("clang", joined)
                self.assertNotIn("gnat", joined)
            else:
                self.assertIn("gnat --version", joined)
                self.assertIn("alr -n build", joined)

    def run_cpp_smoke(self, consumer_output="6313 checks, 0 failures\n", write_codec=True,
                      failing=None, missing=None, shape_outputs=None, runtime_outputs=None,
                      float64_outputs=None, bounded_ascii_output=None, structured_ascii_output=None,
                      hex_output=None, float32_output=None, choice_output=None, time_output=None,
                      polymorphic_output=None, unicode31_output=None, oracle31_output=None):
        float64_outputs = float64_outputs or {}
        if bounded_ascii_output is None:
            bounded_ascii_output = smoke.CPP_BOUNDED_ASCII_MARKER + "\n"
        if structured_ascii_output is None:
            structured_ascii_output = smoke.CPP_STRUCTURED_ASCII_MARKER + "\n"
        if hex_output is None:
            hex_output = smoke.CPP_HEX_MARKER + "\n"
        if float32_output is None:
            float32_output = smoke.CPP_FLOAT32_MARKER + "\n"
        if choice_output is None:
            choice_output = smoke.CPP_CHOICE_OCCURRENCE_MARKER + "\n"
        if time_output is None:
            time_output = smoke.CPP_TIME_ZULU_MARKER + "\n"
        if polymorphic_output is None:
            polymorphic_output = smoke.CPP_POLYMORPHIC_MARKER + "\n"
        if unicode31_output is None:
            unicode31_output = smoke.CPP_UNICODE31_MARKER + "\n"
        if oracle31_output is None:
            oracle31_output = smoke.CPP_UNICODE31_ORACLE_MARKER + "\n"
        shape_outputs = dict({shape: smoke.cpp_shape_marker(shape, checks, rejections) + "\n"
                              for _, shape, checks, rejections in smoke.CPP_SHAPES},
                             **(shape_outputs or {}))
        runtime_outputs = {**{binary: marker + "\n" for binary, _, _, marker in smoke.CPP_RUNTIME_SUITES},
                           "cpp-uci-client-unit": smoke.CPP_CLIENT_UNIT_MARKER + "\n",
                           "verified_wss.py": smoke.CPP_WSS_SMOKE_MARKER + "\n",
                           **(runtime_outputs or {})}
        seen = []
        def checked(command, **kwargs):
            seen.append((list(map(str, command)), kwargs))
            name = Path(str(command[0])).name
            if name == missing:
                raise FileNotFoundError(name)
            if failing and name == failing:
                raise subprocess.CalledProcessError(1, command)
            if "--output" in command:
                out = Path(command[command.index("--output") + 1])
                out.mkdir()
                for file in ("oam.hpp", "test.hpp", "service_api.hpp") + (("service_codec.hpp",) if write_codec else ()):
                    (out / file).write_text("")
            if name.startswith("shapes-"):
                return shape_outputs[name.removeprefix("shapes-")]
            if name == "bounded-ascii-consumer":
                return bounded_ascii_output
            if name == "structured-ascii-consumer":
                return structured_ascii_output
            if name == "constrained-hex-consumer":
                return hex_output
            if name == "float32-consumer":
                return float32_output
            if name == "choice-occurrence-consumer":
                return choice_output
            if name == "time-zulu-consumer":
                return time_output
            if name == "polymorphic-consumer":
                return polymorphic_output
            if name == "unicode31-consumer":
                return unicode31_output
            if any(part.endswith(smoke.CPP_UNICODE31_ORACLE) for part in map(str, command)):
                return oracle31_output
            if name in runtime_outputs:
                return runtime_outputs[name]
            if "--smoke" in command:
                return runtime_outputs["verified_wss.py"]
            if float64_key(command) in float64_outputs:
                return float64_outputs[float64_key(command)]
            if float64_output(command) is not None:
                return float64_output(command)
            return consumer_output if name == "consumer" else ""
        with tempfile.TemporaryDirectory() as directory, patch.object(smoke, "checked", side_effect=checked):
            smoke.cpp_smoke(Path(directory) / "consumer")
        return seen

    def test_cpp_smoke_executes_generation_compile_and_consumer(self):
        seen = self.run_cpp_smoke()
        commands = [" ".join(command) for command, _ in seen]
        self.assertEqual([c.split()[0] for c in commands if c.startswith(("g++", "cargo"))].count("g++"),
                         2 + len(smoke.CPP_SHAPES) + len(smoke.CPP_RUNTIME_SUITES) + 11)
        tls = next(c for c in commands if "runtime_tls_probe.cpp" in c)
        for flag in (*smoke.CPP_STRICT, "-O1", "-DAMS_GRA_LACAL_ENABLE_TLS=1", "-lssl", "-lcrypto"):
            self.assertIn(flag, tls.split())
        self.assertTrue(any("verified_wss.py offline" in c and c.endswith("--smoke") for c in commands))
        cargo = [kwargs for command, kwargs in seen if command[0] == "cargo"][0]
        self.assertTrue(cargo["tests"])
        self.assertIn("3 passed; 0 failed", cargo["marker"])
        cargo_command = [command for command, _ in seen if command[0] == "cargo"][0]
        for name in smoke.CPP_SMOKE_TESTS:
            self.assertIn(name, cargo_command)
        self.assertIn("--exact", cargo_command)
        generates = [c for c in commands if "--language cpp" in c]
        self.assertEqual(len(generates), 1 + len(smoke.CPP_SHAPES) + 10)
        unicode31_generate = generates.pop()
        polymorphic_generate = generates.pop()
        time_generate = generates.pop()
        for (fixture, shape, _, _), command in zip(smoke.CPP_SHAPES, generates[1:-7], strict=True):
            self.assertIn(f"tests/fixtures/{fixture}.xsd", command)
            self.assertIn(f"tests/fixtures/{fixture}.yaml", command)
            self.assertIn("--with-codec", command)
            compile_command = next(c for c in commands if f"-DSHAPE_{shape}" in c)
            self.assertIn("tests/cpp-codec/shapes_consumer.cpp", compile_command)
            for flag in smoke.CPP_STRICT:
                self.assertIn(flag, compile_command.split())
            run = next(i for i, c in enumerate(commands) if c.endswith(f"/shapes-{shape}") and " " not in c)
            self.assertGreater(run, commands.index(compile_command))
            self.assertGreater(commands.index(compile_command), commands.index(command))
        generate = generates[0]
        self.assertIn("service-generate", generate)
        self.assertIn("--with-codec", generate)
        self.assertIn("tests/fixtures/cpp-codec/oam.xsd", generate)
        self.assertIn("tests/fixtures/cpp-codec/service.yaml", generate)
        # Order: tests, generate, compile, execute the consumer, then the
        # CPP-OMS-002 shapes; the last command executes the final shape.
        order = [next(i for i, c in enumerate(commands) if needle in c)
                 for needle in ("--test cpp_codec", "service-generate", "-Werror")]
        order.append(next(i for i, c in enumerate(commands) if c.endswith("/consumer") and " " not in c))
        order.append(next(i for i, c in enumerate(commands) if "-DSHAPE_" in c))
        # CPP-OMS-003 runtime: generated after the shapes, then each suite is
        # strict-compiled and executed; the last command runs the mock suite.
        runtime_generate = generates[-7]
        self.assertIn("tests/fixtures/service-generate/runtime-test.xsd", runtime_generate)
        self.assertIn("tests/fixtures/service-generate/runtime-test.yaml", runtime_generate)
        self.assertIn("--with-codec", runtime_generate)
        order.append(commands.index(runtime_generate))
        for binary, source, needs_generated, _ in smoke.CPP_RUNTIME_SUITES:
            compile_command = next(c for c in commands if source in c)
            self.assertTrue(compile_command.startswith("g++ "))
            for flag in (*smoke.CPP_STRICT, "-pthread"):
                self.assertIn(flag, compile_command.split())
            self.assertIn("cpp/oms-lacal-runtime/include", compile_command)
            self.assertIn("cpp/oms-lacal-runtime/src/owp.cpp", compile_command)
            self.assertEqual("cpp/oms-lacal-runtime/src/runtime.cpp" in compile_command, needs_generated)
            self.assertEqual("/runtime-test" in compile_command.split(" -o ")[0], needs_generated)
            order.append(commands.index(compile_command))
            order.append(next(i for i, c in enumerate(commands) if c.endswith(f"/{binary}") and " " not in c))
        # CPP-OMS-008 standalone client unit test: strict compile with the
        # runtime sources and the client headers (no generated UCI), then run.
        compile_command = next(c for c in commands if smoke.CPP_CLIENT_UNIT_SOURCE in c)
        self.assertTrue(compile_command.startswith("g++ "))
        for flag in (*smoke.CPP_STRICT, "-pthread"):
            self.assertIn(flag, compile_command.split())
        for needle in ("cpp/oms-lacal-runtime/include", "examples/cpp-uci-client/src", *smoke.CPP_RUNTIME_SOURCES):
            self.assertIn(needle, compile_command)
        self.assertNotIn("/runtime-test", compile_command)
        order.append(commands.index(compile_command))
        order.append(next(i for i, c in enumerate(commands) if c.endswith("/cpp-uci-client-unit") and " " not in c))
        # CPP-OMS-004 Float64: generated after the runtime suites; corpus,
        # oracle self-test, strict compile, the three consumer modes, and the
        # oracle check of the encoder tokens comes last.
        float64_generate = generates[-6]
        self.assertIn("tests/fixtures/cpp-codec/float64/float64.xsd", float64_generate)
        self.assertIn("tests/fixtures/cpp-codec/float64/service.yaml", float64_generate)
        self.assertIn("--with-codec", float64_generate)
        order.append(commands.index(float64_generate))
        for needle in ("float64_oracle.py corpus", "float64_oracle.py selftest", "float64_consumer.cpp"):
            order.append(next(i for i, c in enumerate(commands) if needle in c))
        compile_command = next(c for c in commands if "float64_consumer.cpp" in c)
        for flag in smoke.CPP_STRICT:
            self.assertIn(flag, compile_command.split())
        for mode in ("", " decode ", " encode "):
            order.append(next(i for i, c in enumerate(commands)
                              if c.split()[0].endswith("/float64-consumer") and (mode in c if mode else " " not in c)))
        self.assertIn("focused-conversions.tsv", next(c for c in commands if " decode " in c))
        order.append(next(i for i, c in enumerate(commands) if "float64_oracle.py check-encoding" in c))
        # CPP-OMS-005 bounded ASCII: generated after Float64, strict compile,
        # and executing the consumer is the last command.
        bounded_generate = generates[-5]
        self.assertIn("tests/fixtures/cpp-codec/bounded-ascii/bounded-ascii.xsd", bounded_generate)
        self.assertIn("tests/fixtures/cpp-codec/bounded-ascii/service.yaml", bounded_generate)
        self.assertIn("--with-codec", bounded_generate)
        order.append(commands.index(bounded_generate))
        compile_command = next(c for c in commands if "bounded_ascii_consumer.cpp" in c)
        self.assertTrue(compile_command.startswith("g++ "))
        for flag in smoke.CPP_STRICT:
            self.assertIn(flag, compile_command.split())
        order.append(commands.index(compile_command))
        order.append(next(i for i, c in enumerate(commands)
                          if c.endswith("/bounded-ascii-consumer") and " " not in c))
        # CPP-OMS-006 structured ASCII: generated after bounded ASCII, strict
        # compile and execution, followed by constrained hexBinary.
        structured_generate = generates[-4]
        self.assertIn("tests/fixtures/service-generate/codec-structured-ascii.xsd", structured_generate)
        self.assertIn("tests/fixtures/service-generate/codec-structured-ascii.yaml", structured_generate)
        self.assertIn("--with-codec", structured_generate)
        order.append(commands.index(structured_generate))
        compile_command = next(c for c in commands if "structured_ascii_consumer.cpp" in c)
        self.assertTrue(compile_command.startswith("g++ "))
        for flag in smoke.CPP_STRICT:
            self.assertIn(flag, compile_command.split())
        order.append(commands.index(compile_command))
        order.append(next(i for i, c in enumerate(commands)
                          if c.endswith("/structured-ascii-consumer") and " " not in c))
        hex_generate = generates[-3]
        self.assertIn("tests/fixtures/cpp-codec/constrained-hex/constrained-hex.xsd", hex_generate)
        self.assertIn("tests/fixtures/cpp-codec/constrained-hex/service.yaml", hex_generate)
        compile_command = next(c for c in commands if "constrained_hex_consumer.cpp" in c)
        for flag in smoke.CPP_STRICT:
            self.assertIn(flag, compile_command.split())
        hex_run = next(i for i, c in enumerate(commands) if c.endswith("/constrained-hex-consumer") and " " not in c)
        order.extend([commands.index(hex_generate), commands.index(compile_command), hex_run])
        float32_generate = generates[-2]
        self.assertIn("tests/fixtures/cpp-codec/float32/float32.xsd", float32_generate)
        self.assertIn("tests/fixtures/cpp-codec/float32/service.yaml", float32_generate)
        compile_command = next(c for c in commands if "float32_consumer.cpp" in c)
        for flag in (*smoke.CPP_STRICT, "-pthread"):
            self.assertIn(flag, compile_command.split())
        float32_run = next(i for i, c in enumerate(commands) if c.endswith("/float32-consumer") and " " not in c)
        order.extend([commands.index(float32_generate), commands.index(compile_command), float32_run])
        choice_generate = generates[-1]
        self.assertIn("tests/fixtures/cpp-codec/choice-occurrence/choice-occurrence.xsd", choice_generate)
        self.assertIn("tests/fixtures/cpp-codec/choice-occurrence/service.yaml", choice_generate)
        self.assertIn("--with-codec", choice_generate)
        compile_command = next(c for c in commands if "choice_occurrence_consumer.cpp" in c)
        for flag in (*smoke.CPP_STRICT, "-pthread"):
            self.assertIn(flag, compile_command.split())
        choice_run = next(i for i, c in enumerate(commands) if c.endswith("/choice-occurrence-consumer") and " " not in c)
        order.extend([commands.index(choice_generate), commands.index(compile_command), choice_run])
        self.assertIn("tests/fixtures/cpp-codec/time-zulu/time-zulu.xsd", time_generate)
        self.assertIn("tests/fixtures/cpp-codec/time-zulu/service.yaml", time_generate)
        self.assertIn("--with-codec", time_generate)
        compile_command = next(c for c in commands if "time_zulu_consumer.cpp" in c)
        for flag in (*smoke.CPP_STRICT, "-pthread"):
            self.assertIn(flag, compile_command.split())
        time_run = next(i for i, c in enumerate(commands) if c.endswith("/time-zulu-consumer") and " " not in c)
        order.extend([commands.index(time_generate), commands.index(compile_command), time_run])
        self.assertIn("tests/fixtures/cpp-codec/polymorphic/polymorphic.xsd", polymorphic_generate)
        self.assertIn("tests/fixtures/cpp-codec/polymorphic/service.yaml", polymorphic_generate)
        self.assertIn("--with-codec", polymorphic_generate)
        compile_command = next(c for c in commands if "polymorphic_consumer.cpp" in c)
        for flag in (*smoke.CPP_STRICT, "-pthread"):
            self.assertIn(flag, compile_command.split())
        polymorphic_run = next(i for i, c in enumerate(commands)
                               if c.endswith("/polymorphic-consumer") and " " not in c)
        order.extend([commands.index(polymorphic_generate), commands.index(compile_command), polymorphic_run])
        # CPP-OMS-016: generate, independent oracle, strict compile, and the
        # consumer reading the oracle's rows is the last command.
        self.assertIn("tests/fixtures/cpp-codec/unicode31/unicode31.xsd", unicode31_generate)
        self.assertIn("tests/fixtures/cpp-codec/unicode31/service.yaml", unicode31_generate)
        self.assertIn("--with-codec", unicode31_generate)
        oracle_command = next(c for c in commands if "unicode31_oracle.py" in c)
        compile_command = next(c for c in commands if "unicode31_consumer.cpp" in c)
        for flag in (*smoke.CPP_STRICT, "-pthread"):
            self.assertIn(flag, compile_command.split())
        for needle in ("task066-unicode31-nd.tsv", "task066-corpus.tsv", oracle_command.split()[-1]):
            self.assertIn(needle, commands[-1])
        order.extend([commands.index(unicode31_generate), commands.index(oracle_command),
                      commands.index(compile_command), len(commands) - 1])
        self.assertEqual(order, sorted(order))
        self.assertTrue(commands[-1].split()[0].endswith("/unicode31-consumer"))

    def test_cpp_smoke_fails_closed(self):
        with self.assertRaises(FileNotFoundError):  # no compiler
            self.run_cpp_smoke(missing="g++")
        with self.assertRaises(subprocess.CalledProcessError):  # compile error
            self.run_cpp_smoke(failing="g++")
        with self.assertRaises(subprocess.CalledProcessError):  # failed test run
            self.run_cpp_smoke(failing="cargo")
        with self.assertRaises(subprocess.CalledProcessError):  # failed consumer
            self.run_cpp_smoke(failing="consumer")
        with self.assertRaises(RuntimeError):  # codec not generated
            self.run_cpp_smoke(write_codec=False)
        for output in ("", "0 checks, 0 failures\n", "5 checks, 0 failures\n",
                       "6313 checks, 2 failures\n", "no summary\n"):
            with self.subTest(output=output), self.assertRaises(RuntimeError):
                self.run_cpp_smoke(consumer_output=output)
        # CPP-OMS-002 shapes: a failing shape binary, or any summary that is not
        # exactly the expected positive/negative counts, fails the smoke.
        for _, shape, checks, rejections in smoke.CPP_SHAPES:
            with self.subTest(failing=shape), self.assertRaises(subprocess.CalledProcessError):
                self.run_cpp_smoke(failing=f"shapes-{shape}")
            for output in ("", "no summary\n",
                           smoke.cpp_shape_marker(shape, checks - 1, rejections) + "\n",
                           smoke.cpp_shape_marker(shape, checks, rejections + 1) + "\n",
                           smoke.cpp_shape_marker(shape, checks, 0) + "\n",
                           smoke.cpp_shape_marker(shape, checks, rejections) + " trailing\n",
                           f"CPP_OMS_002_SHAPES_FAILED failures=1 checks={checks}\n"):
                with self.subTest(shape=shape, output=output), self.assertRaises(RuntimeError):
                    self.run_cpp_smoke(shape_outputs={shape: output})
        # CPP-OMS-003 runtime suites: a failing binary, a compile error is
        # covered above; any summary other than the exact one fails.
        for binary, _, _, marker in smoke.CPP_RUNTIME_SUITES:
            with self.subTest(failing=binary), self.assertRaises(subprocess.CalledProcessError):
                self.run_cpp_smoke(failing=binary)
            fewer = re.sub(r"checks=(\d+)", lambda m: f"checks={int(m.group(1)) - 1}", marker)
            for output in ("", "no summary\n", fewer + "\n", marker + " trailing\n",
                           marker.replace("COMPLETE", "FAILED") + "\n"):
                with self.subTest(binary=binary, output=output), self.assertRaises(RuntimeError):
                    self.run_cpp_smoke(runtime_outputs={binary: output})
        # CPP-OMS-008 client unit test: a failing binary, or any summary other
        # than the exact one, fails the smoke.
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_cpp_smoke(failing="cpp-uci-client-unit")
        marker = smoke.CPP_CLIENT_UNIT_MARKER
        fewer = re.sub(r"checks=(\d+)", lambda m: f"checks={int(m.group(1)) - 1}", marker)
        for output in ("", "no summary\n", fewer + "\n", marker + " trailing\n", "1 of 129 checks failed\n"):
            with self.subTest(client_unit=output), self.assertRaises(RuntimeError):
                self.run_cpp_smoke(runtime_outputs={"cpp-uci-client-unit": output})
        for output in ("", smoke.CPP_WSS_SMOKE_MARKER + " trailing\n"):
            with self.subTest(wss=output), self.assertRaises(RuntimeError):
                self.run_cpp_smoke(runtime_outputs={"verified_wss.py": output})
        # CPP-OMS-004 Float64: a failing consumer, or any step whose summary
        # is not exactly the expected one (including any mismatch count).
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_cpp_smoke(failing="float64-consumer")
        for key, marker in smoke.CPP_FLOAT64_MARKERS.items():
            worse = re.sub(r"(mismatches|failures)=0", r"\1=1", marker)
            fewer = re.sub(r"(rows|checks|conversions)=(\d+)", lambda m: f"{m.group(1)}={int(m.group(2)) - 1}",
                           marker, count=1)
            for output in ("", "no summary\n", worse + "\n", fewer + "\n", marker + " trailing\n"):
                if output == marker + "\n":
                    continue
                with self.subTest(step=key, output=output), self.assertRaises(RuntimeError):
                    self.run_cpp_smoke(float64_outputs={key: output})

        # CPP-OMS-005 bounded ASCII: a failing consumer, or any summary that
        # is not exactly the expected positive/negative counts.
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_cpp_smoke(failing="bounded-ascii-consumer")
        marker = smoke.CPP_BOUNDED_ASCII_MARKER
        fewer = re.sub(r"checks=(\d+)", lambda m: f"checks={int(m.group(1)) - 1}", marker)
        for output in ("", "no summary\n", fewer + "\n", marker.replace("rejections=148", "rejections=0") + "\n",
                       marker + " trailing\n", "1 failure(s) of 289 checks\n"):
            with self.subTest(bounded_ascii=output), self.assertRaises(RuntimeError):
                self.run_cpp_smoke(bounded_ascii_output=output)

        # CPP-OMS-006 structured ASCII: same fail-closed rules.
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_cpp_smoke(failing="structured-ascii-consumer")
        marker = smoke.CPP_STRUCTURED_ASCII_MARKER
        fewer = re.sub(r"checks=(\d+)", lambda m: f"checks={int(m.group(1)) - 1}", marker)
        for output in ("", "no summary\n", fewer + "\n", marker.replace("rejections=166", "rejections=0") + "\n",
                       marker + " trailing\n", "1 failure(s) of 323 checks\n"):
            with self.subTest(structured_ascii=output), self.assertRaises(RuntimeError):
                self.run_cpp_smoke(structured_ascii_output=output)

    def test_cpp_hex_smoke_fails_closed(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_cpp_smoke(failing="constrained-hex-consumer")
        marker = smoke.CPP_HEX_MARKER
        for output in ("", marker.replace("272", "271"), marker.replace("rejections=67", "rejections=0"),
                       marker + " trailing\n"):
            with self.subTest(hex_output=output), self.assertRaises(RuntimeError):
                self.run_cpp_smoke(hex_output=output)

    def test_cpp_smoke_missing_compiler_is_red_for_real(self):
        with patch.object(smoke.subprocess, "run", side_effect=FileNotFoundError("g++")), \
                tempfile.TemporaryDirectory() as directory, self.assertRaises(FileNotFoundError):
            smoke.cpp_smoke(Path(directory) / "consumer")

    def test_cpp_float32_smoke_fails_closed(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_cpp_smoke(failing="float32-consumer")
        marker = smoke.CPP_FLOAT32_MARKER
        for output in ("", marker.replace("rejections=36", "rejections=0"), marker + " trailing\n"):
            with self.subTest(float32_output=output), self.assertRaises(RuntimeError):
                self.run_cpp_smoke(float32_output=output)

    def test_cpp_choice_occurrence_smoke_fails_closed(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_cpp_smoke(failing="choice-occurrence-consumer")
        marker = smoke.CPP_CHOICE_OCCURRENCE_MARKER
        for output in ("", marker.replace("rejections=24", "rejections=0"), marker + " trailing\n"):
            with self.subTest(choice_output=output), self.assertRaisesRegex(RuntimeError, "Choice occurrence"):
                self.run_cpp_smoke(choice_output=output)

    def test_cpp_time_zulu_smoke_fails_closed(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_cpp_smoke(failing="time-zulu-consumer")
        marker = smoke.CPP_TIME_ZULU_MARKER
        for output in ("", marker.replace("rejections=30", "rejections=0"), marker + " trailing\n"):
            with self.subTest(time_output=output), self.assertRaisesRegex(RuntimeError, "Time consumer"):
                self.run_cpp_smoke(time_output=output)

    def test_cpp_polymorphic_smoke_fails_closed(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_cpp_smoke(failing="polymorphic-consumer")
        marker = smoke.CPP_POLYMORPHIC_MARKER
        for output in ("", marker.replace("rejections=43", "rejections=0"), marker + " trailing\n"):
            with self.subTest(polymorphic_output=output), self.assertRaisesRegex(RuntimeError, "polymorphic consumer"):
                self.run_cpp_smoke(polymorphic_output=output)

    def test_cpp_unicode31_smoke_fails_closed(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_cpp_smoke(failing="unicode31-consumer")
        marker = smoke.CPP_UNICODE31_MARKER
        for output in ("", marker.replace("rejections=72", "rejections=0"), marker.split("\n")[0],
                       marker + " trailing\n"):
            with self.subTest(unicode31_output=output), self.assertRaisesRegex(RuntimeError, "Unicode consumer"):
                self.run_cpp_smoke(unicode31_output=output)
        for output in ("", "CPP_OMS_016_ORACLE cases=0 accepted=0\n"):
            with self.subTest(oracle31_output=output), self.assertRaisesRegex(RuntimeError, "Unicode oracle"):
                self.run_cpp_smoke(oracle31_output=output)

    def test_actual_main_outcome_gate_fails_on_every_unsuccessful_result(self):
        text = (smoke.ROOT / ".github/workflows/ci.yml").read_text()
        gate = text.split("  main-ci-required:\n", 1)[1]
        script = gate.split("          python3 - <<'PYTHON'\n", 1)[1].split("          PYTHON", 1)[0]
        script = "\n".join(line[10:] for line in script.splitlines())
        for result in ("success", "failure", "skipped", "cancelled", "timed_out"):
            with self.subTest(result=result):
                env = dict(os.environ, NEEDS_JSON=json.dumps({"deep-qualification": {"result": result}}))
                completed = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True)
                self.assertEqual(completed.returncode == 0, result == "success")

    def test_main_workflow_contract(self):
        workflows = smoke.ROOT / ".github/workflows"
        for file in ("ci.yml", "ci002-validation.yml"):
            self.assertNotIn("  pull_request:", (workflows / file).read_text())
        main = (workflows / "ci.yml").read_text()
        for retired in ("needs.changes", "ci-policy.py", "check-ci-split.sh", "ci-required-gate.py"):
            self.assertNotIn(retired, main)
        self.assertIn("uses: ./.github/workflows/deep-ci.yml", main)
        self.assertIn("  workflow_dispatch:", main)
        self.assertNotIn("inputs.selection", (workflows / "deep-ci.yml").read_text())


class ParallelWorkflow(unittest.TestCase):
    languages = ("cpp", "ada", "rust", "python")
    mandatory = ("route", "ci-contracts", "static-validation")
    dependencies = ("route", *(f"smoke-{lang}" for lang in languages), "ci-contracts", "static-validation")
    checkout = ("uses: actions/checkout@v4\n        with:\n          ref: ${{ github.sha }}\n"
                "          persist-credentials: false")
    full_checkout = checkout.replace("          persist-credentials:",
                                     "          fetch-depth: 0\n          persist-credentials:")
    rust = "uses: dtolnay/rust-toolchain@1.95.0"

    def setUp(self):
        self.header, self.jobs = blocks((smoke.ROOT / ".github/workflows/pr-smoke.yml").read_text())

    def job(self, name):
        header, steps = self.jobs[name].split("    steps:\n", 1)
        return header.splitlines(), [step.rstrip() for step in re.split(r"^      - ", steps, flags=re.M)[1:]]

    def body(self, name, index):
        # Execute the exact inline run block, not a copy of the gate logic.
        return "\n".join(line.removeprefix("          ") for line in
                         self.job(name)[1][index].split("        run: |\n", 1)[1].splitlines())

    def test_exact_trigger_permissions_concurrency_and_dag(self):
        self.assertEqual(self.header.split(), (
            "name: PR smoke on: pull_request: permissions: contents: read concurrency: "
            "group: pr-smoke-${{ github.event.pull_request.number }} cancel-in-progress: true "
            "env: PYTHONDONTWRITEBYTECODE: '1'").split())
        self.assertCountEqual(self.jobs, (*self.dependencies, "smoke-complete"))
        for name, text in self.jobs.items():
            with self.subTest(job=name):
                self.assertNotRegex(text, r"(?m)^ {8}(?:if|continue-on-error)\s*:")
                for forbidden in ("matrix:", "secrets.", "continue-on-error", "actions/cache",
                                  "download-artifact", "CARGO_TARGET_DIR"):
                    self.assertNotIn(forbidden, text)
        runner = "    runs-on: ubuntu-24.04"
        for validator in self.mandatory[1:]:
            self.assertEqual(self.job(validator)[0], [runner, "    timeout-minutes: 30"])
        for lang in self.languages:
            self.assertEqual(self.job(f"smoke-{lang}")[0], [
                "    needs: route", f"    if: needs.route.outputs.{lang} == 'true'",
                runner, "    timeout-minutes: 30",
            ])
        self.assertEqual(self.job("route")[0], [runner, "    timeout-minutes: 5", "    outputs:", *(
            f"      {key}: ${{{{ steps.route.outputs.{key} }}}}" for key in (*self.languages, "workflows")
        )])
        aggregate, steps = self.job("smoke-complete")
        self.assertEqual(aggregate, [
            "    name: PR smoke", f"    needs: [{', '.join(self.dependencies)}]",
            "    if: ${{ always() }}", runner, "    timeout-minutes: 5",
        ])
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].split("        run: |\n", 1)[0],
                         "name: Require successful PR qualification\n        env:\n"
                         "          NEEDS_JSON: ${{ toJSON(needs) }}\n")

    def test_language_jobs_keep_exact_runs_and_isolated_toolchains(self):
        boost = """name: Install Boost.Beast and OpenSSL for the C++ LA-CAL runtime smoke
        run: |
          set -euo pipefail
          sudo apt-get update
          sudo apt-get install --no-install-recommends -y libboost-dev libssl-dev openssl
          dpkg-query -W libboost-dev libboost1.83-dev libssl-dev openssl"""
        alire = "\n".join((
            "name: Install Alire for one Ada toolchain",
            "        run: |",
            "          set -euo pipefail",
            '          curl --fail --location --retry 3 --output "$RUNNER_TEMP/alire.zip" '
            "https://github.com/alire-project/alire/releases/download/v2.1.1/alr-2.1.1-bin-x86_64-linux.zip",
            '          echo "09c66bcd8c35dd4b97b72c3d9b76e44caa6964a2db35aba069f396f00f1f64c7  '
            '$RUNNER_TEMP/alire.zip" | sha256sum --check --strict',
            '          unzip -q "$RUNNER_TEMP/alire.zip" -d "$RUNNER_TEMP/alire"',
            '          echo "$RUNNER_TEMP/alire/bin" >> "$GITHUB_PATH"',
        ))
        setup_python = "uses: actions/setup-python@v5\n        with:\n          python-version: '3.11'"
        standalone = ("name: Standalone Cargo dependency preparation smoke\n"
                      "        run: python3 scripts/check-qualification-cargo.py")
        display = {"cpp": "C++", "ada": "Ada", "rust": "Rust", "python": "Python"}
        setup = {"cpp": [boost], "ada": [alire], "rust": [], "python": [setup_python]}
        for lang in self.languages:
            with self.subTest(language=lang):
                python = "python" if lang == "python" else "python3"
                command = f"name: {display[lang]} smoke\n        run: {python} scripts/pr_smoke.py run {lang}"
                self.assertEqual(self.job(f"smoke-{lang}")[1], [self.checkout, self.rust, *setup[lang],
                                 command, *([standalone] if lang == "rust" else [])])

    def test_workflow_contracts_and_syntax_run_without_a_diff_route(self):
        checkout, contract = self.job("ci-contracts")[1]
        self.assertEqual(checkout, self.full_checkout)
        self.assertEqual(contract.splitlines(), [
            "name: Validate mandatory workflow contracts",
            "        shell: bash",
            "        run: |",
            "          set -euo pipefail",
            "          python3 scripts/test-task077b-ci-layout.py",
            "          python3 -m unittest discover -s scripts -p 'test_ada_deep_pack.py'",
            "          PYTHONPATH=scripts python3 -m unittest test_validate_uci_pages.MemberDestinationTests.test_pages_checkout_preserves_history_and_security",
            "          python3 -m unittest discover -s scripts -p 'test_real_uci*.py'",
            "          python3 scripts/test-task060-ci-wrappers.py",
            "          python3 scripts/test-task061-ci-wrappers.py",
            "          python3 scripts/test-task062-ci-wrappers.py",
            "          python3 scripts/test-task063-ci-wrappers.py",
            "          python3 scripts/test-task066-ci-wrappers.py",
            "          python3 -m unittest discover -s scripts -p 'test_rust_orders_metadata_runner.py'",
        ])
        checkout, router, inventory, install, syntax = self.job("static-validation")[1]
        self.assertEqual(checkout, self.full_checkout)
        self.assertEqual(router, "name: Router and execution regression tests\n"
                         "        run: python3 -m unittest discover -s scripts -p test_pr_smoke.py -v")
        self.assertEqual(inventory, "name: OMS completion inventory mutation controls\n"
                         "        run: python3 -m unittest discover -s scripts -p test_oms_coverage.py -k InventoryTests -v")
        self.assertEqual(install.splitlines(), [
            "name: Install workflow syntax validator",
            "        run: |",
            "          set -euo pipefail",
            '          curl --fail --location --retry 3 --output "$RUNNER_TEMP/actionlint.tar.gz" '
            "https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz",
            '          echo "8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8  '
            '$RUNNER_TEMP/actionlint.tar.gz" | sha256sum --check --strict',
            '          mkdir -p "$RUNNER_TEMP/smoke-tools"',
            '          tar -xzf "$RUNNER_TEMP/actionlint.tar.gz" -C "$RUNNER_TEMP/smoke-tools" actionlint',
            '          echo "$RUNNER_TEMP/smoke-tools" >> "$GITHUB_PATH"',
        ])
        self.assertEqual(syntax, "name: Validate workflow syntax\n        run: bash scripts/check-ci-actionlint.sh")

    def test_router_binds_both_parents_and_routes_actual_merge(self):
        checkout, route = self.job("route")[1]
        self.assertEqual(checkout, self.full_checkout)
        self.assertEqual(route.split("        run: |\n", 1)[0],
                         "name: Route actual proposed merge diff\n        id: route\n        env:\n"
                         "          BASE_SHA: ${{ github.event.pull_request.base.sha }}\n"
                         "          HEAD_SHA: ${{ github.event.pull_request.head.sha }}\n"
                         "          MERGE_SHA: ${{ github.sha }}\n")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

            def commit(path):
                path = root / path
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("fixture\n")
                git("add", ".")
                git("commit", "-qm", "fixture")
                return git("rev-parse", "HEAD")

            git("init", "-qb", "main")
            git("config", "user.name", "Smoke Test")
            git("config", "user.email", "smoke@example.test")
            (root / "scripts").mkdir()
            (root / "scripts/pr_smoke.py").write_bytes(Path(smoke.__file__).read_bytes())
            old_base = commit("docs/setup.md")
            git("switch", "-qc", "topic")
            commit("python/probe.py")
            head = commit("crates/backend-rust/probe.rs")
            git("switch", "-q", "main")
            base = commit("ada/base-change.ads")
            git("merge", "-q", "--no-ff", "topic")
            merge = git("rev-parse", "HEAD")
            output = root / "router-outputs"
            for b, h, m, matches in ((base, head, merge, True), (old_base, head, merge, False),
                                     (base, head, head, False), (base, base, merge, False)):
                with self.subTest(base=b, head=h, merge=m):
                    output.unlink(missing_ok=True)
                    env = dict(os.environ, BASE_SHA=b, HEAD_SHA=h, MERGE_SHA=m, GITHUB_OUTPUT=str(output))
                    result = subprocess.run(["bash", "-c", self.body("route", 1)], cwd=root,
                                            env=env, capture_output=True, text=True)
                    self.assertEqual(result.returncode == 0, matches, result.stderr)
                    if matches:
                        self.assertCountEqual(output.read_text().splitlines(),
                                              ["cpp=false", "ada=false", "python=true", "rust=true", "workflows=false"])
                    else:
                        self.assertFalse(output.exists())

    def needs_for(self, selected, workflows=False):
        needs = {job: {"result": "success", "outputs": {}} for job in self.dependencies}
        needs["route"]["outputs"] = {lang: str(lang in selected).lower() for lang in self.languages}
        needs["route"]["outputs"]["workflows"] = str(workflows).lower()
        for lang in set(self.languages) - set(selected):
            needs[f"smoke-{lang}"]["result"] = "skipped"
        return needs

    def assert_gate(self, needs, diagnostic=None):
        result = subprocess.run(["bash", "-c", self.body("smoke-complete", 0)],
                                env=dict(os.environ, NEEDS_JSON=json.dumps(needs)),
                                capture_output=True, text=True)
        if diagnostic is None:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "PR smoke qualification complete")
        else:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(diagnostic, result.stderr)
            self.assertFalse(result.stdout)

    def test_aggregate_accepts_equivalent_routes(self):
        cases = [(["docs/notes.md"], (), False), ([".github/workflows/ci.yml"], (), True),
                 (["crates/codegen-core/src/lib.rs"], self.languages, False),
                 (["scripts/pr_smoke.py", ".github/workflows/ci.yml"], self.languages, True)]
        paths = {lang: f"crates/backend-{lang}/src/lib.rs" for lang in self.languages}
        cases.extend(([path], (lang,), False) for lang, path in paths.items())
        cases.extend([([paths["cpp"], paths["ada"]], ("cpp", "ada"), False),
                      (list(paths.values()), self.languages, False)])
        for changed, languages, workflows in cases:
            with self.subTest(changed=changed):
                self.assertEqual(smoke.classify(changed), (set(languages), workflows))
                self.assert_gate(self.needs_for(languages, workflows))

    def test_aggregate_rejects_incomplete_or_unsuccessful_qualification(self):
        for job in self.dependencies:
            for status in ("failure", "cancelled", "skipped", "timed_out", None):
                with self.subTest(job=job, result=status):
                    needs = self.needs_for(self.languages)
                    needs[job]["result"] = status
                    diagnostic = "Routing did not succeed" if job == "route" else f"{job}: expected success"
                    self.assert_gate(needs, diagnostic)
            with self.subTest(missing_job=job):
                needs = self.needs_for(self.languages)
                del needs[job]
                self.assert_gate(needs, "Unexpected or missing PR smoke dependencies")
        for status in ("success", "failure", "cancelled", None):
            with self.subTest(unselected_result=status):
                needs = self.needs_for(("rust",))
                needs["smoke-cpp"]["result"] = status
                self.assert_gate(needs, "smoke-cpp: expected skipped")

    def test_aggregate_rejects_invalid_or_missing_route_outputs(self):
        for key in (*self.languages, "workflows"):
            with self.subTest(missing=key):
                needs = self.needs_for(())
                del needs["route"]["outputs"][key]
                self.assert_gate(needs, "Unexpected or missing routing outputs")
            for value in ("", "TRUE", "yes", True, None):
                with self.subTest(output=key, value=value):
                    needs = self.needs_for(())
                    needs["route"]["outputs"][key] = value
                    self.assert_gate(needs, f"Invalid routing output {key}")
        for outputs in (None, {}, {"other": "true"}):
            with self.subTest(outputs=outputs):
                needs = self.needs_for(())
                needs["route"]["outputs"] = outputs
                self.assert_gate(needs, "Unexpected or missing routing outputs")


if __name__ == "__main__":
    unittest.main()