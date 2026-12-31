//! Task 050: generated OMS JSON payload-codec readiness.
//!
//! A separate, opt-in readiness dimension. It never changes model readiness,
//! a selected-type count, or any default report line. It answers: can
//! `service-generate --with-codec` emit a codec for this projected selected
//! schema without guessing a wire rule?
//!
//! The wire rules are OMSC-SPC-013 Rev B section 6.1 (see
//! `docs/task-050-rust-oms-json-codecs.md` and
//! `docs/task-051-member-qname-provenance.md`). Two boundaries are deliberate:
//!
//! * **Member names (Task 051).** A particle member is keyed by its ELEMENT
//!   DECLARATION's target namespace (`FieldDecl::wire_name`): bare local name
//!   for the OAM namespace, `{namespace}local` otherwise ([`oms_json_member_name`]).
//!   `$type` values use the concrete complexType's QName the same way
//!   ([`oms_json_type_name`]). A local element whose target namespace is
//!   ABSENT (unqualified) has no evidenced OMS JSON spelling, so it fails
//!   closed ([`ServiceCodecError::UnqualifiedMember`]).
//! * **Binary (Task 052).** `PrimitiveKind::Binary` is semantic octets; its
//!   OMS JSON string spelling depends on which XSD primitive it came from.
//!   The encoding is read ONLY from IR lexical provenance
//!   (`ams_gra_oms_ir::resolve_binary_encoding` /
//!   `declaration_binary_encoding`), never assumed from the value kind:
//!   `HexBinary` is supported; UNKNOWN provenance fails closed
//!   ([`ServiceCodecError::UnknownBinaryEncoding`]); `Base64Binary` fails
//!   closed as unimplemented ([`ServiceCodecError::UnsupportedBinaryEncoding`]).
//!
//! The backend single-namespace boundary is NOT relaxed here: normal backend
//! preflight still rejects a projection spanning several namespaces.

use crate::{
    BackendLanguage, EffectiveValueMember, GenerationWorld, ServiceApiModel, StringProfile,
    TemporalProfile, TypeEmission, binary_length_domain, direct_temporal_profile,
    effective_choice_alternatives, effective_record_fields, field_storage_semantics,
    plan_type_emissions, rust_model_file_name, service_api_fixed_names, string_profile,
    temporal_profile,
};
use ams_gra_oms_ir::{
    BinaryLexicalEncoding, ConstraintSet, FieldDecl, OccurrenceShape, PrimitiveKind, SchemaIr,
    TypeKind, TypeRefTarget, declaration_binary_encoding, resolve_binary_encoding,
};
use std::collections::BTreeSet;
use std::fmt;

const ADA_CODEC_FIXED_NAMES: &[&str] = &[
    "Model",
    "Codec_Error",
    "Require_Kind",
    "Scalar_Boolean",
    "Scalar_String",
    "Scalar_Integer",
    "Member",
    "Scalar_Date_Time",
    "Scalar_Duration",
    "Encode_Hex_Binary",
    "Decode_Hex_Binary",
];

/// Explicit deployment contract for Ada codecs. The default never admits
/// Float32; the qualified profile must also be enforced by the target runtime.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub enum AdaCodecRuntime {
    #[default]
    Portable,
    LinuxX86_64Glibc241,
    LinuxX86_64Glibc241LosslessV1,
    /// ADA-OMS-CODEC-001: the lossless codec shape over the C++17 `<charconv>`
    /// core shared with the C++ backend. Not tied to a libc version.
    Cpp17CharconvV1,
}

impl AdaCodecRuntime {
    /// Whether codecs use the lossless ingress and the structural emitter, and
    /// so admit Float64 and repeated length-restricted Binary carriers.
    #[must_use]
    pub const fn is_lossless(self) -> bool {
        matches!(
            self,
            Self::LinuxX86_64Glibc241LosslessV1 | Self::Cpp17CharconvV1
        )
    }

    /// The runtime a codec with these floating requirements actually needs. A
    /// codec without floating values is the portable one under every profile.
    /// The glibc lossless profile uses its Float32 runtime for Float32 alone;
    /// the C++17 profile must not, because that runtime needs glibc 2.41.
    #[must_use]
    pub const fn effective(self, required: AdaCodecFloatingRequirements) -> Self {
        match self {
            Self::LinuxX86_64Glibc241LosslessV1 | Self::Cpp17CharconvV1
                if !required.float32 && !required.float64 =>
            {
                Self::Portable
            }
            Self::LinuxX86_64Glibc241LosslessV1 if !required.float64 => Self::LinuxX86_64Glibc241,
            other => other,
        }
    }
}

/// Floating requirements of actual top-level emissions and effective Record
/// operations. Never inspect declaration spellings or the unprojected XSD.
/// Choice scalar floats are rejected separately, not activated here.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct AdaCodecFloatingRequirements {
    pub float32: bool,
    pub float64: bool,
}

/// # Errors
/// Propagates invalid effective Record inheritance rather than guessing demand.
pub fn ada_codec_floating_requirements(
    schema: &SchemaIr,
    emissions: &[TypeEmission<'_>],
) -> Result<AdaCodecFloatingRequirements, ServiceCodecError> {
    let mut result = AdaCodecFloatingRequirements::default();
    let mut admit = |kind| match kind {
        PrimitiveKind::Float32 => result.float32 = true,
        PrimitiveKind::Float64 => result.float64 = true,
        _ => {}
    };
    for emission in emissions.iter().filter(|e| e.emits_own_top_level_name()) {
        if let TypeEmission::Declaration(d) = emission {
            match &d.kind {
                TypeKind::Primitive(kind) => admit(*kind),
                TypeKind::Record { .. } => {
                    for field in effective_record_fields(schema, &d.name)
                        .map_err(|e| ServiceCodecError::EmissionPlan(e.to_string()))?
                    {
                        if let TypeRefTarget::Primitive(kind) = field.type_ref.target {
                            admit(kind);
                        }
                    }
                }
                _ => {}
            }
        }
    }
    Ok(result)
}

/// The OAM namespace (OMSC-SPC-013 Rev B section 6.1): members of element
/// declarations in this namespace are keyed by their bare local name.
pub const OAM_NAMESPACE: &str = "https://www.vdl.afrl.af.mil/programs/oam";

/// The OMS JSON member name of a QUALIFIED element particle
/// (OMSC-SPC-013 Rev B section 6.1.2): `local_name` when `namespace_uri` is
/// the OAM namespace, otherwise `{namespace_uri}local_name`.
///
/// The one shared formatter for Record member keys and Choice alternative
/// keys. An unqualified (absent-namespace) element never reaches it: codec
/// readiness rejects it first.
#[must_use]
pub fn oms_json_member_name(namespace_uri: &str, local_name: &str) -> String {
    oms_json_qname(namespace_uri, local_name)
}

/// The OMS JSON `"$type"` value naming a concrete complexType
/// (OMSC-SPC-013 Rev B section 6.1.2): `{complexType name}` in the OAM
/// namespace, otherwise `{{complexType target namespace}}{complexType name}`.
/// Always derived from the concrete type declaration's own QName.
#[must_use]
pub fn oms_json_type_name(namespace_uri: &str, local_name: &str) -> String {
    oms_json_qname(namespace_uri, local_name)
}

fn oms_json_qname(namespace_uri: &str, local_name: &str) -> String {
    if namespace_uri == OAM_NAMESPACE {
        local_name.to_owned()
    } else {
        format!("{{{namespace_uri}}}{local_name}")
    }
}

/// The Rust codec file written beside the model and `service_api.rs`.
pub const RUST_SERVICE_CODEC_FILE: &str = "service_codec.rs";

/// The Rust module `service_api.rs` mounts the codec file as.
pub const RUST_SERVICE_CODEC_MODULE: &str = "service_codec";

/// CPP-OMS-001: the C++17 codec header written beside the model header and
/// `service_api.hpp`.
pub const CPP_SERVICE_CODEC_FILE: &str = "service_codec.hpp";

/// CPP-OMS-001: the top-level C++ namespace the codec header opens. The model
/// namespace may not reuse it (a `Service_Codec` artifact collision).
pub const CPP_SERVICE_CODEC_NAMESPACE: &str = "service_codec";

/// Why a codec cannot be generated for a projected selected schema.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ServiceCodecError {
    /// No generated OMS JSON codec exists for this language.
    LanguageNotImplemented(BackendLanguage),
    /// A stored member is an unqualified local element (absent target
    /// namespace). OMSC-SPC-013 Rev B gives no unambiguous member name for
    /// it, so no spelling is guessed (Task 051).
    UnqualifiedMember { location: String },
    /// Task 052: a Binary value whose XSD lexical primitive is unknown in the
    /// IR (synthetic/manual Binary). No lexical family is assumed.
    UnknownBinaryEncoding { location: String },
    /// Task 052: a Binary value whose XSD lexical primitive is known but has
    /// no generated codec mapping (`base64Binary`).
    UnsupportedBinaryEncoding {
        location: String,
        encoding: BinaryLexicalEncoding,
    },
    /// A primitive with no evidenced codec mapping in this task.
    UnsupportedPrimitive {
        location: String,
        kind: PrimitiveKind,
    },
    /// Any other construct the codec does not represent.
    UnsupportedConstruct { location: String, reason: String },
    /// The codec file or module would collide with another generated artifact.
    ArtifactCollision { artifact: String },
    /// Type emission planning failed (an integrity defect; projection already
    /// planned the same schema).
    EmissionPlan(String),
}

impl fmt::Display for ServiceCodecError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::LanguageNotImplemented(language) => write!(
                f,
                "generated OMS JSON codec is not implemented for {}",
                language.name()
            ),
            Self::UnqualifiedMember { location } => write!(
                f,
                "{location} has an unqualified local element with no evidenced OMS JSON \
                 member-name mapping"
            ),
            Self::UnknownBinaryEncoding { location } => write!(
                f,
                "{location} is Binary but its XSD lexical encoding provenance is unknown"
            ),
            Self::UnsupportedBinaryEncoding { location, encoding } => write!(
                f,
                "{location} is Binary with XSD lexical encoding {}; the {} codec \
                 mapping is not implemented",
                encoding.xsd_name(),
                encoding.xsd_name()
            ),
            Self::UnsupportedPrimitive { location, kind } => write!(
                f,
                "{location} is {kind:?}, which has no generated OMS JSON codec mapping"
            ),
            Self::UnsupportedConstruct { location, reason } => write!(f, "{location}: {reason}"),
            Self::ArtifactCollision { artifact } => write!(
                f,
                "codec file '{RUST_SERVICE_CODEC_FILE}' (module '{RUST_SERVICE_CODEC_MODULE}') \
                 collides with generated artifact '{artifact}'"
            ),
            Self::EmissionPlan(message) => {
                write!(
                    f,
                    "codec preflight could not plan the projected model: {message}"
                )
            }
        }
    }
}

impl std::error::Error for ServiceCodecError {}

/// Codec readiness for one projected selected schema in one language.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ServiceCodecReadiness {
    pub language: BackendLanguage,
    /// Whether any OMS exchange exists; without one the codec is vacuous and
    /// no codec file is written.
    pub has_oms_exchanges: bool,
    /// Planned emitted declarations the codec must cover: every
    /// `TypeEmission` that owns a generated top-level type (abstract Records
    /// kept only as inheritance metadata are excluded), INCLUDING generated
    /// support declarations. This is deliberately not the selected-type
    /// closure used by model readiness.
    pub emitted_declarations: usize,
    /// How many of those the codec can encode/decode.
    pub renderable_emitted_declarations: usize,
    /// The first blocker, in emission order, if any.
    pub blocker: Option<ServiceCodecError>,
}

impl ServiceCodecReadiness {
    #[must_use]
    pub const fn is_ready(&self) -> bool {
        self.blocker.is_none()
    }

    /// Whether `service-generate --with-codec` writes a codec file.
    #[must_use]
    pub const fn emits_codec_file(&self) -> bool {
        self.has_oms_exchanges && self.blocker.is_none()
    }
}

/// Measure codec readiness for an already-lowered service API model over the
/// same projected schema `service-generate` hands to the backend.
///
/// # Errors
///
/// [`ServiceCodecError::EmissionPlan`] when the projection cannot be planned
/// (an integrity defect, never an ordinary NOT READY).
pub fn analyze_service_codec(
    model: &ServiceApiModel,
    schema: &SchemaIr,
    language: BackendLanguage,
    world: GenerationWorld,
) -> Result<ServiceCodecReadiness, ServiceCodecError> {
    analyze_service_codec_with_runtime(model, schema, language, world, AdaCodecRuntime::Portable)
}

/// Analyze codecs against an explicitly selected deployment runtime.
///
/// # Errors
/// Returns emission-plan errors exactly as the portable analyzer does.
pub fn analyze_service_codec_with_runtime(
    model: &ServiceApiModel,
    schema: &SchemaIr,
    language: BackendLanguage,
    world: GenerationWorld,
    runtime: AdaCodecRuntime,
) -> Result<ServiceCodecReadiness, ServiceCodecError> {
    let emissions = if schema.types.is_empty() {
        Vec::new()
    } else {
        plan_type_emissions(schema, world)
            .map_err(|error| ServiceCodecError::EmissionPlan(error.message))?
    };
    let emitted: Vec<&TypeEmission<'_>> = emissions
        .iter()
        .filter(|emission| emission.emits_own_top_level_name())
        .collect();
    let runtime = if language == BackendLanguage::Ada && runtime.is_lossless() {
        runtime.effective(ada_codec_floating_requirements(schema, &emissions)?)
    } else {
        runtime
    };
    let has_oms_exchanges = model.has_oms_exchanges();
    let mut readiness = ServiceCodecReadiness {
        language,
        has_oms_exchanges,
        emitted_declarations: emitted.len(),
        renderable_emitted_declarations: 0,
        blocker: None,
    };
    if language != BackendLanguage::Ada && runtime != AdaCodecRuntime::Portable {
        readiness.blocker = Some(unsupported(
            "Service_Codec",
            "Ada runtime profile requires Ada output".into(),
        ));
        return Ok(readiness);
    }
    if !has_oms_exchanges {
        return Ok(readiness);
    }
    if language == BackendLanguage::Ada {
        let package = crate::ada_model_package(schema)
            .map_err(|error| ServiceCodecError::EmissionPlan(error.message))?;
        if runtime != AdaCodecRuntime::Portable
            && package.iter().any(|part| {
                ["AMS_GRA_OMS_JSON_Float32", "AMS_GRA_OMS_JSON_Occurrences"]
                    .iter()
                    .any(|fixed| part.eq_ignore_ascii_case(fixed))
            })
        {
            readiness.blocker = Some(unsupported(
                "Service_Codec",
                "model package collision".into(),
            ));
            return Ok(readiness);
        }
        if runtime == AdaCodecRuntime::Cpp17CharconvV1
            && package
                .iter()
                .any(|part| part.eq_ignore_ascii_case("AMS_GRA_OMS_Float_Conversion"))
        {
            readiness.blocker = Some(unsupported(
                "Service_Codec",
                "model package collision".into(),
            ));
            return Ok(readiness);
        }
        if runtime.is_lossless()
            && package.iter().any(|part| {
                ["AMS_GRA_OMS_JSON_Float64", "AMS_GRA_OMS_JSON_Emitter"]
                    .iter()
                    .any(|fixed| part.eq_ignore_ascii_case(fixed))
            })
        {
            readiness.blocker = Some(unsupported(
                "Service_Codec",
                "model package collision".into(),
            ));
            return Ok(readiness);
        }
        if package.iter().any(|part| {
            [
                "Service_Codec",
                "AMS_GRA_OMS_JSON_Guard",
                "GNATCOLL",
                "Interfaces",
                "Ada",
            ]
            .iter()
            .any(|fixed| part.eq_ignore_ascii_case(fixed))
        }) {
            readiness.blocker = Some(unsupported(
                "Service_Codec",
                "model package collision".into(),
            ));
            return Ok(readiness);
        }
        let files = crate::ada_model_file_names(&package);
        if runtime.is_lossless() {
            let views = crate::ada_codec_views(schema, &emissions, world)
                .map_err(|e| ServiceCodecError::EmissionPlan(e.message))?;
            if !views.is_empty() {
                if let Err(e) = crate::validate_ada_codec_views_name(schema, &emissions, world) {
                    readiness.blocker = Some(unsupported("Service_Codec", e.to_string()));
                    return Ok(readiness);
                }
                let child_files = crate::ada_codec_views_files(&package);
                let paths = [
                    files.parent_spec.as_str(),
                    files.spec.as_str(),
                    files.body.as_str(),
                    "service_api.ads",
                    "service_codec.ads",
                    "service_codec.adb",
                    child_files[0].as_str(),
                    child_files[1].as_str(),
                ];
                for (index, path) in paths.iter().enumerate() {
                    if paths[..index]
                        .iter()
                        .any(|other| path.eq_ignore_ascii_case(other))
                    {
                        readiness.blocker = Some(unsupported(
                            "Service_Codec",
                            format!("artifact collision: {path}"),
                        ));
                        return Ok(readiness);
                    }
                }
            }
        }
        for artifact in [files.parent_spec, files.spec, files.body] {
            if ["service_codec.ads", "service_codec.adb"]
                .iter()
                .any(|codec| artifact.eq_ignore_ascii_case(codec))
            {
                readiness.blocker = Some(unsupported(
                    "Service_Codec",
                    format!("artifact collision: {artifact}"),
                ));
                return Ok(readiness);
            }
        }
        // Names in the codec live in a separate library package, not the model
        // or wrapper scope. Reserve the fixed local names and both public/private
        // operation families case-insensitively before rendering any artifact.
        let mut names = std::collections::BTreeSet::new();
        for fixed in ADA_CODEC_FIXED_NAMES {
            names.insert(fixed.to_ascii_lowercase());
        }
        if runtime != AdaCodecRuntime::Portable {
            for fixed in ["Scalar_Float32", "Ingress"] {
                names.insert(fixed.to_ascii_lowercase());
            }
        }
        if runtime.is_lossless() {
            for fixed in ["Scalar_Float64", "Output"] {
                names.insert(fixed.to_ascii_lowercase());
            }
        }
        for emission in &emitted {
            if let TypeEmission::Declaration(declaration) = emission {
                for prefix in ["To_JSON_", "From_JSON_", "Encode_", "Decode_"] {
                    let name = format!("{prefix}{}", declaration.name.local_name);
                    if !names.insert(name.to_ascii_lowercase()) {
                        readiness.blocker =
                            Some(unsupported(&name, "codec identifier collision".into()));
                        return Ok(readiness);
                    }
                }
            }
        }
        let mut analysis = AdaCodecAnalysis::new(&emissions);
        analysis.runtime = runtime;
        for emission in emitted {
            match analysis.support(schema, emission, world) {
                Ok(()) => readiness.renderable_emitted_declarations += 1,
                Err(error) if readiness.blocker.is_none() => readiness.blocker = Some(error),
                Err(_) => {}
            }
        }
        return Ok(readiness);
    }
    if language == BackendLanguage::Cpp {
        if let Err(error) = check_cpp_codec_artifact(schema) {
            readiness.blocker = Some(error);
            return Ok(readiness);
        }
        for emission in emitted {
            match cpp_emission_codec_support(schema, emission, world) {
                Ok(()) => readiness.renderable_emitted_declarations += 1,
                Err(error) => {
                    if readiness.blocker.is_none() {
                        readiness.blocker = Some(error);
                    }
                }
            }
        }
        return Ok(readiness);
    }
    if language != BackendLanguage::Rust {
        readiness.blocker = Some(ServiceCodecError::LanguageNotImplemented(language));
        return Ok(readiness);
    }
    if let Err(error) = check_rust_codec_artifact(schema) {
        readiness.blocker = Some(error);
        return Ok(readiness);
    }
    for emission in emitted {
        match emission_codec_support(schema, emission, world) {
            Ok(()) => readiness.renderable_emitted_declarations += 1,
            Err(error) => {
                if readiness.blocker.is_none() {
                    readiness.blocker = Some(error);
                }
            }
        }
    }
    Ok(readiness)
}

/// The codec file must be neither the model file nor the wrapper (compared
/// case-insensitively), and its module must not reuse `model`/`service_api`.
fn check_rust_codec_artifact(schema: &SchemaIr) -> Result<(), ServiceCodecError> {
    let fixed = service_api_fixed_names(BackendLanguage::Rust);
    if !schema.types.is_empty() {
        let model = rust_model_file_name(schema)
            .map_err(|error| ServiceCodecError::EmissionPlan(error.message))?;
        if model.eq_ignore_ascii_case(RUST_SERVICE_CODEC_FILE) {
            return Err(ServiceCodecError::ArtifactCollision { artifact: model });
        }
    }
    if fixed.file.eq_ignore_ascii_case(RUST_SERVICE_CODEC_FILE) {
        return Err(ServiceCodecError::ArtifactCollision {
            artifact: fixed.file.to_owned(),
        });
    }
    for module in [fixed.model_module.unwrap_or_default(), fixed.root] {
        if module == RUST_SERVICE_CODEC_MODULE {
            return Err(ServiceCodecError::ArtifactCollision {
                artifact: module.to_owned(),
            });
        }
    }
    Ok(())
}

/// CPP-OMS-001: the codec header must be neither the model header nor the
/// service API header (case-insensitively), and the model's outer namespace
/// must not merge into the codec's own namespace.
///
/// Under today's layout rule both are unreachable: namespace components are
/// alphanumeric-only (`namespace_uri_components`), so no model header stem or
/// namespace can spell `service_codec`. The check is kept so a future layout
/// change cannot silently produce colliding artifacts.
fn check_cpp_codec_artifact(schema: &SchemaIr) -> Result<(), ServiceCodecError> {
    let fixed = service_api_fixed_names(BackendLanguage::Cpp);
    let collision =
        |what: String| unsupported("Service_Codec", format!("artifact collision: {what}"));
    if fixed.file.eq_ignore_ascii_case(CPP_SERVICE_CODEC_FILE) {
        return Err(collision(fixed.file.to_owned()));
    }
    if !schema.types.is_empty() {
        let header = crate::cpp_model_header_name(schema)
            .map_err(|error| ServiceCodecError::EmissionPlan(error.message))?;
        if header.eq_ignore_ascii_case(CPP_SERVICE_CODEC_FILE) {
            return Err(collision(header));
        }
        let namespace = crate::cpp_model_namespace(schema)
            .map_err(|error| ServiceCodecError::EmissionPlan(error.message))?;
        if namespace[0] == CPP_SERVICE_CODEC_NAMESPACE {
            return Err(collision(format!("model namespace '{}'", namespace[0])));
        }
    }
    Ok(())
}

/// CPP-OMS-001/002: the C++ codec subset, decided per emitted declaration.
///
/// Runs only after model readiness, so every construct reaching it is already
/// renderable by the C++ model. The subset is deliberately smaller than the
/// model: Boolean, integral, plain String, enumeration, concrete Records and
/// Choices with required, optional and repeated members (CPP-OMS-001/012),
/// closed-schema abstract values discriminated by `"$type"` (CPP-OMS-014),
/// Task 026 absent-only members (CPP-OMS-015: never encoded, rejected when
/// present), plus the exact value profiles the authentic UCI `Log`
/// closure needs (CPP-OMS-002):
///
/// * named Strings of the UUID, UCI schema-version, visible-ASCII,
///   whitespace-visible and NATO special-words profiles (each a checked
///   carrier with `create(std::string_view)`), (CPP-OMS-005) the Task 058
///   bounded-ASCII profiles, (CPP-OMS-006) the Task 059 structured-ASCII
///   profiles, and (CPP-OMS-009A) the Task 060 alternating-ASCII and Task 062
///   IPv6 profiles — see [`cpp_codec_admits_string_profile`];
/// * named `DateTimeZulu` and `Duration` declarations and the direct
///   unconstrained `xs:dateTime` / `xs:duration` members;
/// * named `TimeZulu` declarations (CPP-OMS-013); no direct `xs:time`;
/// * unconstrained `xs:hexBinary`, direct or named, from IR provenance, and
///   named length-only restrictions backed by a checked model carrier;
/// * (CPP-OMS-004/010) named Float32/Float64 declarations whose effective constraints the
///   shared `floating_domain` classifier accepts (unconstrained or bound-only,
///   inclusive or exclusive), and direct unconstrained `xs:float`/`xs:double` members.
///
/// Field-local constrained direct floating members stay NOT READY. Everything
/// else fails closed here, before any file is written.
fn cpp_emission_codec_support(
    schema: &SchemaIr,
    emission: &TypeEmission<'_>,
    world: GenerationWorld,
) -> Result<(), ServiceCodecError> {
    let declaration = match emission {
        TypeEmission::Declaration(declaration) => *declaration,
        // CPP-OMS-014: `"$type"` dispatch over the closed sum. Each concrete
        // alternative is itself an emitted Declaration, checked here on its
        // own; only the discriminator identities are decided for the sum.
        TypeEmission::AbstractValue(projection) => return cpp_type_identity_support(projection),
    };
    let owner = &declaration.name.local_name;
    match &declaration.kind {
        TypeKind::Primitive(
            PrimitiveKind::Boolean | PrimitiveKind::SignedInteger | PrimitiveKind::UnsignedInteger,
        )
        | TypeKind::Enumeration { .. } => Ok(()),
        TypeKind::Primitive(PrimitiveKind::String) => {
            match string_profile(PrimitiveKind::String, &declaration.constraints) {
                Ok(Some(profile)) if cpp_codec_admits_string_profile(&profile) => Ok(()),
                Ok(Some(other)) => Err(unsupported(
                    owner,
                    format!(
                        "named String profile {} has no C++ codec mapping (supported: UUID, \
                         schema-version, visible ASCII, whitespace-visible, NATO special words, \
                         bounded ASCII, structured ASCII, alternating ASCII, IPv6 address, \
                         Unicode 3.1)",
                        cpp_string_profile_label(&other)
                    ),
                )),
                Ok(None) => Err(unsupported(
                    owner,
                    "unconstrained named String has no C++ codec mapping".into(),
                )),
                Err(reason) => Err(unsupported(owner, reason.to_string())),
            }
        }
        TypeKind::Primitive(
            kind @ (PrimitiveKind::DateTime | PrimitiveKind::Duration | PrimitiveKind::Time),
        ) => match (kind, temporal_profile(*kind, &declaration.constraints)) {
            (PrimitiveKind::DateTime, Ok(Some(TemporalProfile::DateTimeZulu)))
            | (PrimitiveKind::Duration, Ok(Some(TemporalProfile::Duration)))
            | (PrimitiveKind::Time, Ok(Some(TemporalProfile::TimeZulu))) => Ok(()),
            (_, Err(reason)) => Err(unsupported(owner, reason.to_string())),
            (_, _) => Err(unsupported(
                owner,
                format!("named {kind:?} has no C++ codec mapping"),
            )),
        },
        TypeKind::Primitive(PrimitiveKind::Binary) => {
            // Use the model's octet-length domain; lexical provenance is
            // independently checked so other Binary encodings stay unsupported.
            binary_length_domain(PrimitiveKind::Binary, &declaration.constraints)
                .map_err(|reason| unsupported(owner, reason.to_string()))?;
            binary_support(declaration_binary_encoding(schema, declaration), owner)
        }
        // A named float, unconstrained (public explicit
        // constructor) or with the bound-only effective domain the SHARED
        // classifier accepts (checked `create`). The codec never restates a
        // bound: decode calls the model's `create`, encode re-checks with it.
        TypeKind::Primitive(kind @ (PrimitiveKind::Float32 | PrimitiveKind::Float64)) => {
            crate::floating_domain(*kind, &declaration.constraints)
                .map(|_| ())
                .map_err(|reason| unsupported(owner, reason.to_string()))
        }
        TypeKind::Primitive(kind) => Err(unsupported(
            owner,
            format!("named {kind:?} has no C++ codec mapping"),
        )),
        TypeKind::Record { .. } => {
            let fields = effective_record_fields(schema, &declaration.name).map_err(|error| {
                unsupported(owner, format!("record projection failed: {error:?}"))
            })?;
            let mut keys = BTreeSet::new();
            for field in fields {
                let stored = field_storage_semantics(schema, field, world)
                    .map_err(|error| unsupported(owner, error.to_string()))?;
                if matches!(stored, EffectiveValueMember::AbsentOnly(_)) {
                    // CPP-OMS-015 (Task 026): the model has no storage, so
                    // nothing is encoded and a present member is rejected.
                    continue;
                }
                let location = format!("{owner}.{}", field.name);
                cpp_member_support(schema, field, &location)?;
                cpp_unique_key(field, &location, &mut keys)?;
            }
            Ok(())
        }
        TypeKind::Choice { .. } => {
            let alternatives =
                effective_choice_alternatives(schema, &declaration.name).map_err(|error| {
                    unsupported(owner, format!("choice projection failed: {error:?}"))
                })?;
            let mut keys = BTreeSet::new();
            for alternative in alternatives {
                let location = format!("{owner}.{}", alternative.name);
                // Member occurrence describes the selected branch's payload,
                // not how many branches are selected. An optional branch can
                // only be encoded when engaged (absence cannot name a branch).
                cpp_member_support(schema, alternative, &location)?;
                cpp_unique_key(alternative, &location, &mut keys)?;
            }
            Ok(())
        }
        TypeKind::Alias(_) | TypeKind::List { .. } => Err(unsupported(
            owner,
            "alias/list declarations have no generated codec".into(),
        )),
    }
}

/// CPP-OMS-014: every alternative of a closed abstract value needs one
/// unambiguous `"$type"` spelling. A concrete type without a target namespace
/// has no evidenced one (the same Task 051 rule as for member names).
fn cpp_type_identity_support(
    projection: &crate::AbstractValueProjection<'_>,
) -> Result<(), ServiceCodecError> {
    let owner = &projection.declaration.name.local_name;
    let mut identities = BTreeSet::new();
    for descendant in &projection.concrete_descendants {
        let name = &descendant.name;
        if name.namespace_uri.is_empty() {
            return Err(unsupported(
                owner,
                format!(
                    "concrete type {} has no target namespace and therefore no evidenced OMS JSON \
                     \"$type\" spelling",
                    name.local_name
                ),
            ));
        }
        if !identities.insert(oms_json_type_name(&name.namespace_uri, &name.local_name)) {
            return Err(unsupported(
                owner,
                format!("ambiguous OMS JSON \"$type\" identity {}", name.local_name),
            ));
        }
    }
    Ok(())
}

/// The named String profiles the generated C++ codec maps (CPP-OMS-002,
/// CPP-OMS-005, CPP-OMS-006 and CPP-OMS-009A), decided once for both the
/// readiness analyzer and the C++ renderer's own defensive check.
///
/// Every admitted profile is a checked model carrier whose
/// `create(std::string_view)` is the sole validation authority and whose
/// `value()` is the exact stored lexical form, so the codec restates no
/// character class, length, pattern or whitespace rule:
///
/// * UUID, UCI schema-version, visible ASCII, whitespace-visible and NATO
///   special words (CPP-OMS-002);
/// * Task 058 bounded ASCII: exactly the pinned `(alphabet, spelling, length)`
///   rows the shared classifier recognizes, including the zero-length
///   `EmptyType` shape (CPP-OMS-005);
/// * Task 059 structured ASCII: exactly the pinned expression/facet rows of
///   [`crate::structured_ascii_profiles`] (CPP-OMS-006). A
///   `StringProfile::StructuredAscii` value that is not one of those rows
///   (one built by hand rather than by the shared classifier) is refused, so
///   the codec cannot be widened past what the classifier recognizes;
/// * Task 060 alternating ASCII: only references to the canonical classifier
///   rows, not profiles constructed independently of that table;
/// * Task 062 IPv6 address: the shared classifier's exact constraint match;
/// * Task 066 Unicode 3.1 (CPP-OMS-016): exactly the three
///   [`crate::UnicodeStringProfile`] rows. The enum is closed and the shared
///   classifier yields a row only on a match of the complete effective
///   constraint set.
///
/// No new profile can become codec-ready by default.
#[must_use]
pub fn cpp_codec_admits_string_profile(profile: &StringProfile) -> bool {
    match profile {
        StringProfile::UciSchemaVersion
        | StringProfile::UniversallyUniqueIdentifier
        | StringProfile::VisibleAscii { .. }
        | StringProfile::WhitespaceVisible { .. }
        | StringProfile::NatoSpecialWords
        | StringProfile::BoundedAscii { .. }
        | StringProfile::Ipv6Address
        | StringProfile::Unicode(_) => true,
        StringProfile::StructuredAscii(structured) => crate::structured_ascii_profiles()
            .iter()
            .any(|(_, row)| row == structured),
        StringProfile::AlternatingAscii(alternating) => crate::alternating_ascii_rows()
            .iter()
            .any(|row| std::ptr::eq(&row.profile, *alternating)),
    }
}

fn cpp_string_profile_label(profile: &StringProfile) -> &'static str {
    match profile {
        StringProfile::UciSchemaVersion => "schema-version",
        StringProfile::UniversallyUniqueIdentifier => "UUID",
        StringProfile::VisibleAscii { .. } => "visible ASCII",
        StringProfile::WhitespaceVisible { .. } => "whitespace-visible",
        StringProfile::NatoSpecialWords => "NATO special words",
        StringProfile::BoundedAscii { .. } => "bounded ASCII",
        StringProfile::StructuredAscii(_) => "structured ASCII",
        StringProfile::AlternatingAscii(_) => "alternating ASCII",
        StringProfile::Ipv6Address => "IPv6 address",
        StringProfile::Unicode(_) => "Unicode 3.1",
    }
}

/// A member key must be unique inside its Record or Choice and never `$type`.
fn cpp_unique_key(
    field: &FieldDecl,
    location: &str,
    keys: &mut BTreeSet<String>,
) -> Result<(), ServiceCodecError> {
    let wire = field.wire_name();
    let key = oms_json_member_name(wire.namespace_uri.unwrap_or_default(), wire.local_name);
    if key == "$type" || !keys.insert(key) {
        return Err(unsupported(
            location,
            "duplicate or reserved OMS JSON member name".into(),
        ));
    }
    Ok(())
}

fn cpp_member_support(
    schema: &SchemaIr,
    field: &FieldDecl,
    location: &str,
) -> Result<(), ServiceCodecError> {
    if field.wire_name().namespace_uri.is_none() {
        return Err(ServiceCodecError::UnqualifiedMember {
            location: location.to_owned(),
        });
    }
    if field.nillable {
        return Err(unsupported(location, "nillable member".into()));
    }
    if !field.cardinality.is_valid() {
        return Err(unsupported(location, "invalid occurrence bounds".into()));
    }
    match field.cardinality.shape() {
        OccurrenceShape::RequiredOne
        | OccurrenceShape::OptionalOne
        | OccurrenceShape::Unbounded { .. } => {}
        OccurrenceShape::Bounded { max, .. } if max > 1 => {}
        _ => return Err(unsupported(location, "unsupported occurrence shape".into())),
    }
    match &field.type_ref.target {
        TypeRefTarget::Primitive(
            PrimitiveKind::Boolean
            | PrimitiveKind::SignedInteger
            | PrimitiveKind::UnsignedInteger
            | PrimitiveKind::String,
        )
        // A named member type is itself an emitted declaration, checked there.
        | TypeRefTarget::Named(_) => Ok(()),
        // Direct members: exactly the unconstrained shapes the model carries
        // as `XmlSchemaDateTime` / `XmlSchemaDuration`.
        TypeRefTarget::Primitive(kind @ (PrimitiveKind::DateTime | PrimitiveKind::Duration)) => {
            match direct_temporal_profile(*kind, &field.constraints) {
                Ok(Some(_)) => Ok(()),
                _ => Err(unsupported(
                    location,
                    format!("direct {kind:?} member carries unsupported facets"),
                )),
            }
        }
        TypeRefTarget::Primitive(PrimitiveKind::Binary) => {
            if field.constraints != ConstraintSet::default() {
                return Err(unsupported(
                    location,
                    "constrained direct hexBinary has no C++ codec mapping".into(),
                ));
            }
            binary_support(resolve_binary_encoding(schema, &field.type_ref), location)
        }
        // Direct floating members use the model's plain `float` or `double`;
        // there is no checked carrier for field-local floating constraints.
        TypeRefTarget::Primitive(kind @ (PrimitiveKind::Float32 | PrimitiveKind::Float64)) => {
            if field.constraints != ConstraintSet::default() {
                return Err(unsupported(
                    location,
                    format!("field-local constrained direct {kind:?} has no C++ codec mapping"),
                ));
            }
            Ok(())
        }
        TypeRefTarget::Primitive(kind) => Err(ServiceCodecError::UnsupportedPrimitive {
            location: location.to_owned(),
            kind: *kind,
        }),
    }
}

fn emission_codec_support(
    schema: &SchemaIr,
    emission: &TypeEmission<'_>,
    world: GenerationWorld,
) -> Result<(), ServiceCodecError> {
    let declaration = match emission {
        TypeEmission::Declaration(declaration) => *declaration,
        // `$type` values are every concrete descendant's own type QName, which
        // is always known (`oms_json_type_name`). Each concrete descendant is
        // itself an emitted Declaration and its members are checked there.
        TypeEmission::AbstractValue(_) => return Ok(()),
    };
    let owner = &declaration.name.local_name;
    match &declaration.kind {
        // Task 052: a named Binary's lexical family is its declaration's
        // restriction ancestry, resolved by the one shared IR query.
        TypeKind::Primitive(PrimitiveKind::Binary) => {
            binary_support(declaration_binary_encoding(schema, declaration), owner)
        }
        TypeKind::Primitive(PrimitiveKind::Time) => {
            match crate::temporal_profile(PrimitiveKind::Time, &declaration.constraints) {
                Ok(Some(crate::TemporalProfile::TimeZulu)) => Ok(()),
                _ => Err(unsupported(
                    owner,
                    "unsupported named Time constraints".into(),
                )),
            }
        }
        TypeKind::Primitive(PrimitiveKind::String) => {
            crate::string_profile(PrimitiveKind::String, &declaration.constraints)
                .map(|_| ())
                .map_err(|reason| unsupported(owner, reason.to_string()))
        }
        TypeKind::Primitive(kind) => primitive_support(*kind, owner),
        TypeKind::Enumeration { .. } => Ok(()),
        TypeKind::Record { .. } => {
            let fields = effective_record_fields(schema, &declaration.name).map_err(|error| {
                unsupported(owner, format!("record projection failed: {error:?}"))
            })?;
            for field in fields {
                let stored = field_storage_semantics(schema, field, world)
                    .map_err(|error| unsupported(owner, error.to_string()))?;
                if matches!(stored, EffectiveValueMember::AbsentOnly(_)) {
                    // Task 026: encoded as nothing, decoded as rejected.
                    continue;
                }
                member_support(schema, field, owner)?;
            }
            Ok(())
        }
        TypeKind::Choice { .. } => {
            let alternatives =
                effective_choice_alternatives(schema, &declaration.name).map_err(|error| {
                    unsupported(owner, format!("choice projection failed: {error:?}"))
                })?;
            for alternative in alternatives {
                if alternative.cardinality.shape() == OccurrenceShape::OptionalOne {
                    return Err(unsupported(
                        &format!("{owner}.{}", alternative.name),
                        "optional Choice alternative has no unambiguous OMS JSON form".into(),
                    ));
                }
                member_support(schema, alternative, owner)?;
            }
            Ok(())
        }
        TypeKind::Alias(_) | TypeKind::List { .. } => Err(unsupported(
            owner,
            "alias/list declarations have no generated codec".into(),
        )),
    }
}

fn member_support(
    schema: &SchemaIr,
    field: &FieldDecl,
    owner: &str,
) -> Result<(), ServiceCodecError> {
    let location = format!("{owner}.{}", field.name);
    // Task 051: the member key comes from the ELEMENT's own target namespace,
    // never the owning type's, the message's, or the member type's.
    if field.wire_name().namespace_uri.is_none() {
        return Err(ServiceCodecError::UnqualifiedMember { location });
    }
    if field.nillable {
        return Err(unsupported(&location, "nillable member".into()));
    }
    match &field.type_ref.target {
        // Task 052: a direct Binary reference carries its own provenance.
        TypeRefTarget::Primitive(PrimitiveKind::Binary) => {
            binary_support(resolve_binary_encoding(schema, &field.type_ref), &location)
        }
        TypeRefTarget::Primitive(kind) => primitive_support(*kind, &location),
        // A named member type is itself an emitted declaration, checked there.
        TypeRefTarget::Named(_) => Ok(()),
    }
}

/// Task 052: the codec decision for one Binary value, from its RESOLVED
/// lexical provenance only. There is deliberately no path from
/// `PrimitiveKind::Binary` alone to a hex encoding.
fn binary_support(
    encoding: Option<BinaryLexicalEncoding>,
    location: &str,
) -> Result<(), ServiceCodecError> {
    match encoding {
        Some(BinaryLexicalEncoding::HexBinary) => Ok(()),
        Some(encoding @ BinaryLexicalEncoding::Base64Binary) => {
            Err(ServiceCodecError::UnsupportedBinaryEncoding {
                location: location.to_owned(),
                encoding,
            })
        }
        None => Err(ServiceCodecError::UnknownBinaryEncoding {
            location: location.to_owned(),
        }),
    }
}

/// Non-Binary primitives. Binary never reaches here: it is decided by
/// [`binary_support`] from its provenance.
fn primitive_support(kind: PrimitiveKind, location: &str) -> Result<(), ServiceCodecError> {
    match kind {
        PrimitiveKind::Boolean
        | PrimitiveKind::SignedInteger
        | PrimitiveKind::UnsignedInteger
        | PrimitiveKind::Float32
        | PrimitiveKind::Float64
        | PrimitiveKind::String
        | PrimitiveKind::DateTime
        // Task 057: OMSC-SPC-013 Rev B section 6.1.4 maps a simple type by
        // its {primitive type definition} only; xs:duration matches none of
        // cases 1-4, so case 5 ("Otherwise string") applies, and section
        // 6.1.5.4 makes that string's characters the XML lexical value.
        | PrimitiveKind::Duration => Ok(()),
        PrimitiveKind::Binary => Err(ServiceCodecError::UnknownBinaryEncoding {
            location: location.to_owned(),
        }),
        PrimitiveKind::Decimal | PrimitiveKind::Time => {
            Err(ServiceCodecError::UnsupportedPrimitive {
                location: location.to_owned(),
                kind,
            })
        }
    }
}

fn unsupported(location: &str, reason: String) -> ServiceCodecError {
    ServiceCodecError::UnsupportedConstruct {
        location: location.to_owned(),
        reason,
    }
}

fn ada_scalar_support(
    kind: PrimitiveKind,
    constraints: &ams_gra_oms_ir::ConstraintSet,
    named: bool,
    location: &str,
) -> Result<(), ServiceCodecError> {
    use crate::InclusiveIntegralDomain;
    match kind {
        PrimitiveKind::Duration if named => match crate::temporal_profile(kind, constraints) {
            Ok(Some(crate::TemporalProfile::Duration)) => Ok(()),
            Ok(_) => Err(unsupported(
                location,
                "unsupported named Duration profile".into(),
            )),
            Err(reason) => Err(unsupported(location, reason.to_string())),
        },
        PrimitiveKind::Duration => match crate::direct_temporal_profile(kind, constraints) {
            Ok(Some(crate::DirectTemporalProfile::Duration)) => Ok(()),
            Ok(_) => Err(unsupported(
                location,
                "unsupported direct Duration profile".into(),
            )),
            Err(reason) => Err(unsupported(location, format!("{reason:?}"))),
        },
        PrimitiveKind::DateTime if named => match crate::temporal_profile(kind, constraints) {
            Ok(Some(crate::TemporalProfile::DateTimeZulu)) => Ok(()),
            Err(reason) => Err(unsupported(location, reason.to_string())),
            _ => Err(unsupported(
                location,
                "unsupported named DateTime profile".into(),
            )),
        },
        // Task 098: only the Task 061 named TimeZulu carrier (`.+Z`, nothing
        // else) is admitted, through the same shared semantic classifier the
        // model generator uses -- never a declaration name. Direct `xs:time`
        // (`named == false`) still falls through to the generic rejection.
        PrimitiveKind::Time if named => match crate::temporal_profile(kind, constraints) {
            Ok(Some(crate::TemporalProfile::TimeZulu)) => Ok(()),
            Err(reason) => Err(unsupported(location, reason.to_string())),
            _ => Err(unsupported(
                location,
                "unsupported named Time profile".into(),
            )),
        },
        PrimitiveKind::DateTime => match crate::direct_temporal_profile(kind, constraints) {
            Ok(Some(crate::DirectTemporalProfile::DateTime)) => Ok(()),
            Err(reason) => Err(unsupported(location, format!("{reason:?}"))),
            _ => Err(unsupported(
                location,
                "unsupported direct DateTime profile".into(),
            )),
        },
        PrimitiveKind::SignedInteger | PrimitiveKind::UnsignedInteger => {
            let domain = if named {
                crate::named_integral_domain(kind, constraints)
            } else {
                crate::inclusive_integral_domain(kind, constraints)
            }
            .map_err(|reason| unsupported(location, reason.into()))?;
            match (kind, domain) {
                (
                    PrimitiveKind::SignedInteger,
                    None | Some(InclusiveIntegralDomain::Signed { .. }),
                ) => Ok(()),
                (_, Some(InclusiveIntegralDomain::Unsigned { max, .. }))
                    if max <= i64::MAX as u64 =>
                {
                    Ok(())
                }
                _ => Err(unsupported(
                    location,
                    "integer domain exceeds signed-64 JSON boundary".into(),
                )),
            }
        }
        PrimitiveKind::String if named => crate::string_profile(kind, constraints)
            .map(|_| ())
            .map_err(|reason| unsupported(location, reason.to_string())),
        PrimitiveKind::String | PrimitiveKind::Boolean if *constraints == Default::default() => {
            Ok(())
        }
        _ => Err(unsupported(
            location,
            format!("unsupported Ada codec primitive or facets: {kind:?}"),
        )),
    }
}

fn ada_runtime_scalar_support(
    kind: PrimitiveKind,
    constraints: &ams_gra_oms_ir::ConstraintSet,
    named: bool,
    location: &str,
    runtime: AdaCodecRuntime,
) -> Result<(), ServiceCodecError> {
    let admitted = match kind {
        PrimitiveKind::Float32 => runtime != AdaCodecRuntime::Portable,
        PrimitiveKind::Float64 => runtime.is_lossless(),
        _ => false,
    };
    if !admitted {
        return ada_scalar_support(kind, constraints, named, location);
    }
    if !named && *constraints != Default::default() {
        return Err(unsupported(
            location,
            format!("field-local {kind:?} facets"),
        ));
    }
    crate::floating_domain(kind, constraints)
        .map(|_| ())
        .map_err(|reason| unsupported(location, reason.to_string()))
}

#[cfg(test)]
fn ada_codec_support(
    schema: &SchemaIr,
    emission: &TypeEmission<'_>,
    world: GenerationWorld,
) -> Result<(), ServiceCodecError> {
    let emissions = plan_type_emissions(schema, world)
        .map_err(|error| ServiceCodecError::EmissionPlan(error.message))?;
    AdaCodecAnalysis::new(&emissions).support(schema, emission, world)
}

struct AdaCodecAnalysis<'a, 's> {
    runtime: AdaCodecRuntime,
    emitted: std::collections::BTreeMap<ams_gra_oms_ir::QualifiedName, &'a TypeEmission<'s>>,
    capability:
        std::collections::BTreeMap<ams_gra_oms_ir::QualifiedName, Result<(), ServiceCodecError>>,
    record_values:
        std::collections::BTreeMap<ams_gra_oms_ir::QualifiedName, Result<(), ServiceCodecError>>,
}

impl<'a, 's> AdaCodecAnalysis<'a, 's> {
    fn new(emissions: &'a [TypeEmission<'s>]) -> Self {
        Self {
            runtime: AdaCodecRuntime::Portable,
            emitted: emissions
                .iter()
                .filter(|item| item.emits_own_top_level_name())
                .map(|item| (item.name().clone(), item))
                .collect(),
            capability: Default::default(),
            record_values: Default::default(),
        }
    }

    fn support(
        &mut self,
        schema: &SchemaIr,
        emission: &TypeEmission<'_>,
        world: GenerationWorld,
    ) -> Result<(), ServiceCodecError> {
        if let Some(result) = self.capability.get(emission.name()) {
            return result.clone();
        }
        // The planner rejects cycles. Keep a fail-closed in-progress sentinel
        // as well, rather than allowing an accidental re-entry to recurse.
        self.capability.insert(
            emission.name().clone(),
            Err(unsupported(
                &emission.name().local_name,
                "cyclic codec dependency".into(),
            )),
        );
        #[cfg(test)]
        ADA_CAPABILITY_VISITS.with(|visits| {
            *visits
                .borrow_mut()
                .entry(emission.name().clone())
                .or_default() += 1;
        });
        let result = self.support_uncached(schema, emission, world);
        self.capability
            .insert(emission.name().clone(), result.clone());
        result
    }

    fn support_uncached(
        &mut self,
        schema: &SchemaIr,
        emission: &TypeEmission<'_>,
        world: GenerationWorld,
    ) -> Result<(), ServiceCodecError> {
        let TypeEmission::Declaration(declaration) = emission else {
            return Err(unsupported(
                "abstract value",
                "polymorphic Ada codec is unsupported".into(),
            ));
        };
        let owner = &declaration.name.local_name;
        if declaration.is_abstract {
            return Err(unsupported(
                owner,
                "abstract Ada codec is unsupported".into(),
            ));
        }
        match &declaration.kind {
            TypeKind::Primitive(PrimitiveKind::Binary) => {
                binary_support(declaration_binary_encoding(schema, declaration), owner)?;
                crate::binary_length_domain(PrimitiveKind::Binary, &declaration.constraints)
                    .map(|_| ())
                    .map_err(|reason| unsupported(owner, reason.to_string()))
            }
            TypeKind::Primitive(kind) => ada_runtime_scalar_support(
                *kind,
                &declaration.constraints,
                true,
                owner,
                self.runtime,
            ),
            TypeKind::Enumeration { .. } => Ok(()),
            TypeKind::Record { .. } => {
                let fields = effective_record_fields(schema, &declaration.name)
                    .map_err(|error| unsupported(owner, format!("{error:?}")))?;
                for field in fields {
                    let location = format!("{owner}.{}", field.name);
                    if field.wire_name().namespace_uri.is_none() {
                        return Err(ServiceCodecError::UnqualifiedMember { location });
                    }
                    if field.nillable {
                        return Err(unsupported(&location, "nillable member".into()));
                    }
                    let repeated = match field.cardinality.shape() {
                        OccurrenceShape::RequiredOne | OccurrenceShape::OptionalOne => false,
                        OccurrenceShape::Bounded { min, max }
                            if max > 1
                                && min <= max
                                && max <= crate::ADA_PORTABLE_POSITIVE_INDEX_MAX =>
                        {
                            true
                        }
                        OccurrenceShape::Unbounded { min }
                            if min <= crate::ADA_PORTABLE_POSITIVE_INDEX_MAX =>
                        {
                            true
                        }
                        _ => {
                            return Err(unsupported(
                                &location,
                                "unsupported repeated cardinality".into(),
                            ));
                        }
                    };
                    if !matches!(
                        field_storage_semantics(schema, field, world)
                            .map_err(|error| unsupported(&location, error.to_string()))?,
                        EffectiveValueMember::Stored(_)
                    ) {
                        return Err(unsupported(&location, "abstract member".into()));
                    }
                    match field.type_ref.target {
                        TypeRefTarget::Primitive(PrimitiveKind::Binary) => {
                            if repeated {
                                return Err(unsupported(
                                    &location,
                                    "direct Binary repeated element is not qualified".into(),
                                ));
                            }
                            if field.constraints != Default::default() {
                                return Err(unsupported(
                                    &location,
                                    "field-local Binary facets are unsupported".into(),
                                ));
                            }
                            binary_support(
                                resolve_binary_encoding(schema, &field.type_ref),
                                &location,
                            )?;
                        }
                        TypeRefTarget::Primitive(kind) => {
                            // Repeated temporal storage uses the same checked carrier as
                            // single values; retain the full direct-profile facet check.
                            ada_runtime_scalar_support(
                                kind,
                                &field.constraints,
                                false,
                                &location,
                                self.runtime,
                            )?
                        }
                        TypeRefTarget::Named(_) if field.constraints != Default::default() => {
                            return Err(unsupported(&location, "field-local named facets".into()));
                        }
                        TypeRefTarget::Named(ref name) if repeated => {
                            let referenced = self.emitted.get(name).copied().ok_or_else(|| {
                                unsupported(&location, "named repeated value is not emitted".into())
                            })?;
                            if !matches!(referenced, TypeEmission::Declaration(d) if matches!(d.kind,
                                TypeKind::Primitive(_) | TypeKind::Enumeration { .. } | TypeKind::Record { .. } | TypeKind::Choice { .. }))
                            {
                                return Err(unsupported(
                                    &location,
                                    "alias/list repeated element is unsupported".into(),
                                ));
                            }
                            if matches!(referenced, TypeEmission::Declaration(d) if matches!(d.kind, TypeKind::Primitive(PrimitiveKind::Binary)))
                                && !(self.runtime.is_lossless()
                                    && matches!(referenced, TypeEmission::Declaration(d) if crate::binary_length_domain(PrimitiveKind::Binary, &d.constraints).is_ok_and(|domain| domain.is_some())))
                            {
                                return Err(unsupported(
                                    &location,
                                    "named Binary repeated element is not qualified".into(),
                                ));
                            }
                            // The emitted declaration must pass its existing named
                            // scalar classifier, including temporal profile constraints.
                            self.support(schema, referenced, world)?;
                            self.record_support(schema, referenced, world)?;
                        }
                        TypeRefTarget::Named(_) => {}
                    }
                }
                Ok(())
            }
            TypeKind::Choice { .. } => {
                let alternatives = effective_choice_alternatives(schema, &declaration.name)
                    .map_err(|error| unsupported(owner, error.to_string()))?;
                let mut keys = std::collections::BTreeSet::new();
                for field in alternatives {
                    let location = format!("{owner}.{}", field.name);
                    if field.cardinality.shape() != OccurrenceShape::RequiredOne {
                        return Err(unsupported(
                            &location,
                            "Choice alternative must be required-single".into(),
                        ));
                    }
                    let Some(namespace) = field.wire_name().namespace_uri else {
                        return Err(ServiceCodecError::UnqualifiedMember { location });
                    };
                    if !keys.insert(oms_json_member_name(namespace, &field.name)) {
                        return Err(unsupported(
                            &location,
                            "duplicate effective Choice JSON key".into(),
                        ));
                    }
                    if field.nillable {
                        return Err(unsupported(&location, "nillable Choice alternative".into()));
                    }
                    if !matches!(
                        field_storage_semantics(schema, field, world)
                            .map_err(|error| unsupported(&location, error.to_string()))?,
                        EffectiveValueMember::Stored(_)
                    ) {
                        return Err(unsupported(&location, "abstract Choice alternative".into()));
                    }
                    match &field.type_ref.target {
                        TypeRefTarget::Primitive(PrimitiveKind::Binary) => {
                            return Err(unsupported(
                                &location,
                                "direct Binary Choice alternative is not qualified".into(),
                            ));
                        }
                        TypeRefTarget::Primitive(
                            PrimitiveKind::Float32 | PrimitiveKind::Float64,
                        ) if self.runtime != AdaCodecRuntime::Portable => {
                            return Err(unsupported(
                                &location,
                                format!(
                                    "direct {:?} Choice alternative is not qualified",
                                    match field.type_ref.target {
                                        TypeRefTarget::Primitive(kind) => kind,
                                        _ => unreachable!(),
                                    }
                                ),
                            ));
                        }
                        TypeRefTarget::Primitive(PrimitiveKind::DateTime) => {
                            return Err(unsupported(
                                &location,
                                "direct DateTime Choice alternative is unsupported".into(),
                            ));
                        }
                        TypeRefTarget::Primitive(PrimitiveKind::Duration) => {
                            return Err(unsupported(
                                &location,
                                "direct Duration Choice alternative is not qualified".into(),
                            ));
                        }
                        TypeRefTarget::Primitive(kind) => {
                            ada_scalar_support(*kind, &field.constraints, false, &location)?
                        }
                        TypeRefTarget::Named(_) if field.constraints != Default::default() => {
                            return Err(unsupported(&location, "field-local named facets".into()));
                        }
                        TypeRefTarget::Named(name) => {
                            let referenced = self.emitted.get(name).copied().ok_or_else(|| {
                                unsupported(&location, "named Choice value is not emitted".into())
                            })?;
                            if self.runtime != AdaCodecRuntime::Portable
                                && matches!(referenced, TypeEmission::Declaration(d) if matches!(d.kind, TypeKind::Primitive(PrimitiveKind::Float32 | PrimitiveKind::Float64)))
                            {
                                return Err(unsupported(
                                    &location,
                                    format!(
                                        "named {:?} Choice alternative is not qualified",
                                        match referenced {
                                            TypeEmission::Declaration(d) => match d.kind {
                                                TypeKind::Primitive(kind) => kind,
                                                _ => unreachable!(),
                                            },
                                            _ => unreachable!(),
                                        }
                                    ),
                                ));
                            }
                            if matches!(referenced, TypeEmission::Declaration(d) if matches!(d.kind, TypeKind::Primitive(PrimitiveKind::DateTime)))
                            {
                                return Err(unsupported(
                                    &location,
                                    "named DateTime Choice alternative is not qualified".into(),
                                ));
                            }
                            if matches!(referenced, TypeEmission::Declaration(d) if matches!(d.kind, TypeKind::Primitive(PrimitiveKind::Duration)))
                            {
                                return Err(unsupported(
                                    &location,
                                    "named Duration Choice alternative is not qualified".into(),
                                ));
                            }
                            if matches!(referenced, TypeEmission::Declaration(d) if matches!(d.kind, TypeKind::Primitive(PrimitiveKind::Binary)))
                            {
                                return Err(unsupported(
                                    &location,
                                    "named Binary Choice alternative is not qualified".into(),
                                ));
                            }
                            self.support(schema, referenced, world)
                                .map_err(|error| unsupported(&location, error.to_string()))?;
                            // Record analysis historically counts local capability.
                            // A Choice must additionally cover every reachable value
                            // without changing Choice-free readiness counts.
                            self.record_support(schema, referenced, world)
                                .map_err(|error| unsupported(&location, error.to_string()))?;
                        }
                    }
                }
                Ok(())
            }
            _ => Err(unsupported(
                owner,
                "alias/list Ada codec is unsupported".into(),
            )),
        }
    }

    fn record_support(
        &mut self,
        schema: &SchemaIr,
        emission: &TypeEmission<'_>,
        world: GenerationWorld,
    ) -> Result<(), ServiceCodecError> {
        if let Some(result) = self.record_values.get(emission.name()) {
            return result.clone();
        }
        self.record_values.insert(
            emission.name().clone(),
            Err(unsupported(
                &emission.name().local_name,
                "cyclic codec dependency".into(),
            )),
        );
        #[cfg(test)]
        ADA_RECORD_VISITS.with(|visits| {
            *visits
                .borrow_mut()
                .entry(emission.name().clone())
                .or_default() += 1;
        });
        let result = self.record_support_uncached(schema, emission, world);
        self.record_values
            .insert(emission.name().clone(), result.clone());
        result
    }

    fn record_support_uncached(
        &mut self,
        schema: &SchemaIr,
        emission: &TypeEmission<'_>,
        world: GenerationWorld,
    ) -> Result<(), ServiceCodecError> {
        let TypeEmission::Declaration(declaration) = emission else {
            return Ok(()); // Already rejected by ada_codec_support.
        };
        if !matches!(declaration.kind, TypeKind::Record { .. }) {
            return Ok(());
        }
        let fields = effective_record_fields(schema, &declaration.name)
            .map_err(|error| unsupported(&declaration.name.local_name, error.to_string()))?;
        for field in fields {
            if let TypeRefTarget::Named(name) = &field.type_ref.target {
                let location = format!("{}.{}", declaration.name.local_name, field.name);
                let referenced = self.emitted.get(name).copied().ok_or_else(|| {
                    unsupported(&location, "named Choice value is not emitted".into())
                })?;
                self.support(schema, referenced, world)?;
                self.record_support(schema, referenced, world)?;
            }
        }
        Ok(())
    }
}

#[cfg(test)]
thread_local! {
    static ADA_CAPABILITY_VISITS: std::cell::RefCell<std::collections::BTreeMap<ams_gra_oms_ir::QualifiedName, usize>> = const { std::cell::RefCell::new(std::collections::BTreeMap::new()) };
    static ADA_RECORD_VISITS: std::cell::RefCell<std::collections::BTreeMap<ams_gra_oms_ir::QualifiedName, usize>> = const { std::cell::RefCell::new(std::collections::BTreeMap::new()) };
}

#[cfg(test)]
mod tests {
    use super::*;
    use ams_gra_oms_ir::{Cardinality, ConstraintSet, QualifiedName, SourceRef, TypeDecl, TypeRef};

    fn source() -> SourceRef {
        SourceRef {
            document: "t.xsd".to_owned(),
            line: None,
        }
    }

    fn field(name: &str, type_ref: TypeRef) -> FieldDecl {
        FieldDecl {
            name: name.to_owned(),
            // Every record() below uses one namespace; tests override this.
            wire_namespace_uri: Some(OAM_NAMESPACE.to_owned()),
            type_ref,
            cardinality: Cardinality::REQUIRED_ONE,
            nillable: false,
            constraints: ConstraintSet::default(),
            documentation: None,
            source: source(),
        }
    }

    fn record(namespace: &str, fields: Vec<FieldDecl>) -> SchemaIr {
        let mut schema = SchemaIr::empty();
        schema.namespaces.push(ams_gra_oms_ir::NamespaceDecl {
            uri: namespace.to_owned(),
            preferred_prefix: None,
        });
        schema.types.push(TypeDecl {
            name: QualifiedName::new(namespace, "P"),
            is_abstract: false,
            base_type: None,
            kind: TypeKind::Record { fields },
            constraints: ConstraintSet::default(),
            documentation: None,
            source: source(),
        });
        schema
    }

    #[test]
    fn cpp_choice_occurrences_share_member_admission_and_fail_closed() {
        let mut schema = record(OAM_NAMESPACE, Vec::new());
        let check = |schema: &SchemaIr| {
            cpp_emission_codec_support(
                schema,
                &TypeEmission::Declaration(&schema.types[0]),
                GenerationWorld::ClosedSchemaSet,
            )
        };
        let alternative = |cardinality| {
            let mut member = field("Value", TypeRef::primitive(PrimitiveKind::Boolean));
            member.cardinality = cardinality;
            member
        };
        for (min, max, expected) in [
            (1, Some(1), None),
            (0, Some(1), None),
            (0, Some(2), None),
            (2, Some(3), None),
            (0, None, None),
            (2, None, None),
            (0, Some(0), Some("unsupported occurrence shape")),
            (3, Some(2), Some("invalid occurrence bounds")),
        ] {
            schema.types[0].kind = TypeKind::Choice {
                alternatives: vec![alternative(Cardinality {
                    min_occurs: min,
                    max_occurs: max,
                })],
            };
            assert_eq!(
                check(&schema).err().map(|e| e.to_string()),
                expected.map(|reason| format!("P.Value: {reason}"))
            );
        }
        let mut member = alternative(Cardinality::OPTIONAL_ONE);
        member.nillable = true;
        schema.types[0].kind = TypeKind::Choice {
            alternatives: vec![member.clone()],
        };
        assert_eq!(
            check(&schema).unwrap_err().to_string(),
            "P.Value: nillable member"
        );
        member.nillable = false;
        schema.types[0].kind = TypeKind::Choice {
            alternatives: vec![member.clone(), member],
        };
        assert!(
            check(&schema)
                .unwrap_err()
                .to_string()
                .contains("InheritedMemberNameCollision")
        );
    }

    #[test]
    fn cpp_time_only_admits_the_exact_named_zulu_profile() {
        use ams_gra_oms_ir::{NumericValue, PatternExpression, WhiteSpacePolicy};

        let zulu = task098_zulu();
        let mut different = zulu.clone();
        different.lexical.pattern_groups[0].alternatives[0] = PatternExpression::xml_schema(".*Z");
        let mut alternatives = zulu.clone();
        alternatives.lexical.pattern_groups[0]
            .alternatives
            .push(PatternExpression::xml_schema(".+Z"));
        let mut groups = zulu.clone();
        groups
            .lexical
            .pattern_groups
            .push(zulu.lexical.pattern_groups[0].clone());
        let mut whitespace = zulu.clone();
        whitespace.lexical.white_space = Some(WhiteSpacePolicy::Collapse);
        let mut bound = zulu.clone();
        bound.min_inclusive = Some(NumericValue::Integer(0));

        let mut schema = record(OAM_NAMESPACE, Vec::new());
        schema.types[0].kind = TypeKind::Primitive(PrimitiveKind::Time);
        for (constraints, supported) in [
            (zulu.clone(), true),
            (ConstraintSet::default(), false),
            (different, false),
            (alternatives, false),
            (groups, false),
            (whitespace, false),
            (bound, false),
        ] {
            schema.types[0].constraints = constraints;
            let result = cpp_emission_codec_support(
                &schema,
                &TypeEmission::Declaration(&schema.types[0]),
                GenerationWorld::ClosedSchemaSet,
            );
            if supported {
                assert_eq!(result, Ok(()));
            } else {
                assert_eq!(
                    result.unwrap_err().to_string(),
                    "P: unsupported temporal declaration: Time"
                );
            }
        }
        let mut direct = field("At", TypeRef::primitive(PrimitiveKind::Time));
        for constraints in [ConstraintSet::default(), zulu] {
            direct.constraints = constraints;
            assert!(matches!(
                cpp_member_support(&schema, &direct, "P.At"),
                Err(ServiceCodecError::UnsupportedPrimitive {
                    kind: PrimitiveKind::Time,
                    ..
                })
            ));
        }
    }

    #[test]
    fn cpp_float32_rejects_field_local_and_non_bound_facets() {
        let ty = PrimitiveKind::Float32;
        let mut member = field("Single", TypeRef::primitive(ty));
        assert!(cpp_member_support(&SchemaIr::empty(), &member, "P.Single").is_ok());
        member.constraints.min_inclusive = Some(ams_gra_oms_ir::NumericValue::Float32(
            ams_gra_oms_ir::Float32Value::from_value(0.0),
        ));
        assert!(
            cpp_member_support(&SchemaIr::empty(), &member, "P.Single")
                .unwrap_err()
                .to_string()
                .contains("field-local constrained direct Float32")
        );

        let mut schema = record(OAM_NAMESPACE, vec![]);
        schema.types[0].kind = TypeKind::Primitive(ty);
        schema.types[0].constraints = member.constraints;
        let check = |schema: &SchemaIr| {
            cpp_emission_codec_support(
                schema,
                &TypeEmission::Declaration(&schema.types[0]),
                GenerationWorld::ClosedSchemaSet,
            )
        };
        assert!(check(&schema).is_ok());
        schema.types[0].constraints.min_length = Some(1);
        assert!(check(&schema).is_err());
    }

    #[test]
    fn cpp_checked_hex_binary_admission_retains_encoding_and_facet_gates() {
        let check_cpp = |schema: &SchemaIr| {
            let world = GenerationWorld::ClosedSchemaSet;
            plan_type_emissions(schema, world)
                .expect("plan")
                .iter()
                .try_for_each(|emission| cpp_emission_codec_support(schema, emission, world))
        };
        let named = |encoding: Option<BinaryLexicalEncoding>, constraints| {
            let mut schema = record(OAM_NAMESPACE, vec![]);
            schema.types[0] = TypeDecl {
                name: QualifiedName::new(OAM_NAMESPACE, "Digest"),
                is_abstract: false,
                base_type: encoding.map(TypeRef::binary),
                kind: TypeKind::Primitive(PrimitiveKind::Binary),
                constraints,
                documentation: None,
                source: source(),
            };
            schema
        };
        let exact = ConstraintSet {
            length: Some(32),
            ..Default::default()
        };
        for constraints in [ConstraintSet::default(), exact.clone()] {
            assert!(
                check_cpp(&named(
                    Some(BinaryLexicalEncoding::HexBinary),
                    constraints.clone(),
                ))
                .is_ok()
            );
            assert!(
                check_cpp(&named(
                    Some(BinaryLexicalEncoding::Base64Binary),
                    constraints.clone(),
                ))
                .is_err()
            );
            assert!(check_cpp(&named(None, constraints)).is_err());
        }
        let mut patterned = exact;
        patterned
            .lexical
            .pattern_groups
            .push(ams_gra_oms_ir::PatternGroup {
                alternatives: vec![ams_gra_oms_ir::PatternExpression::xml_schema("[A-F]+")],
            });
        assert!(check_cpp(&named(Some(BinaryLexicalEncoding::HexBinary), patterned)).is_err());

        let mut direct = field("Data", TypeRef::binary(BinaryLexicalEncoding::HexBinary));
        direct.constraints.length = Some(32);
        assert!(check_cpp(&record(OAM_NAMESPACE, vec![direct])).is_err());
    }

    #[test]
    fn cpp_type_identities_must_be_spellable_and_unambiguous() {
        let base = record(OAM_NAMESPACE, Vec::new()).types.remove(0);
        let named = |namespace: &str, local: &str| {
            let mut declaration = base.clone();
            declaration.name.namespace_uri = namespace.to_owned();
            declaration.name.local_name = local.to_owned();
            declaration
        };
        let check = |descendants: &[&ams_gra_oms_ir::TypeDecl]| {
            cpp_type_identity_support(&crate::AbstractValueProjection {
                declaration: &base,
                concrete_descendants: descendants.to_vec(),
            })
        };
        let first = named(OAM_NAMESPACE, "First");
        let other = named("urn:other", "First");
        let bare = named("", "Bare");
        // The same local name in two namespaces is two identities.
        assert!(check(&[&first, &other]).is_ok());
        for (descendants, expected) in [
            (vec![&first, &first], "ambiguous"),
            (vec![&first, &bare], "no target namespace"),
        ] {
            let error = check(&descendants).expect_err(expected).to_string();
            assert!(error.contains(expected), "{error}");
        }
    }

    fn check(schema: &SchemaIr) -> Result<(), ServiceCodecError> {
        let emissions =
            plan_type_emissions(schema, GenerationWorld::ClosedSchemaSet).expect("plan");
        emissions.iter().try_for_each(|emission| {
            emission_codec_support(schema, emission, GenerationWorld::ClosedSchemaSet)
        })
    }

    #[test]
    fn every_primitive_has_an_explicit_codec_decision() {
        for kind in [
            PrimitiveKind::Boolean,
            PrimitiveKind::SignedInteger,
            PrimitiveKind::UnsignedInteger,
            PrimitiveKind::Float32,
            PrimitiveKind::Float64,
            PrimitiveKind::String,
            PrimitiveKind::DateTime,
            PrimitiveKind::Duration,
        ] {
            let schema = record(OAM_NAMESPACE, vec![field("F", TypeRef::primitive(kind))]);
            assert_eq!(check(&schema), Ok(()), "{kind:?}");
        }
        // Task 052: Binary is decided by provenance, never by the kind.
        let hex = record(
            OAM_NAMESPACE,
            vec![field(
                "F",
                TypeRef::binary(BinaryLexicalEncoding::HexBinary),
            )],
        );
        assert_eq!(check(&hex), Ok(()));
        let binary = record(
            OAM_NAMESPACE,
            vec![field("F", TypeRef::primitive(PrimitiveKind::Binary))],
        );
        assert!(matches!(
            check(&binary),
            Err(ServiceCodecError::UnknownBinaryEncoding { .. })
        ));
        for kind in [PrimitiveKind::Decimal, PrimitiveKind::Time] {
            let schema = record(OAM_NAMESPACE, vec![field("F", TypeRef::primitive(kind))]);
            assert!(
                matches!(check(&schema), Err(ServiceCodecError::UnsupportedPrimitive { kind: k, .. }) if k == kind),
                "{kind:?}"
            );
        }
    }

    #[test]
    fn task093_c3_binary_float32_runtime_matrix() {
        for runtime in [
            AdaCodecRuntime::Portable,
            AdaCodecRuntime::LinuxX86_64Glibc241,
        ] {
            for binary in [false, true] {
                for float32 in [false, true] {
                    let mut fields = vec![];
                    if binary {
                        fields.push(field(
                            "Data",
                            TypeRef::binary(BinaryLexicalEncoding::HexBinary),
                        ));
                    }
                    if float32 {
                        fields.push(field("Number", TypeRef::primitive(PrimitiveKind::Float32)));
                    }
                    let schema = record(OAM_NAMESPACE, fields);
                    let emissions =
                        plan_type_emissions(&schema, GenerationWorld::ClosedSchemaSet).unwrap();
                    let mut analysis = AdaCodecAnalysis::new(&emissions);
                    analysis.runtime = runtime;
                    assert_eq!(
                        analysis
                            .support(&schema, &emissions[0], GenerationWorld::ClosedSchemaSet)
                            .is_ok(),
                        !float32 || runtime != AdaCodecRuntime::Portable,
                        "{runtime:?} binary={binary} float32={float32}"
                    );
                }
            }
            for reference in [
                TypeRef::primitive(PrimitiveKind::Binary),
                TypeRef::binary(BinaryLexicalEncoding::Base64Binary),
            ] {
                let schema = record(OAM_NAMESPACE, vec![field("Data", reference)]);
                let emissions =
                    plan_type_emissions(&schema, GenerationWorld::ClosedSchemaSet).unwrap();
                let mut analysis = AdaCodecAnalysis::new(&emissions);
                analysis.runtime = runtime;
                assert!(
                    analysis
                        .support(&schema, &emissions[0], GenerationWorld::ClosedSchemaSet)
                        .is_err()
                );
            }
            for repeated in [false, true] {
                let mut data = field("Data", TypeRef::binary(BinaryLexicalEncoding::HexBinary));
                if repeated {
                    data.cardinality.max_occurs = Some(2);
                } else {
                    data.constraints.length = Some(2);
                }
                let schema = record(OAM_NAMESPACE, vec![data]);
                let emissions =
                    plan_type_emissions(&schema, GenerationWorld::ClosedSchemaSet).unwrap();
                let mut analysis = AdaCodecAnalysis::new(&emissions);
                analysis.runtime = runtime;
                assert!(
                    analysis
                        .support(&schema, &emissions[0], GenerationWorld::ClosedSchemaSet)
                        .is_err()
                );
            }
        }
    }

    #[test]
    fn task097_float64_profile_is_separate_and_facets_fail_closed() {
        for runtime in [
            AdaCodecRuntime::Portable,
            AdaCodecRuntime::LinuxX86_64Glibc241,
            AdaCodecRuntime::LinuxX86_64Glibc241LosslessV1,
            AdaCodecRuntime::Cpp17CharconvV1,
        ] {
            for kind in [
                PrimitiveKind::Float32,
                PrimitiveKind::Float64,
                PrimitiveKind::Decimal,
            ] {
                for named in [false, true] {
                    let admitted = match kind {
                        PrimitiveKind::Float32 => runtime != AdaCodecRuntime::Portable,
                        PrimitiveKind::Float64 => {
                            matches!(
                                runtime,
                                AdaCodecRuntime::LinuxX86_64Glibc241LosslessV1
                                    | AdaCodecRuntime::Cpp17CharconvV1
                            )
                        }
                        _ => false,
                    };
                    assert_eq!(
                        ada_runtime_scalar_support(
                            kind,
                            &ConstraintSet::default(),
                            named,
                            "P.F",
                            runtime
                        )
                        .is_ok(),
                        admitted
                    );
                    let invalid = ConstraintSet {
                        length: Some(1),
                        ..Default::default()
                    };
                    assert!(
                        ada_runtime_scalar_support(kind, &invalid, named, "P.F", runtime).is_err()
                    );
                }
            }
        }
        for cardinality in [
            Cardinality::REQUIRED_ONE,
            Cardinality {
                min_occurs: 0,
                max_occurs: Some(1),
            },
            Cardinality {
                min_occurs: 0,
                max_occurs: Some(3),
            },
            Cardinality {
                min_occurs: 1,
                max_occurs: None,
            },
        ] {
            let mut f = field("F", TypeRef::primitive(PrimitiveKind::Float64));
            f.cardinality = cardinality;
            let schema = record(OAM_NAMESPACE, vec![f]);
            let emissions = plan_type_emissions(&schema, GenerationWorld::ClosedSchemaSet).unwrap();
            let mut analysis = AdaCodecAnalysis::new(&emissions);
            analysis.runtime = AdaCodecRuntime::LinuxX86_64Glibc241LosslessV1;
            assert!(
                analysis
                    .support(&schema, &emissions[0], GenerationWorld::ClosedSchemaSet)
                    .is_ok()
            );
        }
    }

    /// ADA-OMS-CODEC-001: a codec without floating values stays portable, and
    /// Float32 alone never falls back to the glibc-only Float32 runtime.
    #[test]
    fn ada_oms_codec_001_effective_runtime() {
        use AdaCodecRuntime::{
            Cpp17CharconvV1 as Cpp17, LinuxX86_64Glibc241 as Glibc,
            LinuxX86_64Glibc241LosslessV1 as Lossless, Portable,
        };
        for (float32, float64, lossless, cpp17) in [
            (false, false, Portable, Portable),
            (true, false, Glibc, Cpp17),
            (false, true, Lossless, Cpp17),
            (true, true, Lossless, Cpp17),
        ] {
            let required = AdaCodecFloatingRequirements { float32, float64 };
            assert_eq!(Lossless.effective(required), lossless);
            assert_eq!(Cpp17.effective(required), cpp17);
            // The two older profiles are used as selected.
            assert_eq!(Portable.effective(required), Portable);
            assert_eq!(Glibc.effective(required), Glibc);
        }
    }

    /// CPP-OMS-004: Float64 admits the shared named bounds and unconstrained
    /// direct members. CPP-OMS-010 does not allow mixing widths in the bounds.
    #[test]
    fn cpp_oms_004_float64_admission_boundary() {
        use ams_gra_oms_ir::{Float64Value, NumericValue};
        let f64v = |value: f64| Some(NumericValue::Float64(Float64Value::from_value(value)));
        // An IR the planner itself refuses (e.g. an empty range) is also "not
        // admitted"; either way no codec can be produced.
        let cpp = |schema: &SchemaIr| -> Result<(), ServiceCodecError> {
            let emissions = plan_type_emissions(schema, GenerationWorld::ClosedSchemaSet)
                .map_err(|error| ServiceCodecError::EmissionPlan(error.message))?;
            emissions.iter().try_for_each(|emission| {
                cpp_emission_codec_support(schema, emission, GenerationWorld::ClosedSchemaSet)
            })
        };
        let named = |kind: PrimitiveKind, constraints: ConstraintSet| {
            let mut schema = record(
                OAM_NAMESPACE,
                vec![field(
                    "F",
                    TypeRef::named(QualifiedName::new(OAM_NAMESPACE, "N")),
                )],
            );
            schema.types.push(TypeDecl {
                name: QualifiedName::new(OAM_NAMESPACE, "N"),
                is_abstract: false,
                base_type: None,
                kind: TypeKind::Primitive(kind),
                constraints,
                documentation: None,
                source: source(),
            });
            schema
        };
        let admitted = [
            ConstraintSet::default(),
            ConstraintSet {
                min_inclusive: f64v(-180.0),
                max_inclusive: f64v(180.0),
                ..Default::default()
            },
            ConstraintSet {
                min_exclusive: f64v(0.0),
                ..Default::default()
            },
            ConstraintSet {
                max_exclusive: f64v(1.0),
                ..Default::default()
            },
            ConstraintSet {
                min_inclusive: f64v(-3.5),
                max_exclusive: f64v(3.5),
                ..Default::default()
            },
        ];
        for constraints in admitted {
            assert_eq!(
                cpp(&named(PrimitiveKind::Float64, constraints.clone())),
                Ok(()),
                "{constraints:?}"
            );
            let outcome = cpp(&named(PrimitiveKind::Float32, constraints.clone()));
            assert_eq!(outcome.is_ok(), constraints == ConstraintSet::default());
        }
        for rejected in [
            ConstraintSet {
                length: Some(1),
                ..Default::default()
            },
            ConstraintSet {
                min_inclusive: f64v(2.0),
                max_inclusive: f64v(1.0),
                ..Default::default()
            },
        ] {
            assert!(
                cpp(&named(PrimitiveKind::Float64, rejected.clone())).is_err(),
                "{rejected:?}"
            );
        }
        // Unconstrained direct members in every supported occurrence shape
        // and as required-single Choice alternatives, at both widths.
        for cardinality in [
            Cardinality::REQUIRED_ONE,
            Cardinality {
                min_occurs: 0,
                max_occurs: Some(1),
            },
            Cardinality {
                min_occurs: 0,
                max_occurs: Some(3),
            },
            Cardinality {
                min_occurs: 1,
                max_occurs: None,
            },
        ] {
            for kind in [PrimitiveKind::Float32, PrimitiveKind::Float64] {
                let mut f = field("F", TypeRef::primitive(kind));
                f.cardinality = cardinality;
                assert_eq!(cpp(&record(OAM_NAMESPACE, vec![f])), Ok(()));
            }
        }
        let mut constrained = field("F", TypeRef::primitive(PrimitiveKind::Float64));
        constrained.constraints.min_inclusive = f64v(0.0);
        let failure = cpp(&record(OAM_NAMESPACE, vec![constrained])).unwrap_err();
        assert!(
            failure
                .to_string()
                .contains("field-local constrained direct Float64"),
            "{failure}"
        );
        for kind in [PrimitiveKind::Float32, PrimitiveKind::Float64] {
            let mut choice = record(OAM_NAMESPACE, vec![]);
            choice.types[0].kind = TypeKind::Choice {
                alternatives: vec![field("F", TypeRef::primitive(kind))],
            };
            assert_eq!(cpp(&choice), Ok(()));
        }
    }

    /// CPP-OMS-005: the C++ codec admits exactly the String profiles the
    /// shared classifier recognizes as Task 058 bounded ASCII (every pinned
    /// row, including the zero-length `EmptyType` shape), in every occurrence
    /// shape and as a Choice alternative. Unpinned neighbours never reach the
    /// codec (the shared classifier refuses them).
    #[test]
    fn cpp_oms_005_bounded_ascii_admission_boundary() {
        use ams_gra_oms_ir::{PatternExpression, PatternGroup, WhiteSpacePolicy};
        let cpp = |schema: &SchemaIr| -> Result<(), ServiceCodecError> {
            let emissions = plan_type_emissions(schema, GenerationWorld::ClosedSchemaSet)
                .map_err(|error| ServiceCodecError::EmissionPlan(error.message))?;
            emissions.iter().try_for_each(|emission| {
                cpp_emission_codec_support(schema, emission, GenerationWorld::ClosedSchemaSet)
            })
        };
        let named = |constraints: ConstraintSet, cardinality: Cardinality, choice: bool| {
            let mut member = field("F", TypeRef::named(QualifiedName::new(OAM_NAMESPACE, "N")));
            member.cardinality = cardinality;
            let mut schema = record(OAM_NAMESPACE, vec![member]);
            if choice {
                let TypeKind::Record { fields } = schema.types[0].kind.clone() else {
                    unreachable!()
                };
                schema.types[0].kind = TypeKind::Choice {
                    alternatives: fields,
                };
            }
            schema.types.push(TypeDecl {
                name: QualifiedName::new(OAM_NAMESPACE, "N"),
                is_abstract: false,
                base_type: None,
                kind: TypeKind::Primitive(PrimitiveKind::String),
                constraints,
                documentation: None,
                source: source(),
            });
            schema
        };
        let constrained = |expression: String, length: crate::BoundedAsciiLength| {
            let mut constraints = ConstraintSet::default();
            match length {
                crate::BoundedAsciiLength::Exact(n) => constraints.length = Some(n),
                crate::BoundedAsciiLength::Range {
                    min_length,
                    max_length,
                } => {
                    constraints.min_length = Some(min_length);
                    constraints.max_length = Some(max_length);
                }
            }
            constraints.lexical.pattern_groups = vec![PatternGroup {
                alternatives: vec![PatternExpression::xml_schema(expression)],
            }];
            constraints
        };
        let quantified = |spelling: &str, length: crate::BoundedAsciiLength| match length {
            crate::BoundedAsciiLength::Exact(n) => format!("{spelling}{{{n}}}"),
            crate::BoundedAsciiLength::Range {
                min_length,
                max_length,
            } => format!("{spelling}{{{min_length},{max_length}}}"),
        };
        let shapes = [
            Cardinality::REQUIRED_ONE,
            Cardinality {
                min_occurs: 0,
                max_occurs: Some(1),
            },
            Cardinality {
                min_occurs: 0,
                max_occurs: Some(3),
            },
            Cardinality {
                min_occurs: 1,
                max_occurs: None,
            },
        ];
        let rows = crate::bounded_ascii_profiles();
        assert_eq!(rows.len(), 60, "the pinned Task 058 domain");
        for &(alphabet, spelling, length) in rows {
            let constraints = constrained(quantified(spelling, length), length);
            assert_eq!(
                string_profile(PrimitiveKind::String, &constraints),
                Ok(Some(StringProfile::BoundedAscii { alphabet, length })),
                "{spelling} {length:?}"
            );
            for cardinality in shapes {
                assert_eq!(
                    cpp(&named(constraints.clone(), cardinality, false)),
                    Ok(()),
                    "{spelling} {length:?} {cardinality:?}"
                );
            }
            assert_eq!(
                cpp(&named(constraints, Cardinality::REQUIRED_ONE, true)),
                Ok(()),
                "{spelling} {length:?} as a Choice alternative"
            );
        }

        // Near misses of admitted rows: the shared classifier refuses them, so
        // no carrier exists and the codec analyzer refuses them too.
        let exact = crate::BoundedAsciiLength::Exact;
        let range = |min_length, max_length| crate::BoundedAsciiLength::Range {
            min_length,
            max_length,
        };
        let mut near_misses = vec![
            // AircraftIdentifierType with length 9.
            constrained("[A-Z0-9 ]{9}".into(), exact(9)),
            // An unobserved spelling of an observed member set.
            constrained("[0-9A-Z ]{8}".into(), exact(8)),
            // An observed alphabet with an unobserved bound.
            constrained("[a-zA-Z0-9]{1,21}".into(), range(1, 21)),
            // EmptyType written with minLength/maxLength 0 instead of length 0.
            constrained("[a-zA-Z]{0}".into(), range(0, 0)),
            // Quantifier and facet disagree.
            constrained("[a-zA-Z]{0}".into(), exact(1)),
        ];
        // maxLength only: minLength is never inferred from the quantifier, so
        // this is not bounded ASCII. It is exactly the pinned Task 059
        // structured row `Link16_SpecificTypeModelType`, which CPP-OMS-006
        // admits as structured ASCII (see
        // `cpp_oms_006_structured_ascii_admission_boundary`).
        let mut max_only = constrained("[A-Za-z0-9]{1,4}".into(), range(1, 4));
        max_only.min_length = None;
        assert!(matches!(
            string_profile(PrimitiveKind::String, &max_only),
            Ok(Some(StringProfile::StructuredAscii(_)))
        ));
        assert_eq!(
            cpp(&named(max_only, Cardinality::REQUIRED_ONE, false)),
            Ok(())
        );
        // An explicit whiteSpace facet, even `preserve`.
        let mut white_space = constrained("[a-zA-Z]{0}".into(), exact(0));
        white_space.lexical.white_space = Some(WhiteSpacePolicy::Preserve);
        near_misses.push(white_space);
        for constraints in near_misses {
            assert!(
                !matches!(
                    string_profile(PrimitiveKind::String, &constraints),
                    Ok(Some(StringProfile::BoundedAscii { .. }))
                ),
                "{constraints:?}"
            );
            assert!(
                cpp(&named(
                    constraints.clone(),
                    Cardinality::REQUIRED_ONE,
                    false
                ))
                .is_err(),
                "{constraints:?}"
            );
        }
    }

    /// CPP-OMS-006: the C++ codec admits exactly the String profiles the
    /// shared classifier recognizes as Task 059 structured ASCII (all 27
    /// pinned expression/facet rows), in every occurrence shape and as a
    /// Choice alternative. Unpinned neighbours never classify as structured
    /// ASCII and stay NOT READY. A hand-built `StructuredAscii` profile that
    /// is not one of the pinned rows is refused by the predicate itself.
    #[test]
    fn cpp_oms_006_structured_ascii_admission_boundary() {
        use crate::{
            StructuredAsciiFacets, StructuredAsciiProfile, StructuredAsciiRepetition,
            StructuredAsciiSegment,
        };
        use ams_gra_oms_ir::{PatternExpression, PatternGroup, WhiteSpacePolicy};
        let cpp = |schema: &SchemaIr| -> Result<(), ServiceCodecError> {
            let emissions = plan_type_emissions(schema, GenerationWorld::ClosedSchemaSet)
                .map_err(|error| ServiceCodecError::EmissionPlan(error.message))?;
            emissions.iter().try_for_each(|emission| {
                cpp_emission_codec_support(schema, emission, GenerationWorld::ClosedSchemaSet)
            })
        };
        let named = |constraints: ConstraintSet, cardinality: Cardinality, choice: bool| {
            let mut member = field("F", TypeRef::named(QualifiedName::new(OAM_NAMESPACE, "N")));
            member.cardinality = cardinality;
            let mut schema = record(OAM_NAMESPACE, vec![member]);
            if choice {
                let TypeKind::Record { fields } = schema.types[0].kind.clone() else {
                    unreachable!()
                };
                schema.types[0].kind = TypeKind::Choice {
                    alternatives: fields,
                };
            }
            schema.types.push(TypeDecl {
                name: QualifiedName::new(OAM_NAMESPACE, "N"),
                is_abstract: false,
                base_type: None,
                kind: TypeKind::Primitive(PrimitiveKind::String),
                constraints,
                documentation: None,
                source: source(),
            });
            schema
        };
        let constrained = |expressions: &[&str], facets: StructuredAsciiFacets| {
            let mut constraints = ConstraintSet::default();
            match facets {
                StructuredAsciiFacets::Exact(n) => constraints.length = Some(n),
                StructuredAsciiFacets::Range(min, max) => {
                    constraints.min_length = Some(min);
                    constraints.max_length = Some(max);
                }
                StructuredAsciiFacets::Max(max) => constraints.max_length = Some(max),
            }
            constraints.lexical.pattern_groups = vec![PatternGroup {
                alternatives: expressions
                    .iter()
                    .map(|e| PatternExpression::xml_schema(*e))
                    .collect(),
            }];
            constraints
        };
        let shapes = [
            Cardinality::REQUIRED_ONE,
            Cardinality {
                min_occurs: 0,
                max_occurs: Some(1),
            },
            Cardinality {
                min_occurs: 0,
                max_occurs: Some(3),
            },
            Cardinality {
                min_occurs: 1,
                max_occurs: None,
            },
        ];
        let rows = crate::structured_ascii_profiles();
        assert_eq!(rows.len(), 27, "the pinned Task 059 domain");
        for &(expression, row) in rows {
            let constraints = constrained(&[expression], row.facets);
            assert_eq!(
                string_profile(PrimitiveKind::String, &constraints),
                Ok(Some(StringProfile::StructuredAscii(row))),
                "{expression}"
            );
            assert!(cpp_codec_admits_string_profile(
                &StringProfile::StructuredAscii(row)
            ));
            for cardinality in shapes {
                assert_eq!(
                    cpp(&named(constraints.clone(), cardinality, false)),
                    Ok(()),
                    "{expression} {cardinality:?}"
                );
            }
            assert_eq!(
                cpp(&named(constraints, Cardinality::REQUIRED_ONE, true)),
                Ok(()),
                "{expression} as a Choice alternative"
            );
        }

        // Near misses of admitted rows: the shared classifier refuses them as
        // structured ASCII, so the codec analyzer refuses them too.
        let file_name = r"[a-zA-Z0-9_\-]+\.[a-zA-Z0-9_\.\-]+";
        let mut near_misses = vec![
            // FileNameType with an unobserved maxLength.
            constrained(&[file_name], StructuredAsciiFacets::Range(1, 256)),
            // FileNameType with only maxLength (minLength is never inferred).
            constrained(&[file_name], StructuredAsciiFacets::Max(255)),
            // IMO_NumberType with the wrong length.
            constrained(&["IMO[0-9]{7}"], StructuredAsciiFacets::Exact(11)),
            // An unobserved prefix.
            constrained(&["IMX[0-9]{7}"], StructuredAsciiFacets::Exact(10)),
            // AO_PRF_CodeType with a widened range: the length-guided prefix
            // is only sound for exactly 3..4.
            constrained(&["1?[1-7][1-8]{2}"], StructuredAsciiFacets::Range(3, 5)),
            constrained(&["1?[1-7][1-8]{2}"], StructuredAsciiFacets::Max(4)),
            // A similar optional overlap that was never pinned.
            constrained(&["2?[1-7][1-8]{2}"], StructuredAsciiFacets::Range(3, 4)),
            // The pinned expression split across two alternatives.
            constrained(
                &["IMO[0-9]{7}", "IMO[0-9]{7}"],
                StructuredAsciiFacets::Exact(10),
            ),
        ];
        let mut white_space = constrained(&["IMO[0-9]{7}"], StructuredAsciiFacets::Exact(10));
        white_space.lexical.white_space = Some(WhiteSpacePolicy::Preserve);
        near_misses.push(white_space);
        for constraints in near_misses {
            assert!(
                !matches!(
                    string_profile(PrimitiveKind::String, &constraints),
                    Ok(Some(StringProfile::StructuredAscii(_)))
                ),
                "{constraints:?}"
            );
            assert!(
                cpp(&named(
                    constraints.clone(),
                    Cardinality::REQUIRED_ONE,
                    false
                ))
                .is_err(),
                "{constraints:?}"
            );
        }

        // A StructuredAscii value the classifier never produces is refused by
        // the shared predicate (and therefore by the C++ renderer's check).
        static WIDENED: &[StructuredAsciiSegment] = &[
            StructuredAsciiSegment::Literal("IMO"),
            StructuredAsciiSegment::Class(
                crate::StructuredAsciiAlphabet::Existing(crate::BoundedAsciiAlphabet::Digits),
                StructuredAsciiRepetition::OneOrMore,
            ),
        ];
        let forged = StructuredAsciiProfile {
            segments: WIDENED,
            facets: StructuredAsciiFacets::Exact(10),
        };
        assert!(!rows.iter().any(|(_, row)| *row == forged));
        assert!(!cpp_codec_admits_string_profile(
            &StringProfile::StructuredAscii(forged)
        ));
        let (_, imo) = rows
            .iter()
            .find(|(expression, _)| *expression == "IMO[0-9]{7}")
            .unwrap();
        let wrong_facets = StructuredAsciiProfile {
            segments: imo.segments,
            facets: StructuredAsciiFacets::Exact(11),
        };
        assert!(!cpp_codec_admits_string_profile(
            &StringProfile::StructuredAscii(wrong_facets)
        ));
    }

    /// CPP-OMS-016: the C++ codec admits exactly the three Unicode 3.1 rows of
    /// the shared classifier, in every occurrence shape and as a Choice
    /// alternative. A neighbouring facet set is not a row and stays NOT READY.
    #[test]
    fn cpp_oms_016_unicode31_admission_boundary() {
        use ams_gra_oms_ir::WhiteSpacePolicy;

        let cpp = |schema: &SchemaIr| -> Result<(), ServiceCodecError> {
            let emissions = plan_type_emissions(schema, GenerationWorld::ClosedSchemaSet)
                .map_err(|error| ServiceCodecError::EmissionPlan(error.message))?;
            for emission in emissions
                .iter()
                .filter(|item| item.emits_own_top_level_name())
            {
                cpp_emission_codec_support(schema, emission, GenerationWorld::ClosedSchemaSet)?;
            }
            Ok(())
        };
        let named = |constraints: ConstraintSet, cardinality: Cardinality, choice: bool| {
            let mut member = field("F", TypeRef::named(QualifiedName::new(OAM_NAMESPACE, "N")));
            member.cardinality = cardinality;
            let mut schema = record(OAM_NAMESPACE, vec![member]);
            if choice {
                let TypeKind::Record { fields } = schema.types[0].kind.clone() else {
                    unreachable!()
                };
                schema.types[0].kind = TypeKind::Choice {
                    alternatives: fields,
                };
            }
            schema.types.push(TypeDecl {
                name: QualifiedName::new(OAM_NAMESPACE, "N"),
                is_abstract: false,
                base_type: None,
                kind: TypeKind::Primitive(PrimitiveKind::String),
                constraints,
                documentation: None,
                source: source(),
            });
            schema
        };
        let occurs = |min_occurs, max_occurs| Cardinality {
            min_occurs,
            max_occurs,
        };
        let shapes = [
            (Cardinality::REQUIRED_ONE, false),
            (Cardinality::OPTIONAL_ONE, false),
            (occurs(0, None), false),
            (occurs(1, Some(3)), false),
            (Cardinality::REQUIRED_ONE, true),
        ];
        for profile in crate::UnicodeStringProfile::ALL {
            assert!(cpp_codec_admits_string_profile(&StringProfile::Unicode(
                profile
            )));
            for (cardinality, choice) in shapes {
                assert_eq!(
                    cpp(&named(profile.constraints(), cardinality, choice)),
                    Ok(()),
                    "{profile:?} {cardinality:?} choice={choice}"
                );
            }
            let mut longer = profile.constraints();
            longer.length = longer.length.map(|length| length + 1);
            let mut bounded = profile.constraints();
            bounded.length = None;
            bounded.min_length = Some(profile.length() as u64);
            bounded.max_length = Some(profile.length() as u64);
            let mut spaced = profile.constraints();
            spaced.lexical.white_space = Some(WhiteSpacePolicy::Collapse);
            let mut narrowed = profile.constraints();
            narrowed.lexical.pattern_groups[0].alternatives.pop();
            for constraints in [longer, bounded, spaced, narrowed] {
                assert!(
                    cpp(&named(
                        constraints.clone(),
                        Cardinality::REQUIRED_ONE,
                        false
                    ))
                    .is_err(),
                    "{constraints:?}"
                );
            }
        }
    }

    #[test]
    fn cpp_oms_009a_checked_address_and_alternating_ascii_admission_boundary() {
        use crate::StructuredAsciiFacets;
        use ams_gra_oms_ir::{PatternExpression, PatternGroup, WhiteSpacePolicy};

        // No UCI declaration name is involved, even in the codec analysis.
        let named_support = |constraints| {
            let schema = record(OAM_NAMESPACE, vec![]);
            let mut declaration = schema.types[0].clone();
            declaration.kind = TypeKind::Primitive(PrimitiveKind::String);
            declaration.constraints = constraints;
            cpp_emission_codec_support(
                &schema,
                &TypeEmission::Declaration(&declaration),
                GenerationWorld::ClosedSchemaSet,
            )
        };
        let rows = crate::alternating_ascii_rows();
        assert_eq!(rows.len(), 16);
        let mut exact_profiles = Vec::new();
        for row in rows {
            let mut constraints = ConstraintSet::default();
            match row.profile.facets {
                StructuredAsciiFacets::Exact(n) => constraints.length = Some(n),
                StructuredAsciiFacets::Range(min, max) => {
                    constraints.min_length = Some(min);
                    constraints.max_length = Some(max);
                }
                StructuredAsciiFacets::Max(_) => panic!("unexpected Task 060 facets"),
            }
            constraints.lexical.pattern_groups = vec![PatternGroup {
                alternatives: row
                    .patterns
                    .iter()
                    .map(|p| PatternExpression::xml_schema(*p))
                    .collect(),
            }];
            let Ok(Some(StringProfile::AlternatingAscii(classified))) =
                string_profile(PrimitiveKind::String, &constraints)
            else {
                panic!("unrecognized row: {:?}", row.patterns);
            };
            assert!(std::ptr::eq(classified, &row.profile));
            assert!(cpp_codec_admits_string_profile(
                &StringProfile::AlternatingAscii(classified)
            ));
            let forged = Box::leak(Box::new(row.profile.clone()));
            assert!(!cpp_codec_admits_string_profile(
                &StringProfile::AlternatingAscii(forged)
            ));
            exact_profiles.push(constraints);
        }
        let ipv6 = crate::ipv6_address_constraints();
        assert_eq!(
            string_profile(PrimitiveKind::String, &ipv6),
            Ok(Some(StringProfile::Ipv6Address))
        );
        exact_profiles.push(ipv6);

        for constraints in exact_profiles {
            assert_eq!(named_support(constraints.clone()), Ok(()));
            let mut altered_pattern = constraints.clone();
            altered_pattern.lexical.pattern_groups[0].alternatives[0]
                .expression
                .push_str("|ZZZ");
            let mut altered_length = constraints.clone();
            if let Some(n) = &mut altered_length.length {
                *n += 100;
            } else {
                *altered_length.max_length.as_mut().unwrap() += 100;
            }
            let mut whitespace = constraints;
            whitespace.lexical.white_space = Some(WhiteSpacePolicy::Collapse);
            for near_miss in [altered_pattern, altered_length, whitespace] {
                assert!(string_profile(PrimitiveKind::String, &near_miss).is_err());
                assert!(named_support(near_miss).is_err());
            }
        }
        let unknown = Box::leak(Box::new(crate::AlternatingAsciiProfile {
            groups: vec![],
            facets: StructuredAsciiFacets::Exact(2),
        }));
        assert!(!cpp_codec_admits_string_profile(
            &StringProfile::AlternatingAscii(unknown)
        ));
        let unconstrained = named_support(ConstraintSet::default()).unwrap_err();
        assert!(
            unconstrained
                .to_string()
                .contains("unconstrained named String")
        );
    }

    #[test]
    fn task095_float32_requires_explicit_runtime_and_rejects_facets() {
        let empty = ConstraintSet::default();
        assert!(
            ada_runtime_scalar_support(
                PrimitiveKind::Float32,
                &empty,
                false,
                "P.F",
                AdaCodecRuntime::Portable
            )
            .is_err()
        );
        for named in [false, true] {
            assert!(
                ada_runtime_scalar_support(
                    PrimitiveKind::Float32,
                    &empty,
                    named,
                    "P.F",
                    AdaCodecRuntime::LinuxX86_64Glibc241
                )
                .is_ok()
            );
            for kind in [PrimitiveKind::Float64, PrimitiveKind::Decimal] {
                assert!(
                    ada_runtime_scalar_support(
                        kind,
                        &empty,
                        named,
                        "P.F",
                        AdaCodecRuntime::LinuxX86_64Glibc241
                    )
                    .is_err()
                );
            }
        }
        let mut restricted = empty;
        restricted.length = Some(1);
        for named in [false, true] {
            assert!(
                ada_runtime_scalar_support(
                    PrimitiveKind::Float32,
                    &restricted,
                    named,
                    "P.F",
                    AdaCodecRuntime::LinuxX86_64Glibc241
                )
                .is_err()
            );
        }
    }

    #[test]
    fn task095_qualified_record_admits_float32_but_direct_choice_does_not() {
        let mut f = field("F", TypeRef::primitive(PrimitiveKind::Float32));
        f.cardinality = Cardinality {
            min_occurs: 0,
            max_occurs: None,
        };
        let schema = record(OAM_NAMESPACE, vec![f]);
        let emissions = plan_type_emissions(&schema, GenerationWorld::ClosedSchemaSet).unwrap();
        let mut analysis = AdaCodecAnalysis::new(&emissions);
        analysis.runtime = AdaCodecRuntime::LinuxX86_64Glibc241;
        assert!(
            analysis
                .support(&schema, &emissions[0], GenerationWorld::ClosedSchemaSet)
                .is_ok()
        );
        assert!(
            ada_codec_support(&schema, &emissions[0], GenerationWorld::ClosedSchemaSet).is_err()
        );
        let mut choice = record(OAM_NAMESPACE, vec![]);
        choice.types[0].kind = TypeKind::Choice {
            alternatives: vec![field("F", TypeRef::primitive(PrimitiveKind::Float32))],
        };
        let emissions = plan_type_emissions(&choice, GenerationWorld::ClosedSchemaSet).unwrap();
        let mut analysis = AdaCodecAnalysis::new(&emissions);
        analysis.runtime = AdaCodecRuntime::LinuxX86_64Glibc241;
        let error = analysis
            .support(&choice, &emissions[0], GenerationWorld::ClosedSchemaSet)
            .unwrap_err();
        assert_eq!(
            error,
            unsupported(
                "P.F",
                "direct Float32 Choice alternative is not qualified".into()
            )
        );
    }

    /// Task 051: one semantic formatter for member keys, one for `$type`;
    /// OAM is bare, anything else is Clark notation, applied literally.
    #[test]
    fn oms_json_names_follow_omsc_spc_013_section_6_1_2() {
        assert_eq!(oms_json_member_name(OAM_NAMESPACE, "Count"), "Count");
        assert_eq!(oms_json_member_name("urn:test", "Count"), "{urn:test}Count");
        assert_eq!(
            oms_json_member_name("https://www.vdl.afrl.af.mil/programs/oam/", "Count"),
            "{https://www.vdl.afrl.af.mil/programs/oam/}Count",
            "only the exact OAM URI is special"
        );
        assert_eq!(oms_json_type_name(OAM_NAMESPACE, "BoxShape"), "BoxShape");
        assert_eq!(
            oms_json_type_name("urn:shape", "BoxShape"),
            "{urn:shape}BoxShape"
        );
    }

    /// Task 051: the blanket non-OAM rejection is gone. A qualified
    /// single-namespace non-OAM Record is ready; an UNQUALIFIED member is not,
    /// whatever its owner's namespace is.
    #[test]
    fn qualified_non_oam_is_ready_and_unqualified_members_fail_closed() {
        let mut member = field("F", TypeRef::primitive(PrimitiveKind::Boolean));
        member.wire_namespace_uri = Some("urn:test".to_owned());
        assert_eq!(check(&record("urn:test", vec![member.clone()])), Ok(()));

        for owner in ["urn:test", OAM_NAMESPACE] {
            member.wire_namespace_uri = None;
            let error = check(&record(owner, vec![member.clone()])).expect_err("unqualified");
            assert_eq!(
                error,
                ServiceCodecError::UnqualifiedMember {
                    location: "P.F".to_owned()
                }
            );
            assert_eq!(
                error.to_string(),
                "P.F has an unqualified local element with no evidenced OMS JSON \
                 member-name mapping"
            );
        }
    }

    /// Choice alternatives use the same member rule.
    #[test]
    fn unqualified_choice_alternative_fails_closed() {
        let mut schema = record("urn:test", Vec::new());
        let mut alternative = field("A", TypeRef::primitive(PrimitiveKind::Boolean));
        alternative.wire_namespace_uri = None;
        schema.types[0].kind = TypeKind::Choice {
            alternatives: vec![alternative],
        };
        assert_eq!(
            check(&schema),
            Err(ServiceCodecError::UnqualifiedMember {
                location: "P.A".to_owned()
            })
        );
    }

    /// Task 052 negative control: semantic Binary WITHOUT lexical provenance
    /// (hand-constructed IR) is valid model IR but the codec fails closed with
    /// a deterministic diagnostic. This is what proves no code path assumes
    /// "Binary means hexBinary".
    #[test]
    fn task052_unknown_binary_provenance_fails_closed() {
        let mut schema = record(
            OAM_NAMESPACE,
            vec![field("Data", TypeRef::primitive(PrimitiveKind::Binary))],
        );
        schema.types[0].name.local_name = "Payload".to_owned();
        assert_eq!(schema.validate(), Ok(()), "legal model IR");
        let error = check(&schema).expect_err("unknown provenance");
        assert_eq!(
            error,
            ServiceCodecError::UnknownBinaryEncoding {
                location: "Payload.Data".to_owned()
            }
        );
        assert_eq!(
            error.to_string(),
            "Payload.Data is Binary but its XSD lexical encoding provenance is unknown"
        );
    }

    /// Task 052: Base64Binary is representable in IR but has no codec
    /// mapping; it must never be routed through hex.
    #[test]
    fn task052_base64_binary_is_not_ready() {
        let schema = record(
            OAM_NAMESPACE,
            vec![field(
                "F",
                TypeRef::binary(BinaryLexicalEncoding::Base64Binary),
            )],
        );
        let error = check(&schema).expect_err("base64");
        assert_eq!(
            error.to_string(),
            "P.F is Binary with XSD lexical encoding base64Binary; the base64Binary \
             codec mapping is not implemented"
        );
    }

    /// Task 052: a named Binary declaration is decided by its own
    /// restriction ancestry: `Hex1 -> Hex0 -> xs:hexBinary` is ready, a
    /// named Binary with no provenance is not.
    #[test]
    fn task052_named_binary_uses_declaration_ancestry() {
        let named_binary = |name: &str, base: Option<TypeRef>| TypeDecl {
            name: QualifiedName::new(OAM_NAMESPACE, name),
            is_abstract: false,
            base_type: base,
            kind: TypeKind::Primitive(PrimitiveKind::Binary),
            constraints: ConstraintSet::default(),
            documentation: None,
            source: source(),
        };
        let mut schema = record(OAM_NAMESPACE, Vec::new());
        schema.types.push(named_binary(
            "Hex0",
            Some(TypeRef::binary(BinaryLexicalEncoding::HexBinary)),
        ));
        schema.types.push(named_binary(
            "Hex1",
            Some(TypeRef::named(QualifiedName::new(OAM_NAMESPACE, "Hex0"))),
        ));
        assert_eq!(check(&schema), Ok(()));
        schema.types.push(named_binary("Opaque", None));
        assert_eq!(
            check(&schema),
            Err(ServiceCodecError::UnknownBinaryEncoding {
                location: "Opaque".to_owned()
            })
        );
    }

    #[test]
    fn nillable_members_fail_closed() {
        let mut nillable = field("F", TypeRef::primitive(PrimitiveKind::Boolean));
        nillable.nillable = true;
        let schema = record(OAM_NAMESPACE, vec![nillable]);
        assert_eq!(
            check(&schema).map_err(|error| error.to_string()),
            Err("P.F: nillable member".to_owned())
        );
    }

    #[test]
    fn task091_duration_uses_only_zero_facet_profiles() {
        use ams_gra_oms_ir::{
            LexicalConstraintSet, NumericValue, PatternExpression, PatternGroup, WhiteSpacePolicy,
        };
        for named in [false, true] {
            assert!(
                ada_scalar_support(
                    PrimitiveKind::Duration,
                    &ConstraintSet::default(),
                    named,
                    "Renamed.Span"
                )
                .is_ok()
            );
            for constraints in [
                ConstraintSet {
                    min_inclusive: Some(NumericValue::Integer(0)),
                    ..Default::default()
                },
                ConstraintSet {
                    max_length: Some(20),
                    ..Default::default()
                },
                ConstraintSet {
                    lexical: LexicalConstraintSet {
                        white_space: Some(WhiteSpacePolicy::Collapse),
                        ..Default::default()
                    },
                    ..Default::default()
                },
                ConstraintSet {
                    lexical: LexicalConstraintSet {
                        pattern_groups: vec![PatternGroup {
                            alternatives: vec![PatternExpression::xml_schema("P.*")],
                        }],
                        ..Default::default()
                    },
                    ..Default::default()
                },
            ] {
                assert!(
                    ada_scalar_support(
                        PrimitiveKind::Duration,
                        &constraints,
                        named,
                        "Renamed.Span"
                    )
                    .is_err()
                );
            }
            for kind in [
                PrimitiveKind::Time,
                PrimitiveKind::Binary,
                PrimitiveKind::Float64,
            ] {
                assert!(ada_scalar_support(kind, &ConstraintSet::default(), named, "P.F").is_err());
            }
        }
    }

    #[test]
    fn task090_ada_datetime_domains_remain_distinct() {
        use ams_gra_oms_ir::{PatternExpression, PatternGroup};
        let empty = ConstraintSet::default();
        let mut zulu = empty.clone();
        zulu.lexical.pattern_groups.push(PatternGroup {
            alternatives: vec![PatternExpression::xml_schema(".+Z")],
        });
        assert!(ada_scalar_support(PrimitiveKind::DateTime, &zulu, true, "Instant").is_ok());
        assert!(ada_scalar_support(PrimitiveKind::DateTime, &empty, false, "P.F").is_ok());
        assert!(ada_scalar_support(PrimitiveKind::DateTime, &empty, true, "Instant").is_err());
        assert!(ada_scalar_support(PrimitiveKind::DateTime, &zulu, false, "P.F").is_err());
        for kind in [
            PrimitiveKind::Time,
            PrimitiveKind::Decimal,
            PrimitiveKind::Float32,
            PrimitiveKind::Float64,
            PrimitiveKind::Binary,
        ] {
            for named in [false, true] {
                assert!(ada_scalar_support(kind, &empty, named, "P.F").is_err());
                // Task 098: exact named TimeZulu is the one admitted neighbour.
                assert_eq!(
                    ada_scalar_support(kind, &zulu, named, "P.F").is_ok(),
                    kind == PrimitiveKind::Time && named,
                    "{kind:?} named={named}"
                );
            }
        }
        zulu.max_length = Some(100);
        assert!(ada_scalar_support(PrimitiveKind::DateTime, &zulu, true, "Instant").is_err());
    }

    fn task098_zulu() -> ConstraintSet {
        let mut zulu = ConstraintSet::default();
        zulu.lexical
            .pattern_groups
            .push(ams_gra_oms_ir::PatternGroup {
                alternatives: vec![ams_gra_oms_ir::PatternExpression::xml_schema(".+Z")],
            });
        zulu
    }

    #[test]
    fn task098_named_time_zulu_is_the_only_admitted_time_profile() {
        use ams_gra_oms_ir::{NumericValue, PatternExpression, PatternGroup, WhiteSpacePolicy};
        let zulu = task098_zulu();
        // Named exact `.+Z` is admitted under every runtime profile.
        for runtime in [
            AdaCodecRuntime::Portable,
            AdaCodecRuntime::LinuxX86_64Glibc241,
            AdaCodecRuntime::LinuxX86_64Glibc241LosslessV1,
        ] {
            assert_eq!(
                ada_runtime_scalar_support(PrimitiveKind::Time, &zulu, true, "Clock", runtime),
                Ok(())
            );
        }
        // Direct xs:time is never admitted, with or without facets.
        for constraints in [ConstraintSet::default(), zulu.clone()] {
            assert_eq!(
                ada_scalar_support(PrimitiveKind::Time, &constraints, false, "P.F")
                    .unwrap_err()
                    .to_string(),
                "P.F: unsupported Ada codec primitive or facets: Time"
            );
        }
        // Every named neighbour fails closed with the shared classifier reason.
        let mut neighbours = vec![ConstraintSet::default()];
        let mut other = zulu.clone();
        other.lexical.pattern_groups[0].alternatives[0] = PatternExpression::xml_schema(".*Z");
        neighbours.push(other);
        let mut two_alternatives = zulu.clone();
        two_alternatives.lexical.pattern_groups[0]
            .alternatives
            .push(PatternExpression::xml_schema(".+Z"));
        neighbours.push(two_alternatives);
        let mut two_groups = zulu.clone();
        two_groups.lexical.pattern_groups.push(PatternGroup {
            alternatives: vec![PatternExpression::xml_schema(".+Z")],
        });
        neighbours.push(two_groups);
        let mut white_space = zulu.clone();
        white_space.lexical.white_space = Some(WhiteSpacePolicy::Collapse);
        neighbours.push(white_space);
        let mut length = zulu.clone();
        length.max_length = Some(20);
        neighbours.push(length);
        let mut bound = zulu.clone();
        bound.min_inclusive = Some(NumericValue::Integer(0));
        neighbours.push(bound);
        for constraints in neighbours {
            assert_eq!(
                ada_scalar_support(PrimitiveKind::Time, &constraints, true, "Clock")
                    .unwrap_err()
                    .to_string(),
                "Clock: unsupported temporal declaration: Time",
                "{constraints:?}"
            );
        }
        // Admission is semantic: the UCI spelling `TimeType` is irrelevant.
        assert_eq!(
            ada_scalar_support(PrimitiveKind::Time, &zulu, true, "TimeType"),
            Ok(())
        );
        assert!(
            ada_scalar_support(
                PrimitiveKind::Time,
                &ConstraintSet::default(),
                true,
                "TimeType"
            )
            .is_err()
        );
        // No neighbouring kind borrows the Time admission.
        for kind in [
            PrimitiveKind::Decimal,
            PrimitiveKind::Binary,
            PrimitiveKind::Float32,
            PrimitiveKind::Float64,
            PrimitiveKind::Duration,
        ] {
            assert!(
                ada_scalar_support(kind, &zulu, true, "Clock").is_err(),
                "{kind:?}"
            );
        }
    }

    /// Record `P` with `fields`, a named Time `Clock`, a Choice `Pick` of
    /// {Time: Clock, Text: string} and a Record `Outer` nesting both.
    fn task098_schema(clock: ConstraintSet, fields: Vec<FieldDecl>) -> SchemaIr {
        let named = |local: &str| TypeRef::named(QualifiedName::new(OAM_NAMESPACE, local));
        let mut schema = record(OAM_NAMESPACE, fields);
        let declaration = |name: &str, kind: TypeKind, constraints: ConstraintSet| TypeDecl {
            name: QualifiedName::new(OAM_NAMESPACE, name),
            is_abstract: false,
            base_type: None,
            kind,
            constraints,
            documentation: None,
            source: source(),
        };
        let mut clock = declaration("Clock", TypeKind::Primitive(PrimitiveKind::Time), clock);
        clock.base_type = Some(TypeRef::primitive(PrimitiveKind::Time));
        schema.types.push(clock);
        schema.types.push(declaration(
            "Pick",
            TypeKind::Choice {
                alternatives: vec![
                    field("Time", named("Clock")),
                    field("Text", TypeRef::primitive(PrimitiveKind::String)),
                ],
            },
            ConstraintSet::default(),
        ));
        schema.types.push(declaration(
            "Outer",
            TypeKind::Record {
                fields: vec![
                    field("Inner", named("P")),
                    field("Selection", named("Pick")),
                ],
            },
            ConstraintSet::default(),
        ));
        schema
    }

    fn task098_support(schema: &SchemaIr, owner: &str) -> Result<(), ServiceCodecError> {
        let emissions = plan_type_emissions(schema, GenerationWorld::ClosedSchemaSet).unwrap();
        let mut analysis = AdaCodecAnalysis::new(&emissions);
        let emission = emissions
            .iter()
            .find(|emission| emission.name().local_name == owner)
            .unwrap();
        analysis.support(schema, emission, GenerationWorld::ClosedSchemaSet)?;
        analysis.record_support(schema, emission, GenerationWorld::ClosedSchemaSet)
    }

    #[test]
    fn task098_named_time_composes_through_records_choices_and_repetition() {
        let clock = || TypeRef::named(QualifiedName::new(OAM_NAMESPACE, "Clock"));
        let member = |name: &str, min_occurs: u64, max_occurs: Option<u64>| {
            let mut member = field(name, clock());
            member.cardinality = Cardinality {
                min_occurs,
                max_occurs,
            };
            member
        };
        let fields = vec![
            member("Required", 1, Some(1)),
            member("Optional", 0, Some(1)),
            member("Bounded", 0, Some(3)),
            member("Unbounded", 0, None),
            member("Positive", 2, None),
        ];
        let schema = task098_schema(task098_zulu(), fields.clone());
        for owner in ["Clock", "P", "Pick", "Outer"] {
            assert_eq!(task098_support(&schema, owner), Ok(()), "{owner}");
        }

        // Unsupported named Time fails closed in every composition, attributed
        // to the rejected declaration (and the Choice alternative that uses it).
        let rejected = task098_schema(ConstraintSet::default(), fields.clone());
        let reason = "Clock: unsupported temporal declaration: Time";
        for owner in ["Clock", "P", "Outer"] {
            assert_eq!(
                task098_support(&rejected, owner).unwrap_err().to_string(),
                reason,
                "{owner}"
            );
        }
        assert_eq!(
            task098_support(&rejected, "Pick").unwrap_err().to_string(),
            format!("Pick.Time: {reason}")
        );
        // Single required/optional members reach the declaration via the
        // Record-value closure, not only via repetition.
        let single = task098_schema(ConstraintSet::default(), fields[..2].to_vec());
        assert_eq!(
            task098_support(&single, "P").unwrap_err().to_string(),
            reason
        );

        // Field-local facets on a named Time reference are not silently merged.
        let mut local = fields.clone();
        local[0].constraints = task098_zulu();
        assert_eq!(
            task098_support(&task098_schema(task098_zulu(), local), "P")
                .unwrap_err()
                .to_string(),
            "P.Required: field-local named facets"
        );

        // Direct xs:time stays rejected as a member and as a Choice alternative.
        for (min_occurs, max_occurs) in [(1, Some(1)), (0, Some(1)), (0, Some(3)), (0, None)] {
            let mut direct = field("When", TypeRef::primitive(PrimitiveKind::Time));
            direct.cardinality = Cardinality {
                min_occurs,
                max_occurs,
            };
            assert_eq!(
                task098_support(&task098_schema(task098_zulu(), vec![direct]), "P")
                    .unwrap_err()
                    .to_string(),
                "P.When: unsupported Ada codec primitive or facets: Time"
            );
        }
        let mut direct_choice = schema.clone();
        let TypeKind::Choice { alternatives } = &mut direct_choice.types[2].kind else {
            unreachable!()
        };
        alternatives[0].type_ref = TypeRef::primitive(PrimitiveKind::Time);
        assert_eq!(
            task098_support(&direct_choice, "Pick")
                .unwrap_err()
                .to_string(),
            "Pick.Time: unsupported Ada codec primitive or facets: Time"
        );
    }

    #[test]
    fn task090r_direct_datetime_contexts_fail_closed() {
        for max_occurs in [Some(3), None] {
            let mut member = field("Dates", TypeRef::primitive(PrimitiveKind::DateTime));
            member.cardinality = Cardinality {
                min_occurs: 0,
                max_occurs,
            };
            let schema = record(OAM_NAMESPACE, vec![member.clone()]);
            assert!(
                ada_codec_support(
                    &schema,
                    &TypeEmission::Declaration(&schema.types[0]),
                    GenerationWorld::ClosedSchemaSet,
                )
                .is_ok()
            );
            // Preserve the rejection purpose with an unsupported neighboring
            // direct temporal profile, not the now-qualified repeated shape.
            member.constraints.max_length = Some(100);
            let schema = record(OAM_NAMESPACE, vec![member]);
            assert!(
                ada_codec_support(
                    &schema,
                    &TypeEmission::Declaration(&schema.types[0]),
                    GenerationWorld::ClosedSchemaSet,
                )
                .is_err()
            );
        }
        let mut schema = record(OAM_NAMESPACE, Vec::new());
        schema.types[0].kind = TypeKind::Choice {
            alternatives: vec![field("Date", TypeRef::primitive(PrimitiveKind::DateTime))],
        };
        assert_eq!(
            ada_codec_support(
                &schema,
                &TypeEmission::Declaration(&schema.types[0]),
                GenerationWorld::ClosedSchemaSet,
            )
            .unwrap_err()
            .to_string(),
            "P.Date: direct DateTime Choice alternative is unsupported"
        );
    }

    #[test]
    fn task090r_datetime_helper_uses_case_insensitive_fixed_name_reservation() {
        let names: std::collections::BTreeSet<_> = ADA_CODEC_FIXED_NAMES
            .iter()
            .map(|name| name.to_ascii_lowercase())
            .collect();
        for spelling in ["Scalar_Date_Time", "SCALAR_DATE_TIME", "scalar_date_time"] {
            assert!(names.contains(&spelling.to_ascii_lowercase()));
        }
        assert_eq!(names.len(), ADA_CODEC_FIXED_NAMES.len());
    }

    #[test]
    fn task093_binary_provenance_and_context_fail_closed() {
        for encoding in [
            None,
            Some(BinaryLexicalEncoding::Base64Binary),
            Some(BinaryLexicalEncoding::HexBinary),
        ] {
            for optional in [false, true] {
                let mut reference = TypeRef::primitive(PrimitiveKind::Binary);
                reference.binary_encoding = encoding;
                let mut member = field("Data", reference);
                if optional {
                    member.cardinality.min_occurs = 0;
                }
                let mut schema = record(OAM_NAMESPACE, vec![member]);
                let support = |schema: &SchemaIr| {
                    ada_codec_support(
                        schema,
                        &TypeEmission::Declaration(&schema.types[0]),
                        GenerationWorld::ClosedSchemaSet,
                    )
                };
                assert_eq!(
                    support(&schema).is_ok(),
                    encoding == Some(BinaryLexicalEncoding::HexBinary)
                );
                match encoding {
                    None => assert_eq!(
                        support(&schema).unwrap_err().to_string(),
                        "P.Data is Binary but its XSD lexical encoding provenance is unknown"
                    ),
                    Some(BinaryLexicalEncoding::Base64Binary) => assert!(matches!(
                        support(&schema),
                        Err(ServiceCodecError::UnsupportedBinaryEncoding { .. })
                    )),
                    Some(BinaryLexicalEncoding::HexBinary) => {}
                }
                if let TypeKind::Record { fields } = &mut schema.types[0].kind {
                    fields[0].cardinality.max_occurs = None;
                }
                assert_eq!(
                    support(&schema).unwrap_err().to_string(),
                    "P.Data: direct Binary repeated element is not qualified"
                );
                if let TypeKind::Record { fields } = &mut schema.types[0].kind {
                    fields[0].cardinality.max_occurs = Some(1);
                    fields[0].constraints.length = Some(2);
                }
                assert_eq!(
                    support(&schema).unwrap_err().to_string(),
                    "P.Data: field-local Binary facets are unsupported"
                );
            }
        }
    }

    #[test]
    fn task093_named_binary_uses_own_provenance_and_domain() {
        let mut schema = record(OAM_NAMESPACE, vec![]);
        schema.types[0].kind = TypeKind::Primitive(PrimitiveKind::Binary);
        let support = |schema: &SchemaIr| {
            ada_codec_support(
                schema,
                &TypeEmission::Declaration(&schema.types[0]),
                GenerationWorld::ClosedSchemaSet,
            )
        };
        assert!(support(&schema).is_err());
        schema.types[0].base_type = Some(TypeRef::binary(BinaryLexicalEncoding::Base64Binary));
        assert!(support(&schema).is_err());
        schema.types[0].base_type = Some(TypeRef::binary(BinaryLexicalEncoding::HexBinary));
        assert!(support(&schema).is_ok());
        schema.types[0].constraints.length = Some(0);
        assert!(support(&schema).is_ok());
        schema.types[0].constraints.length = None;
        schema.types[0].constraints.min_length = Some(1);
        schema.types[0].constraints.max_length = Some(4);
        assert!(support(&schema).is_ok());
        schema.types[0]
            .constraints
            .lexical
            .pattern_groups
            .push(ams_gra_oms_ir::PatternGroup {
                alternatives: vec![ams_gra_oms_ir::PatternExpression::xml_schema("[0-9A-F]*")],
            });
        assert_eq!(
            support(&schema).unwrap_err().to_string(),
            "P: Binary pattern constraints"
        );
        schema.types[0].constraints.lexical.pattern_groups.clear();
        schema.types[0].constraints.lexical.white_space =
            Some(ams_gra_oms_ir::WhiteSpacePolicy::Preserve);
        assert!(support(&schema).is_err());
    }

    #[test]
    fn task093_combined_choice_temporal_binary_boundaries() {
        for outer_max in [Some(3), None] {
            let mut schema = record(
                OAM_NAMESPACE,
                vec![
                    field("Data", TypeRef::binary(BinaryLexicalEncoding::HexBinary)),
                    field("Dates", TypeRef::primitive(PrimitiveKind::DateTime)),
                    field(
                        "Spans",
                        TypeRef::named(QualifiedName::new(OAM_NAMESPACE, "Span")),
                    ),
                ],
            );
            schema.types[0].name = QualifiedName::new(OAM_NAMESPACE, "Details");
            let TypeKind::Record { fields } = &mut schema.types[0].kind else {
                unreachable!()
            };
            fields[1].cardinality.max_occurs = Some(3);
            fields[2].cardinality.max_occurs = None;
            let mut span = schema.types[0].clone();
            span.name = QualifiedName::new(OAM_NAMESPACE, "Span");
            span.kind = TypeKind::Primitive(PrimitiveKind::Duration);
            schema.types.push(span);
            let mut choice = schema.types[0].clone();
            choice.name = QualifiedName::new(OAM_NAMESPACE, "Selection");
            choice.kind = TypeKind::Choice {
                alternatives: vec![field(
                    "Nested",
                    TypeRef::named(schema.types[0].name.clone()),
                )],
            };
            schema.types.push(choice);
            let mut picks = field("Picks", TypeRef::named(schema.types[2].name.clone()));
            picks.cardinality.max_occurs = outer_max;
            let mut parent = record(OAM_NAMESPACE, vec![picks]).types.remove(0);
            parent.name = QualifiedName::new(OAM_NAMESPACE, "Combined");
            schema.types.push(parent);
            let support = |schema: &SchemaIr| {
                let emissions =
                    plan_type_emissions(schema, GenerationWorld::ClosedSchemaSet).unwrap();
                let mut analysis = AdaCodecAnalysis::new(&emissions);
                let parent = emissions.iter().find(|emission| {
                    matches!(emission, TypeEmission::Declaration(d) if d.name.local_name == "Combined")
                }).unwrap();
                analysis.support(schema, parent, GenerationWorld::ClosedSchemaSet)
            };
            assert!(support(&schema).is_ok());
            let TypeKind::Record { fields } = &mut schema.types[0].kind else {
                unreachable!()
            };
            fields[0].cardinality.max_occurs = Some(2);
            assert_eq!(
                support(&schema).unwrap_err().to_string(),
                "Selection.Nested: Details.Data: direct Binary repeated element is not qualified"
            );
            let TypeKind::Record { fields } = &mut schema.types[0].kind else {
                unreachable!()
            };
            fields[0].cardinality.max_occurs = Some(1);
            let TypeKind::Choice { alternatives } = &mut schema.types[2].kind else {
                unreachable!()
            };
            alternatives[0].type_ref = TypeRef::binary(BinaryLexicalEncoding::HexBinary);
            assert_eq!(
                support(&schema).unwrap_err().to_string(),
                "Selection.Nested: direct Binary Choice alternative is not qualified"
            );
        }
    }

    #[test]
    fn task093_binary_helpers_are_case_insensitively_reserved() {
        for name in ["Encode_Hex_Binary", "Decode_Hex_Binary"] {
            assert!(
                ADA_CODEC_FIXED_NAMES
                    .iter()
                    .any(|reserved| reserved.eq_ignore_ascii_case(name))
            );
        }
    }

    #[test]
    fn task088_shared_dependency_dag_has_bounded_capability_visits() {
        let mut schema = record(
            OAM_NAMESPACE,
            vec![field("Text", TypeRef::primitive(PrimitiveKind::String))],
        );
        schema.types[0].name = QualifiedName::new(OAM_NAMESPACE, "Layer0");
        for layer in 1..=8 {
            let mut declaration = schema.types[0].clone();
            declaration.name = QualifiedName::new(OAM_NAMESPACE, format!("Layer{layer}"));
            declaration.kind = TypeKind::Record {
                fields: vec![
                    field(
                        "Left",
                        TypeRef::named(QualifiedName::new(
                            OAM_NAMESPACE,
                            format!("Layer{}", layer - 1),
                        )),
                    ),
                    field(
                        "Right",
                        TypeRef::named(QualifiedName::new(
                            OAM_NAMESPACE,
                            format!("Layer{}", layer - 1),
                        )),
                    ),
                ],
            };
            schema.types.push(declaration);
        }
        let mut choice = schema.types[0].clone();
        choice.name = QualifiedName::new(OAM_NAMESPACE, "Selection");
        choice.kind = TypeKind::Choice {
            alternatives: vec![field(
                "Value",
                TypeRef::named(QualifiedName::new(OAM_NAMESPACE, "Layer8")),
            )],
        };
        schema.types.push(choice);
        let emissions = plan_type_emissions(&schema, GenerationWorld::ClosedSchemaSet)
            .expect("valid acyclic shared DAG");
        assert_eq!(emissions.len(), 10);
        ADA_CAPABILITY_VISITS.with(|visits| visits.borrow_mut().clear());
        ADA_RECORD_VISITS.with(|visits| visits.borrow_mut().clear());
        assert!(
            ada_codec_support(
                &schema,
                emissions.last().unwrap(),
                GenerationWorld::ClosedSchemaSet
            )
            .is_ok()
        );
        ADA_CAPABILITY_VISITS.with(|visits| {
            let visits = visits.borrow();
            println!(
                "TASK088_DAG declarations={} evaluations={} leaf_evaluations={}",
                emissions.len(),
                visits.values().sum::<usize>(),
                visits[&schema.types[0].name]
            );
            assert_eq!(visits.values().sum::<usize>(), 10);
            assert_eq!(visits[&schema.types[0].name], 1);
        });
        ADA_RECORD_VISITS.with(|visits| {
            assert_eq!(visits.borrow().values().sum::<usize>(), 9);
            assert!(visits.borrow().values().all(|count| *count == 1));
        });
        // Exercise the shared context used by the production top-level scan,
        // including a cache primed by the Choice before scanning its children.
        let mut analysis = AdaCodecAnalysis::new(&emissions);
        ADA_CAPABILITY_VISITS.with(|visits| visits.borrow_mut().clear());
        for emission in emissions.iter().rev().chain(emissions.iter()) {
            assert!(
                analysis
                    .support(&schema, emission, GenerationWorld::ClosedSchemaSet)
                    .is_ok()
            );
        }
        ADA_CAPABILITY_VISITS.with(|visits| {
            assert_eq!(visits.borrow().values().sum::<usize>(), emissions.len());
        });
    }

    #[test]
    fn task088_shared_nested_record_choice_dependencies_fail_closed() {
        let mut schema = record(
            OAM_NAMESPACE,
            vec![field("Bad", TypeRef::primitive(PrimitiveKind::Float64))],
        );
        schema.types[0].name = QualifiedName::new(OAM_NAMESPACE, "Leaf");
        let mut nested = schema.types[0].clone();
        nested.name = QualifiedName::new(OAM_NAMESPACE, "NestedChoice");
        nested.kind = TypeKind::Choice {
            alternatives: vec![field(
                "Selected",
                TypeRef::named(schema.types[0].name.clone()),
            )],
        };
        schema.types.push(nested);
        let mut parent = schema.types[0].clone();
        parent.name = QualifiedName::new(OAM_NAMESPACE, "Parent");
        parent.kind = TypeKind::Record {
            fields: vec![field("Pick", TypeRef::named(schema.types[1].name.clone()))],
        };
        schema.types.push(parent);
        for name in ["FirstChoice", "SecondChoice"] {
            let mut choice = schema.types[1].clone();
            choice.name = QualifiedName::new(OAM_NAMESPACE, name);
            choice.kind = TypeKind::Choice {
                alternatives: vec![field("Value", TypeRef::named(schema.types[2].name.clone()))],
            };
            schema.types.push(choice);
        }
        let emissions = plan_type_emissions(&schema, GenerationWorld::ClosedSchemaSet)
            .expect("nested acyclic DAG");
        let mut analysis = AdaCodecAnalysis::new(&emissions);
        ADA_CAPABILITY_VISITS.with(|visits| visits.borrow_mut().clear());
        for name in ["FirstChoice", "SecondChoice"] {
            let emission = emissions
                .iter()
                .find(|item| item.name().local_name == name)
                .unwrap();
            assert_eq!(
                analysis
                    .support(&schema, emission, GenerationWorld::ClosedSchemaSet)
                    .unwrap_err()
                    .to_string(),
                format!(
                    "{name}.Value: NestedChoice.Selected: Leaf.Bad: unsupported Ada codec primitive or facets: Float64"
                )
            );
        }
        let mut first = None;
        for emission in &emissions {
            if let Err(error) =
                analysis.support(&schema, emission, GenerationWorld::ClosedSchemaSet)
            {
                first.get_or_insert(error);
            }
        }
        assert_eq!(
            first.unwrap().to_string(),
            "Leaf.Bad: unsupported Ada codec primitive or facets: Float64"
        );
        ADA_CAPABILITY_VISITS.with(|visits| {
            assert_eq!(visits.borrow().len(), emissions.len());
            assert!(visits.borrow().values().all(|count| *count == 1));
        });
        let TypeKind::Record { fields } = &mut schema.types[0].kind else {
            unreachable!()
        };
        fields[0].type_ref = TypeRef::primitive(PrimitiveKind::String);
        let emissions = plan_type_emissions(&schema, GenerationWorld::ClosedSchemaSet).unwrap();
        let mut analysis = AdaCodecAnalysis::new(&emissions);
        assert!(emissions.iter().all(|item| {
            analysis
                .support(&schema, item, GenerationWorld::ClosedSchemaSet)
                .is_ok()
        }));
        // Missing and cyclic named dependencies remain planner errors.
        let TypeKind::Record { fields } = &mut schema.types[0].kind else {
            unreachable!()
        };
        fields[0].type_ref = TypeRef::named(QualifiedName::new(OAM_NAMESPACE, "Missing"));
        assert!(plan_type_emissions(&schema, GenerationWorld::ClosedSchemaSet).is_err());
        fields_retarget_cycle(&mut schema);
        assert!(plan_type_emissions(&schema, GenerationWorld::ClosedSchemaSet).is_err());
    }

    fn fields_retarget_cycle(schema: &mut SchemaIr) {
        let TypeKind::Record { fields } = &mut schema.types[0].kind else {
            unreachable!()
        };
        fields[0].type_ref = TypeRef::named(QualifiedName::new(OAM_NAMESPACE, "Parent"));
    }

    #[test]
    fn task088_ada_choice_checks_all_alternatives_and_wire_identity() {
        let mut schema = record(OAM_NAMESPACE, Vec::new());
        let mut alternatives = vec![
            field("Flag", TypeRef::primitive(PrimitiveKind::Boolean)),
            field("Text", TypeRef::primitive(PrimitiveKind::String)),
        ];
        schema.types[0].kind = TypeKind::Choice {
            alternatives: alternatives.clone(),
        };
        let check = |schema: &SchemaIr| {
            ada_codec_support(
                schema,
                &TypeEmission::Declaration(&schema.types[0]),
                GenerationWorld::ClosedSchemaSet,
            )
        };
        assert!(check(&schema).is_ok());
        for cardinality in [
            Cardinality {
                min_occurs: 0,
                max_occurs: Some(1),
            },
            Cardinality {
                min_occurs: 1,
                max_occurs: Some(2),
            },
            Cardinality {
                min_occurs: 1,
                max_occurs: None,
            },
        ] {
            alternatives[1].cardinality = cardinality;
            schema.types[0].kind = TypeKind::Choice {
                alternatives: alternatives.clone(),
            };
            assert_eq!(
                check(&schema).unwrap_err().to_string(),
                "P.Text: Choice alternative must be required-single"
            );
        }
        alternatives[1].cardinality = Cardinality::REQUIRED_ONE;
        alternatives[1].wire_namespace_uri = None;
        schema.types[0].kind = TypeKind::Choice {
            alternatives: alternatives.clone(),
        };
        assert!(matches!(
            check(&schema),
            Err(ServiceCodecError::UnqualifiedMember { .. })
        ));
        alternatives[1].wire_namespace_uri = Some(OAM_NAMESPACE.into());
        alternatives[1].nillable = true;
        schema.types[0].kind = TypeKind::Choice {
            alternatives: alternatives.clone(),
        };
        assert_eq!(
            check(&schema).unwrap_err().to_string(),
            "P.Text: nillable Choice alternative"
        );
        alternatives[1].nillable = false;
        alternatives[1].type_ref = TypeRef::primitive(PrimitiveKind::Float64);
        schema.types[0].kind = TypeKind::Choice {
            alternatives: alternatives.clone(),
        };
        assert!(
            check(&schema)
                .unwrap_err()
                .to_string()
                .starts_with("P.Text:")
        );
        alternatives[1].type_ref = TypeRef::primitive(PrimitiveKind::String);
        alternatives[1].name = "Flag".into();
        schema.types[0].kind = TypeKind::Choice {
            alternatives: alternatives.clone(),
        };
        // Existing structural/model validation may reject duplicate source
        // identifiers before codec wire-key validation; do not loosen it.
        assert!(check(&schema).is_err());
        alternatives[1].wire_namespace_uri = Some("urn:other".into());
        schema.types[0].kind = TypeKind::Choice { alternatives };
        assert!(
            check(&schema).is_err(),
            "model name collision remains unsupported"
        );
        assert_ne!(
            oms_json_member_name(OAM_NAMESPACE, "Flag"),
            oms_json_member_name("urn:other", "Flag")
        );
    }

    #[test]
    fn task088_ada_choice_named_values_require_renderable_closure() {
        let mut schema = record(OAM_NAMESPACE, Vec::new());
        schema.types[0].kind = TypeKind::Choice {
            alternatives: vec![field(
                "Value",
                TypeRef::named(QualifiedName::new(OAM_NAMESPACE, "Missing")),
            )],
        };
        assert!(
            ada_codec_support(
                &schema,
                &TypeEmission::Declaration(&schema.types[0]),
                GenerationWorld::ClosedSchemaSet
            )
            .is_err()
        );
        let mut value = schema.types[0].clone();
        value.name = QualifiedName::new(OAM_NAMESPACE, "ValueType");
        value.kind = TypeKind::Primitive(PrimitiveKind::Float64);
        schema.types.push(value);
        schema.types[0].kind = TypeKind::Choice {
            alternatives: vec![field(
                "Value",
                TypeRef::named(QualifiedName::new(OAM_NAMESPACE, "ValueType")),
            )],
        };
        assert!(
            ada_codec_support(
                &schema,
                &TypeEmission::Declaration(&schema.types[0]),
                GenerationWorld::ClosedSchemaSet
            )
            .unwrap_err()
            .to_string()
            .starts_with("P.Value:")
        );
        schema.types[1].kind = TypeKind::Record { fields: Vec::new() };
        schema.types[1].is_abstract = true;
        assert!(
            ada_codec_support(
                &schema,
                &TypeEmission::Declaration(&schema.types[0]),
                GenerationWorld::ClosedSchemaSet
            )
            .is_err()
        );
        schema.types[1].is_abstract = false;
        assert!(
            ada_codec_support(
                &schema,
                &TypeEmission::Declaration(&schema.types[0]),
                GenerationWorld::ClosedSchemaSet
            )
            .is_ok()
        );
    }

    #[test]
    fn task087b_ada_scalar_domains_and_feature_boundaries() {
        use ams_gra_oms_ir::NumericValue;
        let empty = ConstraintSet::default();
        for kind in [
            PrimitiveKind::Boolean,
            PrimitiveKind::String,
            PrimitiveKind::SignedInteger,
            PrimitiveKind::Duration,
        ] {
            assert!(ada_scalar_support(kind, &empty, false, "P.F").is_ok());
        }
        for kind in [
            PrimitiveKind::UnsignedInteger,
            PrimitiveKind::Float32,
            PrimitiveKind::Float64,
            PrimitiveKind::Decimal,
            PrimitiveKind::Binary,
            PrimitiveKind::Time,
        ] {
            assert!(
                ada_scalar_support(kind, &empty, false, "P.F").is_err(),
                "{kind:?}"
            );
        }
        let mut bounded = ConstraintSet {
            min_inclusive: Some(NumericValue::Integer(0)),
            max_inclusive: Some(NumericValue::Integer(i128::from(i64::MAX))),
            ..Default::default()
        };
        assert!(ada_scalar_support(PrimitiveKind::UnsignedInteger, &bounded, false, "P.F").is_ok());
        bounded.max_inclusive = Some(NumericValue::Integer(i128::from(i64::MAX) + 1));
        assert!(
            ada_scalar_support(PrimitiveKind::UnsignedInteger, &bounded, false, "P.F")
                .unwrap_err()
                .to_string()
                .contains("signed-64")
        );
        bounded.max_inclusive = Some(NumericValue::Integer(i128::from(i64::MAX) + 1));
        assert!(ada_scalar_support(PrimitiveKind::SignedInteger, &bounded, true, "P.F").is_err());
    }

    #[test]
    fn task087b_ada_checks_every_member_not_only_authored_json() {
        let mut schema = record(
            OAM_NAMESPACE,
            vec![
                field("First", TypeRef::primitive(PrimitiveKind::Boolean)),
                field("Second", TypeRef::primitive(PrimitiveKind::Float64)),
            ],
        );
        let emission = TypeEmission::Declaration(&schema.types[0]);
        let error =
            ada_codec_support(&schema, &emission, GenerationWorld::ClosedSchemaSet).unwrap_err();
        assert!(error.to_string().starts_with("P.Second:"));
        let TypeKind::Record { fields } = &mut schema.types[0].kind else {
            unreachable!()
        };
        fields[1].type_ref = TypeRef::primitive(PrimitiveKind::String);
        fields[1].cardinality = Cardinality {
            min_occurs: 0,
            max_occurs: Some(3),
        };
        assert!(
            ada_codec_support(
                &schema,
                &TypeEmission::Declaration(&schema.types[0]),
                GenerationWorld::ClosedSchemaSet,
            )
            .is_ok()
        );
    }

    #[test]
    fn task089_repeated_cardinalities_and_element_boundaries() {
        for cardinality in [
            Cardinality {
                min_occurs: 0,
                max_occurs: Some(3),
            },
            Cardinality {
                min_occurs: 2,
                max_occurs: Some(3),
            },
            Cardinality {
                min_occurs: 2,
                max_occurs: Some(2),
            },
            Cardinality {
                min_occurs: 0,
                max_occurs: None,
            },
            Cardinality {
                min_occurs: 2,
                max_occurs: None,
            },
        ] {
            for kind in [
                PrimitiveKind::String,
                PrimitiveKind::Boolean,
                PrimitiveKind::SignedInteger,
                PrimitiveKind::DateTime,
                PrimitiveKind::Duration,
            ] {
                let mut member = field("Repeated", TypeRef::primitive(kind));
                member.cardinality = cardinality;
                let schema = record(OAM_NAMESPACE, vec![member]);
                assert!(
                    ada_codec_support(
                        &schema,
                        &TypeEmission::Declaration(&schema.types[0]),
                        GenerationWorld::ClosedSchemaSet
                    )
                    .is_ok()
                );
                if matches!(kind, PrimitiveKind::DateTime | PrimitiveKind::Duration) {
                    let mut constrained = field("Repeated", TypeRef::primitive(kind));
                    constrained.cardinality = cardinality;
                    constrained.constraints.max_length = Some(100);
                    let schema = record(OAM_NAMESPACE, vec![constrained]);
                    assert!(
                        ada_codec_support(
                            &schema,
                            &TypeEmission::Declaration(&schema.types[0]),
                            GenerationWorld::ClosedSchemaSet
                        )
                        .is_err(),
                        "{kind:?} must reject local length facets at {cardinality:?}"
                    );
                }
            }
        }
        for cardinality in [
            Cardinality {
                min_occurs: 4,
                max_occurs: Some(3),
            },
            Cardinality {
                min_occurs: 0,
                max_occurs: Some(32_768),
            },
            Cardinality {
                min_occurs: 32_768,
                max_occurs: None,
            },
        ] {
            for kind in [
                PrimitiveKind::String,
                PrimitiveKind::DateTime,
                PrimitiveKind::Duration,
            ] {
                let mut member = field("Repeated", TypeRef::primitive(kind));
                member.cardinality = cardinality;
                let schema = record(OAM_NAMESPACE, vec![member]);
                assert!(
                    ada_codec_support(
                        &schema,
                        &TypeEmission::Declaration(&schema.types[0]),
                        GenerationWorld::ClosedSchemaSet
                    )
                    .is_err(),
                    "{kind:?} must reject invalid cardinality {cardinality:?}"
                );
            }
        }
        for kind in [
            PrimitiveKind::Float32,
            PrimitiveKind::Float64,
            PrimitiveKind::Decimal,
            PrimitiveKind::Time,
            PrimitiveKind::Binary,
            PrimitiveKind::UnsignedInteger,
        ] {
            let mut member = field("Repeated", TypeRef::primitive(kind));
            member.cardinality = Cardinality {
                min_occurs: 0,
                max_occurs: None,
            };
            let schema = record(OAM_NAMESPACE, vec![member]);
            assert!(
                ada_codec_support(
                    &schema,
                    &TypeEmission::Declaration(&schema.types[0]),
                    GenerationWorld::ClosedSchemaSet
                )
                .is_err()
            );
        }
    }

    #[test]
    fn task089r_shared_repeated_record_dependencies_are_cached() {
        for malformed in [false, true] {
            let mut schema = record(
                OAM_NAMESPACE,
                vec![field(
                    "Value",
                    TypeRef::primitive(if malformed {
                        PrimitiveKind::Float64
                    } else {
                        PrimitiveKind::String
                    }),
                )],
            );
            schema.types[0].name = QualifiedName::new(OAM_NAMESPACE, "Leaf");
            for level in 0..18 {
                let previous = schema.types.last().unwrap().name.clone();
                let mut members = Vec::new();
                for name in ["Left", "Right"] {
                    let mut member = field(name, TypeRef::named(previous.clone()));
                    member.cardinality = Cardinality {
                        min_occurs: 0,
                        max_occurs: Some(3),
                    };
                    members.push(member);
                }
                let mut parent = record(OAM_NAMESPACE, members).types.remove(0);
                parent.name = QualifiedName::new(OAM_NAMESPACE, format!("Level{level}"));
                schema.types.push(parent);
            }
            let emissions = plan_type_emissions(&schema, GenerationWorld::ClosedSchemaSet).unwrap();
            let mut analysis = AdaCodecAnalysis::new(&emissions);
            ADA_CAPABILITY_VISITS.with(|visits| visits.borrow_mut().clear());
            ADA_RECORD_VISITS.with(|visits| visits.borrow_mut().clear());
            for emission in emissions.iter().rev().chain(emissions.iter()) {
                let result = analysis.support(&schema, emission, GenerationWorld::ClosedSchemaSet);
                assert_eq!(result.is_err(), malformed);
                if let Err(error) = result {
                    assert!(error.to_string().contains("Leaf.Value"));
                }
            }
            ADA_CAPABILITY_VISITS.with(|visits| {
                assert_eq!(visits.borrow().len(), emissions.len());
                assert!(visits.borrow().values().all(|count| *count == 1));
            });
            ADA_RECORD_VISITS.with(|visits| {
                assert!(visits.borrow().len() <= emissions.len());
                assert!(visits.borrow().values().all(|count| *count == 1));
            });
        }
    }

    #[test]
    fn task092_missing_and_cyclic_repeated_choice_dependencies_fail_closed() {
        let mut schema = record(OAM_NAMESPACE, vec![]);
        let parent = schema.types[0].name.clone();
        let choice_name = QualifiedName::new(OAM_NAMESPACE, "Selection");
        let mut member = field("Items", TypeRef::named(choice_name.clone()));
        member.cardinality.max_occurs = None;
        schema.types[0].kind = TypeKind::Record {
            fields: vec![member],
        };
        let mut choice = schema.types[0].clone();
        choice.name = choice_name;
        choice.kind = TypeKind::Choice {
            alternatives: vec![field("Back", TypeRef::named(parent))],
        };
        schema.types.push(choice);
        assert!(plan_type_emissions(&schema, GenerationWorld::ClosedSchemaSet).is_err());
        // Exercise the analyzer's fail-closed sentinels even if a future caller
        // supplies a hand-built emission list instead of the rejecting planner.
        let emissions: Vec<_> = schema.types.iter().map(TypeEmission::Declaration).collect();
        let mut analysis = AdaCodecAnalysis::new(&emissions);
        let error = analysis
            .support(&schema, &emissions[0], GenerationWorld::ClosedSchemaSet)
            .unwrap_err();
        assert!(error.to_string().contains("cyclic codec dependency"));
        let projected = vec![TypeEmission::Declaration(&schema.types[0])];
        let mut analysis = AdaCodecAnalysis::new(&projected);
        let error = analysis
            .support(&schema, &projected[0], GenerationWorld::ClosedSchemaSet)
            .unwrap_err();
        assert!(
            error
                .to_string()
                .contains("named repeated value is not emitted")
        );
    }

    #[test]
    fn task092_shared_repeated_choice_closure_is_cached() {
        for malformed in [false, true] {
            let mut schema = record(
                OAM_NAMESPACE,
                vec![field(
                    "Value",
                    TypeRef::primitive(if malformed {
                        PrimitiveKind::Float64
                    } else {
                        PrimitiveKind::Boolean
                    }),
                )],
            );
            schema.types[0].name = QualifiedName::new(OAM_NAMESPACE, "Leaf");
            for level in 0..12 {
                let previous = schema.types.last().unwrap().name.clone();
                let mut choice = record(OAM_NAMESPACE, vec![]).types.remove(0);
                choice.name = QualifiedName::new(OAM_NAMESPACE, format!("Choice{level}"));
                choice.kind = TypeKind::Choice {
                    alternatives: vec![field("Selected", TypeRef::named(previous))],
                };
                schema.types.push(choice);
                let name = schema.types.last().unwrap().name.clone();
                let mut members = Vec::new();
                for member_name in ["First", "Second"] {
                    let mut member = field(member_name, TypeRef::named(name.clone()));
                    member.cardinality.max_occurs = None;
                    members.push(member);
                }
                let mut parent = record(OAM_NAMESPACE, members).types.remove(0);
                parent.name = QualifiedName::new(OAM_NAMESPACE, format!("Parent{level}"));
                schema.types.push(parent);
            }
            let emissions = plan_type_emissions(&schema, GenerationWorld::ClosedSchemaSet).unwrap();
            let mut analysis = AdaCodecAnalysis::new(&emissions);
            ADA_CAPABILITY_VISITS.with(|visits| visits.borrow_mut().clear());
            ADA_RECORD_VISITS.with(|visits| visits.borrow_mut().clear());
            for emission in emissions.iter().rev().chain(emissions.iter()) {
                let result = analysis.support(&schema, emission, GenerationWorld::ClosedSchemaSet);
                assert_eq!(result.is_err(), malformed);
                if let Err(error) = result {
                    assert!(error.to_string().contains("Leaf.Value"));
                    assert!(!error.to_string().contains("Second"));
                }
            }
            ADA_CAPABILITY_VISITS.with(|visits| {
                assert_eq!(visits.borrow().len(), emissions.len());
                assert!(visits.borrow().values().all(|count| *count == 1));
            });
            ADA_RECORD_VISITS.with(|visits| {
                assert!(visits.borrow().values().all(|count| *count == 1));
            });
        }
    }

    #[test]
    fn task089_repeated_named_record_checks_complete_closure() {
        let mut schema = record(
            OAM_NAMESPACE,
            vec![field("Bad", TypeRef::primitive(PrimitiveKind::Float64))],
        );
        schema.types[0].name = QualifiedName::new(OAM_NAMESPACE, "Child");
        let mut repeated = field("Children", TypeRef::named(schema.types[0].name.clone()));
        repeated.cardinality = Cardinality {
            min_occurs: 0,
            max_occurs: None,
        };
        let parent = record(OAM_NAMESPACE, vec![repeated]).types.remove(0);
        schema.types.push(parent);
        let error = ada_codec_support(
            &schema,
            &TypeEmission::Declaration(&schema.types[1]),
            GenerationWorld::ClosedSchemaSet,
        )
        .unwrap_err();
        assert!(error.to_string().contains("Child.Bad"));
        schema.types[0].kind = TypeKind::Choice {
            alternatives: vec![field("Value", TypeRef::primitive(PrimitiveKind::String))],
        };
        // Task 092 qualifies repeated named Choices through the same closure.
        ada_codec_support(
            &schema,
            &TypeEmission::Declaration(&schema.types[1]),
            GenerationWorld::ClosedSchemaSet,
        )
        .unwrap();
        // Preserve the historical fail-closed purpose with an unsupported
        // repeated alternative, rather than rejecting the now-qualified member.
        let TypeKind::Choice { alternatives } = &mut schema.types[0].kind else {
            unreachable!();
        };
        alternatives[0].cardinality.max_occurs = Some(2);
        assert!(
            ada_codec_support(
                &schema,
                &TypeEmission::Declaration(&schema.types[1]),
                GenerationWorld::ClosedSchemaSet
            )
            .unwrap_err()
            .to_string()
            .contains("Choice alternative must be required-single")
        );
    }
}
