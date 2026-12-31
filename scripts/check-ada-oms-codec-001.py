#!/usr/bin/env python3
"""ADA-OMS-CODEC-001: qualification of the Ada cpp17-charconv-v1 codec runtime.

  bridge     the private C ABI alone: edges, locale, floating-point controls and
             the full Float32/Float64 oracle corpora, per C++ compiler
  mutations  the same checks must fail for every seeded defect
  float32    the Float32 corpora through generated Ada codecs (needs --setup)

The Float64 corpus, conformance and floating-point environment gates of the
generated Ada codecs are the existing scripts/task097 ones, run with
`--runtime cpp17-charconv-v1`. Expected values come only from the existing
exact-rational oracles; no result is accepted without its exact marker.
"""
import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SUPPORT = ROOT / "ada/oms-json-support"
TESTS = ROOT / "tests/ada-cpp17-codec"
RUNTIME = "cpp17-charconv-v1"
STRICT = ["-std=c++17", "-O2", "-Wall", "-Wextra", "-Wpedantic", "-Werror", "-Wconversion",
          "-Wsign-conversion", "-Wshadow", "-Wold-style-cast", "-Wcast-align", "-Wdouble-promotion"]
ENVIRONMENT = {"x86_64": "accepted=1 refused=8", "aarch64": "accepted=2 refused=7"}
CORPORA = [("decode", "32", "rows=16968 overflow=6"), ("encode", "32", "rows=10758 overflow=0"),
           ("decode", "64", "rows=27167 overflow=5"), ("encode", "64", "rows=20474 overflow=0")]
CORE, BRIDGE = "ams_gra_oms_charconv.hpp", "ams_gra_oms_charconv_bridge.cpp"
# (name, file, original, replacement, the check that must notice)
MUTANTS = [
    ("binary32 through binary64", CORE,
     "Float result = Float(0);\n    const std::from_chars_result parsed = std::from_chars(first, last, result,",
     "double wide = 0;\n    Float result = Float(0);\n    const std::from_chars_result parsed = std::from_chars(first, last, wide,",
     "edges"),
    ("underflow loses the sign", CORE, "value = lexeme[0] == '-' ? -Float(0) : Float(0);", "value = Float(0);", "edges"),
    ("overflow accepted as zero", CORE, "return adjusted < 0;", "return adjusted < 0 || adjusted > 0;", "edges"),
    ("underflow reported as overflow", CORE, "return adjusted < 0;", "return adjusted < -400;", "decode"),
    ("-0 formatted as 0", CORE, "const bool negative = text[0] == '-';",
     "const bool negative = text[0] == '-' && value != Float(0);", "encode"),
    ("digits dropped", CORE, "digits(digit_buffer, digit_count);",
     "digits(digit_buffer, digit_count > 16 ? 16 : digit_count);", "encode"),
    ("decimal point misplaced", CORE, "const int n = exponent + 1;", "const int n = exponent + 2;", "edges"),
    ("layout threshold", CORE, "-6 < n && n <= 0", "-7 < n && n <= 0", "edges"),
    ("special spelling", CORE, 'text == "-Infinity"', 'text == "-INF"', "edges"),
    ("grammar not checked", BRIDGE, "|| !is_json_number(lexeme)", "", "edges"),
    ("leading zero accepted", BRIDGE, "|| (whole_digits > 1 && text[whole] == '0')", "", "edges"),
    ("environment not checked", BRIDGE, "bool environment_is_supported() noexcept {",
     "bool environment_is_supported() noexcept {\n    return true;", "environment"),
    ("capacity not checked", BRIDGE, "|| token.size > capacity", "", "edges"),
]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


class Campaign:
    def __init__(self, scratch):
        self.scratch = scratch.resolve()
        self.scratch.mkdir(parents=True, exist_ok=False)
        self.results = []

    def attempt(self, label, command, cwd=ROOT, env=None):
        command = list(map(str, command))
        result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=3600)
        (self.scratch / f"{label}.log").write_text(
            f"+ {shlex.join(command)}\n{result.stdout}{result.stderr}\nexit {result.returncode}\n")
        return result

    def run(self, label, command, marker=None, **kwargs):
        result = self.attempt(label, command, **kwargs)
        require(result.returncode == 0, f"{label}: exit {result.returncode}; see {self.scratch / label}.log")
        require(marker is None or marker in result.stdout.splitlines(), f"{label}: missing marker {marker!r}")
        return result.stdout

    def corpora(self):
        self.run("oracle32", [sys.executable, "-I", ROOT / "tests/cpp-codec/float32_oracle.py", self.scratch / "32"],
                 "CPP_OMS_010_ORACLE decode=16968 encode=10758 overflow=6")
        oracle64 = ROOT / "tests/cpp-codec/float64_oracle.py"
        self.run("oracle64", [sys.executable, "-I", oracle64, "corpus", self.scratch / "oracle64"])
        self.run("oracle64-selftest", [sys.executable, "-I", oracle64, "selftest"],
                 "CPP_OMS_004_ORACLE_SELFTEST cases=18 failures=0")
        sys.path.insert(0, str(ROOT / "tests/cpp-codec"))
        import float64_oracle
        (self.scratch / "64").mkdir()
        full = self.scratch / "oracle64/full"
        # One two-column format for both widths; the frozen rows are unchanged.
        (self.scratch / "64/decode.tsv").write_text("".join(
            line.split("\t", 1)[1] for line in (full / "conversions.tsv").read_text().splitlines(keepends=True)))
        (self.scratch / "64/encode.tsv").write_text("".join(
            f"{bits}\t{float64_oracle.expected_token(int(bits, 16))}\n"
            for bits in (full / "encoding.tsv").read_text().split()))
        decode32 = self.scratch / "32/decode.tsv"
        decode32.write_text(decode32.read_text().replace("overflow\t", "OVERFLOW\t"))

    def compile(self, label, compiler, flags, sources):
        binary = self.scratch / f"{label}.bin"
        return binary, self.attempt(f"{label}-compile", [
            *shlex.split(compiler), *STRICT, *flags, "-I", sources, TESTS / "bridge_consumer.cpp", sources / BRIDGE,
            "-o", binary])

    def bridge(self, compiler, flags, runner, machine, locale_required):
        name = "-".join([Path(shlex.split(compiler)[0]).name, *("sanitized" for f in flags if "sanitize=" in f)][:2])
        label = f"bridge-{machine}-{name}"
        version = self.run(f"{label}-version", [*shlex.split(compiler), "--version"]).splitlines()[0]
        binary, built = self.compile(label, compiler, flags, SUPPORT / "cpp17")
        require(built.returncode == 0, f"{label}: compile failed")
        command = [*shlex.split(runner), binary]
        self.run(f"{label}-edges", [*command, "edges"], "ADA_OMS_CODEC_001_BRIDGE_EDGES checks=155")
        self.run(f"{label}-environment", [*command, "environment"],
                 f"ADA_OMS_CODEC_001_BRIDGE_ENVIRONMENT {ENVIRONMENT[machine]}")
        for mode, width, counts in CORPORA:
            self.run(f"{label}-{mode}{width}", [*command, mode, width, self.scratch / width / f"{mode}.tsv"],
                     f"ADA_OMS_CODEC_001_BRIDGE_{mode.upper()} width={width} {counts} mismatches=0")
        locale = self.attempt(f"{label}-locale", [*command, "locale"])
        require(locale.returncode == 0 or (locale.returncode == 77 and not locale_required), f"{label}: locale")
        self.results.append(dict(stage="bridge", machine=machine, compiler=version, flags=flags,
                                 runner=runner or "native", comma_locale=locale.returncode == 0))
        print(f"BRIDGE {machine} {version} {'sanitized ' if flags else ''}{runner or 'native'} "
              f"comma_locale={'yes' if locale.returncode == 0 else 'not installed'}", flush=True)

    def mutations(self, compiler):
        for index, (name, file, old, new, check) in enumerate(MUTANTS):
            sources = self.scratch / f"mutant-{index}"
            shutil.copytree(SUPPORT / "cpp17", sources)
            text = (sources / file).read_text()
            require(text.count(old) == 1, f"mutant {name!r} does not apply once")
            text = text.replace(old, new)
            if name.startswith("binary32 through"):
                text = text.replace("        value = result;\n", "        value = static_cast<Float>(wide);\n", 1)
            (sources / file).write_text(text)
            binary, built = self.compile(f"mutant-{index}", compiler, ["-Wno-error"], sources)
            require(built.returncode == 0, f"mutant {name!r} did not compile, so it proves nothing")
            arguments = [[check, width, self.scratch / width / f"{check}.tsv"] for width in ("32", "64")] \
                if check in ("decode", "encode") else [[check]]
            codes = [self.attempt(f"mutant-{index}-{i}", [binary, *argv]).returncode for i, argv in enumerate(arguments)]
            require(any(codes), f"mutant survived: {name}")
            print(f"MUTANT DETECTED {name} by {check}", flush=True)
        self.results.append(dict(stage="mutations", detected=len(MUTANTS), total=len(MUTANTS)))

    def float32(self, setup, generator, cxx):
        """Generated FloatPayload codecs; provisioning is scripts/task096/setup.py."""
        setup = setup.resolve()
        consumer = self.scratch / "consumer"
        fixture = ROOT / "tests/fixtures/service-generate/codec-ada-float32"
        common = [generator.resolve(), "service-generate", "--schema", fixture.with_suffix(".xsd"), "--contract",
                  fixture.with_suffix(".yaml"), "--language", "ada", "--world", "closed-schema"]
        self.run("plain", [*common, "--output", self.scratch / "plain"])
        self.run("generate", [*common, "--with-codec", "--ada-codec-runtime", RUNTIME, "--output", consumer])
        for path in (self.scratch / "plain").iterdir():
            require(path.read_bytes() == (consumer / path.name).read_bytes(), f"public artifact changed: {path.name}")
        shutil.copy2(TESTS / "float32_corpus.adb", consumer)
        shutil.copy2(ROOT / "tests/ada-generated-codec/float32_consumer.adb", consumer)
        shutil.copytree(SUPPORT, self.scratch / "support", ignore=shutil.ignore_patterns("obj*"))
        env = dict(os.environ, HOME=str(setup / "home"), XDG_CONFIG_HOME=str(setup / "home/.config"),
                   XDG_CACHE_HOME=str(setup / "home/.cache"), XDG_DATA_HOME=str(setup / "home/.local/share"))
        printed = self.run("printenv", ["alr", "-s", setup / "settings", "-n", "printenv"],
                           cwd=setup / "consumer", env=env)
        provider = setup / "consumer/alire/cache/dependencies"
        shutil.copytree(provider, self.scratch / "provider")
        environment = self.scratch / "environment.sh"
        environment.write_text(printed.replace(str(provider), str(self.scratch / "provider")))
        (consumer / "consumer.gpr").write_text(
            'with "../support/ams_gra_oms_json_cpp17";\nproject Consumer is\n'
            'for Source_Dirs use ("."); for Object_Dir use "obj"; for Exec_Dir use "bin";\n'
            'for Main use ("float32_corpus.adb", "float32_consumer.adb");\n'
            'package Compiler is for Default_Switches ("Ada") use ("-gnat2022", "-gnato", "-O0");\n'
            'end Compiler; end Consumer;\n')

        def shell(command):
            return ["sh", "-ec", f". {shlex.quote(str(environment))}; exec {shlex.join(map(str, command))}"]

        version = self.run("gnat", shell(["gnat", "--version"])).splitlines()[0]
        for policy in ("Normal", "Check", "Ignore"):
            command = ["gprbuild", "-P", "consumer.gpr", "-p", "-f", f"-XAMS_GRA_OMS_CXX={cxx}"]
            if policy != "Normal":
                configuration = self.scratch / f"{policy}.adc"
                configuration.write_text(f"pragma Assertion_Policy ({policy});\n")
                command += ["-cargs:Ada", f"-gnatec={configuration}"]
            self.run(f"{policy}-build", shell(command), cwd=consumer)
            for mode, counts in (("decode", "rows= 16968 overflow= 6"), ("encode", "rows= 10758 overflow= 0")):
                self.run(f"{policy}-{mode}", [consumer / "bin/float32_corpus", mode, self.scratch / f"32/{mode}.tsv"],
                         f"ADA_OMS_CODEC_001_FLOAT32 mode={mode} {counts}")
            golden = self.run(f"{policy}-golden", [consumer / "bin/float32_consumer",
                              ROOT / "tests/fixtures/service-generate/task095-populated.json"])
            require(golden.startswith("TASK095_GENERATED_COMPLETE "), f"{policy}: composition consumer incomplete")
            self.results.append(dict(stage="float32", gnat=version, cxx=cxx, policy=policy, golden=golden.strip()))
            print(f"FLOAT32 {version} cxx={cxx} policy={policy}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", choices=["bridge", "mutations", "float32"])
    parser.add_argument("--scratch", type=Path, required=True, help="new directory for logs and binaries")
    parser.add_argument("--compilers", nargs="+", default=["g++", "clang++"])
    parser.add_argument("--sanitize", action="store_true", help="also run the bridge under ASan and UBSan")
    parser.add_argument("--static", action="store_true", help="link the bridge consumer statically")
    parser.add_argument("--runner", default="", help="command prefix that executes a foreign-architecture binary")
    parser.add_argument("--machine", choices=list(ENVIRONMENT), default=os.uname().machine)
    parser.add_argument("--require-locale", action="store_true", help="fail if no comma-decimal locale is installed")
    parser.add_argument("--setup", type=Path, help="float32: completed scripts/task096/setup.py directory")
    parser.add_argument("--generator", type=Path, help="float32: ams-gra-codegen-oms executable")
    parser.add_argument("--cxx", choices=["default", "clang"], default="default", help="float32: AMS_GRA_OMS_CXX")
    args = parser.parse_args()
    if args.stage == "float32" and not (args.setup and args.generator):
        parser.error("float32 requires --setup and --generator")
    campaign = Campaign(args.scratch)
    campaign.corpora()
    if args.stage == "bridge":
        static = ["-static"] if args.static else []
        for compiler in args.compilers:
            campaign.bridge(compiler, static, args.runner, args.machine, args.require_locale)
            if args.sanitize:
                campaign.bridge(compiler, ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"], args.runner,
                                args.machine, args.require_locale)
    elif args.stage == "mutations":
        campaign.mutations(args.compilers[0])
    else:
        campaign.float32(args.setup, args.generator, args.cxx)
    (campaign.scratch / "result.json").write_text(json.dumps(campaign.results, indent=2) + "\n")
    print(f"ADA_OMS_CODEC_001_COMPLETE stage={args.stage} cells={len(campaign.results)}")


if __name__ == "__main__":
    main()
