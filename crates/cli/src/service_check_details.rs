//! Structured observations from the production service checks, not a second analyzer.
use super::*;
use ams_gra_oms_codegen_core::{
    AbstractValueProjectionError, BackendPreflightError, RenderedServiceReadiness, ServiceApiError,
    ServiceCodecError, ServiceGenerationError, ServiceMessageBlocker, plan_type_emissions,
};
use ams_gra_oms_ir::QualifiedName;
use serde::Serialize;

pub(super) fn identity(name: &QualifiedName) -> String {
    format!("{{{}}}{}", name.namespace_uri, name.local_name)
}

#[derive(Serialize)]
struct Blocker {
    kind: &'static str,
    location: Option<String>,
    diagnostic: String,
}

impl Blocker {
    fn new(kind: &'static str, location: Option<String>, diagnostic: impl fmt::Display) -> Self {
        Self {
            kind,
            location,
            diagnostic: diagnostic.to_string(),
        }
    }

    fn abstract_value(error: &AbstractValueProjectionError) -> Self {
        use AbstractValueProjectionError as E;
        let (kind, name) = match error {
            E::MissingDeclaration(name) => ("missing_declaration", name),
            E::NonStructuralTarget(name) => ("nonstructural_target", name),
            E::NonAbstractTarget(name) => ("nonabstract_target", name),
            E::NoConcreteDescendants(name) => ("no_concrete_descendants", name),
            E::NotClosedUnderOpenExtensions(name) => ("open_abstract_value", name),
            E::UnrepresentableConcreteDescendant { descendant, .. } => {
                ("unrepresentable_concrete_descendant", descendant.as_ref())
            }
        };
        Self::new(kind, Some(identity(name)), error)
    }

    fn codec(error: &ServiceCodecError) -> Self {
        use ServiceCodecError as E;
        let (kind, location) = match error {
            E::LanguageNotImplemented(_) => ("codec_not_implemented", None),
            E::UnqualifiedMember { location } => ("unqualified_member", Some(location)),
            E::UnknownBinaryEncoding { location } => ("unknown_binary_encoding", Some(location)),
            E::UnsupportedBinaryEncoding { location, .. } => {
                ("unsupported_binary_encoding", Some(location))
            }
            E::UnsupportedPrimitive { location, .. } => ("unsupported_primitive", Some(location)),
            E::UnsupportedConstruct { location, .. } => ("unsupported_construct", Some(location)),
            E::ArtifactCollision { artifact } => ("artifact_collision", Some(artifact)),
            E::EmissionPlan(_) => ("emission_plan", None),
        };
        Self::new(kind, location.cloned(), error)
    }
}

#[derive(Serialize)]
struct Capability {
    state: &'static str,
    blocker: Option<Blocker>,
}

impl Capability {
    fn state(state: &'static str) -> Self {
        Self {
            state,
            blocker: None,
        }
    }

    fn measured(blocker: Option<Blocker>) -> Self {
        Self {
            state: if blocker.is_none() {
                "READY"
            } else {
                "NOT_READY"
            },
            blocker,
        }
    }
}

#[derive(Default, Serialize)]
pub(super) struct Details {
    model: Option<Capability>,
    api: Option<Capability>,
    codec: Option<Capability>,
    selected: Option<usize>,
    renderable_selected: Option<usize>,
    support: Option<usize>,
    renderable_support: Option<usize>,
    codec_emitted: Option<usize>,
    codec_renderable: Option<usize>,
    unsupported_selected: Vec<String>,
    unsupported_support: Vec<String>,
}

fn codec_dependency(
    with_codec: bool,
    required: bool,
    model: &Capability,
    api: &Capability,
) -> &'static str {
    if !with_codec {
        "NOT_MEASURED"
    } else if !required {
        "NOT_APPLICABLE"
    } else if model.state != "READY" {
        "BLOCKED_BY_MODEL"
    } else if api.state != "READY" {
        "BLOCKED_BY_DEPENDENCY"
    } else {
        "READY"
    }
}

impl Details {
    pub(super) fn unsupported_projection(
        plan: &ServicePlan,
        schema: &SchemaIr,
        projection: &ServiceGenerationError,
        diagnostic: impl fmt::Display,
        with_codec: bool,
    ) -> Result<Option<Self>, CliError> {
        let ServiceGenerationError::UnsupportedEmission {
            kind,
            location,
            support_count,
            ..
        } = projection
        else {
            return Ok(None);
        };
        Ok(Some(Self {
            model: Some(Capability::measured(Some(Blocker::new(
                kind,
                location.as_ref().map(identity),
                diagnostic,
            )))),
            api: Some(Capability::state("BLOCKED_BY_MODEL")),
            codec: Some(Capability::state(if with_codec {
                "BLOCKED_BY_MODEL"
            } else {
                "NOT_MEASURED"
            })),
            selected: Some(
                plan.selected_type_closure(schema)
                    .map_err(|error| CliError::execution(error.to_string()))?
                    .len(),
            ),
            support: Some(*support_count),
            ..Self::default()
        }))
    }

    pub(super) fn analyzed(
        readiness: &ServiceBackendReadiness,
        codec: Option<&ServiceCodecReadiness>,
        with_codec: bool,
    ) -> Self {
        let model_blocker = readiness
            .projection_blocker
            .as_ref()
            .map(Blocker::abstract_value)
            .or_else(|| {
                readiness.blocked_messages.first().map(|message| {
                    let (kind, location) = match &message.blocker {
                        ServiceMessageBlocker::Declaration(name) => {
                            ("declaration", Some(identity(name)))
                        }
                        ServiceMessageBlocker::PayloadReference(name) => {
                            ("payload_reference", Some(identity(name)))
                        }
                        ServiceMessageBlocker::Primitive(_) => {
                            ("primitive_payload", Some(identity(&message.message_name)))
                        }
                    };
                    Blocker::new(kind, location, &message.blocker)
                })
            })
            .or_else(|| {
                readiness.backend_blocker.as_ref().map(|error| {
                    let kind = match error {
                        BackendPreflightError::MultipleNamespaces { .. } => "multiple_namespaces",
                        BackendPreflightError::Name(_) => "backend_name",
                    };
                    Blocker::new(kind, None, error)
                })
            })
            .or_else(|| {
                readiness
                    .unsupported_generated_support_types
                    .first()
                    .map(|name| {
                        Blocker::new("generated_support", Some(identity(name)), identity(name))
                    })
            });
        let model = Capability::measured(model_blocker);
        let api = if let Some(error) = &readiness.service_api_blocker {
            let (kind, location) = match error {
                ServiceApiError::UnboundPayload(payload) => {
                    ("unbound_payload", Some(identity(&payload.message)))
                }
                ServiceApiError::Name(_) => ("api_name", None),
                ServiceApiError::ArtifactPathCollision(_) => ("api_artifact_collision", None),
                ServiceApiError::ModelWrapperNameCollision(_) => ("api_model_name_collision", None),
                ServiceApiError::EmissionPlan(_) => ("api_emission_plan", None),
                ServiceApiError::ModelLayout(_) => ("api_model_layout", None),
            };
            Capability::measured(Some(Blocker::new(kind, location, error)))
        } else if model.state != "READY" {
            Capability::state("BLOCKED_BY_MODEL")
        } else {
            Capability::state("READY")
        };
        let dependency = codec_dependency(
            with_codec,
            codec.is_some_and(|c| c.has_oms_exchanges),
            &model,
            &api,
        );
        let measured = codec.filter(|_| dependency == "READY");
        Self {
            model: Some(model),
            api: Some(api),
            codec: Some(measured.map_or_else(
                || Capability::state(dependency),
                |c| Capability::measured(c.blocker.as_ref().map(Blocker::codec)),
            )),
            selected: Some(readiness.selected_types_total),
            renderable_selected: Some(readiness.selected_types_renderable),
            support: Some(readiness.generated_support_types_total),
            renderable_support: Some(readiness.generated_support_types_renderable),
            codec_emitted: measured.map(|c| c.emitted_declarations),
            codec_renderable: measured.map(|c| c.renderable_emitted_declarations),
            unsupported_selected: readiness.unsupported_types.iter().map(identity).collect(),
            unsupported_support: readiness
                .unsupported_generated_support_types
                .iter()
                .map(identity)
                .collect(),
        }
    }

    pub(super) fn rendered(
        plan: &ServicePlan,
        schema: &SchemaIr,
        readiness: &RenderedServiceReadiness,
        target: GenerationTarget,
    ) -> Result<Self, CliError> {
        let model = Capability::measured(readiness.model_blocker.as_ref().map(|diagnostic| {
            match &readiness.projection_blocker {
                Some(ServiceGenerationError::AbstractValue(error)) => {
                    let mut blocker = Blocker::abstract_value(error);
                    blocker.diagnostic.clone_from(diagnostic);
                    blocker
                }
                Some(ServiceGenerationError::UnsupportedEmission { kind, location, .. }) => {
                    Blocker::new(kind, location.as_ref().map(identity), diagnostic)
                }
                _ => Blocker::new("model_renderer", None, diagnostic),
            }
        }));
        let api = if let Some(diagnostic) = &readiness.service_api_blocker {
            Capability::measured(Some(Blocker::new("api_renderer", None, diagnostic)))
        } else if model.state != "READY" {
            Capability::state("BLOCKED_BY_MODEL")
        } else {
            Capability::state("READY")
        };
        let dependency = codec_dependency(
            target.with_codec,
            plan.oms_message_exchange_count() > 0,
            &model,
            &api,
        );
        let codec = if dependency == "READY" {
            if !readiness.codec_measured {
                return Err(CliError::execution("Python codec readiness result missing"));
            }
            Capability::measured(
                readiness
                    .codec_blocker
                    .as_ref()
                    .map(|diagnostic| Blocker::new("codec_renderer", None, diagnostic)),
            )
        } else {
            Capability::state(dependency)
        };
        let (selected, support) = if let Some(projection) = &readiness.projection {
            (
                projection.selected_type_names().len(),
                Some(projection.generated_support_type_names().len()),
            )
        } else {
            let support = match readiness.projection_blocker {
                Some(ServiceGenerationError::UnsupportedEmission { support_count, .. }) => {
                    Some(support_count)
                }
                _ => None,
            };
            (
                plan.selected_type_closure(schema)
                    .map_err(|error| CliError::execution(error.to_string()))?
                    .len(),
                support,
            )
        };
        let codec_emitted = if readiness.codec_measured && dependency == "READY" {
            let projection = readiness
                .projection
                .as_ref()
                .expect("measured codec has projection");
            Some(
                plan_type_emissions(projection.schema(), target.world)
                    .map_err(|error| CliError::execution(error.to_string()))?
                    .iter()
                    .filter(|emission| emission.emits_own_top_level_name())
                    .count(),
            )
        } else {
            None
        };
        Ok(Self {
            selected: Some(selected),
            renderable_selected: (model.state == "READY").then_some(selected),
            support,
            renderable_support: support.filter(|_| model.state == "READY"),
            codec_emitted,
            codec_renderable: codec_emitted.filter(|_| codec.state == "READY"),
            model: Some(model),
            api: Some(api),
            codec: Some(codec),
            ..Self::default()
        })
    }
}
