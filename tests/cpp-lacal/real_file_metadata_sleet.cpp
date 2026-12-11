// Authentic CPP-OMS-007 traffic through the existing LA-CAL runtime and Sleet.
//
// CPP-OMS-007R2: an INDEPENDENT raw OWP subscriber (raw_owp_client.hpp, its own
// connection, INIT and SID) witnesses the exact MSG text Sleet routes for every
// generated C++ publication. It never uses the generated codec, the service
// API or the runtime's receive queue; its expectations are the handwritten
// golden documents of file_metadata_documents.hpp and literal hash strings.
#include "ams_gra/lacal/runtime.hpp"
#include "check.hpp"
#include "file_metadata_documents.hpp"
#include "file_metadata_wire.hpp"
#include "raw_owp_client.hpp"
#include "service_api.hpp"
#include <condition_variable>
#include <deque>
#include <dirent.h>
#include <mutex>

AMS_GRA_LACAL_PAYLOAD_CODEC(::programs::oam::FileMetadataMT, ::service_codec::encode_FileMetadataMT,
                            ::service_codec::decode_FileMetadataMT)
namespace fm = file_metadata;
namespace wire = file_metadata_wire;
namespace lacal = ams_gra::lacal;
namespace svc = service_api::function_loop;
using std::chrono::milliseconds;

namespace {
constexpr milliseconds kWait{10000};
constexpr milliseconds kQuiet{100};

/// Open socket descriptors of this process (leak check against the initial state).
int sockets() {
    DIR* dir = opendir("/proc/self/fd");
    if (dir == nullptr) return -1;
    int count = 0;
    while (dirent* entry = readdir(dir)) {
        char target[64] = {};
        const std::string path = std::string("/proc/self/fd/") + entry->d_name;
        const ssize_t n = readlink(path.c_str(), target, sizeof(target) - 1);
        if (n > 0 && std::string(target, static_cast<std::size_t>(n)).rfind("socket:[", 0) == 0) ++count;
    }
    closedir(dir);
    return count;
}

/// Handwritten wire text of the hash for a valid document (not codec output).
std::optional<std::string> wire_hash(int payload, bool hash) {
    if (!hash) return std::nullopt;
    return payload == 0 ? wire::zero_hash : wire::max_hash;
}

struct Negative {
    std::string name;
    std::string token;  // replaces the quoted valid hash in a handwritten document
    std::string error;  // exact corrected-Sleet validation error
};

std::vector<Negative> negatives() {
    const std::string path = "path: \"FileMetadata.MessageData.SHA_2_Hash\"";
    const auto facet = [&](const std::string& name, const std::string& detail) {
        return "FacetViolation { " + path + ", facet: \"" + name + "\", detail: \"" + detail + "\" }";
    };
    const auto lexical = [&](const std::string& text) {
        return facet("lexicalRepresentation", "value '" + text + "' is not a valid xs:hexBinary");
    };
    const auto kind = [&](const std::string& found) {
        return "TypeMismatch { " + path + ", expected: \"string\", found: \"" + found + "\" }";
    };
    const std::string interior = std::string(32, '0') + ' ' + std::string(32, '0');
    return {
        {"31-octets", '"' + std::string(62, '0') + '"', facet("length", "length 31 != 32")},
        {"33-octets", '"' + std::string(66, 'F') + '"', facet("length", "length 33 != 32")},
        {"odd-length", '"' + std::string(63, '0') + '"', lexical(std::string(63, '0'))},
        {"non-hex", '"' + std::string(64, 'G') + '"', lexical(std::string(64, 'G'))},
        {"interior-space", "\"00 00\"", lexical("00 00")},
        {"interior-space-64", '"' + interior + '"', lexical(interior)},
        {"json-null", "null", kind("null")},
        {"json-number", "42", kind("number")},
        {"json-boolean", "true", kind("boolean")},
        {"json-object", "{}", kind("object")},
        {"json-array", "[]", "OccurrenceMismatch { " + path + ", expected_array: false }"},
    };
}

void roundtrip(bool include_hash) {
    const char* env_url = std::getenv("CPP_OMS_007_SLEET_URL");
    CHECK(env_url != nullptr);
    if (env_url == nullptr) return;
    const std::string url(env_url);
    const auto host_start = url.find("://") + 3;
    const auto colon = url.rfind(':');
    const std::string host = url.substr(host_start, colon - host_start);
    const std::string port = url.substr(colon + 1);
    const int initial_sockets = sockets();
    CHECK(initial_sockets >= 0);

    // Declared before Runtime: the handler's state outlives the dispatcher.
    std::mutex mutex;
    std::condition_variable cv;
    std::deque<fm::m::FileMetadataMT> messages;
    lacal::Config config;
    config.url = url;
    config.service_id = "cpp-oms-007";
    config.schema_version = fm::version;
    config.connect_timeout = kWait;
    config.operation_timeout = kWait;
    auto connected = lacal::Runtime::connect(config);
    CHECK(connected.ok());
    if (!connected.ok()) { std::cerr << connected.error().message << '\n'; return; }
    auto runtime = std::move(connected).value();
    auto subscription = svc::exchange_input::subscribe(runtime, [&](const fm::m::FileMetadataMT& value) {
        std::lock_guard<std::mutex> lock(mutex);
        messages.push_back(value); // retain a checked owning copy beyond callback lifetime
        cv.notify_one();
    });
    CHECK(subscription.ok());
    if (!subscription.ok()) return;

    std::uint64_t typed_deliveries = 0;
    {
        // Each raw constructor requires the verbose INIT's +OK and INFO, or throws.
        raw::Client observer(host, port, config.service_id, fm::version, kWait);
        // A separate publisher bypasses the generated codec to exercise broker
        // validation, rather than proving only local checked-carrier rejection.
        raw::Client publisher(host, port, config.service_id, fm::version, kWait);
        CHECK_EQ(observer.command("SUB " + wire::sid + " FileMetadata file.metadata"), std::string("+OK"));
        CHECK_EQ(sockets(), initial_sockets + 3);

        const auto no_event = [&] { CHECK(!runtime.poll_event(milliseconds(0)).has_value()); };
        const auto publish = [&](int payload, bool hash, const std::string& suffix) {
            // The publisher's payload is a temporary, destroyed before either
            // subscriber's copy is inspected.
            const auto status = svc::exchange_output::publish(runtime, fm::make(payload, hash, suffix));
            CHECK(status.ok());
            if (!status.ok()) std::cerr << "publish " << fm::filename(payload, suffix) << ": " << status.error().message << '\n';
            return status.ok();
        };
        const auto observe = [&](int payload, bool hash, const std::string& suffix) {
            const auto frame = observer.receive();
            wire::expect_msg(frame, fm::document(payload, hash, suffix));
            wire::expect_hash(frame, wire_hash(payload, hash));
            std::cerr << "observer frame: " << frame.value_or("<no frame>") << '\n';
        };
        const auto take_typed = [&](int payload, bool hash, const std::string& suffix) {
            std::unique_lock<std::mutex> lock(mutex);
            CHECK(cv.wait_for(lock, kWait, [&] { return !messages.empty(); }));
            if (messages.empty()) return;
            const auto copy = std::move(messages.front());
            messages.pop_front();
            lock.unlock();
            ++typed_deliveries;
            CHECK(fm::verify(copy, payload, hash, suffix)); // exact fields and hash octets
            no_event();
        };
        // Generated publication -> exactly one observer MSG and one typed value.
        // A duplicate fails expect_silence now or the next exact read later.
        const auto valid = [&](int payload, bool hash, const std::string& suffix) {
            if (!publish(payload, hash, suffix)) return;
            observe(payload, hash, suffix);
            take_typed(payload, hash, suffix);
            wire::expect_silence(observer.receive(kQuiet));
        };

        // Distinct populated documents; zero and maximum octets when present,
        // and an absent optional hash in every test.
        valid(0, include_hash, "");
        valid(1, include_hash, "");
        valid(0, false, "-absent");

        const std::string zero = '"' + std::string(64, '0') + '"';
        for (const Negative& test : negatives()) {
            std::string body = fm::document(0, true, "-invalid-" + test.name);
            body.replace(body.find(zero), zero.size(), test.token);
            const auto status = publisher.command("PUB file.metadata {\"FileMetadata\":" + body + "}");
            std::cerr << "broker " << test.name << ": " << status << '\n';
            CHECK_EQ(status, "-ERR Invalid-Message schema validation failed: " + test.error);
            // Sleet queues a PUB's deliveries before replying, and each
            // connection's deliveries are FIFO. So the NEXT frame on both
            // original subscriptions must be this distinct recovery, not the
            // rejected document -- no reliance on an arbitrary sleep.
            valid(1, include_hash, "-recovery-" + test.name);
        }

        // Typed UNSUB is acknowledged (verbose +OK); the observer still receives.
        CHECK(subscription->unsubscribe().ok());
        if (publish(1, include_hash, "-after-typed-unsub")) {
            observe(1, include_hash, "-after-typed-unsub");
            wire::expect_silence(observer.receive(kQuiet));
        }
        {
            std::unique_lock<std::mutex> lock(mutex);
            CHECK(!cv.wait_for(lock, milliseconds(300), [&] { return !messages.empty(); }));
        }
        no_event(); // a routed MSG for the removed SID would be an unknown_subscription event

        // Observer UNSUB, then a sentinel SID on the SAME raw connection. A
        // stale delivery to the removed SID for the first publication would be
        // queued before the sentinel's copy of the second.
        CHECK_EQ(observer.command("UNSUB " + wire::sid), std::string("+OK"));
        CHECK_EQ(observer.command("SUB " + wire::sentinel_sid + " FileMetadata file.metadata"), std::string("+OK"));
        if (publish(0, false, "-after-observer-unsub") && publish(1, false, "-sentinel-marker")) {
            wire::expect_msg(observer.receive(), fm::document(0, false, "-after-observer-unsub"), wire::sentinel_sid);
            wire::expect_msg(observer.receive(), fm::document(1, false, "-sentinel-marker"), wire::sentinel_sid);
            wire::expect_silence(observer.receive(kQuiet));
        }
        CHECK_EQ(observer.command("UNSUB " + wire::sentinel_sid), std::string("+OK"));
        no_event();
    } // both raw connections closed here

    CHECK(runtime.close().ok());
    CHECK(!runtime.connected());
    {
        std::lock_guard<std::mutex> lock(mutex);
        CHECK(messages.empty());
    }
    const auto stats = runtime.stats();
    CHECK_EQ(stats.delivered, typed_deliveries);
    CHECK_EQ(stats.decode_errors, 0U);
    CHECK_EQ(stats.handler_exceptions, 0U);
    CHECK_EQ(stats.unknown_subscription, 0U);
    CHECK_EQ(stats.discarded_on_close, 0U);
    CHECK_EQ(stats.events_dropped, 0U);
    CHECK_EQ(sockets(), initial_sockets);
    CHECK(check::eventually([] { return check::threads_named("ams-lacal") == 0; }));
}
} // namespace

TEST_CASE(real_file_metadata_without_hash) { roundtrip(false); }
// This MUST fail with the original pin, and pass with an approved correction.
TEST_CASE(real_file_metadata_with_hash) { roundtrip(true); }
int main(int argc, char** argv) {
    try {
        return check::run_all(("CPP_OMS_007_REAL_FILE_METADATA uci=" + std::to_string(UCI_FILE_METADATA_VERSION)).c_str(), argc, argv);
    } catch (const std::exception& error) {
        std::cerr << "FAILED: independent raw OWP peer: " << error.what() << '\n';
        return 1;
    }
}