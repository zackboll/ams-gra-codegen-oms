//! CPP-OMS-018: finite inhabitance and recursive dependency analysis over
//! synthetic IR. The XSD fixtures are covered by
//! `crates/cli/tests/value_inhabitance.rs`.

use ams_gra_oms_codegen_core::{
    DependencyRole, ExplanationEnd, GenerationWorld, Inhabitance, OccurrenceClass,
    UnsupportedReason, ValueDependency, ValueInhabitanceError, ValueInhabitanceReport, WitnessForm,
    analyze_value_inhabitance, plan_type_emissions,
};
use ams_gra_oms_ir::{
    Cardinality, ConstraintSet, EnumVariant, FieldDecl, Float32Value, NamespaceDecl, NumericValue,
    PatternExpression, PatternGroup, PrimitiveKind, QualifiedName, SchemaIr, SourceRef, TypeDecl,
    TypeKind, TypeRef, ValidationError,
};
use std::collections::BTreeSet;

use GenerationWorld::{ClosedSchemaSet as Closed, OpenExtensions as Open};
use Inhabitance::{
    FiniteWitnessExists as Finite, IndeterminateUnsupported as Unknown,
    ProvenNoninhabitable as Empty,
};

const NS: &str = "urn:t";

const ONE: (u64, Option<u64>) = (1, Some(1));
const OPT: (u64, Option<u64>) = (0, Some(1));
const MANY: (u64, Option<u64>) = (0, None);
const SOME: (u64, Option<u64>) = (1, None);

fn qname(name: &str) -> QualifiedName {
    QualifiedName::new(NS, name)
}

fn source() -> SourceRef {
    SourceRef {
        document: "synthetic.ir".to_owned(),
        line: Some(1),
    }
}

/// `target` is `bool` for a scalar leaf, otherwise a declaration name.
fn field(name: &str, target: &str, (min, max): (u64, Option<u64>)) -> FieldDecl {
    FieldDecl {
        name: name.to_owned(),
        wire_namespace_uri: Some(NS.to_owned()),
        type_ref: if target == "bool" {
            TypeRef::primitive(PrimitiveKind::Boolean)
        } else {
            TypeRef::named(qname(target))
        },
        cardinality: Cardinality {
            min_occurs: min,
            max_occurs: max,
        },
        nillable: false,
        constraints: ConstraintSet::default(),
        documentation: None,
        source: source(),
    }
}

fn declaration(name: &str, kind: TypeKind) -> TypeDecl {
    TypeDecl {
        name: qname(name),
        is_abstract: false,
        base_type: None,
        kind,
        constraints: ConstraintSet::default(),
        documentation: None,
        source: source(),
    }
}

fn record(name: &str, fields: Vec<FieldDecl>) -> TypeDecl {
    declaration(name, TypeKind::Record { fields })
}

fn choice(name: &str, alternatives: Vec<FieldDecl>) -> TypeDecl {
    declaration(name, TypeKind::Choice { alternatives })
}

fn abstract_(mut declaration: TypeDecl) -> TypeDecl {
    declaration.is_abstract = true;
    declaration
}

fn extends(mut declaration: TypeDecl, base: &str) -> TypeDecl {
    declaration.base_type = Some(TypeRef::named(qname(base)));
    declaration
}

fn schema(types: Vec<TypeDecl>) -> SchemaIr {
    SchemaIr {
        schema_version: None,
        namespaces: vec![NamespaceDecl {
            uri: NS.to_owned(),
            preferred_prefix: None,
        }],
        types,
        messages: Vec::new(),
    }
}

fn analyze(schema: &SchemaIr, world: GenerationWorld) -> ValueInhabitanceReport<'_> {
    analyze_value_inhabitance(schema, world).expect("valid synthetic schema")
}

fn outcome(report: &ValueInhabitanceReport<'_>, name: &str) -> Inhabitance {
    report.get(&qname(name)).expect("declared").outcome
}

fn assert_outcomes(report: &ValueInhabitanceReport<'_>, expected: &[(&str, Inhabitance)]) {
    for (name, expected) in expected {
        assert_eq!(
            outcome(report, name),
            *expected,
            "{name} under {}",
            report.world
        );
    }
}

fn explain(report: &ValueInhabitanceReport<'_>, name: &str) -> String {
    report
        .explain(&qname(name))
        .expect("has an explanation")
        .to_string()
        .replace("{urn:t}", "")
}

fn components<'a>(report: &ValueInhabitanceReport<'a>) -> Vec<Vec<&'a str>> {
    report
        .components
        .iter()
        .map(|c| c.members.iter().map(|n| n.local_name.as_str()).collect())
        .collect()
}

fn edges(dependencies: &[ValueDependency<'_>]) -> Vec<String> {
    dependencies
        .iter()
        .map(|d| {
            format!(
                "{}.{}->{}",
                d.owner.local_name,
                d.member.unwrap_or("*"),
                d.target.local_name
            )
        })
        .collect()
}

#[test]
fn acyclic_records_have_minimal_witnesses_and_no_components() {
    let schema = schema(vec![
        record("Holder", vec![field("leaf", "Leaf", ONE)]),
        record("Leaf", vec![field("flag", "bool", ONE)]),
    ]);
    let report = analyze(&schema, Closed);
    assert_outcomes(&report, &[("Holder", Finite), ("Leaf", Finite)]);
    assert!(report.components.is_empty());
    assert!(report.explain(&qname("Holder")).is_none());
    assert_eq!(report.get(&qname("Leaf")).unwrap().witness_height, Some(1));
    let holder = report.get(&qname("Holder")).unwrap();
    assert_eq!(holder.witness_height, Some(2));
    assert_eq!(
        holder.witness[0].form,
        WitnessForm::Values {
            target: &qname("Leaf"),
            count: 1
        }
    );
}

#[test]
fn optional_self_recursion_terminates_through_absence() {
    let schema = schema(vec![record(
        "Node",
        vec![field("flag", "bool", ONE), field("next", "Node", OPT)],
    )]);
    let report = analyze(&schema, Closed);
    assert_outcomes(&report, &[("Node", Finite)]);
    assert_eq!(components(&report), [["Node"]]);
    assert_eq!(edges(&report.components[0].cycle), ["Node.next->Node"]);
    assert_eq!(
        report.dependencies[0].occurrence(),
        Some(OccurrenceClass::OptionalSingleton)
    );
    let witness = &report.get(&qname("Node")).unwrap().witness;
    assert_eq!(witness[0].form, WitnessForm::Scalars { count: 1 });
    assert_eq!(witness[1].form, WitnessForm::Absent);
}

#[test]
fn mutual_recursion_with_one_optional_edge_is_finite() {
    let schema = schema(vec![
        record("Alpha", vec![field("nested", "Beta", ONE)]),
        record(
            "Beta",
            vec![field("flag", "bool", ONE), field("next", "Alpha", OPT)],
        ),
    ]);
    let report = analyze(&schema, Closed);
    assert_outcomes(&report, &[("Alpha", Finite), ("Beta", Finite)]);
    assert_eq!(components(&report), [["Alpha", "Beta"]]);
    assert_eq!(
        edges(&report.components[0].cycle),
        ["Alpha.nested->Beta", "Beta.next->Alpha"]
    );
    assert_eq!(report.get(&qname("Beta")).unwrap().witness_height, Some(1));
    assert_eq!(report.get(&qname("Alpha")).unwrap().witness_height, Some(2));
}

#[test]
fn zero_minimum_recursive_collections_terminate_through_emptiness() {
    for max in [Some(2), None] {
        let schema = schema(vec![record("Tree", vec![field("child", "Tree", (0, max))])]);
        let report = analyze(&schema, Closed);
        assert_outcomes(&report, &[("Tree", Finite)]);
        assert_eq!(components(&report), [["Tree"]]);
        assert_eq!(
            report.dependencies[0].occurrence(),
            Some(OccurrenceClass::ZeroMinimumRepeated)
        );
        assert_eq!(
            report.get(&qname("Tree")).unwrap().witness[0].form,
            WitnessForm::EmptyCollection
        );
    }
}

#[test]
fn mandatory_recursion_without_a_base_case_is_proven_noninhabitable() {
    for (cardinality, class) in [
        (ONE, OccurrenceClass::RequiredSingleton),
        (SOME, OccurrenceClass::PositiveMinimumRepeated),
        ((2, Some(3)), OccurrenceClass::PositiveMinimumRepeated),
    ] {
        let schema = schema(vec![record(
            "Tree",
            vec![field("child", "Tree", cardinality)],
        )]);
        for world in [Closed, Open] {
            let report = analyze(&schema, world);
            assert_outcomes(&report, &[("Tree", Empty)]);
            assert_eq!(report.dependencies[0].occurrence(), Some(class));
            assert_eq!(
                explain(&report, "Tree"),
                "Tree.child -> Tree (nonterminating cycle)"
            );
            assert!(report.get(&qname("Tree")).unwrap().witness.is_empty());
        }
    }
}

#[test]
fn mutually_required_records_are_proven_noninhabitable_with_provenance() {
    let mut types = vec![
        record("Alpha", vec![field("b", "Beta", ONE)]),
        record("Beta", vec![field("a", "Alpha", ONE)]),
        record("Entry", vec![field("start", "Beta", ONE)]),
    ];
    let TypeKind::Record { fields } = &mut types[0].kind else {
        unreachable!()
    };
    fields[0].source.line = Some(42);
    let schema = schema(types);
    let report = analyze(&schema, Closed);
    assert_outcomes(
        &report,
        &[("Alpha", Empty), ("Beta", Empty), ("Entry", Empty)],
    );
    assert_eq!(components(&report), [["Alpha", "Beta"]]);
    assert_eq!(
        explain(&report, "Entry"),
        "Entry.start -> Beta.a -> Alpha.b -> Beta (nonterminating cycle)"
    );
    let explanation = report.explain(&qname("Entry")).unwrap();
    assert_eq!(
        explanation.end,
        ExplanationEnd::NonterminatingCycle { start: 1 }
    );
    assert_eq!(explanation.steps[2].source.line, Some(42));
}

#[test]
fn recursive_choice_needs_a_terminating_alternative() {
    let finite = schema(vec![choice(
        "Term",
        vec![field("Nested", "Term", ONE), field("Leaf", "bool", ONE)],
    )]);
    let report = analyze(&finite, Closed);
    assert_outcomes(&report, &[("Term", Finite)]);
    let witness = &report.get(&qname("Term")).unwrap().witness;
    assert_eq!(witness.len(), 1);
    assert_eq!(witness[0].member, Some("Leaf"));
    assert_eq!(
        report.dependencies[0].role,
        DependencyRole::ChoiceAlternative
    );

    let empty = schema(vec![choice(
        "Term",
        vec![field("Left", "Term", ONE), field("Right", "Term", SOME)],
    )]);
    let report = analyze(&empty, Closed);
    assert_outcomes(&report, &[("Term", Empty)]);
    assert_eq!(
        explain(&report, "Term"),
        "Term.Left -> Term (nonterminating cycle)"
    );
    // Both alternatives stay in the graph.
    assert_eq!(
        edges(&report.components[0].internal),
        ["Term.Left->Term", "Term.Right->Term"]
    );
}

#[test]
fn a_finite_alternative_does_not_erase_nonfinite_ones() {
    let schema = schema(vec![
        record("Holder", vec![field("maybe", "Never", OPT)]),
        choice(
            "Mixed",
            vec![field("Bad", "Never", ONE), field("Good", "bool", ONE)],
        ),
        record("Never", vec![field("next", "Never", ONE)]),
    ]);
    let report = analyze(&schema, Closed);
    assert_outcomes(
        &report,
        &[("Holder", Finite), ("Mixed", Finite), ("Never", Empty)],
    );
    assert_eq!(
        edges(&report.components[0].incoming),
        ["Holder.maybe->Never", "Mixed.Bad->Never"]
    );
    // A finite witness is not a claim about the rest of the closure.
    let closure = report.dependency_closure(&qname("Mixed")).unwrap();
    assert!(closure.contains(&qname("Never")));
}

#[test]
fn inherited_members_participate_in_the_effective_structure() {
    let required = schema(vec![
        record("Base", vec![field("next", "Derived", ONE)]),
        extends(record("Derived", vec![field("flag", "bool", ONE)]), "Base"),
    ]);
    let report = analyze(&required, Closed);
    assert_outcomes(&report, &[("Base", Empty), ("Derived", Empty)]);
    assert_eq!(
        explain(&report, "Derived"),
        "Derived.next (inherited from Base) -> Derived (nonterminating cycle)"
    );
    assert_eq!(components(&report), [["Derived"]]);
    let inherited = report.components[0].internal[0];
    assert!(inherited.is_inherited());
    assert_eq!(inherited.declared_in, &qname("Base"));
    // Ancestry is reported separately and is not a value dependency.
    assert_eq!(report.structural_dependencies.len(), 1);
    assert_eq!(report.structural_dependencies[0].base, &qname("Base"));

    let optional = schema(vec![
        record("Base", vec![field("next", "Derived", OPT)]),
        extends(record("Derived", vec![field("flag", "bool", ONE)]), "Base"),
    ]);
    assert_outcomes(&analyze(&optional, Closed), &[("Derived", Finite)]);
}

#[test]
fn independent_and_interconnected_components_are_separated_and_ordered() {
    let schema = schema(vec![
        record("Entry", vec![field("a", "A", ONE)]),
        record(
            "A",
            vec![
                field("b", "B", OPT),
                field("c", "C", OPT),
                field("leaf", "Leaf", ONE),
            ],
        ),
        record("B", vec![field("a", "A", ONE)]),
        record("C", vec![field("c", "C", MANY)]),
        record("D", vec![field("e", "E", ONE)]),
        record("E", vec![field("d", "D", ONE), field("leaf", "Leaf", ONE)]),
        record("Leaf", vec![field("flag", "bool", ONE)]),
    ]);
    let report = analyze(&schema, Closed);
    assert_eq!(
        components(&report),
        vec![vec!["A", "B"], vec!["C"], vec!["D", "E"]]
    );
    let [ab, c, de] = report.components.as_slice() else {
        panic!("three components");
    };
    assert_eq!(edges(&ab.internal), ["A.b->B", "B.a->A"]);
    assert_eq!(edges(&ab.incoming), ["Entry.a->A"]);
    assert_eq!(edges(&ab.outgoing), ["A.c->C", "A.leaf->Leaf"]);
    assert_eq!(edges(&c.incoming), ["A.c->C"]);
    assert!(c.outgoing.is_empty());
    assert!(de.incoming.is_empty());
    assert_eq!(edges(&de.outgoing), ["E.leaf->Leaf"]);
    assert_outcomes(
        &report,
        &[
            ("A", Finite),
            ("B", Finite),
            ("C", Finite),
            ("D", Empty),
            ("E", Empty),
            ("Entry", Finite),
            ("Leaf", Finite),
        ],
    );
}

#[test]
fn inheritance_cycles_and_unresolved_references_are_invalid_not_values() {
    let cycle = schema(vec![
        extends(record("Alpha", vec![]), "Beta"),
        extends(record("Beta", vec![]), "Alpha"),
    ]);
    let mut reversed = cycle.clone();
    reversed.types.reverse();
    for world in [Closed, Open] {
        let error = analyze_value_inhabitance(&cycle, world).unwrap_err();
        assert!(matches!(
            error,
            ValueInhabitanceError::InvalidSchema(ValidationError::InheritanceCycle { .. })
        ));
        assert_eq!(
            analyze_value_inhabitance(&reversed, world).unwrap_err(),
            error
        );
    }
    let unresolved = schema(vec![record("R", vec![field("x", "Absent", OPT)])]);
    assert!(matches!(
        analyze_value_inhabitance(&unresolved, Closed),
        Err(ValueInhabitanceError::InvalidSchema(
            ValidationError::UnresolvedTypeReference { .. }
        ))
    ));
}

/// The shapes of `tests/fixtures/cpp-oms-017/closed-sum.xsd`.
fn closed_sum() -> SchemaIr {
    schema(vec![
        abstract_(record("Value", vec![])),
        extends(record("Leaf", vec![field("flag", "bool", ONE)]), "Value"),
        extends(
            record("Branch", vec![field("nested", "Value", ONE)]),
            "Value",
        ),
    ])
}

#[test]
fn closed_abstract_sums_need_a_finite_concrete_alternative() {
    let schema_ = closed_sum();
    for world in [Closed, Open] {
        // A known finite descendant is a value in every larger universe.
        let report = analyze(&schema_, world);
        assert_outcomes(
            &report,
            &[("Value", Finite), ("Leaf", Finite), ("Branch", Finite)],
        );
        assert_eq!(components(&report), [["Branch", "Value"]]);
        assert_eq!(
            edges(&report.components[0].internal),
            ["Branch.nested->Value", "Value.*->Branch"]
        );
        assert_eq!(
            report.get(&qname("Value")).unwrap().witness[0].form,
            WitnessForm::Values {
                target: &qname("Leaf"),
                count: 1
            }
        );
    }

    let mut only_branch = schema_.clone();
    only_branch.types.remove(1);
    let report = analyze(&only_branch, Closed);
    assert_outcomes(&report, &[("Value", Empty), ("Branch", Empty)]);
    assert_eq!(
        explain(&report, "Value"),
        "Value -> Branch.nested -> Value (nonterminating cycle)"
    );
    let report = analyze(&only_branch, Open);
    assert_outcomes(&report, &[("Value", Unknown), ("Branch", Unknown)]);
    assert_eq!(
        explain(&report, "Branch"),
        "Branch.nested -> indeterminate at Value: open extension point"
    );
}

#[test]
fn zero_and_positive_minimum_of_uninhabited_elements() {
    let schema = schema(vec![
        abstract_(record("NoPayload", vec![])),
        record("Never", vec![field("next", "Never", ONE)]),
        record("ZeroAbstract", vec![field("item", "NoPayload", MANY)]),
        record("OptAbstract", vec![field("item", "NoPayload", OPT)]),
        record("OneAbstract", vec![field("item", "NoPayload", ONE)]),
        record("SomeAbstract", vec![field("item", "NoPayload", SOME)]),
        record("ZeroNever", vec![field("item", "Never", MANY)]),
        record("SomeNever", vec![field("item", "Never", SOME)]),
    ]);
    let report = analyze(&schema, Closed);
    assert_outcomes(
        &report,
        &[
            ("NoPayload", Empty),
            ("ZeroAbstract", Finite),
            ("OptAbstract", Finite),
            ("OneAbstract", Empty),
            ("SomeAbstract", Empty),
            ("ZeroNever", Finite),
            ("SomeNever", Empty),
        ],
    );
    assert_eq!(explain(&report, "NoPayload"), "NoPayload has no values");
    assert_eq!(
        explain(&report, "SomeAbstract"),
        "SomeAbstract.item -> NoPayload has no values"
    );

    // Negative control: an open extension point is not a proven empty domain.
    let report = analyze(&schema, Open);
    assert_outcomes(
        &report,
        &[
            ("NoPayload", Unknown),
            ("ZeroAbstract", Finite),
            ("OptAbstract", Finite),
            ("OneAbstract", Unknown),
            ("SomeAbstract", Unknown),
            ("ZeroNever", Finite),
            ("SomeNever", Empty),
        ],
    );
    assert_eq!(
        explain(&report, "SomeAbstract"),
        "SomeAbstract.item -> indeterminate at NoPayload: open extension point"
    );
}

fn pattern() -> ConstraintSet {
    let mut constraints = ConstraintSet::default();
    constraints.lexical.pattern_groups.push(PatternGroup {
        alternatives: vec![PatternExpression::xml_schema("[q]{3}z?")],
    });
    constraints
}

fn float32_range(min: f32, max: f32) -> ConstraintSet {
    ConstraintSet {
        min_exclusive: Some(NumericValue::Float32(Float32Value::from_value(min))),
        max_exclusive: Some(NumericValue::Float32(Float32Value::from_value(max))),
        ..ConstraintSet::default()
    }
}

#[test]
fn unknown_constraints_are_never_terminating_witnesses() {
    let mut unknown_string = declaration("Code", TypeKind::Primitive(PrimitiveKind::String));
    unknown_string.constraints = pattern();
    // No binary32 value lies strictly between adjacent floats.
    let mut adjacent = declaration("Adjacent", TypeKind::Primitive(PrimitiveKind::Float32));
    adjacent.constraints = float32_range(1.0, f32::from_bits(1.0_f32.to_bits() + 1));
    let mut open_range = declaration("Range", TypeKind::Primitive(PrimitiveKind::Float32));
    open_range.constraints = float32_range(1.0, 2.0);
    // Both an inclusive and an exclusive lower bound: ambiguous.
    let mut ambiguous = declaration("Ambiguous", TypeKind::Primitive(PrimitiveKind::Float32));
    ambiguous.constraints = ConstraintSet {
        min_inclusive: Some(NumericValue::Float32(Float32Value::from_value(0.0))),
        ..float32_range(1.0, 2.0)
    };
    let mut direct = field("code", "bool", ONE);
    direct.type_ref = TypeRef::primitive(PrimitiveKind::String);
    direct.constraints = pattern();
    let mut restricted = field("leaf", "Leaf", ONE);
    restricted.constraints = pattern();
    let mut restricted_never = field("never", "Never", ONE);
    restricted_never.constraints = pattern();
    let mut constrained_record = record("Constrained", vec![]);
    constrained_record.constraints = pattern();
    // Positive control for the direct integer facets the frontend emits.
    let mut byte = field("byte", "bool", ONE);
    byte.type_ref = TypeRef::primitive(PrimitiveKind::SignedInteger);
    byte.constraints = ConstraintSet {
        min_inclusive: Some(NumericValue::Integer(-128)),
        max_inclusive: Some(NumericValue::Integer(127)),
        ..ConstraintSet::default()
    };

    let types = vec![
        unknown_string,
        adjacent,
        open_range,
        ambiguous,
        constrained_record,
        record("Byte", vec![byte]),
        record("Leaf", vec![field("flag", "bool", ONE)]),
        record("Never", vec![field("next", "Never", ONE)]),
        record("UsesCode", vec![field("code", "Code", ONE)]),
        record("SomeCode", vec![field("code", "Code", SOME)]),
        record("OptCode", vec![field("code", "Code", OPT)]),
        record("Direct", vec![direct]),
        record("Restricted", vec![restricted]),
        record("RestrictedNever", vec![restricted_never]),
        choice(
            "CodeOrSelf",
            vec![
                field("Code", "Code", ONE),
                field("Again", "CodeOrSelf", ONE),
            ],
        ),
        choice(
            "CodeOrLeaf",
            vec![field("Code", "Code", ONE), field("Leaf", "Leaf", ONE)],
        ),
        record(
            "Mixed",
            vec![field("never", "Never", ONE), field("code", "Code", ONE)],
        ),
        declaration("Alias", TypeKind::Alias(TypeRef::named(qname("Leaf")))),
        declaration(
            "List",
            TypeKind::List {
                item_type: TypeRef::named(qname("Leaf")),
                cardinality: Cardinality {
                    min_occurs: 0,
                    max_occurs: None,
                },
            },
        ),
        // Inherited name collision: the shared projection refuses the shape.
        record("Base", vec![field("same", "bool", ONE)]),
        extends(
            record("Collision", vec![field("same", "bool", ONE)]),
            "Base",
        ),
        // Product ancestry with a local Choice: mixed compositors.
        extends(choice("Compositors", vec![field("x", "bool", ONE)]), "Base"),
        choice("Prohibited", vec![field("x", "bool", (0, Some(0)))]),
    ];
    let schema = schema(types);
    let report = analyze(&schema, Closed);
    assert_outcomes(
        &report,
        &[
            ("Code", Unknown),
            ("Adjacent", Unknown),
            ("Range", Finite),
            ("Ambiguous", Unknown),
            ("Constrained", Unknown),
            ("UsesCode", Unknown),
            ("SomeCode", Unknown),
            ("OptCode", Finite),
            ("Direct", Unknown),
            ("Restricted", Unknown),
            // Constraints only narrow an already empty domain.
            ("RestrictedNever", Empty),
            ("CodeOrSelf", Unknown),
            ("CodeOrLeaf", Finite),
            // One mandatory member is provably impossible.
            ("Mixed", Empty),
            ("Alias", Unknown),
            ("List", Unknown),
            ("Collision", Unknown),
            ("Compositors", Unknown),
            ("Prohibited", Unknown),
            ("Byte", Finite),
        ],
    );
    assert_eq!(
        explain(&report, "UsesCode"),
        "UsesCode.code -> indeterminate at Code: unsupported scalar constraints"
    );
    assert_eq!(
        explain(&report, "Direct"),
        "Direct.code -> indeterminate at Direct: unsupported scalar constraints"
    );
    assert_eq!(
        explain(&report, "Restricted"),
        "Restricted.leaf -> indeterminate at Restricted: unsupported member constraints"
    );
    assert_eq!(
        explain(&report, "CodeOrSelf"),
        "CodeOrSelf.Code -> indeterminate at Code: unsupported scalar constraints"
    );
    assert!(matches!(
        report.explain(&qname("Collision")).unwrap().end,
        ExplanationEnd::Unsupported {
            reason: UnsupportedReason::StructuralProjection(_),
            ..
        }
    ));
    // Unmodelled declarations keep their references.
    let roles = report
        .dependencies
        .iter()
        .filter(|d| matches!(d.owner.local_name.as_str(), "Alias" | "List"))
        .map(|d| d.role)
        .collect::<Vec<_>>();
    assert_eq!(
        roles,
        [DependencyRole::AliasTarget, DependencyRole::ListItem]
    );
}

#[test]
fn nillable_mandatory_recursion_is_indeterminate_not_empty() {
    let mut next = field("next", "Node", ONE);
    next.nillable = true;
    let mut leaf = field("flag", "bool", ONE);
    leaf.nillable = true;
    let schema = schema(vec![record("Node", vec![next]), record("Leaf", vec![leaf])]);
    let report = analyze(&schema, Closed);
    assert_outcomes(&report, &[("Node", Unknown), ("Leaf", Finite)]);
    assert_eq!(
        explain(&report, "Node"),
        "Node.next -> indeterminate at Node: nillable member"
    );
}

/// Negative controls. Each states the answer a plausible wrong rule would
/// give and shows that the fixture separates it from the real one. The
/// mutation campaign in `scripts/check-cpp-oms-018-controls.py` breaks the
/// implementation itself and requires this suite to fail.
#[test]
fn negative_controls_separate_wrong_rules_from_the_analysis() {
    let schema = schema(vec![
        record("Base", vec![field("must", "Required", ONE)]),
        extends(record("Derived", vec![]), "Base"),
        record(
            "Node",
            vec![field("next", "Node", OPT), field("kids", "Node", MANY)],
        ),
        record("Required", vec![field("next", "Required", ONE)]),
    ]);
    let report = analyze(&schema, Closed);
    // "Every cyclic type is uninhabitable": Node is cyclic and finite.
    assert!(components(&report).contains(&vec!["Node"]));
    assert_eq!(outcome(&report, "Node"), Finite);
    // "A pointer makes it inhabitable": indirection gives Required no value,
    // and the shared planner's refusal is unchanged.
    assert_eq!(outcome(&report, "Required"), Empty);
    assert!(plan_type_emissions(&schema, Closed).is_err());
    // "Only local members matter": Derived declares none.
    assert_eq!(outcome(&report, "Derived"), Empty);
    // "Optional and repeated references are not dependencies".
    let node = edges(&report.dependencies)
        .into_iter()
        .filter(|edge| edge.starts_with("Node."))
        .collect::<Vec<_>>();
    assert_eq!(node, ["Node.next->Node", "Node.kids->Node"]);
}

#[test]
fn closure_is_complete_without_expanding_bases_as_values() {
    let schema = schema(vec![
        abstract_(record("Root", vec![field("inherited", "Detail", ONE)])),
        extends(record("Mine", vec![field("flag", "bool", ONE)]), "Root"),
        extends(
            record("Sibling", vec![field("other", "Other", ONE)]),
            "Root",
        ),
        record("Detail", vec![field("flag", "bool", ONE)]),
        record("Other", vec![field("flag", "bool", ONE)]),
        record("Holder", vec![field("mine", "Mine", OPT)]),
        record("Any", vec![field("value", "Root", ONE)]),
    ]);
    let report = analyze(&schema, Closed);
    let closure = |name: &str| {
        report
            .dependency_closure(&qname(name))
            .unwrap()
            .into_iter()
            .map(|n| n.local_name.as_str())
            .collect::<Vec<_>>()
    };
    assert_eq!(closure("Holder"), ["Detail", "Holder", "Mine", "Root"]);
    assert_eq!(
        closure("Any"),
        ["Any", "Detail", "Mine", "Other", "Root", "Sibling"]
    );
    assert!(report.dependency_closure(&qname("Absent")).is_none());
}

/// Every shape above in one schema, so ordering is exercised across them.
fn mixture() -> SchemaIr {
    let mut types = closed_sum().types;
    types.extend([
        abstract_(record("NoPayload", vec![])),
        record("A", vec![field("b", "B", OPT), field("v", "Value", ONE)]),
        record(
            "B",
            vec![field("a", "A", ONE), field("n", "NoPayload", SOME)],
        ),
        record("Never", vec![field("next", "Never", ONE)]),
        choice(
            "Term",
            vec![field("T", "Term", ONE), field("L", "bool", ONE)],
        ),
        record("Base", vec![field("next", "Derived", ONE)]),
        extends(record("Derived", vec![field("t", "Term", ONE)]), "Base"),
        declaration("Alias", TypeKind::Alias(TypeRef::named(qname("Never")))),
    ]);
    schema(types)
}

/// xorshift64*, so the corpus is reproducible without a dependency.
struct Random(u64);

impl Random {
    fn below(&mut self, bound: usize) -> usize {
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        let value = self.0.wrapping_mul(0x2545_f491_4f6c_dd1d) >> 32;
        usize::try_from(value).unwrap() % bound
    }
}

fn permuted(schema: &SchemaIr, seed: u64) -> SchemaIr {
    let mut schema = schema.clone();
    let mut random = Random(seed);
    for i in (1..schema.types.len()).rev() {
        schema.types.swap(i, random.below(i + 1));
    }
    schema
}

#[test]
fn results_are_identical_under_repetition_and_declaration_permutation() {
    let original = mixture();
    let mut reversed = original.clone();
    reversed.types.reverse();
    for world in [Closed, Open] {
        let expected = analyze(&original, world);
        assert_eq!(analyze(&original, world), expected);
        for candidate in
            std::iter::once(reversed.clone()).chain((1..=64).map(|seed| permuted(&original, seed)))
        {
            let actual = analyze(&candidate, world);
            assert_eq!(actual, expected);
            for declaration in &original.types {
                assert_eq!(
                    actual.explain(&declaration.name),
                    expected.explain(&declaration.name)
                );
            }
        }
    }
}

/// Differential check against a deliberately naive oracle: repeat-until-stable
/// inhabitance and all-pairs reachability.
#[test]
fn random_graphs_agree_with_a_naive_oracle() {
    let occurrences = [ONE, ONE, ONE, OPT, MANY, SOME, (2, Some(3))];
    let mut random = Random(0x018);
    let mut seen = BTreeSet::new();
    for _ in 0..4_000 {
        let count = 1 + random.below(7);
        // (is_choice, members as (target or scalar, cardinality))
        let model = (0..count)
            .map(|_| {
                let members = (0..1 + random.below(3))
                    .map(|_| {
                        let target = random.below(count + 1);
                        (
                            (target < count).then_some(target),
                            occurrences[random.below(7)],
                        )
                    })
                    .collect::<Vec<_>>();
                (random.below(3) == 0, members)
            })
            .collect::<Vec<_>>();
        let schema = schema(
            model
                .iter()
                .enumerate()
                .map(|(i, (is_choice, members))| {
                    let fields = members
                        .iter()
                        .enumerate()
                        .map(|(m, (target, cardinality))| {
                            let target = target.map_or("bool".to_owned(), |t| format!("T{t}"));
                            field(&format!("m{m}"), &target, *cardinality)
                        })
                        .collect();
                    if *is_choice {
                        choice(&format!("T{i}"), fields)
                    } else {
                        record(&format!("T{i}"), fields)
                    }
                })
                .collect(),
        );

        let mut finite = vec![false; count];
        loop {
            let next = model
                .iter()
                .map(|(is_choice, members)| {
                    let holds = |&(target, (min, _)): &(Option<usize>, (u64, Option<u64>))| {
                        min == 0 || target.is_none_or(|t| finite[t])
                    };
                    if *is_choice {
                        members.iter().any(holds)
                    } else {
                        members.iter().all(holds)
                    }
                })
                .collect::<Vec<_>>();
            if next == finite {
                break;
            }
            finite = next;
        }
        let mut reach = vec![vec![false; count]; count];
        for (i, (_, members)) in model.iter().enumerate() {
            for &(target, _) in members {
                if let Some(target) = target {
                    reach[i][target] = true;
                }
            }
        }
        for k in 0..count {
            for i in 0..count {
                for j in 0..count {
                    reach[i][j] |= reach[i][k] && reach[k][j];
                }
            }
        }
        let expected_components = (0..count)
            .filter(|&i| reach[i][i])
            .map(|i| {
                (0..count)
                    .filter(|&j| reach[i][j] && reach[j][i])
                    .map(|j| format!("T{j}"))
                    .collect::<Vec<_>>()
            })
            .collect::<BTreeSet<_>>();

        let report = analyze(&schema, Closed);
        for (i, finite) in finite.iter().enumerate() {
            let expected = if *finite { Finite } else { Empty };
            assert_eq!(outcome(&report, &format!("T{i}")), expected, "{model:?}");
            seen.insert((*finite, reach[i][i]));
        }
        let actual = components(&report)
            .into_iter()
            .map(|c| c.into_iter().map(str::to_owned).collect::<Vec<_>>())
            .collect::<BTreeSet<_>>();
        assert_eq!(actual, expected_components, "{model:?}");
        for component in &report.components {
            // The witness cycle is a closed walk inside the component.
            let cycle = &component.cycle;
            assert_eq!(cycle[0].owner, component.members[0]);
            for (i, edge) in cycle.iter().enumerate() {
                assert_eq!(edge.target, cycle[(i + 1) % cycle.len()].owner);
                assert!(component.internal.contains(edge));
            }
        }
        for result in &report.types {
            // Following a witness strictly descends, so it is a finite tree.
            for member in &result.witness {
                if let WitnessForm::Values { target, count } = member.form
                    && count > 0
                {
                    assert!(report.get(target).unwrap().witness_height < result.witness_height);
                }
            }
            assert_eq!(
                report.explain(&result.declaration.name).is_some(),
                result.outcome != Finite
            );
        }
    }
    // All four combinations of finite/empty and cyclic/acyclic occurred.
    assert_eq!(seen.len(), 4);
}

/// `count` records in a chain; the last one refers to `last`.
fn chain(count: usize, last: Option<(usize, (u64, Option<u64>))>) -> SchemaIr {
    schema(
        (0..count)
            .map(|i| {
                let next = if i + 1 < count {
                    Some((i + 1, ONE))
                } else {
                    last
                };
                let fields = match next {
                    Some((target, cardinality)) => {
                        vec![field("next", &format!("T{target:06}"), cardinality)]
                    }
                    None => vec![field("flag", "bool", ONE)],
                };
                record(&format!("T{i:06}"), fields)
            })
            .collect(),
    )
}

/// Large graphs on a deliberately small stack: nothing recurses over them.
#[test]
fn large_graphs_terminate_without_recursion() {
    const COUNT: usize = 20_000;
    std::thread::Builder::new()
        .stack_size(192 * 1024)
        .spawn(|| {
            for (last, expected, component_count, size) in [
                (None, Finite, 0, 0),
                (Some((0, OPT)), Finite, 1, COUNT),
                (Some((0, ONE)), Empty, 1, COUNT),
                (Some((COUNT - 1, ONE)), Empty, 1, 1),
            ] {
                let schema = chain(COUNT, last);
                let report = analyze(&schema, Closed);
                assert!(report.types.iter().all(|t| t.outcome == expected));
                assert_eq!(report.components.len(), component_count);
                if let Some(component) = report.components.first() {
                    assert_eq!(component.members.len(), size);
                    assert_eq!(component.cycle.len(), size);
                }
                let root = qname("T000000");
                assert_eq!(report.dependency_closure(&root).unwrap().len(), COUNT);
                if expected == Empty {
                    assert!(report.explain(&root).is_some());
                } else {
                    assert_eq!(report.get(&root).unwrap().witness_height, Some(COUNT));
                }
            }
        })
        .unwrap()
        .join()
        .unwrap();
}

fn enumeration(name: &str) -> TypeDecl {
    declaration(
        name,
        TypeKind::Enumeration {
            variants: vec![EnumVariant {
                wire_value: "x".to_owned(),
                documentation: None,
            }],
        },
    )
}

fn alias(name: &str) -> TypeDecl {
    declaration(
        name,
        TypeKind::Alias(TypeRef::primitive(PrimitiveKind::String)),
    )
}

fn list(name: &str) -> TypeDecl {
    declaration(
        name,
        TypeKind::List {
            item_type: TypeRef::primitive(PrimitiveKind::String),
            cardinality: Cardinality {
                min_occurs: 0,
                max_occurs: None,
            },
        },
    )
}

fn string(name: &str) -> TypeDecl {
    declaration(name, TypeKind::Primitive(PrimitiveKind::String))
}

fn restricts_primitive(mut declaration: TypeDecl, base: PrimitiveKind) -> TypeDecl {
    declaration.base_type = Some(TypeRef::primitive(base));
    declaration
}

fn permutations(types: &[TypeDecl]) -> Vec<Vec<TypeDecl>> {
    if types.is_empty() {
        return vec![Vec::new()];
    }
    (0..types.len())
        .flat_map(|first| {
            let mut rest = types.to_vec();
            let head = rest.remove(first);
            permutations(&rest).into_iter().map(move |mut order| {
                order.insert(0, head.clone());
                order
            })
        })
        .collect()
}

/// The report, including witnesses and dependencies, ignores declaration order.
fn assert_order_independent(original: &SchemaIr, world: GenerationWorld) {
    let report = analyze(original, world);
    for order in permutations(&original.types) {
        let permuted = schema(order);
        let other = analyze(&permuted, world);
        assert_eq!(other, report);
        for declaration in &original.types {
            let name = &declaration.name;
            assert_eq!(other.explain(name), report.explain(name));
            assert_eq!(
                other.dependency_closure(name),
                report.dependency_closure(name)
            );
        }
    }
}

fn closure(report: &ValueInhabitanceReport<'_>, name: &str) -> Vec<String> {
    report
        .dependency_closure(&qname(name))
        .expect("declared")
        .into_iter()
        .map(|n| n.local_name.clone())
        .collect()
}

/// Validation accepts a `base_type` cycle between these kinds. It is never a
/// value dependency and never justifies a witness.
#[test]
fn unvalidated_restriction_cycles_are_indeterminate() {
    for (make, reason) in [
        (
            enumeration as fn(&str) -> TypeDecl,
            "unsupported enumeration base restriction",
        ),
        (alias, "alias declaration"),
        (list, "list declaration"),
    ] {
        for (cycle, members) in [
            (vec![extends(make("A"), "A")], vec!["A"]),
            (
                vec![extends(make("A"), "B"), extends(make("B"), "A")],
                vec!["A", "B"],
            ),
        ] {
            let mut types = cycle;
            types.push(record("Holder", vec![field("value", "A", ONE)]));
            let original = schema(types);
            for world in [Closed, Open] {
                let report = analyze(&original, world);
                for name in members.iter().chain([&"Holder"]) {
                    assert_eq!(outcome(&report, name), Unknown, "{name}: {reason}");
                    let result = report.get(&qname(name)).unwrap();
                    assert_eq!(result.witness_height, None);
                    assert!(result.witness.is_empty());
                }
                for name in &members {
                    assert_eq!(
                        explain(&report, name),
                        format!("indeterminate at {name}: {reason}")
                    );
                    assert_eq!(closure(&report, name), members);
                }
                assert_eq!(
                    explain(&report, "Holder"),
                    format!("Holder.value -> indeterminate at A: {reason}")
                );
                let mut everything = members.clone();
                everything.push("Holder");
                assert_eq!(closure(&report, "Holder"), everything);
                assert!(report.components.is_empty());
                assert!(report.structural_dependencies.is_empty());
                assert_eq!(edges(&report.dependencies), ["Holder.value->A"]);
                assert_order_independent(&original, world);
            }
        }
    }
}

/// Acyclic bases the analysis cannot check against the variants.
#[test]
fn enumerations_with_unsupported_bases_are_indeterminate() {
    let original = schema(vec![
        string("Code"),
        extends(enumeration("OfCode"), "Code"),
        enumeration("Plain"),
        extends(enumeration("OfPlain"), "Plain"),
        restricts_primitive(enumeration("OfBoolean"), PrimitiveKind::Boolean),
    ]);
    for world in [Closed, Open] {
        let report = analyze(&original, world);
        assert_outcomes(
            &report,
            &[
                ("Code", Finite),
                ("Plain", Finite),
                ("OfCode", Unknown),
                ("OfPlain", Unknown),
                ("OfBoolean", Unknown),
            ],
        );
        for name in ["OfCode", "OfPlain", "OfBoolean"] {
            assert_eq!(
                explain(&report, name),
                format!("indeterminate at {name}: unsupported enumeration base restriction")
            );
        }
        assert_eq!(closure(&report, "OfCode"), ["Code", "OfCode"]);
        assert_eq!(closure(&report, "OfPlain"), ["OfPlain", "Plain"]);
        assert_eq!(closure(&report, "OfBoolean"), ["OfBoolean"]);
        assert!(report.dependencies.is_empty());
        assert_order_independent(&original, world);
    }
}

#[test]
fn supported_enumerations_keep_their_finite_witness() {
    let mut constrained = enumeration("Constrained");
    constrained.constraints.min_length = Some(1);
    let original = schema(vec![
        enumeration("Standalone"),
        // The form the XSD frontend records.
        restricts_primitive(enumeration("Normalized"), PrimitiveKind::String),
        record(
            "Holder",
            vec![
                field("a", "Standalone", ONE),
                field("b", "Normalized", SOME),
            ],
        ),
        constrained,
    ]);
    for world in [Closed, Open] {
        let report = analyze(&original, world);
        assert_outcomes(
            &report,
            &[
                ("Standalone", Finite),
                ("Normalized", Finite),
                ("Holder", Finite),
                ("Constrained", Unknown),
            ],
        );
        for name in ["Standalone", "Normalized"] {
            let result = report.get(&qname(name)).unwrap();
            assert_eq!(result.witness_height, Some(1));
            assert!(report.explain(&qname(name)).is_none());
            assert_eq!(closure(&report, name), [name]);
        }
        assert_eq!(
            report.get(&qname("Holder")).unwrap().witness_height,
            Some(2)
        );
        assert_eq!(
            explain(&report, "Constrained"),
            "indeterminate at Constrained: unsupported declaration constraints"
        );
        assert_order_independent(&original, world);
    }
}

/// Validation accepts any built-in at the root of a primitive chain. A base of
/// another kind is not evidence for the root or anything restricting it.
#[test]
fn primitives_with_incompatible_bases_are_indeterminate() {
    use PrimitiveKind as P;
    const REASON: &str = "unsupported primitive base restriction";
    for (kind, base) in [
        (P::String, P::Boolean),
        (P::SignedInteger, P::UnsignedInteger),
        (P::Float64, P::Float32),
        (P::Binary, P::String),
    ] {
        let primitive = |name: &str| declaration(name, TypeKind::Primitive(kind));
        let original = schema(vec![
            restricts_primitive(primitive("Bad"), base),
            extends(primitive("Child"), "Bad"),
            extends(primitive("Leaf"), "Child"),
            record(
                "Required",
                vec![field("direct", "Bad", ONE), field("derived", "Leaf", SOME)],
            ),
            record(
                "Optional",
                vec![field("direct", "Bad", OPT), field("derived", "Leaf", MANY)],
            ),
        ]);
        for world in [Closed, Open] {
            let report = analyze(&original, world);
            assert_outcomes(
                &report,
                &[
                    ("Bad", Unknown),
                    ("Child", Unknown),
                    ("Leaf", Unknown),
                    ("Required", Unknown),
                    ("Optional", Finite),
                ],
            );
            for name in ["Bad", "Child", "Leaf"] {
                assert_eq!(
                    explain(&report, name),
                    format!("indeterminate at {name}: {REASON}")
                );
                assert!(report.get(&qname(name)).unwrap().witness.is_empty());
            }
            assert_eq!(
                explain(&report, "Required"),
                format!("Required.direct -> indeterminate at Bad: {REASON}")
            );
            let forms: Vec<_> = report
                .get(&qname("Optional"))
                .unwrap()
                .witness
                .iter()
                .map(|member| member.form)
                .collect();
            assert_eq!(forms, [WitnessForm::Absent, WitnessForm::EmptyCollection]);
            assert_eq!(closure(&report, "Leaf"), ["Bad", "Child", "Leaf"]);
            assert_order_independent(&original, world);
        }
    }
}

#[test]
fn standalone_and_same_kind_restriction_chains_keep_their_witness() {
    use PrimitiveKind as P;
    for kind in [
        P::Boolean,
        P::SignedInteger,
        P::UnsignedInteger,
        P::Float32,
        P::Float64,
        P::Decimal,
        P::String,
        P::Binary,
        P::DateTime,
        P::Time,
        P::Duration,
    ] {
        let primitive = |name: &str| declaration(name, TypeKind::Primitive(kind));
        let original = schema(vec![
            primitive("Bare"),
            extends(primitive("OfBare"), "Bare"),
            restricts_primitive(primitive("Typed"), kind),
            extends(primitive("OfTyped"), "Typed"),
            extends(primitive("Leaf"), "OfTyped"),
            record(
                "Holder",
                vec![field("a", "OfBare", ONE), field("b", "Leaf", SOME)],
            ),
        ]);
        for world in [Closed, Open] {
            let report = analyze(&original, world);
            assert!(
                report.types.iter().all(|t| t.outcome == Finite),
                "{kind:?} under {world}"
            );
            assert_order_independent(&original, world);
        }
    }
}

#[test]
fn primitive_restriction_cycles_are_rejected() {
    for (cycle, names) in [
        (vec![extends(string("A"), "A")], vec!["A", "A"]),
        (
            vec![extends(string("A"), "B"), extends(string("B"), "A")],
            vec!["A", "B", "A"],
        ),
    ] {
        let mut types = cycle;
        types.push(record("Holder", vec![field("value", "A", ONE)]));
        let expected =
            ValueInhabitanceError::InvalidSchema(ValidationError::NamedRestrictionCycle {
                names: names.into_iter().map(qname).collect(),
            });
        for order in permutations(&types) {
            let permuted = schema(order);
            for world in [Closed, Open] {
                assert_eq!(
                    analyze_value_inhabitance(&permuted, world).unwrap_err(),
                    expected
                );
            }
        }
    }
}

/// Bounded control for chains whose cost is ancestry traversal although they
/// have no members and no value dependencies. The depth is small because that
/// cost is quadratic; the report example records timings and memory.
#[test]
fn memberless_inheritance_and_restriction_chains_are_classified() {
    const COUNT: usize = 500;
    let chain_of = |make: fn(&str) -> TypeDecl| {
        schema(
            (0..COUNT)
                .map(|i| {
                    let level = make(&format!("T{i:06}"));
                    if i == 0 {
                        level
                    } else {
                        extends(level, &format!("T{:06}", i - 1))
                    }
                })
                .collect(),
        )
    };
    for (original, structural) in [
        (chain_of(|name| record(name, Vec::new())), COUNT - 1),
        (chain_of(string), 0),
    ] {
        for world in [Closed, Open] {
            let report = analyze(&original, world);
            assert!(report.types.iter().all(|t| t.outcome == Finite));
            assert!(report.dependencies.is_empty());
            assert!(report.components.is_empty());
            assert_eq!(report.structural_dependencies.len(), structural);
            let leaf = qname(&format!("T{:06}", COUNT - 1));
            assert_eq!(report.dependency_closure(&leaf).unwrap().len(), COUNT);
        }
    }
}
