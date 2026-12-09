// CPP-OMS-014R2 (test-only): explicit broker-versus-decoder attribution.
//
// scripts/run-real-sleet-test.sh exports AMS_GRA_QUALIFICATION_BROKER only after
// scripts/qualification_broker.py verified the exact source, lockfile, compiler
// and built executable. The expected boundary is therefore selected from the
// reviewed broker identity, never inferred from the response a broker gives.

/// The reviewed corrected cumulative Sleet profile rejects schema-invalid
/// lexical values itself (BROKER_REJECTED); the original pin admits them and
/// the generated decoder rejects them (CLIENT_DECODER_REJECTED).
#[allow(dead_code)]
fn corrected_broker() -> bool {
    std::env::var("AMS_GRA_QUALIFICATION_BROKER").as_deref() == Ok("corrected-53393423")
}

/// BROKER_REJECTED: exact `-ERR Invalid-Message`, category, member path and facet.
#[allow(dead_code)]
fn assert_broker_rejected(result: Result<(), ClientError>, path: &str, facet: &str) -> String {
    let error = result.expect_err("BROKER_REJECTED: corrected broker refuses before routing");
    let ClientError::Server { error: code, details } = &error else {
        panic!("wrong rejection boundary: {error}");
    };
    assert_eq!(code.to_string(), "Invalid-Message", "{error}");
    let details = details.as_deref().unwrap_or_default();
    let expected =
        format!("schema validation failed: FacetViolation {{ path: \"{path}\", facet: \"{facet}\"");
    assert!(details.starts_with(&expected), "{details}");
    details.to_owned()
}

/// CLIENT_DECODER_REJECTED without depending on any broker defect: an
/// independent mock OWP peer delivers genuine inbound `MSG` frames to the
/// production runtime and generated decoder on one subscription.
#[allow(dead_code)]
fn independent_decoder_control<T: Send + 'static>(
    label: &str,
    message: &str,
    topic: &str,
    subscribe: impl FnOnce(
        &mut SleetRuntime<ServiceCodec>,
        mpsc::Sender<T>,
    ) -> ams_gra_oms_runtime_rust::SubscriptionHandle,
    invalid: Vec<(String, Value, String)>,
    valid: &Value,
    check: impl Fn(&T),
) {
    assert!(!invalid.is_empty(), "decoder control requires malformed inputs");
    let peer = crate::common::MockPeer::start();
    let mut runtime = connect(&peer.url);
    assert!(peer.next_text().starts_with("INIT "));
    let (tx, seen) = mpsc::channel();
    let subscription = subscribe(&mut runtime, tx);
    let sid = subscription.id().to_owned();
    peer.expect(&format!("SUB {sid} {message} {topic}"));
    for (name, body, diagnostic) in invalid {
        peer.send(&format!("MSG {sid} {}", json!({message: body})));
        match runtime.recv_event_timeout(WAIT) {
            Some(RuntimeEvent::SubscriptionDecodeError {
                sid: actual,
                message_name,
                error: MessageDecodeError::Codec(error),
            }) => {
                assert_eq!(actual, sid, "{name}: original subscription");
                assert_eq!(message_name, message);
                assert!(error.message().contains(&diagnostic), "{name}: {error}");
            }
            other => panic!("{name}: wrong decoder attribution: {other:?}"),
        }
        assert!(seen.recv_timeout(QUIET).is_err(), "{name}: typed callback");
        peer.send(&format!("MSG {sid} {}", json!({message: valid})));
        check(&seen.recv_timeout(WAIT).expect("same-subscription recovery"));
        assert!(runtime.try_recv_event().is_none());
        eprintln!("{label} {VERSION} {name}: independent MSG CLIENT_DECODER_REJECTED; recovery PASSED");
    }
    subscription.unsubscribe().unwrap();
    peer.expect(&format!("UNSUB {sid}"));
    assert!(runtime.try_recv_event().is_none());
    runtime.close().unwrap();
    peer.expect_closed();
    eprintln!("{label} {VERSION} CLIENT_DECODER_REJECTED independent MSG: PASSED");
}