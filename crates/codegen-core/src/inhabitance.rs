//! CPP-OMS-018: deterministic, backend-independent analysis of recursive
//! schema value dependencies and finite inhabitance.
//!
//! This is analysis only. No planner, backend, capability or readiness
//! decision consults it, and a finite witness is **not** a support claim: it
//! says one finite value exists, not that every alternative, occurrence or
//! reachable declaration can be modelled or encoded.
//!
//! Two graphs are deliberately kept apart:
//!
//! * the **value dependency graph** ([`ValueDependency`]), which retains every
//!   semantic reference, including optional, repeated and alternative ones;
//! * **structural inheritance** ([`StructuralDependency`]), whose cycles are
//!   invalid schema and are rejected before any value analysis.
//!
//! Neither is a C++ complete-type layout graph.
//!
//! Each declaration has one of three [`Inhabitance`] outcomes, computed from
//! two least fixed points over the same AND/OR equations. The *justified*
//! one counts only values the analysis can show to exist. The *optimistic* one
//! additionally assumes that everything unknown could terminate. A type in the
//! first has a finite witness; a type outside even the second is proven
//! noninhabitable; anything between is indeterminate. Unknowns therefore never
//! prove existence or impossibility.

use crate::binary::binary_length_domain;
use crate::direct_named_dependencies;
use crate::floating::{FloatingBoundKind, FloatingDomain, floating_domain};
use crate::integral::{inclusive_integral_domain, named_integral_domain};
use crate::string_profile::string_profile;
use crate::structure::{
    StructuralProjectionError, StructuralSegmentContent, choice_alternatives_from,
    lossless_structural_with_index, project_with_index, record_fields_from,
};
use crate::temporal::temporal_profile;
use crate::world::GenerationWorld;
use ams_gra_oms_ir::{
    Cardinality, ConstraintSet, FieldDecl, PrimitiveKind, QualifiedName, SchemaIr, SourceRef,
    TypeDecl, TypeKind, TypeRefTarget, ValidationError,
};
use std::collections::{BTreeMap, BTreeSet, VecDeque};
use std::fmt;

/// Whether a declaration's value domain contains a finite value.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Inhabitance {
    /// At least one finite value is justified by the schema.
    FiniteWitnessExists,
    /// No finite value exists, whatever the unknown parts turn out to be.
    ProvenNoninhabitable,
    /// The analysis cannot decide. Not evidence in either direction.
    IndeterminateUnsupported,
}

impl Inhabitance {
    #[must_use]
    pub const fn label(self) -> &'static str {
        match self {
            Self::FiniteWitnessExists => "FINITE_WITNESS_EXISTS",
            Self::ProvenNoninhabitable => "PROVEN_NONINHABITABLE",
            Self::IndeterminateUnsupported => "INDETERMINATE_UNSUPPORTED",
        }
    }
}

/// The occurrence category of one member.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OccurrenceClass {
    RequiredSingleton,
    OptionalSingleton,
    ZeroMinimumRepeated,
    PositiveMinimumRepeated,
    /// `maxOccurs = 0`: declared, but never present.
    Prohibited,
}

impl OccurrenceClass {
    #[must_use]
    pub const fn of(cardinality: Cardinality) -> Self {
        match (cardinality.min_occurs, cardinality.max_occurs) {
            (_, Some(0)) => Self::Prohibited,
            (0, Some(1)) => Self::OptionalSingleton,
            (_, Some(1)) => Self::RequiredSingleton,
            (0, _) => Self::ZeroMinimumRepeated,
            _ => Self::PositiveMinimumRepeated,
        }
    }
}

/// Why one declaration's value depends on another.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DependencyRole {
    RecordMember,
    ChoiceAlternative,
    /// Concrete descendant of an abstract structural value. Exhaustive only
    /// under [`GenerationWorld::ClosedSchemaSet`].
    AbstractAlternative,
    AliasTarget,
    ListItem,
}

/// One occurrence-labelled semantic value dependency.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ValueDependency<'a> {
    pub owner: &'a QualifiedName,
    pub target: &'a QualifiedName,
    pub role: DependencyRole,
    /// `None` for abstract alternatives, aliases and list items.
    pub member: Option<&'a str>,
    /// The declaration that wrote the member; differs from `owner` when the
    /// member is inherited.
    pub declared_in: &'a QualifiedName,
    /// `None` for abstract alternatives.
    pub cardinality: Option<Cardinality>,
    pub nillable: bool,
    /// The occurrence carries local constraints.
    pub constrained: bool,
    pub source: &'a SourceRef,
}

impl ValueDependency<'_> {
    #[must_use]
    pub fn occurrence(&self) -> Option<OccurrenceClass> {
        self.cardinality.map(OccurrenceClass::of)
    }

    #[must_use]
    pub fn is_inherited(&self) -> bool {
        self.owner != self.declared_in
    }
}

/// One structural `base_type` link. Never a value dependency.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct StructuralDependency<'a> {
    pub derived: &'a QualifiedName,
    pub base: &'a QualifiedName,
    pub source: &'a SourceRef,
}

/// What the analysis does not understand well enough to decide.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum UnsupportedReason {
    /// A scalar domain whose facets no shared classifier can show nonempty.
    PrimitiveConstraints,
    /// Constraints on a structural or enumeration declaration or its ancestry.
    DeclarationConstraints,
    /// An enumeration restricting something other than the built-in `string`.
    EnumerationBase,
    /// A primitive whose restriction ancestry ends in a built-in of another
    /// kind.
    PrimitiveBase,
    /// Local constraints on a mandatory member of a named type.
    MemberConstraints,
    /// Nil semantics are not modelled.
    NillableMember,
    /// A `maxOccurs = 0` Choice alternative.
    ProhibitedAlternative,
    AliasDeclaration,
    ListDeclaration,
    /// The shared structural projection refuses this shape. Boxed because one
    /// of these is stored beside every effective member.
    StructuralProjection(Box<StructuralProjectionError>),
    /// Unknown derived types may exist under open-extensions.
    OpenExtensionPoint,
}

impl fmt::Display for UnsupportedReason {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::PrimitiveConstraints => f.write_str("unsupported scalar constraints"),
            Self::DeclarationConstraints => f.write_str("unsupported declaration constraints"),
            Self::EnumerationBase => f.write_str("unsupported enumeration base restriction"),
            Self::PrimitiveBase => f.write_str("unsupported primitive base restriction"),
            Self::MemberConstraints => f.write_str("unsupported member constraints"),
            Self::NillableMember => f.write_str("nillable member"),
            Self::ProhibitedAlternative => f.write_str("maxOccurs=0 choice alternative"),
            Self::AliasDeclaration => f.write_str("alias declaration"),
            Self::ListDeclaration => f.write_str("list declaration"),
            Self::StructuralProjection(error) => write!(f, "{error}"),
            Self::OpenExtensionPoint => f.write_str("open extension point"),
        }
    }
}

/// How one member of a finite witness is filled.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WitnessForm<'a> {
    Absent,
    EmptyCollection,
    Scalars {
        count: u64,
    },
    Values {
        target: &'a QualifiedName,
        count: u64,
    },
}

/// One member (or selected alternative) of a finite witness.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct MemberWitness<'a> {
    /// `None` for a selected abstract alternative.
    pub member: Option<&'a str>,
    pub declared_in: &'a QualifiedName,
    pub form: WitnessForm<'a>,
    pub source: &'a SourceRef,
}

/// The result for one declaration.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TypeInhabitance<'a> {
    pub declaration: &'a TypeDecl,
    pub outcome: Inhabitance,
    /// Height of the smallest finite value tree; `Some` exactly when finite.
    pub witness_height: Option<usize>,
    /// One immediate step of that tree: every effective member of a product,
    /// or the single selected alternative of a sum. Referenced types have
    /// strictly smaller heights, so following them always terminates.
    pub witness: Vec<MemberWitness<'a>>,
}

/// One strongly connected component that contains a cycle.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RecursiveComponent<'a> {
    /// Sorted by qualified name.
    pub members: Vec<&'a QualifiedName>,
    pub internal: Vec<ValueDependency<'a>>,
    pub incoming: Vec<ValueDependency<'a>>,
    pub outgoing: Vec<ValueDependency<'a>>,
    /// A shortest cycle through the first member.
    pub cycle: Vec<ValueDependency<'a>>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ExplanationStep<'a> {
    pub owner: &'a QualifiedName,
    pub member: Option<&'a str>,
    pub declared_in: &'a QualifiedName,
    /// `None` when the step ends at a scalar member.
    pub target: Option<&'a QualifiedName>,
    pub source: &'a SourceRef,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ExplanationEnd<'a> {
    /// The chain of failing operands returns to the owner of `steps[start]`.
    NonterminatingCycle { start: usize },
    /// A sum with no selectable alternative.
    EmptyDomain(&'a QualifiedName),
    Unsupported {
        at: &'a QualifiedName,
        reason: UnsupportedReason,
    },
}

/// Why a declaration has no justified finite witness. One deterministic
/// chain; a sum may have further failing alternatives.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Explanation<'a> {
    pub steps: Vec<ExplanationStep<'a>>,
    pub end: ExplanationEnd<'a>,
}

fn label(name: &QualifiedName) -> String {
    format!("{{{}}}{}", name.namespace_uri, name.local_name)
}

impl fmt::Display for Explanation<'_> {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        for step in &self.steps {
            f.write_str(&label(step.owner))?;
            if let Some(member) = step.member {
                write!(f, ".{member}")?;
            }
            if step.owner != step.declared_in {
                write!(f, " (inherited from {})", label(step.declared_in))?;
            }
            f.write_str(" -> ")?;
        }
        match &self.end {
            ExplanationEnd::NonterminatingCycle { start } => {
                write!(
                    f,
                    "{} (nonterminating cycle)",
                    label(self.steps[*start].owner)
                )
            }
            ExplanationEnd::EmptyDomain(name) => write!(f, "{} has no values", label(name)),
            ExplanationEnd::Unsupported { at, reason } => {
                write!(f, "indeterminate at {}: {reason}", label(at))
            }
        }
    }
}

/// The input is not valid schema IR, so no value question is answered.
/// Unresolved references and inheritance cycles are reported here.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ValueInhabitanceError {
    InvalidSchema(ValidationError),
}

impl fmt::Display for ValueInhabitanceError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidSchema(error) => write!(f, "invalid schema IR: {error}"),
        }
    }
}

impl std::error::Error for ValueInhabitanceError {}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Term {
    True,
    False,
    Node(usize),
}

/// One operand of a declaration's equation.
#[derive(Debug, Clone, PartialEq, Eq)]
struct Requirement<'a> {
    /// Operand of the justified fixed point.
    justified: Term,
    /// Operand of the optimistic fixed point.
    optimistic: Term,
    /// Set when this occurrence itself introduces an unknown.
    reason: Option<UnsupportedReason>,
    member: Option<&'a str>,
    declared_in: &'a QualifiedName,
    target: Option<usize>,
    cardinality: Option<Cardinality>,
    source: &'a SourceRef,
}

/// A declaration's equation: a product (all requirements) or a sum (any).
#[derive(Debug, Clone, PartialEq, Eq)]
struct Node<'a> {
    sum: bool,
    requirements: Vec<Requirement<'a>>,
    /// Never justified, whatever the requirements say.
    blocked: Option<UnsupportedReason>,
    /// Always optimistically inhabited, whatever the requirements say.
    assumed: Option<UnsupportedReason>,
}

impl<'a> Node<'a> {
    fn leaf() -> Self {
        Self {
            sum: false,
            requirements: Vec::new(),
            blocked: None,
            assumed: None,
        }
    }

    fn unsupported(reason: UnsupportedReason) -> Self {
        Self {
            blocked: Some(reason.clone()),
            assumed: Some(reason),
            ..Self::leaf()
        }
    }
}

fn next_up32(value: f32) -> f32 {
    if value == 0.0 {
        f32::from_bits(1)
    } else if value > 0.0 {
        f32::from_bits(value.to_bits() + 1)
    } else {
        f32::from_bits(value.to_bits() - 1)
    }
}

fn next_up64(value: f64) -> f64 {
    if value == 0.0 {
        f64::from_bits(1)
    } else if value > 0.0 {
        f64::from_bits(value.to_bits() + 1)
    } else {
        f64::from_bits(value.to_bits() - 1)
    }
}

/// Test the least representable candidate against the other bound. The shared
/// classifier accepts e.g. an exclusive range between adjacent values, which
/// contains no representable number.
fn floating_witness(domain: FloatingDomain) -> bool {
    macro_rules! admits {
        ($lower:expr, $upper:expr, $next_up:ident) => {{
            let inclusive = FloatingBoundKind::Inclusive;
            let candidate = match ($lower, $upper) {
                (Some(low), _) if low.kind == inclusive => low.value.value(),
                (Some(low), _) => $next_up(low.value.value()),
                (None, Some(high)) if high.kind == inclusive => high.value.value(),
                (None, Some(high)) => -$next_up(-high.value.value()),
                (None, None) => return true,
            };
            candidate.is_finite()
                && $upper.is_none_or(|high| {
                    candidate < high.value.value()
                        || (high.kind == inclusive && candidate == high.value.value())
                })
        }};
    }
    match domain {
        FloatingDomain::Float32 { lower, upper } => admits!(lower, upper, next_up32),
        FloatingDomain::Float64 { lower, upper } => admits!(lower, upper, next_up64),
    }
}

/// Whether a scalar domain is shown nonempty by the same classifiers the
/// backends use. `false` means "not shown", never "empty".
fn scalar_inhabited(kind: PrimitiveKind, constraints: &ConstraintSet, named: bool) -> bool {
    use PrimitiveKind as P;
    if *constraints == ConstraintSet::default() {
        return true;
    }
    match kind {
        P::SignedInteger | P::UnsignedInteger if named => {
            matches!(named_integral_domain(kind, constraints), Ok(Some(_)))
        }
        P::SignedInteger | P::UnsignedInteger => {
            matches!(inclusive_integral_domain(kind, constraints), Ok(Some(_)))
        }
        P::Float32 | P::Float64 => floating_domain(kind, constraints)
            .is_ok_and(|domain| domain.is_none_or(floating_witness)),
        P::Binary => binary_length_domain(kind, constraints).is_ok(),
        P::String => matches!(string_profile(kind, constraints), Ok(Some(_))),
        P::DateTime | P::Time | P::Duration => {
            matches!(temporal_profile(kind, constraints), Ok(Some(_)))
        }
        P::Boolean | P::Decimal => false,
    }
}

/// Whether the variants are justified by the declared base: no base, or the
/// built-in `string` the frontend records. Validation accepts any other base, so
/// a named one may be cyclic, of another kind or admit none of the variants.
fn enumeration_base_supported(declaration: &TypeDecl) -> bool {
    matches!(
        declaration.base_type.as_ref().map(|base| &base.target),
        None | Some(TypeRefTarget::Primitive(PrimitiveKind::String))
    )
}

/// Whether the restriction ancestry of a primitive ends in no base or in the
/// built-in of its own `kind`. Validation makes every named link acyclic and of
/// one kind, but accepts any built-in at the root.
fn primitive_base_supported(
    declaration: &TypeDecl,
    kind: PrimitiveKind,
    declarations: &BTreeMap<&QualifiedName, &TypeDecl>,
) -> bool {
    let mut current = declaration;
    loop {
        match current.base_type.as_ref().map(|base| &base.target) {
            None => return true,
            Some(TypeRefTarget::Primitive(base)) => return *base == kind,
            Some(TypeRefTarget::Named(base)) => current = declarations[base],
        }
    }
}

fn member_requirement<'a>(
    field: &'a FieldDecl,
    declared_in: &'a QualifiedName,
    target: Option<usize>,
    in_choice: bool,
) -> Requirement<'a> {
    let occurrence = OccurrenceClass::of(field.cardinality);
    let constrained = field.constraints != ConstraintSet::default();
    let (justified, optimistic, reason) = match occurrence {
        OccurrenceClass::Prohibited if in_choice => (
            Term::False,
            Term::True,
            Some(UnsupportedReason::ProhibitedAlternative),
        ),
        OccurrenceClass::Prohibited
        | OccurrenceClass::OptionalSingleton
        | OccurrenceClass::ZeroMinimumRepeated => (Term::True, Term::True, None),
        OccurrenceClass::RequiredSingleton | OccurrenceClass::PositiveMinimumRepeated => {
            let (justified, mut optimistic, mut reason) = match (&field.type_ref.target, target) {
                (TypeRefTarget::Primitive(kind), _) => {
                    if scalar_inhabited(*kind, &field.constraints, false) {
                        (Term::True, Term::True, None)
                    } else {
                        let reason = UnsupportedReason::PrimitiveConstraints;
                        (Term::False, Term::True, Some(reason))
                    }
                }
                // Constraints only narrow, so an empty target stays empty.
                (TypeRefTarget::Named(_), Some(target)) if constrained => (
                    Term::False,
                    Term::Node(target),
                    Some(UnsupportedReason::MemberConstraints),
                ),
                (TypeRefTarget::Named(_), Some(target)) => {
                    (Term::Node(target), Term::Node(target), None)
                }
                // Unreachable for validated IR; fail closed.
                (TypeRefTarget::Named(_), None) => (
                    Term::False,
                    Term::True,
                    Some(UnsupportedReason::MemberConstraints),
                ),
            };
            // A non-nil value stays legal, so the justified term is kept. Nil
            // might also terminate, but its semantics are not modelled.
            if field.nillable && justified != Term::True {
                optimistic = Term::True;
                reason = Some(UnsupportedReason::NillableMember);
            }
            (justified, optimistic, reason)
        }
    };
    Requirement {
        justified,
        optimistic,
        reason,
        member: Some(field.name.as_str()),
        declared_in,
        target,
        cardinality: Some(field.cardinality),
        source: &field.source,
    }
}

/// The complete analysis of one schema under one world policy.
///
/// Every collection is ordered by qualified name, with members of one owner in
/// their schema (base-to-derived) order, so the report does not depend on the
/// order of `SchemaIr::types`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ValueInhabitanceReport<'a> {
    pub world: GenerationWorld,
    /// One result per declaration.
    pub types: Vec<TypeInhabitance<'a>>,
    pub dependencies: Vec<ValueDependency<'a>>,
    pub structural_dependencies: Vec<StructuralDependency<'a>>,
    pub components: Vec<RecursiveComponent<'a>>,
    index: BTreeMap<&'a QualifiedName, usize>,
    nodes: Vec<Node<'a>>,
    optimistic: Vec<Option<usize>>,
    successors: Vec<Vec<usize>>,
}

impl<'a> ValueInhabitanceReport<'a> {
    #[must_use]
    pub fn get(&self, name: &QualifiedName) -> Option<&TypeInhabitance<'a>> {
        self.index.get(name).map(|&index| &self.types[index])
    }

    /// Every declaration needed to describe `name`: itself, every transitive
    /// value dependency, and every declared reference the shared
    /// [`direct_named_dependencies`] model reports along the way, including
    /// base ancestry. The result is therefore a superset of declaration-level
    /// selection. A declaration reached only as a base is not expanded as a
    /// value, so sibling descendants are not pulled in. `None` when `name` is
    /// not declared.
    #[must_use]
    pub fn dependency_closure(&self, name: &QualifiedName) -> Option<BTreeSet<&'a QualifiedName>> {
        let &root = self.index.get(name)?;
        let mut expanded = vec![false; self.types.len()];
        expanded[root] = true;
        let mut pending = vec![root];
        let mut closure = BTreeSet::new();
        while let Some(current) = pending.pop() {
            let mut declared = self.successors[current].clone();
            let mut level = self.types[current].declaration;
            // A level already in the closure had its whole base chain
            // handled. This also keeps one query linear and stops on a cyclic
            // chain, which validation does not reject on every kind.
            while closure.insert(&level.name) {
                let base = level
                    .base_type
                    .as_ref()
                    .and_then(|base| match &base.target {
                        TypeRefTarget::Named(name) => Some(name),
                        TypeRefTarget::Primitive(_) => None,
                    });
                // The shared model lists the base first; it is walked here
                // rather than expanded as a value.
                declared.extend(
                    direct_named_dependencies(level)
                        .into_iter()
                        .skip(usize::from(base.is_some()))
                        .map(|target| self.index[target]),
                );
                let Some(base) = base else {
                    break;
                };
                level = self.types[self.index[base]].declaration;
            }
            for target in declared {
                if !expanded[target] {
                    expanded[target] = true;
                    pending.push(target);
                }
            }
        }
        Some(closure)
    }

    /// Why `name` has no justified finite witness, or `None` if it has one or
    /// is not declared. Cost is proportional to the members of the
    /// declarations on the reported chain.
    #[must_use]
    pub fn explain(&self, name: &QualifiedName) -> Option<Explanation<'a>> {
        let &start = self.index.get(name)?;
        match self.types[start].outcome {
            Inhabitance::FiniteWitnessExists => None,
            Inhabitance::ProvenNoninhabitable => Some(self.explain_noninhabitable(start)),
            Inhabitance::IndeterminateUnsupported => Some(self.explain_indeterminate(start)),
        }
    }

    fn name_of(&self, index: usize) -> &'a QualifiedName {
        &self.types[index].declaration.name
    }

    fn step(&self, owner: usize, requirement: &Requirement<'a>) -> ExplanationStep<'a> {
        ExplanationStep {
            owner: self.name_of(owner),
            member: requirement.member,
            declared_in: requirement.declared_in,
            target: requirement.target.map(|target| self.name_of(target)),
            source: requirement.source,
        }
    }

    /// Every failing operand leads to another proven-noninhabitable node, so
    /// the chain ends in a repeat or an empty sum.
    fn explain_noninhabitable(&self, start: usize) -> Explanation<'a> {
        let mut steps = Vec::new();
        let mut positions = BTreeMap::new();
        let mut current = start;
        loop {
            if let Some(&start) = positions.get(&current) {
                return Explanation {
                    steps,
                    end: ExplanationEnd::NonterminatingCycle { start },
                };
            }
            positions.insert(current, steps.len());
            let failing =
                self.nodes[current]
                    .requirements
                    .iter()
                    .find_map(|r| match r.optimistic {
                        Term::Node(target) if self.optimistic[target].is_none() => {
                            Some((r, target))
                        }
                        _ => None,
                    });
            let Some((requirement, target)) = failing else {
                return Explanation {
                    steps,
                    end: ExplanationEnd::EmptyDomain(self.name_of(current)),
                };
            };
            steps.push(self.step(current, requirement));
            current = target;
        }
    }

    /// Follow the optimistic derivation toward an unknown. Optimistic heights
    /// strictly decrease, so this terminates.
    fn explain_indeterminate(&self, start: usize) -> Explanation<'a> {
        let mut steps = Vec::new();
        let mut current = start;
        loop {
            let node = &self.nodes[current];
            let at = self.name_of(current);
            if let Some(reason) = node.blocked.as_ref().or(node.assumed.as_ref()) {
                return Explanation {
                    steps,
                    end: ExplanationEnd::Unsupported {
                        at,
                        reason: reason.clone(),
                    },
                };
            }
            let unjustified = |r: &&Requirement<'a>| match r.justified {
                Term::True => false,
                Term::False => true,
                Term::Node(target) => self.types[target].witness_height.is_none(),
            };
            let next = if node.sum {
                node.requirements
                    .iter()
                    .filter(unjustified)
                    .filter_map(|r| Some((r, term_height(r.optimistic, &self.optimistic)?)))
                    .min_by_key(|&(_, height)| height)
                    .map(|(r, _)| r)
            } else {
                node.requirements.iter().find(unjustified)
            };
            let requirement =
                next.expect("an indeterminate declaration has an unjustified operand");
            steps.push(self.step(current, requirement));
            if let Some(reason) = &requirement.reason {
                return Explanation {
                    steps,
                    end: ExplanationEnd::Unsupported {
                        at,
                        reason: reason.clone(),
                    },
                };
            }
            let Term::Node(target) = requirement.optimistic else {
                unreachable!("an operand without a reason refers to a declaration")
            };
            current = target;
        }
    }
}

fn term_height(term: Term, heights: &[Option<usize>]) -> Option<usize> {
    match term {
        Term::True => Some(0),
        Term::False => None,
        Term::Node(target) => heights[target],
    }
}

/// Least fixed point of the AND/OR equations, processed in nondecreasing
/// height order so each recorded height is minimal. Linear in nodes plus
/// requirements.
fn least_fixed_point(nodes: &[Node<'_>], optimistic: bool) -> Vec<Option<usize>> {
    let term = |r: &Requirement<'_>| {
        if optimistic {
            r.optimistic
        } else {
            r.justified
        }
    };
    let mut heights: Vec<Option<usize>> = vec![None; nodes.len()];
    let mut waiting = vec![0_usize; nodes.len()];
    let mut dependents = vec![Vec::new(); nodes.len()];
    let mut ready = VecDeque::new();
    for (index, node) in nodes.iter().enumerate() {
        if optimistic && node.assumed.is_some() {
            heights[index] = Some(1);
            ready.push_back(index);
        }
        if !optimistic && node.blocked.is_some() {
            continue;
        }
        let mut impossible = false;
        for requirement in &node.requirements {
            match term(requirement) {
                Term::Node(target) => {
                    dependents[target].push(index);
                    waiting[index] += 1;
                }
                Term::False => impossible = true,
                Term::True => {}
            }
        }
        let satisfied = if node.sum {
            node.requirements.iter().any(|r| term(r) == Term::True)
        } else {
            if impossible {
                // A false operand of a product can never be satisfied.
                waiting[index] = usize::MAX;
            }
            waiting[index] == 0
        };
        if satisfied && heights[index].is_none() {
            heights[index] = Some(1);
            ready.push_back(index);
        }
    }
    while let Some(done) = ready.pop_front() {
        let height = heights[done].expect("queued nodes have heights");
        for &dependent in &dependents[done] {
            if !nodes[dependent].sum {
                waiting[dependent] -= 1;
                if waiting[dependent] != 0 {
                    continue;
                }
            }
            if heights[dependent].is_none() {
                heights[dependent] = Some(height + 1);
                ready.push_back(dependent);
            }
        }
    }
    heights
}

/// Tarjan's algorithm with an explicit stack, so graph depth is bounded by the
/// heap rather than the call stack. Returns every component.
fn strongly_connected(successors: &[Vec<usize>]) -> Vec<Vec<usize>> {
    const UNVISITED: usize = usize::MAX;
    let count = successors.len();
    let mut order = vec![UNVISITED; count];
    let mut low = vec![0; count];
    let mut on_stack = vec![false; count];
    let mut stack = Vec::new();
    let mut frames: Vec<(usize, usize)> = Vec::new();
    let mut components = Vec::new();
    let mut next = 0;
    for root in 0..count {
        if order[root] != UNVISITED {
            continue;
        }
        frames.push((root, 0));
        while let Some(&(node, edge)) = frames.last() {
            if edge == 0 && order[node] == UNVISITED {
                order[node] = next;
                low[node] = next;
                next += 1;
                stack.push(node);
                on_stack[node] = true;
            }
            if let Some(&successor) = successors[node].get(edge) {
                frames.last_mut().expect("current frame").1 += 1;
                if order[successor] == UNVISITED {
                    frames.push((successor, 0));
                } else if on_stack[successor] {
                    low[node] = low[node].min(order[successor]);
                }
                continue;
            }
            frames.pop();
            if let Some(&(parent, _)) = frames.last() {
                low[parent] = low[parent].min(low[node]);
            }
            if low[node] == order[node] {
                let mut component = Vec::new();
                loop {
                    let member = stack.pop().expect("component root is on the stack");
                    on_stack[member] = false;
                    component.push(member);
                    if member == node {
                        break;
                    }
                }
                component.sort_unstable();
                components.push(component);
            }
        }
    }
    components
}

/// A shortest cycle from `start` back to itself using `internal` edges, ties
/// broken by edge order.
fn shortest_cycle(
    start: usize,
    edges: &[(usize, usize)],
    outgoing: &BTreeMap<usize, Vec<usize>>,
) -> Vec<usize> {
    let mut reached_by = BTreeMap::new();
    let mut queue = VecDeque::from([start]);
    while let Some(node) = queue.pop_front() {
        for &edge in outgoing.get(&node).into_iter().flatten() {
            let target = edges[edge].1;
            if target == start {
                let mut cycle = vec![edge];
                let mut current = node;
                while current != start {
                    let previous = reached_by[&current];
                    cycle.push(previous);
                    current = edges[previous].0;
                }
                cycle.reverse();
                return cycle;
            }
            if let std::collections::btree_map::Entry::Vacant(entry) = reached_by.entry(target) {
                entry.insert(edge);
                queue.push_back(target);
            }
        }
    }
    unreachable!("every member of a cyclic component returns to itself")
}

fn recursive_components<'a>(
    names: &[&'a QualifiedName],
    edges: &[(usize, usize)],
    dependencies: &[ValueDependency<'a>],
) -> Vec<RecursiveComponent<'a>> {
    let mut successors = vec![Vec::new(); names.len()];
    for &(from, to) in edges {
        successors[from].push(to);
    }
    let mut cyclic: Vec<Vec<usize>> = strongly_connected(&successors)
        .into_iter()
        .filter(|members| members.len() > 1 || successors[members[0]].contains(&members[0]))
        .collect();
    cyclic.sort_unstable();
    let mut component_of = vec![None; names.len()];
    for (component, members) in cyclic.iter().enumerate() {
        for &member in members {
            component_of[member] = Some(component);
        }
    }
    // One pass over all edges distributes them to their components.
    let mut internal = vec![Vec::new(); cyclic.len()];
    let mut incoming = vec![Vec::new(); cyclic.len()];
    let mut outgoing = vec![Vec::new(); cyclic.len()];
    let mut internal_by_source: BTreeMap<usize, Vec<usize>> = BTreeMap::new();
    for (edge, &(from, to)) in edges.iter().enumerate() {
        let (source, target) = (component_of[from], component_of[to]);
        if let Some(component) = source {
            if source == target {
                internal[component].push(edge);
                internal_by_source.entry(from).or_default().push(edge);
                continue;
            }
            outgoing[component].push(dependencies[edge]);
        }
        if let Some(component) = target {
            incoming[component].push(dependencies[edge]);
        }
    }
    cyclic
        .into_iter()
        .zip(internal)
        .zip(incoming.into_iter().zip(outgoing))
        .map(
            |((members, internal), (incoming, outgoing))| RecursiveComponent {
                cycle: shortest_cycle(members[0], edges, &internal_by_source)
                    .into_iter()
                    .map(|edge| dependencies[edge])
                    .collect(),
                members: members.into_iter().map(|member| names[member]).collect(),
                internal: internal
                    .into_iter()
                    .map(|edge| dependencies[edge])
                    .collect(),
                incoming,
                outgoing,
            },
        )
        .collect()
}

/// The equation and value dependencies of one declaration under construction.
struct Builder<'s, 'a> {
    declarations: &'s BTreeMap<&'a QualifiedName, &'a TypeDecl>,
    index: &'s BTreeMap<&'a QualifiedName, usize>,
    edges: Vec<(usize, usize)>,
    dependencies: Vec<ValueDependency<'a>>,
}

impl<'a> Builder<'_, 'a> {
    fn target(&self, target: &'a TypeRefTarget) -> Option<(usize, &'a QualifiedName)> {
        match target {
            TypeRefTarget::Named(name) => Some((self.index[name], name)),
            TypeRefTarget::Primitive(_) => None,
        }
    }

    fn member_dependency(
        &mut self,
        owner: &'a TypeDecl,
        declared_in: &'a TypeDecl,
        field: &'a FieldDecl,
        role: DependencyRole,
    ) -> Option<usize> {
        let (target, name) = self.target(&field.type_ref.target)?;
        self.edges.push((self.index[&owner.name], target));
        self.dependencies.push(ValueDependency {
            owner: &owner.name,
            target: name,
            role,
            member: Some(&field.name),
            declared_in: &declared_in.name,
            cardinality: Some(field.cardinality),
            nillable: field.nillable,
            constrained: field.constraints != ConstraintSet::default(),
            source: &field.source,
        });
        Some(target)
    }

    /// A Record or Choice value: its effective members, including inherited
    /// ones. Edges come from the lossless ancestry, so a shape the codegen
    /// projection refuses still keeps every reference.
    fn structural(&mut self, declaration: &'a TypeDecl) -> Node<'a> {
        let is_choice = matches!(declaration.kind, TypeKind::Choice { .. });
        let (projection, mut refusal) =
            match project_with_index(self.declarations, &declaration.name) {
                Ok(projection) => (projection, None),
                Err(error) => (
                    lossless_structural_with_index(self.declarations, &declaration.name)
                        .expect("validated IR has resolvable, acyclic structural ancestry"),
                    Some(error),
                ),
            };
        if refusal.is_none() {
            refusal = if is_choice {
                choice_alternatives_from(projection.clone(), &declaration.name).err()
            } else {
                record_fields_from(projection.clone(), &declaration.name).err()
            };
        }
        let constrained = projection
            .ancestry
            .iter()
            .any(|level| level.declaration.constraints != ConstraintSet::default());
        let mut requirements = Vec::new();
        for segment in &projection.segments {
            let (members, role) = match segment.content {
                StructuralSegmentContent::RecordFields(fields) => {
                    (fields, DependencyRole::RecordMember)
                }
                StructuralSegmentContent::ChoiceAlternatives(alternatives) => {
                    (alternatives, DependencyRole::ChoiceAlternative)
                }
            };
            for field in members {
                let target = self.member_dependency(declaration, segment.owner, field, role);
                requirements.push(member_requirement(
                    field,
                    &segment.owner.name,
                    target,
                    role == DependencyRole::ChoiceAlternative,
                ));
            }
        }
        let unsupported = refusal
            .map(|error| UnsupportedReason::StructuralProjection(Box::new(error)))
            .or_else(|| constrained.then_some(UnsupportedReason::DeclarationConstraints));
        if let Some(reason) = unsupported {
            return Node {
                requirements,
                ..Node::unsupported(reason)
            };
        }
        Node {
            sum: is_choice,
            requirements,
            ..Node::leaf()
        }
    }

    /// An abstract structural value: one of its concrete descendants.
    fn abstract_sum(
        &mut self,
        declaration: &'a TypeDecl,
        descendants: &[&'a TypeDecl],
        world: GenerationWorld,
    ) -> Node<'a> {
        let owner = self.index[&declaration.name];
        let requirements = descendants
            .iter()
            .map(|descendant| {
                let target = self.index[&descendant.name];
                self.edges.push((owner, target));
                self.dependencies.push(ValueDependency {
                    owner: &declaration.name,
                    target: &descendant.name,
                    role: DependencyRole::AbstractAlternative,
                    member: None,
                    declared_in: &declaration.name,
                    cardinality: None,
                    nillable: false,
                    constrained: false,
                    source: &descendant.source,
                });
                Requirement {
                    justified: Term::Node(target),
                    optimistic: Term::Node(target),
                    reason: None,
                    member: None,
                    declared_in: &declaration.name,
                    target: Some(target),
                    cardinality: None,
                    source: &descendant.source,
                }
            })
            .collect();
        Node {
            sum: true,
            requirements,
            blocked: None,
            // Unknown derived types: never proof of emptiness. A known
            // finite descendant remains a value in any larger universe.
            assumed: (world == GenerationWorld::OpenExtensions)
                .then_some(UnsupportedReason::OpenExtensionPoint),
        }
    }

    fn declaration(
        &mut self,
        declaration: &'a TypeDecl,
        descendants: &[&'a TypeDecl],
        world: GenerationWorld,
    ) -> Node<'a> {
        match &declaration.kind {
            TypeKind::Record { .. } | TypeKind::Choice { .. } => {
                if declaration.is_abstract {
                    self.abstract_sum(declaration, descendants, world)
                } else {
                    self.structural(declaration)
                }
            }
            TypeKind::Primitive(kind) => {
                if !primitive_base_supported(declaration, *kind, self.declarations) {
                    Node::unsupported(UnsupportedReason::PrimitiveBase)
                } else if scalar_inhabited(*kind, &declaration.constraints, true) {
                    Node::leaf()
                } else {
                    Node::unsupported(UnsupportedReason::PrimitiveConstraints)
                }
            }
            // Validated enumerations have at least one variant, but validation
            // does not check what an enumeration restricts.
            TypeKind::Enumeration { .. } => {
                if declaration.constraints != ConstraintSet::default() {
                    Node::unsupported(UnsupportedReason::DeclarationConstraints)
                } else if !enumeration_base_supported(declaration) {
                    Node::unsupported(UnsupportedReason::EnumerationBase)
                } else {
                    Node::leaf()
                }
            }
            TypeKind::Alias(reference) => {
                self.unmodelled(
                    declaration,
                    &reference.target,
                    DependencyRole::AliasTarget,
                    None,
                );
                Node::unsupported(UnsupportedReason::AliasDeclaration)
            }
            TypeKind::List {
                item_type,
                cardinality,
            } => {
                self.unmodelled(
                    declaration,
                    &item_type.target,
                    DependencyRole::ListItem,
                    Some(*cardinality),
                );
                Node::unsupported(UnsupportedReason::ListDeclaration)
            }
        }
    }

    fn unmodelled(
        &mut self,
        declaration: &'a TypeDecl,
        reference: &'a TypeRefTarget,
        role: DependencyRole,
        cardinality: Option<Cardinality>,
    ) {
        let Some((target, name)) = self.target(reference) else {
            return;
        };
        self.edges.push((self.index[&declaration.name], target));
        self.dependencies.push(ValueDependency {
            owner: &declaration.name,
            target: name,
            role,
            member: None,
            declared_in: &declaration.name,
            cardinality,
            nillable: false,
            constrained: false,
            source: &declaration.source,
        });
    }
}

fn witness<'a>(
    node: &Node<'a>,
    names: &[&'a QualifiedName],
    heights: &[Option<usize>],
) -> Vec<MemberWitness<'a>> {
    let form = |requirement: &Requirement<'a>| {
        let cardinality = requirement.cardinality;
        let count = cardinality.map_or(1, |c| c.min_occurs);
        match requirement.justified {
            Term::Node(target) => WitnessForm::Values {
                target: names[target],
                count,
            },
            _ if count > 0 => WitnessForm::Scalars { count },
            _ if cardinality.is_some_and(|c| c.max_occurs.is_none_or(|max| max > 1)) => {
                WitnessForm::EmptyCollection
            }
            _ => WitnessForm::Absent,
        }
    };
    let member = |requirement: &Requirement<'a>| MemberWitness {
        member: requirement.member,
        declared_in: requirement.declared_in,
        form: form(requirement),
        source: requirement.source,
    };
    if node.sum {
        // The first alternative of minimal height.
        node.requirements
            .iter()
            .filter_map(|r| Some((r, term_height(r.justified, heights)?)))
            .min_by_key(|&(_, height)| height)
            .map(|(r, _)| vec![member(r)])
            .unwrap_or_default()
    } else {
        node.requirements.iter().map(member).collect()
    }
}

/// Analyse value dependencies and finite inhabitance of every declaration.
///
/// No part of the analysis recurses over the graph. Its cost is **not** bounded
/// by the size of the report: validation and the primitive base check walk the
/// whole named restriction chain above every primitive declaration, and
/// projection and descendant collection walk the whole base chain of every
/// concrete Record and Choice. A
/// single chain of depth `D` therefore takes time quadratic in `D` even when it
/// has no members and no value dependencies. Effective members are counted once
/// per inheriting declaration, so retained storage can be quadratic too. The
/// per-phase bounds are in `docs/task-cpp-oms-018-finite-inhabitance.md`.
///
/// # Errors
///
/// Returns [`ValueInhabitanceError::InvalidSchema`] if the IR fails
/// validation, including unresolved references and inheritance cycles.
pub fn analyze_value_inhabitance(
    schema: &SchemaIr,
    world: GenerationWorld,
) -> Result<ValueInhabitanceReport<'_>, ValueInhabitanceError> {
    if let Err(error) = schema.validate() {
        // Validation reports the first defect in declaration order; repeat it
        // in name order so the diagnostic does not depend on that order.
        let mut canonical = schema.clone();
        canonical.types.sort_by(|a, b| {
            (&a.name, &a.source.document, a.source.line).cmp(&(
                &b.name,
                &b.source.document,
                b.source.line,
            ))
        });
        canonical.messages.sort_by(|a, b| a.name.cmp(&b.name));
        return Err(ValueInhabitanceError::InvalidSchema(
            canonical.validate().err().unwrap_or(error),
        ));
    }
    let declarations: BTreeMap<&QualifiedName, &TypeDecl> =
        schema.types.iter().map(|d| (&d.name, d)).collect();
    let names: Vec<&QualifiedName> = declarations.keys().copied().collect();
    let index: BTreeMap<&QualifiedName, usize> = names.iter().copied().zip(0..).collect();

    // Concrete transitive descendants of each abstract structural
    // declaration, decided from the declared base chain exactly as
    // `project_abstract_value` does.
    let mut structural_dependencies = Vec::new();
    let mut descendants: Vec<Vec<&TypeDecl>> = vec![Vec::new(); names.len()];
    for &declaration in declarations.values() {
        if !matches!(
            declaration.kind,
            TypeKind::Record { .. } | TypeKind::Choice { .. }
        ) {
            continue;
        }
        let Some(TypeRefTarget::Named(base)) =
            declaration.base_type.as_ref().map(|base| &base.target)
        else {
            continue;
        };
        structural_dependencies.push(StructuralDependency {
            derived: &declaration.name,
            base,
            source: &declaration.source,
        });
        if declaration.is_abstract {
            continue;
        }
        let mut current = declaration;
        while let Some(TypeRefTarget::Named(base)) =
            current.base_type.as_ref().map(|base| &base.target)
        {
            current = declarations[base];
            if current.is_abstract {
                descendants[index[&current.name]].push(declaration);
            }
        }
    }

    let mut builder = Builder {
        declarations: &declarations,
        index: &index,
        edges: Vec::new(),
        dependencies: Vec::new(),
    };
    let nodes: Vec<Node<'_>> = declarations
        .values()
        .zip(&descendants)
        .map(|(declaration, descendants)| builder.declaration(declaration, descendants, world))
        .collect();
    let Builder {
        edges,
        dependencies,
        ..
    } = builder;

    let justified = least_fixed_point(&nodes, false);
    let optimistic = least_fixed_point(&nodes, true);
    let types = declarations
        .values()
        .enumerate()
        .map(|(position, &declaration)| {
            let height = justified[position];
            let outcome = if height.is_some() {
                Inhabitance::FiniteWitnessExists
            } else if optimistic[position].is_some() {
                Inhabitance::IndeterminateUnsupported
            } else {
                Inhabitance::ProvenNoninhabitable
            };
            TypeInhabitance {
                declaration,
                outcome,
                witness_height: height,
                witness: height
                    .map(|_| witness(&nodes[position], &names, &justified))
                    .unwrap_or_default(),
            }
        })
        .collect();

    let components = recursive_components(&names, &edges, &dependencies);
    let mut successors = vec![Vec::new(); names.len()];
    for (from, to) in edges {
        successors[from].push(to);
    }
    Ok(ValueInhabitanceReport {
        world,
        types,
        dependencies,
        structural_dependencies,
        components,
        index,
        nodes,
        optimistic,
        successors,
    })
}
