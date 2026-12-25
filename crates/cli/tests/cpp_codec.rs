//! CPP-OMS-001: generated C++17 OMS JSON codec.
//!
//! * readiness and generation agree (`service-check` / `service-generate`
//!   `--language cpp --with-codec`), and a NOT READY codec writes nothing;
//! * the codec is a separate artifact: model and service API headers are
//!   byte-identical with and without the flag;
//! * the exact generated header is pinned by a golden file;
//! * generated consumers compile under strict C++17 flags and exercise
//!   round trips, exact wire text and malformed-input rejection.
//!
//! Re-bless the golden after an intentional generator change with
//! `CPP_OMS_001_BLESS=1 cargo test -p ams-gra-codegen-oms --test cpp_codec`.

use std::path::{Path, PathBuf};
use std::process::{Command, Output};

#[path = "../../../tests/task060_cases.rs"]
mod task060_cases;
#[path = "../../../tests/task062_cases.rs"]
mod task062_cases;

const STRICT: &[&str] = &[
    "-std=c++17",
    "-Wall",
    "-Wextra",
    "-Wpedantic",
    "-Werror",
    "-Wconversion",
    "-Wsign-conversion",
    "-Wshadow",
    "-Wold-style-cast",
    "-Wcast-align",
    "-Wnon-virtual-dtor",
    "-Woverloaded-virtual",
    "-Wnull-dereference",
    "-Wdouble-promotion",
    "-Wformat=2",
];

fn root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../..")
}

fn fixtures() -> PathBuf {
    root().join("tests/fixtures")
}

fn scratch(label: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "ams-gra-oms-cpp-oms-001-{label}-{}",
        std::process::id()
    ));
    let _ = std::fs::remove_dir_all(&dir);
    dir
}

struct Case {
    schema: PathBuf,
    contract: PathBuf,
}

fn codec_case() -> Case {
    Case {
        schema: fixtures().join("cpp-codec/oam.xsd"),
        contract: fixtures().join("cpp-codec/service.yaml"),
    }
}

fn shared_case(name: &str) -> Case {
    Case {
        schema: fixtures().join(format!("service-generate/{name}.xsd")),
        contract: fixtures().join(format!("service-generate/{name}.yaml")),
    }
}

fn run(command: &str, case: &Case, codec: bool, output: Option<&Path>) -> Output {
    let mut process = Command::new(env!("CARGO_BIN_EXE_ams-gra-codegen-oms"));
    process
        .arg(command)
        .arg("--schema")
        .arg(&case.schema)
        .arg("--contract")
        .arg(&case.contract)
        .args(["--language", "cpp", "--world", "closed-schema"]);
    if codec {
        process.arg("--with-codec");
    }
    if let Some(output) = output {
        process.arg("--output").arg(output);
    }
    process.output().expect("CLI runs")
}

fn generate(case: &Case, codec: bool, label: &str) -> PathBuf {
    let dir = scratch(label);
    let output = run("service-generate", case, codec, Some(&dir));
    assert!(
        output.status.success(),
        "{}{}",
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );
    dir
}

fn listing(dir: &Path) -> Vec<String> {
    let mut names: Vec<String> = std::fs::read_dir(dir)
        .expect("output dir")
        .map(|entry| {
            entry
                .expect("entry")
                .file_name()
                .to_string_lossy()
                .into_owned()
        })
        .collect();
    names.sort();
    names
}

fn compiler_available(compiler: &str) -> bool {
    Command::new(compiler)
        .arg("--version")
        .output()
        .is_ok_and(|output| output.status.success())
}

/// Compile `sources` with `flags` against generated headers in `include`, and
/// run the program. Returns its stdout.
fn compile_and_run(
    compiler: &str,
    flags: &[&str],
    include: &Path,
    sources: &[PathBuf],
    label: &str,
) -> String {
    compile_and_run_with_args(compiler, flags, include, sources, label, &[])
}

fn compile_and_run_with_args(
    compiler: &str,
    flags: &[&str],
    include: &Path,
    sources: &[PathBuf],
    label: &str,
    args: &[PathBuf],
) -> String {
    let dir = scratch(&format!("build-{label}"));
    std::fs::create_dir_all(&dir).unwrap();
    let program = dir.join("program");
    let compiled = Command::new(compiler)
        .args(flags)
        .arg("-I")
        .arg(include)
        .args(sources)
        .arg("-o")
        .arg(&program)
        .output()
        .expect("compiler runs");
    assert!(
        compiled.status.success(),
        "{compiler} failed for {label}:\n{}",
        String::from_utf8_lossy(&compiled.stderr)
    );
    let ran = Command::new(&program)
        .args(args)
        .output()
        .expect("program runs");
    assert!(
        ran.status.success(),
        "{label} failed:\n{}{}",
        String::from_utf8_lossy(&ran.stdout),
        String::from_utf8_lossy(&ran.stderr)
    );
    String::from_utf8(ran.stdout).unwrap()
}

#[test]
fn readiness_report_names_the_codec_status() {
    let case = codec_case();
    let output = run("service-check", &case, true, None);
    assert_eq!(output.status.code(), Some(0));
    let report = String::from_utf8(output.stdout).unwrap();
    assert!(report.contains("status: READY\n"), "{report}");
    assert!(
        report.contains("codec renderable emitted declarations: 10/10\n"),
        "{report}"
    );
    assert!(report.ends_with("codec status: READY\n"), "{report}");
    // Without the flag the report has no codec line at all.
    let plain = run("service-check", &case, false, None);
    let plain = String::from_utf8(plain.stdout).unwrap();
    assert!(!plain.contains("codec"), "{plain}");
}

#[test]
fn codec_is_a_separate_artifact_and_leaves_the_model_and_api_unchanged() {
    let case = codec_case();
    let with = generate(&case, true, "with");
    let without = generate(&case, false, "without");
    assert_eq!(listing(&without), ["oam.hpp", "service_api.hpp"]);
    assert_eq!(
        listing(&with),
        ["oam.hpp", "service_api.hpp", "service_codec.hpp"]
    );
    for file in ["oam.hpp", "service_api.hpp"] {
        assert_eq!(
            std::fs::read(with.join(file)).unwrap(),
            std::fs::read(without.join(file)).unwrap(),
            "{file} must not depend on --with-codec"
        );
    }
    // The default summary is unchanged; the flag only appends codec lines.
    let plain = run(
        "service-generate",
        &case,
        false,
        Some(&scratch("summary-plain")),
    );
    let plain = String::from_utf8(plain.stdout).unwrap();
    assert!(!plain.contains("codec"), "{plain}");
    let flagged = run(
        "service-generate",
        &case,
        true,
        Some(&scratch("summary-flag")),
    );
    let flagged = String::from_utf8(flagged.stdout).unwrap();
    assert!(
        flagged.contains("generated service codec files: 1\n"),
        "{flagged}"
    );
    assert!(
        flagged.ends_with("generated 3 file(s) including the codec\n"),
        "{flagged}"
    );
}

#[test]
fn generated_codec_matches_the_golden_and_is_deterministic() {
    let case = codec_case();
    let first = generate(&case, true, "golden-a");
    let second = generate(&case, true, "golden-b");
    let generated = std::fs::read_to_string(first.join("service_codec.hpp")).unwrap();
    assert_eq!(
        generated,
        std::fs::read_to_string(second.join("service_codec.hpp")).unwrap()
    );
    let golden = fixtures().join("cpp-codec/expected/service_codec.hpp");
    if std::env::var_os("CPP_OMS_001_BLESS").is_some() {
        std::fs::create_dir_all(golden.parent().unwrap()).unwrap();
        std::fs::write(&golden, &generated).unwrap();
    }
    assert_eq!(
        generated,
        std::fs::read_to_string(&golden).expect("golden; re-bless with CPP_OMS_001_BLESS=1"),
        "generated service_codec.hpp differs from the golden"
    );
    // One pair per UNIQUE selected payload (two messages share Payload), and
    // nothing for a declaration outside the selected closure.
    assert_eq!(generated.matches("encode_Payload(const").count(), 1);
    assert_eq!(
        generated.matches("decode_Payload(std::string_view").count(),
        1
    );
    assert!(generated.contains("encode_Ack(const"));
    assert!(!generated.contains("Unselected"));
    // Standard library only: no third-party include.
    for line in generated
        .lines()
        .filter(|line| line.starts_with("#include"))
    {
        assert!(
            line.contains('<') || line == "#include \"oam.hpp\"",
            "unexpected include: {line}"
        );
    }
}

#[test]
fn choice_occurrence_readiness_generation_and_model_api_agree() {
    let folder = fixtures().join("cpp-codec/choice-occurrence");
    let case = Case {
        schema: folder.join("choice-occurrence.xsd"),
        contract: folder.join("service.yaml"),
    };
    let check = run("service-check", &case, true, None);
    let report = String::from_utf8(check.stdout).unwrap();
    assert_eq!(check.status.code(), Some(0), "{report}");
    assert!(report.ends_with("codec status: READY\n"), "{report}");

    let codec = generate(&case, true, "choice-occurrence-codec");
    let plain = generate(&case, false, "choice-occurrence-plain");
    let repeat = generate(&case, true, "choice-occurrence-repeat");
    assert_eq!(
        listing(&codec),
        ["oam.hpp", "service_api.hpp", "service_codec.hpp"]
    );
    assert_eq!(listing(&plain), ["oam.hpp", "service_api.hpp"]);
    assert_eq!(listing(&codec), listing(&repeat));
    for file in listing(&codec) {
        let actual = std::fs::read(codec.join(&file)).unwrap();
        assert_eq!(actual, std::fs::read(repeat.join(&file)).unwrap(), "{file}");
        if file != "service_codec.hpp" {
            assert_eq!(actual, std::fs::read(plain.join(&file)).unwrap(), "{file}");
        }
    }
}

#[test]
fn named_time_zulu_chain_is_codec_ready_and_other_time_profiles_are_rejected() {
    let folder = fixtures().join("cpp-codec/time-zulu");
    let case = Case {
        schema: folder.join("time-zulu.xsd"),
        contract: folder.join("service.yaml"),
    };
    let report = run("service-check", &case, true, None);
    assert!(report.status.success(), "{report:?}");
    assert!(String::from_utf8_lossy(&report.stdout).ends_with("codec status: READY\n"));
    let generated = generate(&case, true, "named-time-codec");
    let codec = std::fs::read_to_string(generated.join("service_codec.hpp")).unwrap();
    for name in ["Clock", "DerivedClock"] {
        assert!(codec.contains(&format!("get_checked_text<M::{name}>")));
        assert!(codec.contains(&format!("{name}::create(value.value())")));
    }

    let source = std::fs::read_to_string(&case.schema).unwrap();
    let dir = scratch("named-time-negative");
    std::fs::create_dir(&dir).unwrap();
    for (name, schema, diagnostic) in [
        (
            "unrestricted",
            source.replace(r#"<xs:pattern value=".+Z"/>"#, ""),
            "Clock",
        ),
        (
            "extra-group",
            source.replace(
                r#"base="uci:Clock"/>"#,
                r#"base="uci:Clock"><xs:pattern value=".+Z"/></xs:restriction>"#,
            ),
            "DerivedClock",
        ),
        (
            "direct",
            source.replace(
                r#"name="At" type="uci:Clock""#,
                r#"name="At" type="xs:time""#,
            ),
            "ClockPick",
        ),
    ] {
        assert_ne!(source, schema);
        let modified = Case {
            schema: dir.join(format!("{name}.xsd")),
            contract: case.contract.clone(),
        };
        std::fs::write(&modified.schema, schema).unwrap();
        let output = dir.join(name);
        for (command, path) in [
            ("service-check", None),
            ("service-generate", Some(output.as_path())),
        ] {
            let rejected = run(command, &modified, true, path);
            let text = format!(
                "{}{}",
                String::from_utf8_lossy(&rejected.stdout),
                String::from_utf8_lossy(&rejected.stderr)
            );
            assert_eq!(rejected.status.code(), Some(1), "{name}/{command}: {text}");
            assert!(
                text.contains(diagnostic)
                    && text.contains("codec: not measured (selected model is NOT READY)"),
                "{name}/{command}: {text}"
            );
        }
        assert!(!output.exists(), "{name}: partial output");
    }
}

#[test]
fn consumer_compiles_under_strict_flags_and_passes() {
    let case = codec_case();
    let dir = generate(&case, true, "consumer");
    let consumer = root().join("tests/cpp-codec/consumer.cpp");
    let mut compilers = vec!["g++"];
    if compiler_available("clang++") {
        compilers.push("clang++");
    }
    for compiler in compilers {
        let out = compile_and_run(
            compiler,
            STRICT,
            &dir,
            std::slice::from_ref(&consumer),
            &format!("consumer-{compiler}"),
        );
        assert!(out.ends_with(" 0 failures\n"), "{compiler}: {out}");
    }
}

#[test]
fn consumer_is_clean_under_address_and_undefined_behavior_sanitizers() {
    let case = codec_case();
    let dir = generate(&case, true, "sanitize");
    let consumer = root().join("tests/cpp-codec/consumer.cpp");
    let probe = scratch("sanitize-probe");
    std::fs::create_dir_all(&probe).unwrap();
    std::fs::write(probe.join("probe.cpp"), "int main() { return 0; }\n").unwrap();
    let flags = [
        "-std=c++17",
        "-O1",
        "-g",
        "-fsanitize=address,undefined",
        "-fno-sanitize-recover=all",
    ];
    let usable = Command::new("g++")
        .args(flags)
        .arg(probe.join("probe.cpp"))
        .arg("-o")
        .arg(probe.join("probe"))
        .output()
        .is_ok_and(|output| output.status.success());
    if !usable {
        sanitizers_unavailable("g++");
        return;
    }
    let out = compile_and_run(
        "g++",
        &flags,
        &dir,
        std::slice::from_ref(&consumer),
        "sanitize",
    );
    assert!(out.ends_with(" 0 failures\n"), "{out}");
}

/// Sanitizer coverage that cannot run is NOT a pass. It fails the test unless
/// the environment explicitly opts out with `CPP_OMS_ALLOW_SANITIZER_SKIP=1`,
/// in which case a loud SKIPPED line is printed (the harness cannot mark a
/// Rust test as skipped, so the opt-out is the only way to proceed).
fn sanitizers_unavailable(compiler: &str) {
    assert!(
        std::env::var_os("CPP_OMS_ALLOW_SANITIZER_SKIP").is_some(),
        "{compiler} cannot build with -fsanitize=address,undefined; install the sanitizer runtime \
         or set CPP_OMS_ALLOW_SANITIZER_SKIP=1 to record an explicit SKIP (not a pass)"
    );
    eprintln!("SANITIZER SKIPPED: {compiler} cannot build with -fsanitize=address,undefined");
}

fn sanitizer_flags_usable(compiler: &str, label: &str) -> bool {
    let probe = scratch(&format!("sanitize-probe-{label}"));
    std::fs::create_dir_all(&probe).unwrap();
    std::fs::write(probe.join("probe.cpp"), "int main() { return 0; }\n").unwrap();
    Command::new(compiler)
        .args(SANITIZE)
        .arg(probe.join("probe.cpp"))
        .arg("-o")
        .arg(probe.join("probe"))
        .output()
        .is_ok_and(|output| output.status.success())
}

const SANITIZE: &[&str] = &[
    "-std=c++17",
    "-O1",
    "-g",
    "-fsanitize=address,undefined",
    "-fno-sanitize-recover=all",
];

fn constrained_hex_case() -> Case {
    Case {
        schema: fixtures().join("cpp-codec/constrained-hex/constrained-hex.xsd"),
        contract: fixtures().join("cpp-codec/constrained-hex/service.yaml"),
    }
}

#[test]
fn constrained_hex_codecs_use_checked_carriers() {
    let case = constrained_hex_case();
    let with = generate(&case, true, "hex-with");
    let again = generate(&case, true, "hex-again");
    let plain = generate(&case, false, "hex-plain");
    for file in ["oam.hpp", "service_api.hpp"] {
        let expected = std::fs::read(with.join(file)).unwrap();
        assert_eq!(expected, std::fs::read(plain.join(file)).unwrap());
        assert_eq!(expected, std::fs::read(again.join(file)).unwrap());
    }
    assert!(!plain.join("service_codec.hpp").exists());
    assert_eq!(
        std::fs::read(with.join("service_codec.hpp")).unwrap(),
        std::fs::read(again.join("service_codec.hpp")).unwrap(),
    );
    for name in ["codec-ada-hexbinary-single", "codec-ada-hexbinary-combined"] {
        let case = shared_case(name);
        let output = run("service-check", &case, true, None);
        let report = String::from_utf8(output.stdout).unwrap();
        assert!(output.status.success(), "{name}: {report}");
        assert!(
            report.ends_with("codec status: READY\n"),
            "{name}: {report}"
        );
        assert!(
            generate(&case, true, name)
                .join("service_codec.hpp")
                .is_file()
        );
    }
    for (suite, expected) in [
        ("consumer", "CPP_OMS_007_HEX checks=272 rejections=67\n"),
        ("boundaries", "CPP_OMS_007_BOUNDARIES checks=98\n"),
    ] {
        let source = root().join(format!("tests/cpp-codec/constrained_hex_{suite}.cpp"));
        for compiler in ["g++", "clang++"] {
            if compiler == "clang++" && !compiler_available(compiler) {
                eprintln!("SKIPPED {suite}: {compiler} unavailable");
                continue;
            }
            assert_eq!(
                compile_and_run(
                    compiler,
                    STRICT,
                    &with,
                    std::slice::from_ref(&source),
                    &format!("hex-{suite}-{compiler}"),
                ),
                expected,
            );
        }
    }
}

#[test]
fn constrained_hex_mutations_are_detected() {
    let dir = generate(&constrained_hex_case(), true, "hex-mutants-src");
    let result = Command::new("python3")
        .arg("-I")
        .arg(root().join("tests/cpp-codec/constrained_hex_mutations.py"))
        .arg(dir)
        .arg(root().join("tests/cpp-codec/constrained_hex_consumer.cpp"))
        .arg(scratch("hex-mutants"))
        .output()
        .expect("mutation controls run");
    assert!(
        result.status.success(),
        "{}{}",
        String::from_utf8_lossy(&result.stdout),
        String::from_utf8_lossy(&result.stderr),
    );
    assert!(
        String::from_utf8_lossy(&result.stdout).ends_with("CPP_OMS_007_MUTATIONS detected=5/5\n")
    );
}

/// CPP-OMS-002: the synthetic shapes the authentic Log closure does not use
/// (repeated hexBinary / dateTime / duration, a named hexBinary chain, a Choice
/// with a reserved-word member and a nested Choice) compile under strict flags
/// with every available compiler and pass.
#[test]
fn synthetic_shapes_for_the_new_value_kinds_pass_under_strict_flags() {
    let consumer = root().join("tests/cpp-codec/shapes_consumer.cpp");
    let mut compilers = vec!["g++"];
    if compiler_available("clang++") {
        compilers.push("clang++");
    }
    for (fixture, shape) in SHAPE_FIXTURES {
        let dir = generate(&shared_case(fixture), true, &format!("shape-{fixture}"));
        for compiler in &compilers {
            let define = format!("-DSHAPE_{shape}");
            let mut flags = STRICT.to_vec();
            flags.push(&define);
            let out = compile_and_run(
                compiler,
                &flags,
                &dir,
                std::slice::from_ref(&consumer),
                &format!("shape-{shape}-{compiler}"),
            );
            assert!(
                out.starts_with(&format!(
                    "CPP_OMS_002_SHAPES_COMPLETE shape={shape} checks="
                )),
                "{fixture}/{compiler}: {out}"
            );
        }
    }
}

#[test]
fn synthetic_shapes_for_the_new_value_kinds_are_clean_under_sanitizers() {
    if !sanitizer_flags_usable("g++", "shapes") {
        sanitizers_unavailable("g++");
        return;
    }
    let consumer = root().join("tests/cpp-codec/shapes_consumer.cpp");
    for (fixture, shape) in SHAPE_FIXTURES {
        let dir = generate(&shared_case(fixture), true, &format!("shape-san-{fixture}"));
        let define = format!("-DSHAPE_{shape}");
        let mut flags = SANITIZE.to_vec();
        flags.push(&define);
        let out = compile_and_run(
            "g++",
            &flags,
            &dir,
            std::slice::from_ref(&consumer),
            &format!("shape-san-{shape}"),
        );
        assert!(
            out.starts_with(&format!(
                "CPP_OMS_002_SHAPES_COMPLETE shape={shape} checks="
            )),
            "{fixture}: {out}"
        );
    }
}

const SHAPE_FIXTURES: &[(&str, &str)] = &[
    ("codec-hexbinary", "HEX"),
    ("codec-ada-repeated-temporal", "TEMPORAL"),
    ("codec-ada-choice", "CHOICE"),
];

/// Non-OAM namespace: member keys are Clark-qualified, a Record's own "$type"
/// is Clark-qualified too, inheritance is flattened, and a local element with
/// an explicit `form="qualified"` override is keyed by the schema namespace.
#[test]
fn non_oam_namespaces_use_clark_names_and_flattened_inheritance() {
    let inherit = shared_case("codec-inherit");
    let dir = generate(&inherit, true, "inherit");
    let source = scratch("inherit-source");
    std::fs::create_dir_all(&source).unwrap();
    let main = source.join("main.cpp");
    let header = std::fs::read_dir(&dir)
        .unwrap()
        .map(|entry| entry.unwrap().file_name().to_string_lossy().into_owned())
        .find(|name| name != "service_api.hpp" && name != "service_codec.hpp")
        .expect("model header");
    std::fs::write(
        &main,
        format!(
            r#"#include "{header}"
#include "service_codec.hpp"
#include <iostream>
int main() {{
    namespace sc = ::service_codec;
    const std::string wire =
        R"({{"{{urn:inherit}}BaseValue":-7,"{{urn:inherit}}ExtraValue":"x"}})";
    const auto decoded = sc::decode_Derived(wire);
    if (!decoded.ok() || decoded.value().basevalue.value() != -7 || decoded.value().extravalue != "x") {{
        std::cerr << "decode failed\n";
        return 1;
    }}
    const auto again = sc::encode_Derived(decoded.value());
    if (!again.ok() || again.value() != wire) {{
        std::cerr << "encode mismatch: " << again.value() << "\n";
        return 1;
    }}
    // Bare local names are NOT the wire names outside the OAM namespace.
    if (sc::decode_Derived(R"({{"BaseValue":1,"ExtraValue":"x"}})").ok()) {{
        std::cerr << "bare names accepted\n";
        return 1;
    }}
    // "$type" must be the Clark-qualified name of exactly this type.
    if (!sc::decode_Derived(R"({{"$type":"{{urn:inherit}}Derived","{{urn:inherit}}BaseValue":1,"{{urn:inherit}}ExtraValue":"x"}})").ok()) {{
        std::cerr << "own $type rejected\n";
        return 1;
    }}
    if (sc::decode_Derived(R"({{"$type":"Derived","{{urn:inherit}}BaseValue":1,"{{urn:inherit}}ExtraValue":"x"}})").ok()) {{
        std::cerr << "bare $type accepted\n";
        return 1;
    }}
    // No nested base object.
    if (sc::decode_Derived(R"({{"Base":{{}},"{{urn:inherit}}ExtraValue":"x"}})").ok()) {{
        return 1;
    }}
    std::cout << "inherit ok\n";
    return 0;
}}
"#
        ),
    )
    .unwrap();
    let out = compile_and_run("g++", STRICT, &dir, &[main], "inherit");
    assert_eq!(out, "inherit ok\n");

    let qualified = shared_case("codec-form-qualified");
    let dir = generate(&qualified, true, "form");
    let main = source.join("form.cpp");
    let header = std::fs::read_dir(&dir)
        .unwrap()
        .map(|entry| entry.unwrap().file_name().to_string_lossy().into_owned())
        .find(|name| name != "service_api.hpp" && name != "service_codec.hpp")
        .expect("model header");
    std::fs::write(
        &main,
        format!(
            r#"#include "{header}"
#include "service_codec.hpp"
#include <iostream>
int main() {{
    namespace sc = ::service_codec;
    const auto decoded = sc::decode_Payload(R"({{"{{urn:form}}Value":5}})");
    if (!decoded.ok() || decoded.value().value.value() != 5) {{
        return 1;
    }}
    if (sc::encode_Payload(decoded.value()).value() != R"({{"{{urn:form}}Value":5}})") {{
        return 1;
    }}
    if (sc::decode_Payload(R"({{"Value":5}})").ok()) {{
        return 1;
    }}
    std::cout << "form ok\n";
    return 0;
}}
"#
        ),
    )
    .unwrap();
    let out = compile_and_run("g++", STRICT, &dir, &[main], "form");
    assert_eq!(out, "form ok\n");
}

/// Every construct outside the subset is rejected explicitly, by BOTH
/// commands, while the MODEL stays READY (so the blocker is the codec's) and
/// before the output directory exists.
///
/// CPP-OMS-002 moved DateTime, Duration, hexBinary, Choice and the Log String
/// profiles into the subset (see `newly_supported_fixtures_*`), CPP-OMS-004
/// moved Float64, CPP-OMS-005 moved bounded ASCII and CPP-OMS-006 moved
/// structured ASCII. CPP-OMS-009A admits the exact Task 060/062 profiles.
/// CPP-OMS-014 admits closed abstract values (`codec-shape`, and the abstract
/// support type of `codec-time-zulu`), CPP-OMS-016 the Unicode 3.1 profiles
/// (`codec-unicode31`). What remains here is still NOT READY.
#[test]
fn unsupported_constructs_are_rejected_before_any_output() {
    let cases: &[(&str, &str)] = &[
        ("codec-form-unqualified", "unqualified local element"),
        ("codec-unqualified", "unqualified local element"),
    ];
    for (name, expected) in cases {
        let case = shared_case(name);
        let check = run("service-check", &case, true, None);
        let report = String::from_utf8(check.stdout).unwrap();
        assert_eq!(check.status.code(), Some(1), "{name}: {report}");
        assert!(
            report.contains("status: READY\n"),
            "{name}: model must stay READY: {report}"
        );
        assert!(
            report.contains("codec status: NOT READY\n"),
            "{name}: {report}"
        );
        assert!(
            report.contains("service codec boundary: "),
            "{name}: {report}"
        );
        assert!(
            report.contains(expected),
            "{name} should mention {expected}: {report}"
        );

        let dir = scratch(&format!("reject-{name}"));
        let generated = run("service-generate", &case, true, Some(&dir));
        assert_eq!(generated.status.code(), Some(1), "{name}");
        assert!(
            !dir.exists(),
            "{name}: NOT READY must not create the output directory"
        );
        assert!(
            String::from_utf8_lossy(&generated.stderr).contains("no files were generated"),
            "{name}"
        );
        // The same selection is still generated normally WITHOUT the flag.
        let plain = run(
            "service-generate",
            &case,
            false,
            Some(&scratch(&format!("plain-{name}"))),
        );
        assert_eq!(plain.status.code(), Some(0), "{name}");
    }
}

fn polymorphic_case() -> Case {
    let dir = fixtures().join("cpp-codec/polymorphic");
    Case {
        schema: dir.join("polymorphic.xsd"),
        contract: dir.join("service.yaml"),
    }
}

/// CPP-OMS-014: `"$type"` dispatch over the model's closed sums. The consumer
/// holds the independently authored documents and typed values.
#[test]
fn polymorphic_values_round_trip_through_the_type_discriminator() {
    let dir = generate(&polymorphic_case(), true, "polymorphic");
    let again = generate(&polymorphic_case(), true, "polymorphic-again");
    let plain = generate(&polymorphic_case(), false, "polymorphic-plain");
    for name in listing(&dir) {
        let bytes = std::fs::read(dir.join(&name)).unwrap();
        assert_eq!(bytes, std::fs::read(again.join(&name)).unwrap(), "{name}");
        if name != "service_codec.hpp" {
            assert_eq!(bytes, std::fs::read(plain.join(&name)).unwrap(), "{name}");
        }
    }
    let consumer = root().join("tests/cpp-codec/polymorphic_consumer.cpp");
    for compiler in ["g++", "clang++"] {
        if !compiler_available(compiler) {
            continue;
        }
        let mut flags = STRICT.to_vec();
        flags.push("-pthread");
        let out = compile_and_run(
            compiler,
            &flags,
            &dir,
            std::slice::from_ref(&consumer),
            &format!("polymorphic-{compiler}"),
        );
        assert_eq!(
            out,
            "CPP_OMS_014_POLYMORPHIC documents=4 rejections=43 recovery=43 concurrent=64\n"
        );
    }
}

/// Outside the OAM namespace `"$type"` is the concrete complexType's Clark
/// name; neither the bare name nor the abstract base is accepted.
#[test]
fn non_oam_polymorphic_values_use_clark_type_identities() {
    let dir = generate(&shared_case("codec-shape"), true, "shape");
    let source = scratch("shape-source");
    std::fs::create_dir_all(&source).unwrap();
    let main = source.join("main.cpp");
    let header = listing(&dir)
        .into_iter()
        .find(|name| name != "service_api.hpp" && name != "service_codec.hpp")
        .expect("model header");
    std::fs::write(
        &main,
        format!(
            r#"#include "{header}"
#include "service_codec.hpp"
#include <iostream>
int main() {{
    namespace sc = ::service_codec;
    const std::string wire =
        R"({{"{{urn:shape}}Shape":{{"$type":"{{urn:shape}}CircleShape","{{urn:shape}}Tag":"c","{{urn:shape}}Radius":2}}}})";
    const auto decoded = sc::decode_ShapePayload(wire);
    if (!decoded.ok() || decoded.value().shape.value.index() != 1) {{
        return 1;
    }}
    const auto again = sc::encode_ShapePayload(decoded.value());
    if (!again.ok() || again.value() != wire) {{
        return 1;
    }}
    for (const char* type : {{"CircleShape", "{{urn:other}}CircleShape", "{{urn:shape}}ShapeBase"}}) {{
        const std::string bad = std::string(R"({{"{{urn:shape}}Shape":{{"$type":")") + type +
                                R"(","{{urn:shape}}Tag":"c","{{urn:shape}}Radius":2}}}})";
        const auto rejected = sc::decode_ShapePayload(bad);
        if (rejected.ok() || rejected.error().path != "ShapePayload.{{urn:shape}}Shape.$type") {{
            return 1;
        }}
    }}
    std::cout << "shape ok\n";
    return 0;
}}
"#
        ),
    )
    .unwrap();
    assert_eq!(
        compile_and_run("g++", STRICT, &dir, &[main], "shape"),
        "shape ok\n"
    );
}

fn uninhabited_case() -> Case {
    let dir = fixtures().join("cpp-codec/uninhabited");
    Case {
        schema: dir.join("uninhabited.xsd"),
        contract: dir.join("service.yaml"),
    }
}

/// CPP-OMS-015: an optional member of an abstract type with no concrete
/// descendants has no model storage, is never encoded and is rejected on decode.
#[test]
fn uninhabited_optional_members_are_absent_on_the_wire() {
    let case = uninhabited_case();
    let check = run("service-check", &case, true, None);
    let report = String::from_utf8(check.stdout).unwrap();
    assert_eq!(check.status.code(), Some(0), "{report}");
    assert!(report.contains("codec status: READY\n"), "{report}");

    let dir = generate(&case, true, "uninhabited");
    let again = generate(&case, true, "uninhabited-again");
    let plain = generate(&case, false, "uninhabited-plain");
    for name in listing(&dir) {
        let bytes = std::fs::read(dir.join(&name)).unwrap();
        assert_eq!(bytes, std::fs::read(again.join(&name)).unwrap(), "{name}");
        if name != "service_codec.hpp" {
            assert_eq!(bytes, std::fs::read(plain.join(&name)).unwrap(), "{name}");
        }
    }
    let consumer = root().join("tests/cpp-codec/uninhabited_consumer.cpp");
    let marker = "CPP_OMS_015_UNINHABITED rejections=33\n";
    for compiler in ["g++", "clang++"] {
        if !compiler_available(compiler) {
            continue;
        }
        let label = format!("uninhabited-{compiler}");
        let out = compile_and_run(
            compiler,
            STRICT,
            &dir,
            std::slice::from_ref(&consumer),
            &label,
        );
        assert_eq!(out, marker);
        if sanitizer_flags_usable(compiler, &label) {
            let mut flags = STRICT.to_vec();
            flags.extend(["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]);
            let out = compile_and_run(
                compiler,
                &flags,
                &dir,
                std::slice::from_ref(&consumer),
                &format!("{label}-sanitized"),
            );
            assert_eq!(out, marker);
        }
    }
}

/// Every occurrence that could not be represented faithfully by absence stays
/// NOT READY and writes nothing, as does the open world.
#[test]
fn uninhabited_values_that_absence_cannot_represent_write_nothing() {
    let base = uninhabited_case();
    let source = std::fs::read_to_string(&base.schema).unwrap();
    let head = r#"<xs:element name="Head" type="uci:Reserved" minOccurs="0"/>"#;
    let with_head = |replacement: &str| source.replacen(head, replacement, 1);
    let cases = [
        (
            "required",
            with_head(r#"<xs:element name="Head" type="uci:Reserved"/>"#),
        ),
        (
            "empty-collection",
            with_head(
                r#"<xs:element name="Head" type="uci:Reserved" minOccurs="0" maxOccurs="unbounded"/>"#,
            ),
        ),
        (
            "bounded-collection",
            with_head(
                r#"<xs:element name="Head" type="uci:Reserved" minOccurs="0" maxOccurs="3"/>"#,
            ),
        ),
        (
            "nillable",
            with_head(
                r#"<xs:element name="Head" type="uci:Reserved" minOccurs="0" nillable="true"/>"#,
            ),
        ),
        (
            "choice-alternative",
            source.replacen(
                r#"<xs:element name="Void" type="uci:Hollow"/>"#,
                r#"<xs:element name="Void" type="uci:Reserved" minOccurs="0"/>"#,
                1,
            ),
        ),
        (
            "payload",
            source.replacen(
                r#"name="HollowNotice" type="uci:Hollow""#,
                r#"name="HollowNotice" type="uci:Reserved""#,
                1,
            ),
        ),
    ];
    let dir = scratch("uninhabited-negative-schemas");
    std::fs::create_dir_all(&dir).unwrap();
    for (label, text) in cases {
        assert_ne!(text, source, "{label}: the mutation must apply");
        let schema = dir.join(format!("{label}.xsd"));
        std::fs::write(&schema, text).unwrap();
        let case = Case {
            schema,
            contract: base.contract.clone(),
        };
        let out = scratch(&format!("uninhabited-reject-{label}"));
        let generated = run("service-generate", &case, true, Some(&out));
        assert_eq!(generated.status.code(), Some(1), "{label}");
        assert!(!out.exists(), "{label}: nothing may be written");
        let stderr = String::from_utf8_lossy(&generated.stderr);
        assert!(stderr.contains("Reserved"), "{label}: {stderr}");
    }

    let out = scratch("uninhabited-open");
    let open = Command::new(env!("CARGO_BIN_EXE_ams-gra-codegen-oms"))
        .args(["service-generate", "--schema"])
        .arg(&base.schema)
        .arg("--contract")
        .arg(&base.contract)
        .args(["--language", "cpp", "--world", "open-extensions"])
        .args(["--with-codec", "--output"])
        .arg(&out)
        .output()
        .expect("CLI runs");
    assert_eq!(open.status.code(), Some(1));
    assert!(!out.exists(), "open world must write nothing");
}

fn unicode31_case() -> Case {
    let dir = fixtures().join("cpp-codec/unicode31");
    Case {
        schema: dir.join("unicode31.xsd"),
        contract: dir.join("service.yaml"),
    }
}

/// CPP-OMS-016: the three Unicode 3.1 profiles in every placement. The
/// consumer holds the authored documents; the oracle derives accept/reject from
/// the XSD facets and the frozen Unicode 3.1.0 `Nd` set.
#[test]
fn unicode31_profiles_round_trip_and_reject_independent_references() {
    let case = unicode31_case();
    let check = run("service-check", &case, true, None);
    let report = String::from_utf8(check.stdout).unwrap();
    assert_eq!(check.status.code(), Some(0), "{report}");
    assert!(report.contains("codec status: READY\n"), "{report}");

    let dir = generate(&case, true, "unicode31");
    let again = generate(&case, true, "unicode31-again");
    let plain = generate(&case, false, "unicode31-plain");
    for name in listing(&dir) {
        let bytes = std::fs::read(dir.join(&name)).unwrap();
        assert_eq!(bytes, std::fs::read(again.join(&name)).unwrap(), "{name}");
        if name != "service_codec.hpp" {
            assert_eq!(bytes, std::fs::read(plain.join(&name)).unwrap(), "{name}");
        }
    }

    let work = scratch("unicode31-reference");
    std::fs::create_dir_all(&work).unwrap();
    let reference = work.join("reference.tsv");
    let oracle = Command::new("python3")
        .arg("-I")
        .arg(root().join("tests/cpp-codec/unicode31_oracle.py"))
        .arg(&reference)
        .output()
        .expect("python3 runs");
    assert!(
        oracle.status.success(),
        "{}",
        String::from_utf8_lossy(&oracle.stderr)
    );
    assert_eq!(
        String::from_utf8_lossy(&oracle.stdout),
        "CPP_OMS_016_ORACLE cases=43768 accepted=6418\n"
    );

    let consumer = root().join("tests/cpp-codec/unicode31_consumer.cpp");
    let arguments = [
        fixtures().join("string/task066-unicode31-nd.tsv"),
        fixtures().join("string/task066-corpus.tsv"),
        reference,
    ];
    let marker = "CPP_OMS_016_UNICODE31 documents=5 rejections=72 scalars=3336192 \
                  corpus=560 concurrent=64\n\
                  CPP_OMS_016_REFERENCE cases=43768 accepted=6418\n";
    let mut strict = STRICT.to_vec();
    strict.push("-pthread");
    for compiler in ["g++", "clang++"] {
        if !compiler_available(compiler) {
            continue;
        }
        let label = format!("unicode31-{compiler}");
        let out = compile_and_run_with_args(
            compiler,
            &strict,
            &dir,
            std::slice::from_ref(&consumer),
            &label,
            &arguments,
        );
        assert_eq!(out, marker);
        if sanitizer_flags_usable(compiler, &label) {
            let mut flags = strict.clone();
            flags.extend([
                "-O1",
                "-fsanitize=address,undefined",
                "-fno-sanitize-recover=all",
            ]);
            let out = compile_and_run_with_args(
                compiler,
                &flags,
                &dir,
                std::slice::from_ref(&consumer),
                &format!("{label}-sanitized"),
                &arguments,
            );
            assert_eq!(out, marker);
        }
    }
}

/// A facet set next to a Unicode 3.1 profile is a different language: it has
/// no carrier and no codec, and nothing is written.
#[test]
fn unicode31_neighbouring_profiles_write_nothing() {
    let base = unicode31_case();
    let source = std::fs::read_to_string(&base.schema).unwrap();
    let start = source.find(r#"<xs:simpleType name="DayValue">"#).unwrap();
    let end = start + source[start..].find("</xs:simpleType>").unwrap();
    let day = &source[start..end];
    let blank = r#"<xs:pattern value=" {8}"/>"#;
    let cases = [
        (
            "length",
            day.replacen(r#"length value="8""#, r#"length value="9""#, 1),
        ),
        (
            "length-range",
            day.replacen(
                r#"<xs:length value="8"/>"#,
                r#"<xs:minLength value="8"/><xs:maxLength value="8"/>"#,
                1,
            ),
        ),
        (
            "white-space",
            day.replacen(
                blank,
                &format!(r#"<xs:whiteSpace value="collapse"/>{blank}"#),
                1,
            ),
        ),
        ("missing-alternative", day.replacen(blank, "", 1)),
        (
            "extra-alternative",
            day.replacen(blank, &format!(r#"{blank}<xs:pattern value="0{{8}}"/>"#), 1),
        ),
        ("ascii-digits", day.replace(r"\d", "[0-9]")),
    ];
    let dir = scratch("unicode31-negative-schemas");
    std::fs::create_dir_all(&dir).unwrap();
    for (label, mutated) in cases {
        assert_ne!(mutated, day, "{label}: the mutation must apply");
        let schema = dir.join(format!("{label}.xsd"));
        std::fs::write(&schema, source.replacen(day, &mutated, 1)).unwrap();
        let case = Case {
            schema,
            contract: base.contract.clone(),
        };
        let out = scratch(&format!("unicode31-reject-{label}"));
        let generated = run("service-generate", &case, true, Some(&out));
        assert_eq!(generated.status.code(), Some(1), "{label}");
        assert!(!out.exists(), "{label}: nothing may be written");
        let report =
            String::from_utf8_lossy(&run("service-check", &case, true, None).stdout).into_owned();
        assert!(report.contains("DayValue"), "{label}: {report}");
        assert!(!report.contains("codec status: READY"), "{label}: {report}");
    }
}

#[test]
fn float32_readiness_agrees_with_generation() {
    for name in [
        "codec-ada-float64",
        "codec-ada-float32",
        "constrained-float",
    ] {
        let case = shared_case(name);
        let check = run("service-check", &case, true, None);
        let report = String::from_utf8(check.stdout).unwrap();
        assert!(check.status.success(), "{name}: {report}");
        assert!(report.contains("codec status: READY\n"), "{report}");
        let dir = generate(&case, true, name);
        let codec = std::fs::read_to_string(dir.join("service_codec.hpp")).unwrap();
        assert!(codec.contains("inline std::optional<float> get_f32("));
        assert_eq!(
            codec
                .matches("inline bool lexeme_magnitude_below_one(")
                .count(),
            1
        );
        assert_eq!(
            codec.contains("inline std::optional<double> get_f64("),
            name != "codec-ada-float32"
        );
    }
}

fn address_case() -> Case {
    let dir = fixtures().join("cpp-codec/addresses");
    Case {
        schema: dir.join("oam.xsd"),
        contract: dir.join("service.yaml"),
    }
}

#[test]
fn cpp_oms_009a_real_log_rdma_generated_codec() {
    let mut flags = STRICT.to_vec();
    flags.push("-O1");
    for (version, variable, model, codec, digest) in [
        (
            25,
            "AMS_GRA_UCI_2_5_ROOT",
            55,
            54,
            "ac9430499e1107371345e04430895c8c9f18578c1a6b022958ca43ae8aa7bf27",
        ),
        (
            26,
            "AMS_GRA_UCI_2_6_ROOT",
            57,
            56,
            "af54ce724c4fe869c8208c86985c0b768d74d581691e21d66c88bb6cfe59955b",
        ),
    ] {
        let Some(schema) = std::env::var_os(variable).map(PathBuf::from) else {
            assert!(
                std::env::var_os("AMS_GRA_REQUIRE_CPP_OMS_009A_UCI").is_none(),
                "missing {variable}"
            );
            eprintln!("SKIPPED {variable}");
            continue;
        };
        let hash = Command::new("sha256sum").arg(&schema).output().unwrap();
        assert!(hash.status.success());
        assert_eq!(
            String::from_utf8_lossy(&hash.stdout)
                .split_whitespace()
                .next(),
            Some(digest)
        );
        let case = Case {
            schema,
            contract: fixtures().join(format!(
                "cpp-codec/addresses/uci{version}-log-rdma-service.yaml"
            )),
        };
        let check = run("service-check", &case, true, None);
        let report = String::from_utf8(check.stdout).unwrap();
        assert_eq!(check.status.code(), Some(0), "{report}");
        for expected in [
            "selected oms messages: 2\nrenderable selected oms messages: 2\n".into(),
            format!(
                "selected type closure: {model}\nrenderable selected types: {model}\nstatus: READY\n"
            ),
            format!(
                "codec renderable emitted declarations: {codec}/{codec}\ncodec status: READY\n"
            ),
        ] {
            assert!(report.contains(&expected), "{report}");
        }
        let label = format!("real-log-rdma-{version}");
        let generated = generate(&case, true, &label);
        assert_eq!(
            listing(&generated),
            ["oam.hpp", "service_api.hpp", "service_codec.hpp"]
        );
        let golden = fixtures().join(format!("service-generate/task092-real-rdma{version}.json"));
        let expected: serde_json::Value =
            serde_json::from_slice(&std::fs::read(&golden).unwrap()).unwrap();
        for compiler in ["g++", "clang++"]
            .into_iter()
            .filter(|cc| *cc == "g++" || compiler_available(cc))
        {
            let output = compile_and_run_with_args(
                compiler,
                &flags,
                &generated,
                &[root().join("tests/cpp-codec/rdma_consumer.cpp")],
                &format!("{label}-{compiler}"),
                std::slice::from_ref(&golden),
            );
            assert_eq!(
                serde_json::from_str::<serde_json::Value>(&output).unwrap(),
                expected
            );
            println!("CPP_OMS_009A_REAL_RDMA uci={version} compiler={compiler} PASS");
        }
    }
}

#[test]
fn cpp_oms_009a_address_codec_round_trips_existing_lexical_corpora() {
    let cases = [
        (address_case(), "addresses", 4),
        (shared_case("codec-alternating-ascii"), "alternating", 4),
        (shared_case("codec-ipv6"), "ipv6", 2),
    ];
    let mut address_headers = None;
    for (case, label, count) in cases {
        let check = run("service-check", &case, true, None);
        let report = String::from_utf8(check.stdout).unwrap();
        assert_eq!(check.status.code(), Some(0), "{report}");
        assert!(report.contains(&format!(
            "codec renderable emitted declarations: {count}/{count}\n"
        )));
        assert!(report.ends_with("codec status: READY\n"), "{report}");
        let generated = generate(&case, true, label);
        let plain = generate(&case, false, &format!("{label}-plain"));
        for file in ["oam.hpp", "service_api.hpp"] {
            assert_eq!(
                std::fs::read(generated.join(file)).unwrap(),
                std::fs::read(plain.join(file)).unwrap()
            );
        }
        if label == "addresses" {
            address_headers = Some(generated);
        }
    }
    let dir = address_headers.unwrap();
    let ipv4_profile = task060_cases::profiles()
        .into_iter()
        .map(|(_, profile)| profile)
        .find(|profile| {
            profile.facets == ams_gra_oms_codegen_core::StructuredAsciiFacets::Range(7, 15)
        })
        .expect("Task 060 IPv4 row");
    let mut ipv4 = task060_cases::cases(&ipv4_profile);
    // Explicit authored positive, in addition to Task 060's octet boundaries
    // and malformed spellings. No networking parser decides these expectations.
    ipv4.push(("198.51.100.42".into(), true));
    let ipv6 = task062_cases::cases();
    assert!(
        ipv6.iter()
            .all(|(text, valid)| task062_cases::independent_accepts(text) == *valid)
    );
    let expected = format!(
        "CPP_OMS_009A_ADDRESSES ipv4={} ipv6={}\n",
        ipv4.len(),
        ipv6.len()
    );
    let corpora = [dir.join("ipv4.tsv"), dir.join("ipv6.tsv")];
    for (file, cases) in corpora.iter().zip([ipv4, ipv6]) {
        use std::fmt::Write;
        let mut rows = String::new();
        for (text, valid) in cases {
            writeln!(
                rows,
                "{}\t{}",
                u8::from(valid),
                serde_json::to_string(&text).unwrap()
            )
            .unwrap();
        }
        std::fs::write(file, rows).unwrap();
    }
    let mut flags = STRICT.to_vec();
    flags.push("-O1");
    for compiler in ["g++", "clang++"]
        .into_iter()
        .filter(|cc| *cc == "g++" || compiler_available(cc))
    {
        let summary = compile_and_run_with_args(
            compiler,
            &flags,
            &dir,
            &[root().join("tests/cpp-codec/address_consumer.cpp")],
            &format!("addresses-{compiler}"),
            &corpora,
        );
        assert_eq!(summary, expected);
        print!("{compiler}: {summary}");
    }
}

#[test]
fn cpp_oms_009a_address_near_misses_fail_check_and_generation() {
    let base = address_case();
    let xsd = std::fs::read_to_string(base.schema).unwrap();
    let rejects = [
        ("25[0-5]", "25[0-6]", "DottedType"),
        ("{0,5}", "{0,6}", "ColonType"),
        (
            r#"maxLength value="15""#,
            r#"maxLength value="16""#,
            "DottedType",
        ),
        (
            r#"maxLength value="45""#,
            r#"maxLength value="46""#,
            "ColonType",
        ),
        (
            r#"<xs:minLength value="7"/>"#,
            r#"<xs:whiteSpace value="collapse"/><xs:minLength value="7"/>"#,
            "DottedType",
        ),
        (
            r#"<xs:minLength value="2"/>"#,
            r#"<xs:whiteSpace value="preserve"/><xs:minLength value="2"/>"#,
            "ColonType",
        ),
        // The CLI still refuses anonymous field-local String restrictions.
        (
            r#"<xs:element name="RequiredIPv4" type="t:DottedType"/>"#,
            r#"<xs:element name="RequiredIPv4"><xs:simpleType><xs:restriction base="xs:string"><xs:length value="15"/></xs:restriction></xs:simpleType></xs:element>"#,
            "unsupported XSD construct: xs:anonymous element type",
        ),
    ];
    let dir = scratch("addresses-near-misses");
    std::fs::create_dir_all(&dir).unwrap();
    for (index, (before, after, diagnostic)) in rejects.into_iter().enumerate() {
        assert!(xsd.contains(before));
        let schema = dir.join(format!("case-{index}.xsd"));
        std::fs::write(&schema, xsd.replace(before, after)).unwrap();
        let case = Case {
            schema,
            contract: base.contract.clone(),
        };
        let check = run("service-check", &case, true, None);
        assert_eq!(check.status.code(), Some(1), "{check:?}");
        let report = format!(
            "{}{}",
            String::from_utf8_lossy(&check.stdout),
            String::from_utf8_lossy(&check.stderr)
        );
        assert!(report.contains(diagnostic), "{report}");
        let output = dir.join(format!("output-{index}"));
        let generated = run("service-generate", &case, true, Some(&output));
        assert_eq!(generated.status.code(), Some(1), "{generated:?}");
        assert!(!output.exists());
    }
}

#[test]
fn cpp_oms_009a_exact_address_facets_are_not_admitted_on_direct_fields() {
    use ams_gra_oms_backend_cpp::CppBackend;
    use ams_gra_oms_codegen_core::{
        Backend, BackendLanguage, GenerationWorld, analyze_service_readiness,
        ipv6_address_constraints, resolve_service_plan,
    };
    use ams_gra_oms_ir::{PrimitiveKind, TypeKind, TypeRef};

    let case = address_case();
    let mut schema = ams_gra_oms_xsd_frontend::load_schema_document(&case.schema).unwrap();
    let payload = schema
        .types
        .iter_mut()
        .find(|d| d.name.local_name == "AddressPayload")
        .unwrap();
    let TypeKind::Record { fields } = &mut payload.kind else {
        panic!("expected a record payload");
    };
    let field = fields
        .iter_mut()
        .find(|f| f.name == "RequiredIPv6")
        .unwrap();
    field.type_ref = TypeRef::primitive(PrimitiveKind::String);
    field.constraints = ipv6_address_constraints();
    let contract =
        ams_gra_oms_service_contract::parse_yaml(&std::fs::read_to_string(case.contract).unwrap())
            .unwrap();
    let plan = resolve_service_plan(&contract, &schema).unwrap();
    let world = GenerationWorld::ClosedSchemaSet;
    let readiness = analyze_service_readiness(&plan, &schema, BackendLanguage::Cpp, world).unwrap();
    assert!(
        !readiness.is_ready(),
        "direct constrained String is not a carrier"
    );
    let error = CppBackend.generate(&schema, world).unwrap_err();
    assert!(
        error.message.contains("field constraints on RequiredIPv6"),
        "{error:?}"
    );
}

/// A service with no OMS exchange needs no codec: no file is written and the
/// rest of the output is byte-identical to default generation.
#[test]
fn zero_oms_service_gets_no_codec_file() {
    let case = shared_case("non-uci");
    let case = Case {
        schema: fixtures().join("service-generate/root.xsd"),
        contract: case.contract,
    };
    let with = generate(&case, true, "zero-with");
    let without = generate(&case, false, "zero-without");
    assert_eq!(listing(&with), listing(&without));
    assert!(!listing(&with).contains(&"service_codec.hpp".to_owned()));
}

// ---- CPP-OMS-004: Float64 ------------------------------------------------

fn float64_case() -> Case {
    Case {
        schema: fixtures().join("cpp-codec/float64/float64.xsd"),
        contract: fixtures().join("cpp-codec/float64/service.yaml"),
    }
}

/// The exact edge-suite summary of `tests/cpp-codec/float64_consumer.cpp`.
const FLOAT64_EDGE_SUMMARY: &str = "CPP_OMS_004_FLOAT64 checks=305 rejections=103\n";

fn compile(compiler: &str, flags: &[&str], include: &Path, source: &Path, label: &str) -> PathBuf {
    let dir = scratch(&format!("build-{label}"));
    std::fs::create_dir_all(&dir).unwrap();
    let program = dir.join("program");
    let compiled = Command::new(compiler)
        .args(flags)
        .arg("-I")
        .arg(include)
        .arg(source)
        .arg("-o")
        .arg(&program)
        .output()
        .expect("compiler runs");
    assert!(
        compiled.status.success(),
        "{compiler} failed for {label}:\n{}",
        String::from_utf8_lossy(&compiled.stderr)
    );
    program
}

fn run_ok(program: &Path, args: &[&Path], label: &str) -> String {
    let ran = Command::new(program).args(args).output().expect("runs");
    assert!(
        ran.status.success(),
        "{label} failed:\n{}{}",
        String::from_utf8_lossy(&ran.stdout),
        String::from_utf8_lossy(&ran.stderr)
    );
    String::from_utf8(ran.stdout).unwrap()
}

/// Regenerate the frozen Task 096 corpus with the unchanged exact oracle (its
/// hashes are checked against the committed manifest by the driver).
fn float64_corpus(label: &str) -> PathBuf {
    let dir = scratch(&format!("corpus-{label}"));
    std::fs::create_dir_all(&dir).unwrap();
    let out = Command::new("python3")
        .arg("-I")
        .arg(root().join("tests/cpp-codec/float64_oracle.py"))
        .arg("corpus")
        .arg(&dir)
        .output()
        .expect("python3 runs");
    assert!(
        out.status.success(),
        "{}{}",
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&out.stderr)
    );
    assert!(
        String::from_utf8_lossy(&out.stdout).starts_with(
            "CPP_OMS_004_CORPUS conversions=27167 encodings=20474 \
             sha256-conversions=14c86c5fa674d279d198947dad03f71f517a40b583729df1184bbf6596a6451b"
        ),
        "{}",
        String::from_utf8_lossy(&out.stdout)
    );
    dir.join("full")
}

/// The Float64 runtime section and its headers appear only for a Float64
/// selection; the model and service API stay byte-identical with and without
/// `--with-codec`; generation is deterministic.
#[test]
fn float64_section_is_emitted_only_for_float64_selections() {
    let case = float64_case();
    let with = generate(&case, true, "f64-with");
    let again = generate(&case, true, "f64-again");
    let without = generate(&case, false, "f64-without");
    for file in ["oam.hpp", "service_api.hpp"] {
        assert_eq!(
            std::fs::read(with.join(file)).unwrap(),
            std::fs::read(without.join(file)).unwrap(),
            "{file}"
        );
    }
    let codec = std::fs::read_to_string(with.join("service_codec.hpp")).unwrap();
    assert_eq!(
        codec,
        std::fs::read_to_string(again.join("service_codec.hpp")).unwrap()
    );
    for needle in [
        "#include <charconv>\n#include <cmath>\n#include <system_error>\n\n#include \"oam.hpp\"",
        "inline std::optional<double> get_f64(",
        "std::from_chars(first, last, result, std::chars_format::general)",
        "std::chars_format::scientific",
        "return put_checked_f64<M::AngleDegreesType>(out, value, error, path);",
        "return get_checked_f64<M::TinyType>(value, error, path);",
        "return M::UnboundedDoubleType(*number);",
    ] {
        assert!(codec.contains(needle), "missing {needle}");
    }
    // No bound is restated by the codec: the model owns every limit.
    for bound in [
        "6378237",
        "180.0",
        "3.5",
        "5.0e-324",
        "min_value",
        "max_value",
    ] {
        assert!(!codec.contains(bound), "codec restates the bound {bound}");
    }
    let plain = generate(&codec_case(), true, "f64-free");
    let plain = std::fs::read_to_string(plain.join("service_codec.hpp")).unwrap();
    for needle in ["charconv", "get_f64", "put_f64", "Float64"] {
        assert!(
            !plain.contains(needle),
            "Float64-free codec contains {needle}"
        );
    }
}

/// CPP-OMS-004 numerical qualification: the generated decoder and encoder
/// against the exact-rational oracle, with strict g++ and clang++.
#[test]
fn float64_numerics_match_the_independent_oracle() {
    let dir = generate(&float64_case(), true, "f64-numerics");
    let consumer = root().join("tests/cpp-codec/float64_consumer.cpp");
    let corpus = float64_corpus("numerics");
    let mut compilers = vec!["g++"];
    if compiler_available("clang++") {
        compilers.push("clang++");
    }
    let selftest = Command::new("python3")
        .arg("-I")
        .arg(root().join("tests/cpp-codec/float64_oracle.py"))
        .arg("selftest")
        .output()
        .unwrap();
    assert_eq!(
        String::from_utf8_lossy(&selftest.stdout),
        "CPP_OMS_004_ORACLE_SELFTEST cases=18 failures=0\n"
    );
    for compiler in compilers {
        let mut flags = STRICT.to_vec();
        flags.push("-O2");
        let program = compile(
            compiler,
            &flags,
            &dir,
            &consumer,
            &format!("f64-{compiler}"),
        );
        assert_eq!(run_ok(&program, &[], compiler), FLOAT64_EDGE_SUMMARY);
        let decode = run_ok(
            &program,
            &[Path::new("decode"), &corpus.join("conversions.tsv")],
            compiler,
        );
        assert_eq!(
            decode,
            "CPP_OMS_004_DECODE rows=27167 finite=27162 overflow=5 mismatches=0\n"
        );
        let tokens = program.with_file_name("tokens.tsv");
        let encode = run_ok(
            &program,
            &[Path::new("encode"), &corpus.join("encoding.tsv"), &tokens],
            compiler,
        );
        assert_eq!(
            encode,
            "CPP_OMS_004_ENCODE rows=20474 roundtrip_mismatches=0\n"
        );
        let checked = Command::new("python3")
            .arg("-I")
            .arg(root().join("tests/cpp-codec/float64_oracle.py"))
            .arg("check-encoding")
            .arg(&tokens)
            .output()
            .unwrap();
        assert_eq!(
            String::from_utf8_lossy(&checked.stdout),
            "CPP_OMS_004_ORACLE_ENCODING rows=20474 mismatches=0\n",
            "{compiler}: {}",
            String::from_utf8_lossy(&checked.stderr)
        );
    }
}

#[test]
fn float64_numerics_are_clean_under_sanitizers() {
    if !sanitizer_flags_usable("g++", "f64") {
        sanitizers_unavailable("g++");
        return;
    }
    let dir = generate(&float64_case(), true, "f64-san");
    let consumer = root().join("tests/cpp-codec/float64_consumer.cpp");
    let corpus = float64_corpus("san");
    let program = compile("g++", SANITIZE, &dir, &consumer, "f64-san");
    assert_eq!(run_ok(&program, &[], "f64-san"), FLOAT64_EDGE_SUMMARY);
    assert_eq!(
        run_ok(
            &program,
            &[Path::new("decode"), &corpus.join("conversions.tsv")],
            "f64-san"
        ),
        "CPP_OMS_004_DECODE rows=27167 finite=27162 overflow=5 mismatches=0\n"
    );
}

// ---- CPP-OMS-005: bounded ASCII ---------------------------------------------

fn bounded_ascii_case() -> Case {
    Case {
        schema: fixtures().join("cpp-codec/bounded-ascii/bounded-ascii.xsd"),
        contract: fixtures().join("cpp-codec/bounded-ascii/service.yaml"),
    }
}

/// The exact summary of `tests/cpp-codec/bounded_ascii_consumer.cpp`.
const BOUNDED_ASCII_SUMMARY: &str = "CPP_OMS_005_BOUNDED_ASCII checks=289 rejections=148\n";

/// Readiness and generation agree; the codec is a separate artifact; it
/// delegates every bounded-ASCII value to the model's checked `create` and
/// restates no character class, length or pattern.
#[test]
fn bounded_ascii_codec_is_ready_delegating_and_separate() {
    let case = bounded_ascii_case();
    let check = run("service-check", &case, true, None);
    let report = String::from_utf8(check.stdout).unwrap();
    assert_eq!(check.status.code(), Some(0), "{report}");
    assert!(
        report.contains("codec renderable emitted declarations: 15/15\n"),
        "{report}"
    );
    assert!(report.ends_with("codec status: READY\n"), "{report}");
    let with = generate(&case, true, "ba-with");
    let again = generate(&case, true, "ba-again");
    let without = generate(&case, false, "ba-without");
    for file in ["oam.hpp", "service_api.hpp"] {
        assert_eq!(
            std::fs::read(with.join(file)).unwrap(),
            std::fs::read(without.join(file)).unwrap(),
            "{file} must not depend on --with-codec"
        );
    }
    let codec = std::fs::read_to_string(with.join("service_codec.hpp")).unwrap();
    assert_eq!(
        codec,
        std::fs::read_to_string(again.join("service_codec.hpp")).unwrap()
    );
    for carrier in [
        "EmptyMarkerType",
        "TailType",
        "CodeType",
        "NameType",
        "LabelType",
        "MissionType",
        "UnitNameType",
        "SerialType",
        "PinType",
        "OctalType",
        "VisibleType",
        "LaunchType",
    ] {
        assert!(
            codec.contains(&format!(
                "return get_checked_text<M::{carrier}>(value, error, path, \"{carrier}\");"
            )),
            "{carrier} must decode through the model's create"
        );
    }
    // The model owns the profile: nothing of it is restated by the codec, and
    // no regex machinery or extra dependency appears.
    for restated in [
        "kLength",
        "kMinLength",
        "kMaxLength",
        "is_member",
        "ordinal",
        "0x41",
        "<regex>",
        "std::regex",
        "Float64",
    ] {
        assert!(!codec.contains(restated), "codec restates {restated}");
    }
    for line in codec.lines().filter(|line| line.starts_with("#include")) {
        assert!(
            line.contains('<') || line == "#include \"oam.hpp\"",
            "unexpected include: {line}"
        );
    }
}

/// Positive, negative and encode cases against hand-written JSON, with every
/// available compiler under the strict flags.
#[test]
fn bounded_ascii_consumer_passes_under_strict_flags() {
    let dir = generate(&bounded_ascii_case(), true, "ba-consumer");
    let consumer = root().join("tests/cpp-codec/bounded_ascii_consumer.cpp");
    let mut compilers = vec!["g++"];
    if compiler_available("clang++") {
        compilers.push("clang++");
    }
    for compiler in compilers {
        let mut flags = STRICT.to_vec();
        flags.push("-O1");
        let out = compile_and_run(
            compiler,
            &flags,
            &dir,
            std::slice::from_ref(&consumer),
            &format!("ba-{compiler}"),
        );
        assert_eq!(out, BOUNDED_ASCII_SUMMARY, "{compiler}");
    }
}

#[test]
fn bounded_ascii_consumer_is_clean_under_sanitizers() {
    if !sanitizer_flags_usable("g++", "ba") {
        sanitizers_unavailable("g++");
        return;
    }
    let dir = generate(&bounded_ascii_case(), true, "ba-san");
    let consumer = root().join("tests/cpp-codec/bounded_ascii_consumer.cpp");
    let out = compile_and_run(
        "g++",
        SANITIZE,
        &dir,
        std::slice::from_ref(&consumer),
        "ba-san",
    );
    assert_eq!(out, BOUNDED_ASCII_SUMMARY);
}

/// Negative controls: deliberately weakened copies of the generated model and
/// codec (length, class, case, non-ASCII, control characters, trimming,
/// present-empty as absent, JSON kind, error path, escaping) must each make
/// the consumer fail.
#[test]
fn bounded_ascii_mutation_controls_are_detected() {
    let dir = generate(&bounded_ascii_case(), true, "ba-mutants-src");
    let work = scratch("ba-mutants");
    let out = Command::new("python3")
        .arg("-I")
        .arg(root().join("tests/cpp-codec/bounded_ascii_mutations.py"))
        .arg(&dir)
        .arg(root().join("tests/cpp-codec/bounded_ascii_consumer.cpp"))
        .arg(&work)
        .output()
        .expect("python3 runs");
    let stdout = String::from_utf8_lossy(&out.stdout);
    assert!(
        out.status.success(),
        "{stdout}{}",
        String::from_utf8_lossy(&out.stderr)
    );
    assert!(
        stdout.ends_with("CPP_OMS_005_MUTATIONS detected=13/13\n"),
        "{stdout}"
    );
}

/// The shared Task 058 fixture (also used by the Rust codec) is C++ codec
/// READY too, and round-trips the same documents the Rust mock-OWP test uses.
#[test]
fn task058_shared_bounded_ascii_fixture_round_trips_in_cpp() {
    let case = shared_case("codec-bounded-ascii");
    let check = run("service-check", &case, true, None);
    let report = String::from_utf8(check.stdout).unwrap();
    assert_eq!(check.status.code(), Some(0), "{report}");
    assert!(report.ends_with("codec status: READY\n"), "{report}");
    let dir = generate(&case, true, "ba-shared");
    let source = scratch("ba-shared-source");
    std::fs::create_dir_all(&source).unwrap();
    let main = source.join("main.cpp");
    std::fs::write(
        &main,
        r#"#include "oam.hpp"
#include "service_codec.hpp"
#include <iostream>
#include <string>
int main() {
    namespace sc = ::service_codec;
    const std::string wire = R"({"Marker":"","Tail":"N123AB  ","Markers":[""],"Pick":{"Empty":""}})";
    const auto decoded = sc::decode_BoundedPayload(wire);
    if (!decoded.ok() || decoded.value().tail.value() != "N123AB  " || !decoded.value().marker.value().empty()) {
        return 1;
    }
    if (sc::encode_BoundedPayload(decoded.value()).value() != wire) {
        return 2;
    }
    const std::string spaced = R"({"Marker":"","Tail":" 7 7 7 7","Label":"a b","Pick":{"Launch":"Z"}})";
    const auto label = sc::decode_BoundedPayload(spaced);
    if (!label.ok() || label.value().tail.value() != " 7 7 7 7" || !label.value().label ||
        label.value().label->value() != "a b" || sc::encode_BoundedPayload(label.value()).value() != spaced) {
        return 3;
    }
    const auto wrong = sc::decode_BoundedPayload(R"({"Marker":"","Tail":"n123ab  ","Pick":{"Launch":"Z"}})");
    if (wrong.ok() || wrong.error().path != "BoundedPayload.Tail" ||
        wrong.error().message != "value rejected by the generated model's TailType check") {
        return 4;
    }
    std::cout << "shared bounded ascii ok\n";
    return 0;
}
"#,
    )
    .unwrap();
    let out = compile_and_run("g++", STRICT, &dir, &[main], "ba-shared");
    assert_eq!(out, "shared bounded ascii ok\n");
}

// ---- CPP-OMS-006: structured ASCII ------------------------------------------

/// The shared Task 059 fixture (also used by the Rust codec and its mock-OWP
/// test).
fn structured_ascii_case() -> Case {
    shared_case("codec-structured-ascii")
}

/// The synthetic fixture with one declaration per pinned Task 059 row.
fn structured_rows_case() -> Case {
    Case {
        schema: fixtures().join("cpp-codec/structured-ascii/structured-ascii.xsd"),
        contract: fixtures().join("cpp-codec/structured-ascii/service.yaml"),
    }
}

/// The exact summaries of the two CPP-OMS-006 consumers.
const STRUCTURED_ASCII_SUMMARY: &str = "CPP_OMS_006_STRUCTURED_ASCII checks=323 rejections=166\n";
const STRUCTURED_ROWS_SUMMARY: &str =
    "CPP_OMS_006_STRUCTURED_ROWS rows=27 checks=828 rejections=259\n";

/// Readiness and generation agree; the codec is a separate artifact; it
/// delegates every structured-ASCII value to the model's checked `create` and
/// restates no segment, class, literal, length or pattern.
#[test]
fn structured_ascii_codec_is_ready_delegating_and_separate() {
    for (case, label, declarations, carriers) in [
        (
            structured_ascii_case(),
            "sa",
            "7/7",
            &[
                "ImoType",
                "PrfType",
                "FileNameType",
                "OctalType",
                "ModelType",
            ][..],
        ),
        (
            structured_rows_case(),
            "sr",
            "29/29",
            &[
                "PrfCodeType",
                "CycleNumberType",
                "SenoType",
                "FileNameType",
                "ImoNumberType",
                "TrackOneType",
                "ModelCodeType",
                "TrackSixteenType",
                "MeterLetterType",
                "DesignatorType",
                "RatingType",
                "SceneSourceType",
                "FlightNumberType",
                "AuthorityMethodType",
                "ReasonCodeType",
                "DowngradeCodeType",
                "SequenceDigitType",
                "FileClassType",
                "SortieType",
                "DigitType",
                "DefenseAreaType",
                "SurrogateKeyType",
                "SuffixCodeType",
                "OctalCodeType",
                "IdentityCodeType",
                "PacketClassType",
                "UnitCodeType",
            ][..],
        ),
    ] {
        let check = run("service-check", &case, true, None);
        let report = String::from_utf8(check.stdout).unwrap();
        assert_eq!(check.status.code(), Some(0), "{report}");
        assert!(
            report.contains(&format!(
                "codec renderable emitted declarations: {declarations}\n"
            )),
            "{report}"
        );
        assert!(report.ends_with("codec status: READY\n"), "{report}");
        let with = generate(&case, true, &format!("{label}-with"));
        let again = generate(&case, true, &format!("{label}-again"));
        let without = generate(&case, false, &format!("{label}-without"));
        for file in ["oam.hpp", "service_api.hpp"] {
            assert_eq!(
                std::fs::read(with.join(file)).unwrap(),
                std::fs::read(without.join(file)).unwrap(),
                "{file} must not depend on --with-codec"
            );
        }
        assert!(!without.join("service_codec.hpp").exists());
        let codec = std::fs::read_to_string(with.join("service_codec.hpp")).unwrap();
        assert_eq!(
            codec,
            std::fs::read_to_string(again.join("service_codec.hpp")).unwrap()
        );
        for carrier in carriers {
            assert!(
                codec.contains(&format!(
                    "return get_checked_text<M::{carrier}>(value, error, path, \"{carrier}\");"
                )),
                "{carrier} must decode through the model's create"
            );
        }
        // The model owns the profile: nothing of it is restated by the codec,
        // and no regex machinery or extra dependency appears.
        for restated in [
            "is_valid",
            "pos += ",
            "count <",
            "static_cast<unsigned char>(text[pos",
            "0x2E",
            "0x49",
            "text.size() == 10",
            "<regex>",
            "std::regex",
            "Float64",
        ] {
            assert!(!codec.contains(restated), "codec restates {restated}");
        }
        for line in codec.lines().filter(|line| line.starts_with("#include")) {
            assert!(
                line.contains('<') || line == "#include \"oam.hpp\"",
                "unexpected include: {line}"
            );
        }
    }
}

/// Positive, negative and encode cases against hand-written JSON, for both
/// fixtures, with every available compiler under the strict flags.
#[test]
fn structured_ascii_consumers_pass_under_strict_flags() {
    let sa = generate(&structured_ascii_case(), true, "sa-consumer");
    let sr = generate(&structured_rows_case(), true, "sr-consumer");
    let mut compilers = vec!["g++"];
    if compiler_available("clang++") {
        compilers.push("clang++");
    }
    for compiler in compilers {
        let mut flags = STRICT.to_vec();
        flags.push("-O1");
        for (dir, source, summary) in [
            (
                &sa,
                "tests/cpp-codec/structured_ascii_consumer.cpp",
                STRUCTURED_ASCII_SUMMARY,
            ),
            (
                &sr,
                "tests/cpp-codec/structured_ascii_rows_consumer.cpp",
                STRUCTURED_ROWS_SUMMARY,
            ),
        ] {
            let consumer = root().join(source);
            let out = compile_and_run(
                compiler,
                &flags,
                dir,
                std::slice::from_ref(&consumer),
                &format!(
                    "sa-{compiler}-{}",
                    consumer.file_stem().unwrap().to_string_lossy()
                ),
            );
            assert_eq!(out, summary, "{compiler} {source}");
        }
    }
}

#[test]
fn structured_ascii_consumers_are_clean_under_sanitizers() {
    if !sanitizer_flags_usable("g++", "sa") {
        sanitizers_unavailable("g++");
        return;
    }
    for (case, source, summary, label) in [
        (
            structured_ascii_case(),
            "tests/cpp-codec/structured_ascii_consumer.cpp",
            STRUCTURED_ASCII_SUMMARY,
            "sa-san",
        ),
        (
            structured_rows_case(),
            "tests/cpp-codec/structured_ascii_rows_consumer.cpp",
            STRUCTURED_ROWS_SUMMARY,
            "sr-san",
        ),
    ] {
        let dir = generate(&case, true, label);
        let consumer = root().join(source);
        let out = compile_and_run(
            "g++",
            SANITIZE,
            &dir,
            std::slice::from_ref(&consumer),
            label,
        );
        assert_eq!(out, summary, "{source}");
    }
}

/// Negative controls: deliberately weakened copies of the generated model and
/// codec (segment classes, the dot literal, the IMO prefix, the length-guided
/// PRF prefix, length facets, non-ASCII, TAB, trimming, case folding, JSON
/// kind, a dropped invalid optional, error path, encoding) must each make the
/// consumer fail.
#[test]
fn structured_ascii_mutation_controls_are_detected() {
    let dir = generate(&structured_ascii_case(), true, "sa-mutants-src");
    let work = scratch("sa-mutants");
    let out = Command::new("python3")
        .arg("-I")
        .arg(root().join("tests/cpp-codec/structured_ascii_mutations.py"))
        .arg(&dir)
        .arg(root().join("tests/cpp-codec/structured_ascii_consumer.cpp"))
        .arg(&work)
        .output()
        .expect("python3 runs");
    let stdout = String::from_utf8_lossy(&out.stdout);
    assert!(
        out.status.success(),
        "{stdout}{}",
        String::from_utf8_lossy(&out.stderr)
    );
    assert!(
        stdout.ends_with("CPP_OMS_006_MUTATIONS detected=21/21\n"),
        "{stdout}"
    );
}

/// The shared Task 059 fixture round-trips in C++ the same filename shapes the
/// Rust mock-OWP test (`codec_structured_ascii`) uses, including multiple
/// dot extensions, and rejects the same invalid text.
#[test]
fn task059_shared_structured_ascii_fixture_round_trips_in_cpp() {
    let dir = generate(&structured_ascii_case(), true, "sa-shared");
    let source = scratch("sa-shared-source");
    std::fs::create_dir_all(&source).unwrap();
    let main = source.join("main.cpp");
    std::fs::write(
        &main,
        r#"#include "oam.hpp"
#include "service_codec.hpp"
#include <iostream>
#include <string>
int main() {
    namespace sc = ::service_codec;
    const std::string wire = R"({"Imo":"IMO1234567","Prf":"178","FileName":"report.tar.bz2","Imos":["IMO7654321"],"Octals":["17"],"Pick":{"Model":"aZ09"}})";
    const auto decoded = sc::decode_StructuredPayload(wire);
    if (!decoded.ok() || !decoded.value().filename || decoded.value().filename->value() != "report.tar.bz2") {
        return 1;
    }
    if (sc::encode_StructuredPayload(decoded.value()).value() != wire) {
        return 2;
    }
    const auto bad = sc::decode_StructuredPayload(R"({"Imo":"IMO1234567","Prf":"178","FileName":"report.","Pick":{"Model":"a"}})");
    if (bad.ok() || bad.error().path != "StructuredPayload.FileName" ||
        bad.error().message != "value rejected by the generated model's FileNameType check") {
        return 3;
    }
    const auto prf = sc::decode_StructuredPayload(R"({"Imo":"IMO1234567","Prf":"2778","Pick":{"Model":"a"}})");
    if (prf.ok() || prf.error().path != "StructuredPayload.Prf") {
        return 4;
    }
    std::cout << "shared structured ascii ok\n";
    return 0;
}
"#,
    )
    .unwrap();
    let out = compile_and_run("g++", STRICT, &dir, &[main], "sa-shared");
    assert_eq!(out, "shared structured ascii ok\n");
}
