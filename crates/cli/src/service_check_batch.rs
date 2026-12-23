//! Schema ownership and transport only; readiness stays in the production evaluator.
use super::*;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

const HELP: &str = r#"ams-gra-codegen-oms service-check-batch

USAGE:
    ams-gra-codegen-oms service-check-batch --schema PATH --manifest PATH

Manifest JSON (unknown fields rejected):
    {"format":"service-check-batch-v1","schema_version":"002.5.0","requests":[
      {"id":"unique-id","contract":"/absolute/service.yaml",
       "language":"rust","world":"closed-schema","with_codec":false}
    ]}

Each request optionally accepts ada_codec_runtime as in service-check.
v1 supports Ada, Rust and C++. v2 (service-check-batch-v2) also supports
Python, requires each request's exact Clark-notation message identity, and
returns structured readiness details and the normalized global inventory.
Contract paths must be absolute. Empty batches and duplicate IDs are errors.
This interface accepts a single schema set without extension overlays; contracts
declaring extensions fail exact mapping validation, never silently ignore them.
Use independent batch processes for bounded parallelism and isolated schemas.
JSON output contains ordered per-request exit_code, stdout and stderr, exactly
as standalone service-check, plus schema identity and an explicit completion count.
Every request is evaluated even after another fails. Any failure exits nonzero.
An absent/truncated output or missing completion count is NOT a passing batch.
"#;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    format: String,
    schema_version: String,
    requests: Vec<Request>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Request {
    id: String,
    contract: PathBuf,
    language: String,
    world: String,
    #[serde(default)]
    with_codec: bool,
    #[serde(default)]
    ada_codec_runtime: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    message: Option<String>,
}

#[derive(Serialize)]
struct ResultRecord<'a> {
    request: &'a Request,
    exit_code: i32,
    stdout: String,
    stderr: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    details: Option<service_check_details::Details>,
    #[serde(skip_serializing_if = "Option::is_none")]
    error_stage: Option<&'static str>,
}

#[derive(Serialize)]
struct Report<'a> {
    format: &'static str,
    schema: &'a Path,
    schema_version: &'a str,
    schema_loads: usize,
    completed: usize,
    results: Vec<ResultRecord<'a>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    messages: Option<Vec<String>>,
}

pub(super) fn parse(args: Vec<OsString>) -> Result<Command, CliError> {
    if is_help_request(&args) {
        return Ok(Command::Help(HELP));
    }
    let mut schema = None;
    let mut manifest = None;
    parse_options(args, |option, value| match option {
        "--schema" | "-s" => set_once(&mut schema, value, "--schema"),
        "--manifest" => set_once(&mut manifest, value, "--manifest"),
        _ => Err(CliError::usage(format!("unknown option '{option}'"))),
    })?;
    Ok(Command::ServiceCheckBatch {
        schema: required(schema, "--schema")?.into(),
        manifest: required(manifest, "--manifest")?.into(),
    })
}

fn target(
    request: &Request,
    schema: &Path,
    structured: bool,
) -> Result<GenerationTarget, CliError> {
    // Reuse standalone option validation, including codec/runtime restrictions.
    let mut args = vec![
        "--schema".into(),
        schema.as_os_str().to_owned(),
        "--contract".into(),
        request.contract.as_os_str().to_owned(),
        "--language".into(),
        request.language.clone().into(),
        "--world".into(),
        request.world.clone().into(),
    ];
    if request.with_codec {
        args.push("--with-codec".into());
    }
    if let Some(runtime) = &request.ada_codec_runtime {
        args.extend(["--ada-codec-runtime".into(), runtime.into()]);
    }
    let Command::ServiceCheck {
        language,
        world,
        with_codec,
        ada_codec_runtime,
        ..
    } = parse_service_check(args)?
    else {
        unreachable!("not a help request")
    };
    // Standalone Python readiness is render-backed and is not qualified by
    // this batch protocol. Validate the whole manifest before loading/evaluating
    // anything, rather than publishing partial or cross-language verdicts.
    if !structured && language == Language::Python {
        return Err(CliError::usage(
            "service-check-batch supports only Ada, Rust and C++; Python batch requests are not qualified; use standalone service-check",
        ));
    }
    Ok(GenerationTarget {
        language,
        world,
        with_codec,
        ada_codec_runtime,
    })
}

pub(super) fn execute<W: Write>(
    schema_path: &Path,
    manifest_path: &Path,
    stdout: &mut W,
) -> Result<(), CliError> {
    let text = fs::read_to_string(manifest_path)
        .map_err(|e| CliError::execution(format!("batch manifest: {e}")))?;
    let manifest: Manifest =
        serde_json::from_str(&text).map_err(|e| CliError::usage(format!("batch manifest: {e}")))?;
    let structured = manifest.format == "service-check-batch-v2";
    if (!structured && manifest.format != "service-check-batch-v1")
        || manifest.schema_version.is_empty()
        || manifest.requests.is_empty()
    {
        return Err(CliError::usage(
            "invalid batch format, schema_version or empty requests",
        ));
    }
    let mut ids = BTreeSet::new();
    let mut targets = Vec::new();
    for request in &manifest.requests {
        if request.id.trim().is_empty() || !ids.insert(&request.id) {
            return Err(CliError::usage("empty or duplicate batch request ID"));
        }
        if !request.contract.is_absolute() {
            return Err(CliError::usage("batch contract paths must be absolute"));
        }
        if structured != request.message.is_some() {
            return Err(CliError::usage("message is required in batch v2 only"));
        }
        targets.push(target(request, schema_path, structured)?);
    }
    let schema = load_validated_service_schema(schema_path, &[])?;
    if schema.schema_version.as_deref() != Some(&manifest.schema_version) {
        return Err(CliError::execution(
            "batch schema identity/version mismatch",
        ));
    }
    let mut results = Vec::new();
    let mut session = ServiceReadinessSession::new(&schema);
    let mut plans = BTreeMap::new();
    for (request, target) in manifest.requests.iter().zip(targets) {
        let mut output = Vec::new();
        let mut details = service_check_details::Details::default();
        let mut error_stage = "configuration";
        let outcome = (|| {
            let resolve = || {
                let contract = load_contract(&request.contract)
                    .map_err(|e| CliError::execution(e.to_string()))?;
                contract_overlay_order(&contract.standards.uci_extension_schemas, &[])?;
                resolve_service_plan(&contract, &schema)
                    .map_err(|e| CliError::execution(e.to_string()))
            };
            let standalone;
            let plan = if structured {
                match plans.entry(&request.contract) {
                    std::collections::btree_map::Entry::Occupied(entry) => entry.into_mut(),
                    std::collections::btree_map::Entry::Vacant(entry) => entry.insert(resolve()?),
                }
            } else {
                standalone = resolve()?;
                &standalone
            };
            if let Some(expected) = &request.message {
                let [selected] = plan.selected_messages() else {
                    return Err(CliError::execution(
                        "batch v2 requires a single selected message",
                    ));
                };
                if &service_check_details::identity(&selected.name) != expected {
                    return Err(CliError::execution(
                        "batch v2 selected message identity mismatch",
                    ));
                }
            }
            error_stage = "analysis";
            evaluate_service_check_with_details(
                &schema,
                plan,
                target,
                &mut output,
                structured.then_some(&mut details),
                structured.then_some(&mut session),
            )
        })();
        let infrastructure_error = structured && outcome.is_err() && output.is_empty();
        let (exit_code, stderr) = match outcome {
            Ok(()) => (0, String::new()),
            Err(error) => (error.exit_code(), format!("error: {error}\n")),
        };
        results.push(ResultRecord {
            request,
            exit_code,
            stdout: String::from_utf8(output).map_err(|e| CliError::execution(e.to_string()))?,
            stderr,
            details: (structured && !infrastructure_error).then_some(details),
            error_stage: infrastructure_error.then_some(error_stage),
        });
    }
    let failed = results.iter().any(|result| result.exit_code != 0);
    let report = Report {
        format: if structured {
            "service-check-batch-results-v2"
        } else {
            "service-check-batch-results-v1"
        },
        schema: schema_path,
        schema_version: &manifest.schema_version,
        schema_loads: 1,
        completed: results.len(),
        results,
        messages: structured.then(|| {
            schema
                .messages
                .iter()
                .map(|message| service_check_details::identity(&message.name))
                .collect()
        }),
    };
    let json = serde_json::to_string(&report).map_err(|e| CliError::execution(e.to_string()))?;
    write_output(stdout, &(json + "\n"))?;
    if failed {
        return Err(CliError::execution(
            "one or more batch service checks failed",
        ));
    }
    Ok(())
}
