//! CPP-OMS-018: finite inhabitance analysis over the CPP-OMS-017 and
//! CPP-OMS-018 XSD fixtures, through the production frontend. Every row states
//! exact component membership, classifications and, where there is no finite
//! value, the full diagnostic chain.

use ams_gra_oms_codegen_core::{
    GenerationWorld, Inhabitance, ValueInhabitanceReport, analyze_value_inhabitance,
    plan_type_emissions,
};
use ams_gra_oms_ir::{QualifiedName, SchemaIr};
use ams_gra_oms_xsd_frontend::load_schema_set;
use std::path::PathBuf;

use GenerationWorld::{ClosedSchemaSet as Closed, OpenExtensions as Open};
use Inhabitance::{
    FiniteWitnessExists as F, IndeterminateUnsupported as U, ProvenNoninhabitable as E,
};

const NS: &str = "urn:example:recursive";

fn path(fixture: &str) -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../tests/fixtures")
        .join(fixture)
}

fn load(fixture: &str) -> SchemaIr {
    load_schema_set(&path(fixture)).unwrap_or_else(|error| panic!("{fixture}: {error}"))
}

fn name(local: &str) -> QualifiedName {
    QualifiedName::new(NS, local)
}

fn components(report: &ValueInhabitanceReport<'_>) -> String {
    report
        .components
        .iter()
        .map(|component| {
            component
                .members
                .iter()
                .map(|member| member.local_name.as_str())
                .collect::<Vec<_>>()
                .join("+")
        })
        .collect::<Vec<_>>()
        .join(" ")
}

struct Row {
    fixture: &'static str,
    world: GenerationWorld,
    components: &'static str,
    types: &'static [(&'static str, Inhabitance)],
    explain: &'static [(&'static str, &'static str)],
}

const fn row(
    fixture: &'static str,
    world: GenerationWorld,
    components: &'static str,
    types: &'static [(&'static str, Inhabitance)],
    explain: &'static [(&'static str, &'static str)],
) -> Row {
    Row {
        fixture,
        world,
        components,
        types,
        explain,
    }
}

const ROWS: &[Row] = &[
    row(
        "cpp-oms-018/acyclic.xsd",
        Closed,
        "",
        &[("Holder", F), ("Leaf", F)],
        &[],
    ),
    // Frontend-normalized enumerations keep their witness.
    row(
        "cpp-oms-018/enumeration.xsd",
        Closed,
        "",
        &[("Color", F), ("Painted", F)],
        &[],
    ),
    row(
        "cpp-oms-018/enumeration.xsd",
        Open,
        "",
        &[("Color", F), ("Painted", F)],
        &[],
    ),
    // Frontend-normalized primitive restriction chains keep their witness.
    row(
        "cpp-oms-018/restriction.xsd",
        Closed,
        "",
        &[
            ("Count", F),
            ("Label", F),
            ("Octets", F),
            ("ShortOctets", F),
            ("SmallCount", F),
            ("Tally", F),
            ("Text", F),
        ],
        &[],
    ),
    row(
        "cpp-oms-018/restriction.xsd",
        Open,
        "",
        &[
            ("Count", F),
            ("Label", F),
            ("Octets", F),
            ("ShortOctets", F),
            ("SmallCount", F),
            ("Tally", F),
            ("Text", F),
        ],
        &[],
    ),
    row(
        "cpp-oms-017/optional.xsd",
        Closed,
        "Node",
        &[("Node", F)],
        &[],
    ),
    row(
        "cpp-oms-017/mutual.xsd",
        Closed,
        "Alpha+Beta",
        &[("Alpha", F), ("Beta", F)],
        &[],
    ),
    row(
        "cpp-oms-017/collection.xsd",
        Closed,
        "Tree",
        &[("Tree", F)],
        &[],
    ),
    row(
        "cpp-oms-017/tagged.xsd",
        Closed,
        "Term",
        &[("Term", F)],
        &[],
    ),
    row(
        "cpp-oms-017/required.xsd",
        Closed,
        "Required",
        &[("Required", E)],
        &[(
            "Required",
            "Required.Next -> Required (nonterminating cycle)",
        )],
    ),
    row(
        "cpp-oms-017/required-collection.xsd",
        Closed,
        "Tree",
        &[("Tree", E)],
        &[("Tree", "Tree.Child -> Tree (nonterminating cycle)")],
    ),
    row(
        "cpp-oms-017/required-choice.xsd",
        Closed,
        "Term",
        &[("Term", E)],
        &[("Term", "Term.Left -> Term (nonterminating cycle)")],
    ),
    row(
        "cpp-oms-018/mutually-required.xsd",
        Closed,
        "Alpha+Beta",
        &[("Alpha", E), ("Beta", E)],
        &[(
            "Alpha",
            "Alpha.Nested -> Beta.Next -> Alpha (nonterminating cycle)",
        )],
    ),
    row(
        "cpp-oms-018/mixed-alternatives.xsd",
        Closed,
        "Never",
        &[("Term", F), ("Never", E)],
        &[],
    ),
    row(
        "cpp-oms-018/inherited.xsd",
        Closed,
        "Derived",
        &[("Base", E), ("Derived", E)],
        &[(
            "Derived",
            "Derived.Next (inherited from Base) -> Derived (nonterminating cycle)",
        )],
    ),
    row(
        "cpp-oms-018/components.xsd",
        Closed,
        "Alpha+Beta Gamma",
        &[
            ("Entry", F),
            ("Alpha", F),
            ("Beta", F),
            ("Gamma", F),
            ("Leaf", F),
        ],
        &[],
    ),
    row(
        "cpp-oms-017/closed-sum.xsd",
        Closed,
        "Branch+Value",
        &[("Value", F), ("Leaf", F), ("Branch", F)],
        &[],
    ),
    row(
        "cpp-oms-017/closed-sum.xsd",
        Open,
        "Branch+Value",
        &[("Value", F), ("Leaf", F), ("Branch", F)],
        &[],
    ),
    row(
        "cpp-oms-017/empty-collection.xsd",
        Closed,
        "",
        &[("NoPayload", E), ("Holder", F)],
        &[("NoPayload", "NoPayload has no values")],
    ),
    row(
        "cpp-oms-017/empty-collection.xsd",
        Open,
        "",
        &[("NoPayload", U), ("Holder", F)],
        &[(
            "NoPayload",
            "indeterminate at NoPayload: open extension point",
        )],
    ),
    row(
        "cpp-oms-017/absent-only.xsd",
        Closed,
        "",
        &[("NoPayload", E), ("Holder", F)],
        &[],
    ),
    row(
        "cpp-oms-018/unsupported.xsd",
        Closed,
        "Nil",
        &[("Code", U), ("Coded", U), ("Nil", U)],
        &[
            (
                "Coded",
                "Coded.Value -> indeterminate at Code: unsupported scalar constraints",
            ),
            ("Nil", "Nil.Next -> indeterminate at Nil: nillable member"),
        ],
    ),
];

#[test]
fn fixtures_have_exact_components_classifications_and_diagnostics() {
    for row in ROWS {
        let schema = load(row.fixture);
        let report = analyze_value_inhabitance(&schema, row.world).unwrap();
        let label = format!("{} {}", row.fixture, row.world);
        assert_eq!(components(&report), row.components, "{label}");
        assert_eq!(report.types.len(), row.types.len(), "{label}");
        for (local, expected) in row.types {
            assert_eq!(
                report.get(&name(local)).unwrap().outcome,
                *expected,
                "{label} {local}"
            );
        }
        for (local, expected) in row.explain {
            let actual = report.explain(&name(local)).unwrap().to_string();
            assert_eq!(
                actual.replace(&format!("{{{NS}}}"), ""),
                *expected,
                "{label}"
            );
        }
    }
}

#[test]
fn diagnostics_carry_xsd_provenance() {
    let schema = load("cpp-oms-018/inherited.xsd");
    let report = analyze_value_inhabitance(&schema, Closed).unwrap();
    let explanation = report.explain(&name("Derived")).unwrap();
    let step = explanation.steps[0];
    assert_eq!(step.declared_in, &name("Base"));
    assert!(step.source.document.ends_with("inherited.xsd"));
    assert_eq!(step.source.line, Some(5));
}

#[test]
fn invalid_fixtures_are_rejected_not_classified() {
    let error = load_schema_set(&path("cpp-oms-018/unresolved.xsd")).unwrap_err();
    assert!(error.to_string().contains("Absent"), "{error}");
    let error = load_schema_set(&path("cpp-oms-017/inheritance.xsd")).unwrap_err();
    assert!(error.to_string().contains("inheritance cycle"), "{error}");
}

/// A finite witness changes nothing about what the generator accepts.
#[test]
fn finite_recursive_schemas_keep_their_generation_refusals() {
    for (fixture, diagnostic) in [
        (
            "cpp-oms-017/optional.xsd",
            "cyclic type declaration dependencies",
        ),
        (
            "cpp-oms-017/mutual.xsd",
            "cyclic type declaration dependencies",
        ),
        (
            "cpp-oms-017/collection.xsd",
            "cyclic type declaration dependencies",
        ),
        (
            "cpp-oms-017/tagged.xsd",
            "cyclic type declaration dependencies",
        ),
        (
            "cpp-oms-017/closed-sum.xsd",
            "cyclic generated value dependencies",
        ),
    ] {
        let schema = load(fixture);
        let error = plan_type_emissions(&schema, Closed).unwrap_err();
        assert!(error.to_string().contains(diagnostic), "{fixture}: {error}");
    }
}
