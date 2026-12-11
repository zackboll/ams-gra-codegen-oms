// CPP-OMS-007R2 test-only witness of the raw OWP text that Sleet routes.
//
// Deliberately includes no generated, codec or LA-CAL runtime header: frames
// come from raw_owp_client.hpp and expectations are handwritten JSON text.
// The mutation controls require failures attributed to THIS file, so every
// observer assertion lives here.
#pragma once
#include "check.hpp"

#include <optional>
#include <string>

namespace file_metadata_wire {

// Distinct from the runtime's generated "sub-N" SIDs.
inline const std::string sid = "file-metadata-wire";
inline const std::string sentinel_sid = "file-metadata-sentinel";

// Handwritten canonical xs:hexBinary text for 32 octets.
inline const std::string zero_hash = "0000000000000000000000000000000000000000000000000000000000000000";
inline const std::string max_hash = "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF";

/// Exact frame equality: MSG verb, SID, the one-member {"FileMetadata":...}
/// envelope and every populated/omitted field of the handwritten golden body.
inline void expect_msg(const std::optional<std::string>& frame, const std::string& golden_body,
                       const std::string& expected_sid = sid) {
    CHECK_EQ(frame.value_or("<no frame>"), "MSG " + expected_sid + " {\"FileMetadata\":" + golden_body + "}");
}

/// Independent hash inspection of the routed text: the key is absent, or it
/// holds exactly 64 canonical UPPERCASE hexadecimal digits equal to `expected`.
inline void expect_hash(const std::optional<std::string>& frame, const std::optional<std::string>& expected) {
    const std::string text = frame.value_or("");
    const std::string key = "\"SHA_2_Hash\":\"";
    const auto at = text.find(key);
    if (!expected) {
        CHECK(text.find("SHA_2_Hash") == std::string::npos);
        return;
    }
    std::string observed = "<absent>";
    if (at != std::string::npos) {
        const auto start = at + key.size();
        const auto end = text.find('"', start);
        if (end != std::string::npos) observed = text.substr(start, end - start);
    }
    std::size_t canonical = 0;
    for (const char c : observed) {
        if ((c >= '0' && c <= '9') || (c >= 'A' && c <= 'F')) ++canonical;
    }
    CHECK_EQ(observed.size(), std::size_t(64));
    CHECK_EQ(canonical, observed.size());
    CHECK_EQ(observed, *expected);
    std::cerr << "observer SHA_2_Hash expected=" << *expected << " observed=" << observed << '\n';
}

/// No routed frame (any MSG, duplicate or late delivery) within the bound.
inline void expect_silence(const std::optional<std::string>& frame) {
    CHECK(!frame.has_value());
    if (frame) std::cerr << "unexpected observer frame: " << *frame << '\n';
}

} // namespace file_metadata_wire