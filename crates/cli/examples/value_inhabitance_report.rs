//! CPP-OMS-018 qualification: report the finite inhabitance analysis of one
//! schema set, or measure it on a synthetic graph. Analysis only; nothing is
//! generated.
//!
//! ```text
//! value_inhabitance_report schema ROOT.xsd closed-schema|open-extensions
//! value_inhabitance_report scale SHAPE COUNT
//! ```
//!
//! `SHAPE` is `chain`, `ring`, `required-ring`, `self-loops`, `dense`,
//! `inherit`, `empty-inherit` or `restriction`. `validation_ms` times a separate
//! `SchemaIr::validate` call; `analysis_ms` includes validation again.

use ams_gra_oms_codegen_core::{
    GenerationWorld, Inhabitance, OccurrenceClass, RecursiveComponent, ValueInhabitanceReport,
    analyze_value_inhabitance, plan_type_emissions,
};
use ams_gra_oms_ir::{
    Cardinality, ConstraintSet, FieldDecl, NamespaceDecl, PrimitiveKind, QualifiedName, SchemaIr,
    SourceRef, TypeDecl, TypeKind, TypeRef, TypeRefTarget,
};
use ams_gra_oms_xsd_frontend::load_schema_set;
use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;
use std::time::Instant;

const NS: &str = "urn:scale";

/// Peak resident set of this process, from Linux `/proc`.
fn peak_rss_kib() -> u64 {
    std::fs::read_to_string("/proc/self/status")
        .ok()
        .and_then(|status| {
            status
                .lines()
                .find_map(|line| line.strip_prefix("VmHWM:"))
                .and_then(|value| value.trim().trim_end_matches(" kB").parse().ok())
        })
        .unwrap_or(0)
}

fn count_outcomes<'a>(outcomes: impl Iterator<Item = &'a Inhabitance>) -> String {
    let mut counts = BTreeMap::new();
    for outcome in outcomes {
        *counts.entry(outcome.label()).or_insert(0_usize) += 1;
    }
    counts
        .into_iter()
        .map(|(label, count)| format!("{label}={count}"))
        .collect::<Vec<_>>()
        .join(" ")
}

/// Whether the component stays cyclic once the chosen occurrence categories
/// are removed. A qualification probe for later storage planning only; the
/// analysis itself never removes a semantic edge.
fn acyclic_without(component: &RecursiveComponent<'_>, cut: &[OccurrenceClass]) -> bool {
    let mut remaining = component
        .internal
        .iter()
        .filter(|edge| edge.occurrence().is_none_or(|class| !cut.contains(&class)))
        .map(|edge| (edge.owner, edge.target))
        .collect::<Vec<_>>();
    loop {
        let owners = remaining
            .iter()
            .map(|&(owner, _)| owner)
            .collect::<BTreeSet<_>>();
        let before = remaining.len();
        remaining.retain(|(_, target)| owners.contains(target));
        if remaining.len() == before {
            return before == 0;
        }
    }
}

fn describe(schema: &SchemaIr, report: &ValueInhabitanceReport<'_>) {
    println!(
        "types={} dependencies={} structural_dependencies={} components={}",
        report.types.len(),
        report.dependencies.len(),
        report.structural_dependencies.len(),
        report.components.len()
    );
    println!(
        "type_outcomes {}",
        count_outcomes(report.types.iter().map(|t| &t.outcome))
    );
    for (number, component) in report.components.iter().enumerate() {
        let mut occurrences = BTreeMap::new();
        for edge in &component.internal {
            let label = edge
                .occurrence()
                .map_or("abstract-alternative", |class| match class {
                    OccurrenceClass::RequiredSingleton => "required",
                    OccurrenceClass::OptionalSingleton => "optional",
                    OccurrenceClass::ZeroMinimumRepeated => "zero-min-repeated",
                    OccurrenceClass::PositiveMinimumRepeated => "positive-min-repeated",
                    OccurrenceClass::Prohibited => "prohibited",
                });
            *occurrences.entry(label).or_insert(0_usize) += 1;
        }
        println!(
            "component {number}: size={} internal={occurrences:?} {}",
            component.members.len(),
            count_outcomes(
                component
                    .members
                    .iter()
                    .map(|member| &report.get(member).expect("member").outcome)
            )
        );
        for member in &component.members {
            let declaration = report.get(member).expect("member").declaration;
            let kind = match declaration.kind {
                TypeKind::Record { .. } => "record",
                TypeKind::Choice { .. } => "choice",
                _ => "other",
            };
            let abstract_ = if declaration.is_abstract {
                "abstract "
            } else {
                ""
            };
            println!("  member {abstract_}{kind} {}", member.local_name);
        }
        let cycle = component
            .cycle
            .iter()
            .map(|edge| format!("{}.{}", edge.owner.local_name, edge.member.unwrap_or("*")))
            .collect::<Vec<_>>();
        println!("  witness_cycle {}", cycle.join(" -> "));
        use OccurrenceClass::{OptionalSingleton, PositiveMinimumRepeated, ZeroMinimumRepeated};
        let repeated = [ZeroMinimumRepeated, PositiveMinimumRepeated];
        let optional = [
            OptionalSingleton,
            ZeroMinimumRepeated,
            PositiveMinimumRepeated,
        ];
        println!(
            "  acyclic_without_repeated={} acyclic_without_repeated_or_optional={}",
            acyclic_without(component, &repeated),
            acyclic_without(component, &optional)
        );
        if !acyclic_without(component, &optional) {
            for edge in component.internal.iter().filter(|edge| {
                edge.occurrence()
                    .is_none_or(|class| !optional.contains(&class))
            }) {
                println!(
                    "  residual {}.{} -> {}",
                    edge.owner.local_name,
                    edge.member.unwrap_or("*"),
                    edge.target.local_name
                );
            }
        }
    }
    for result in &report.types {
        if result.outcome != Inhabitance::FiniteWitnessExists {
            println!(
                "not_finite {} {}: {}",
                result.outcome.label(),
                result.declaration.name.local_name,
                report
                    .explain(&result.declaration.name)
                    .expect("explained")
                    .to_string()
                    .replace(
                        &format!("{{{}}}", result.declaration.name.namespace_uri),
                        ""
                    )
            );
        }
    }
    // Payloads whose own values reach a recursive component. Value edges only:
    // inheriting from a declaration that is recursive as a value does not count.
    let mut successors: BTreeMap<&QualifiedName, Vec<&QualifiedName>> = BTreeMap::new();
    for edge in &report.dependencies {
        successors.entry(edge.owner).or_default().push(edge.target);
    }
    let mut message_outcomes = Vec::new();
    let mut reaching_recursion = 0;
    for message in &schema.messages {
        let TypeRefTarget::Named(payload) = &message.payload_type.target else {
            continue;
        };
        message_outcomes.push(report.get(payload).expect("payload").outcome);
        let mut visited = BTreeSet::from([payload]);
        let mut pending = vec![payload];
        while let Some(current) = pending.pop() {
            for &target in successors.get(current).into_iter().flatten() {
                if visited.insert(target) {
                    pending.push(target);
                }
            }
        }
        let reached = report
            .components
            .iter()
            .enumerate()
            .filter(|(_, c)| c.members.iter().any(|member| visited.contains(member)))
            .map(|(number, _)| number)
            .collect::<Vec<_>>();
        if !reached.is_empty() {
            reaching_recursion += 1;
            println!(
                "recursive_message {} components={reached:?}",
                message.name.local_name
            );
        }
    }
    println!(
        "messages={} payload_outcomes {} values_reaching_recursion={reaching_recursion}",
        schema.messages.len(),
        count_outcomes(message_outcomes.iter())
    );
}

fn synthetic(shape: &str, count: usize) -> SchemaIr {
    let source = || SourceRef {
        document: "scale.ir".to_owned(),
        line: None,
    };
    let name = |i: usize| QualifiedName::new(NS, format!("T{i:07}"));
    let field = |label: &str, target: Option<usize>, min: u64, max: Option<u64>| FieldDecl {
        name: label.to_owned(),
        wire_namespace_uri: Some(NS.to_owned()),
        type_ref: target.map_or_else(
            || TypeRef::primitive(PrimitiveKind::Boolean),
            |t| TypeRef::named(name(t)),
        ),
        cardinality: Cardinality {
            min_occurs: min,
            max_occurs: max,
        },
        nillable: false,
        constraints: ConstraintSet::default(),
        documentation: None,
        source: source(),
    };
    let types = (0..count)
        .map(|i| {
            let fields = match shape {
                "chain" if i + 1 < count => vec![field("next", Some(i + 1), 1, Some(1))],
                "chain" => vec![field("flag", None, 1, Some(1))],
                "ring" => vec![field(
                    "next",
                    Some((i + 1) % count),
                    u64::from(i + 1 < count),
                    Some(1),
                )],
                "required-ring" => vec![field("next", Some((i + 1) % count), 1, Some(1))],
                "self-loops" => vec![field("again", Some(i), 0, None)],
                // Eight optional or repeated edges per node.
                "dense" => (0..8)
                    .map(|k| {
                        let target = (i * 31 + k * 7919 + 1) % count;
                        field(
                            &format!("m{k}"),
                            Some(target),
                            0,
                            Some(1 + u64::from(k % 2 == 0)),
                        )
                    })
                    .collect(),
                // A single inheritance chain, one scalar member per level, so
                // effective members grow quadratically.
                "inherit" => vec![field(&format!("m{i}"), None, 1, Some(1))],
                // Single chains with no members and no value dependencies.
                "empty-inherit" | "restriction" => Vec::new(),
                other => panic!("unknown shape {other}"),
            };
            let chained = matches!(shape, "inherit" | "empty-inherit" | "restriction");
            TypeDecl {
                name: name(i),
                is_abstract: false,
                base_type: (chained && i > 0).then(|| TypeRef::named(name(i - 1))),
                kind: if shape == "restriction" {
                    TypeKind::Primitive(PrimitiveKind::SignedInteger)
                } else {
                    TypeKind::Record { fields }
                },
                constraints: ConstraintSet::default(),
                documentation: None,
                source: source(),
            }
        })
        .collect();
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

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let arguments = std::env::args().skip(1).collect::<Vec<_>>();
    let arguments = arguments.iter().map(String::as_str).collect::<Vec<_>>();
    match arguments.as_slice() {
        ["schema", root, world] => {
            let world = match *world {
                "closed-schema" => GenerationWorld::ClosedSchemaSet,
                "open-extensions" => GenerationWorld::OpenExtensions,
                other => return Err(format!("unknown world {other}").into()),
            };
            let schema = load_schema_set(Path::new(root))?;
            let start = Instant::now();
            let report = analyze_value_inhabitance(&schema, world)?;
            let elapsed = start.elapsed();
            describe(&schema, &report);
            // The unchanged planner's verdict on the same whole schema.
            match plan_type_emissions(&schema, world) {
                Ok(emissions) => println!("planner=OK emissions={}", emissions.len()),
                Err(error) => println!("planner=REFUSED {error}"),
            }
            eprintln!(
                "analysis_ms={} peak_rss_kib={}",
                elapsed.as_millis(),
                peak_rss_kib()
            );
        }
        ["scale", shape, count] => {
            let schema = synthetic(shape, count.parse()?);
            let built_rss = peak_rss_kib();
            let start = Instant::now();
            schema.validate()?;
            let validation = start.elapsed();
            let start = Instant::now();
            let report = analyze_value_inhabitance(&schema, GenerationWorld::ClosedSchemaSet)?;
            let elapsed = start.elapsed();
            println!(
                "shape={shape} types={} dependencies={} components={} {} validation_ms={} analysis_ms={} \
                 ir_peak_rss_kib={built_rss} peak_rss_kib={}",
                report.types.len(),
                report.dependencies.len(),
                report.components.len(),
                count_outcomes(report.types.iter().map(|t| &t.outcome)),
                validation.as_millis(),
                elapsed.as_millis(),
                peak_rss_kib()
            );
        }
        _ => return Err("usage: schema ROOT.xsd WORLD | scale SHAPE COUNT".into()),
    }
    Ok(())
}
