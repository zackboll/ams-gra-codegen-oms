// Offline OMS JSON tests for the authentic pinned UCI 2.5 and 2.6 declarations.
#include "service_codec.hpp"
#include "../cpp-lacal/check.hpp"

#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <thread>
#include <type_traits>
#include <vector>

namespace m = programs::oam;
namespace sc = service_codec;

namespace {
#if UCI_FILE_METADATA_VERSION == 25
constexpr const char* version = "002.5.0";
constexpr const char* file_size = "";
#elif UCI_FILE_METADATA_VERSION == 26
constexpr const char* version = "002.6.0";
constexpr const char* file_size = R"(,"FileSize":12345)";
#else
#error "define UCI_FILE_METADATA_VERSION=25 or 26"
#endif

using Bytes = std::vector<std::uint8_t>;
static_assert(std::is_same_v<decltype(m::FileMetadataMDT::sha_2_hash), std::optional<m::SHA2256HashType>>);
static_assert(!std::is_default_constructible_v<m::SHA2256HashType> &&
              !std::is_constructible_v<m::SHA2256HashType, Bytes>);
static_assert(std::is_same_v<decltype(&sc::decode_FileMetadataMT),
                            sc::CodecResult<m::FileMetadataMT> (*)(std::string_view)>);

std::string quote(std::string_view text) { return '"' + std::string(text) + '"'; }

// A handwritten wire oracle. hash_token is the complete JSON token, or empty
// to omit the member. 2.6's optional FileSize is tested in schema order.
std::string document(const std::string& hash_token = {}, const std::string& name = "report.tar.bz2",
                     bool with_file_size = true) {
    const std::string security = R"({"Classification":"U","OwnerProducer":[{"GovernmentIdentifier":"USA"}]})";
    const std::string id = R"({"UUID":"550e8400-e29b-41d4-a716-446655440007"})";
    const std::string stamp = R"("2026-11-08T00:00:00Z")";
    return R"({"SecurityInformation":)" + security + R"(,"MessageHeader":{"SystemID":)" + id +
        R"(,"Timestamp":)" + stamp + R"(,"SchemaVersion":)" + quote(version) + R"(,"Mode":"LIVE"},)" +
        R"("MessageData":{"FileMetadataID":)" + id +
        R"(,"FileDescription":{"FileType":["OTHER"],"FileFormat":{"NonMIME":{"Key":"A","SystemName":"A"}}})" +
        R"(,"FileName":)" + quote(name) + (with_file_size ? file_size : "") +
        R"(,"FileSource":{},"CreationSource":"OTHER","UntrustedModification":false,"Timestamp":)" + stamp +
        R"(,"SecurityInformation":)" + security +
        (hash_token.empty() ? "" : R"(,"SHA_2_Hash":)" + hash_token) + "}}";
}

void expect_encoding(const m::FileMetadataMT& value, const std::string& expected) {
    const auto encoded = sc::encode_FileMetadataMT(value);
    CHECK(encoded.ok());
    if (encoded.ok()) CHECK_EQ(encoded.value(), expected);
}

TEST_CASE(optional_and_compatibility) {
    for (bool with_file_size : {false, true}) {
        const auto json = document({}, "report.tar.bz2", with_file_size);
        const auto decoded = sc::decode_FileMetadataMT(json);
        CHECK(decoded.ok());
        if (!decoded.ok()) continue;
        const auto& data = decoded.value().messagedata;
        CHECK(!data.sha_2_hash.has_value());
        CHECK_EQ(data.filename.value(), std::string("report.tar.bz2"));
        expect_encoding(decoded.value(), json);
    }
    for (const char* name : {"report.", "report\\t.txt"}) {
        const auto rejected = sc::decode_FileMetadataMT(document({}, name));
        CHECK(!rejected.ok());
        CHECK_EQ(rejected.error().path, std::string("FileMetadataMT.MessageData.FileName"));
    }
}

TEST_CASE(full_byte_range_and_canonical_hex) {
    constexpr std::string_view wire =
        "000102030405060708090A0B0C0D0E0F101112131415161718191A1B1C1D1E1F"
        "202122232425262728292A2B2C2D2E2F303132333435363738393A3B3C3D3E3F"
        "404142434445464748494A4B4C4D4E4F505152535455565758595A5B5C5D5E5F"
        "606162636465666768696A6B6C6D6E6F707172737475767778797A7B7C7D7E7F"
        "808182838485868788898A8B8C8D8E8F909192939495969798999A9B9C9D9E9F"
        "A0A1A2A3A4A5A6A7A8A9AAABACADAEAFB0B1B2B3B4B5B6B7B8B9BABBBCBDBEBF"
        "C0C1C2C3C4C5C6C7C8C9CACBCCCDCECFD0D1D2D3D4D5D6D7D8D9DADBDCDDDEDF"
        "E0E1E2E3E4E5E6E7E8E9EAEBECEDEEEFF0F1F2F3F4F5F6F7F8F9FAFBFCFDFEFF";
    static_assert(wire.size() == 512);
    const auto seed = sc::decode_FileMetadataMT(document());
    CHECK(seed.ok());
    if (!seed.ok()) return;
    auto model = seed.value();
    for (unsigned first = 0; first < 256; first += 32) {
        Bytes octets;
        for (unsigned i = first; i < first + 32; ++i) octets.push_back(static_cast<std::uint8_t>(i));
        const std::string upper(wire.substr(first * 2, 64));
        const auto expected = document(quote(upper));
        model.messagedata.sha_2_hash = m::SHA2256HashType::create(octets);
        CHECK(model.messagedata.sha_2_hash.has_value());
        expect_encoding(model, expected);

        auto mixed = upper;
        for (std::size_t i = 0; i < mixed.size(); i += 2) {
            if (mixed[i] >= 'A' && mixed[i] <= 'F') mixed[i] = static_cast<char>(mixed[i] - 'A' + 'a');
        }
        for (const auto& token : {quote(upper), quote(" \\t" + mixed + "\\r\\n ")}) {
            const auto decoded = sc::decode_FileMetadataMT(document(token));
            CHECK(decoded.ok());
            if (!decoded.ok()) continue;
            const auto& hash = decoded.value().messagedata.sha_2_hash;
            CHECK(hash.has_value() && hash->value() == octets);
            expect_encoding(decoded.value(), expected);
        }
    }
}

TEST_CASE(rejection_and_recovery) {
    const std::string zeros(64, '0');
    const auto original = document(quote(zeros));
    const auto retained = sc::decode_FileMetadataMT(original);
    CHECK(retained.ok());
    if (!retained.ok()) return;
    for (std::size_t size : {0U, 31U, 32U, 33U}) {
        CHECK(m::SHA2256HashType::create(Bytes(size, 0)).has_value() == (size == 32));
    }
    for (const auto& token : {quote(""), quote(std::string(62, '0')), quote(std::string(66, '0')),
             quote(std::string(63, 'F')), quote(std::string(64, 'G')), quote("00 " + zeros.substr(2)),
             quote("00\\u000B" + zeros.substr(2)), quote("0x" + zeros.substr(2)),
             std::string("null"), std::string("42"), std::string("[]"), std::string("{}"), std::string("true")}) {
        // Valid preceding fields with distinct values must not yield a partial
        // payload or affect a previously decoded payload or a subsequent call.
        const auto rejected = sc::decode_FileMetadataMT(document(token, "other.bin"));
        CHECK(!rejected.ok());
        CHECK_EQ(rejected.error().path, std::string("FileMetadataMT.MessageData.SHA_2_Hash"));
        expect_encoding(retained.value(), original);
        const auto next = sc::decode_FileMetadataMT(document());
        CHECK(next.ok() && !next.value().messagedata.sha_2_hash.has_value());
    }
}

TEST_CASE(independent_concurrent_calls) {
    const auto task = [](const std::string& json) {
        const auto decoded = sc::decode_FileMetadataMT(json);
        CHECK(decoded.ok());
        if (decoded.ok()) expect_encoding(decoded.value(), json);
    };
    std::thread first(task, document(quote(std::string(64, 'F'))));
    std::thread second(task, document());
    first.join();
    second.join();
}
}  // namespace

int main(int argc, char** argv) {
    const std::string label = "OMS_SLEET_002_FILE_METADATA uci=" + std::to_string(UCI_FILE_METADATA_VERSION);
    return check::run_all(label.c_str(), argc, argv);
}