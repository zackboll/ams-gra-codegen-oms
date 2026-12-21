// Offline CPP-OMS-010. Built separately per selected, unmodified UCI schema
// closure. Documents and expected bits are authored independently of the codec.
#include "oam.hpp"
#include "service_api.hpp"
#include "service_codec.hpp"

#include <array>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <string>
#include <string_view>
#include <thread>
#include <type_traits>
#include <variant>

namespace m = programs::oam;
namespace sc = service_codec;
namespace api = service_api::function_f::exchange_out;

namespace {
void require(bool ok, std::string_view context) {
    if (!ok) {
        std::cerr << "Authentic Float32: " << context << '\n';
        std::exit(1);
    }
}

std::uint32_t bits(float value) {
    std::uint32_t result = 0;
    std::memcpy(&result, &value, sizeof(result));
    return result;
}

#if defined(FLOAT32_CHECKED)
static_assert(api::message_name == "DLZ_Request");
static_assert(std::is_same_v<api::Payload, m::DLZRequestMT>);
static_assert(std::is_same_v<decltype(std::declval<m::UnitBallFloatType>().value()), float>);
constexpr auto decode = sc::decode_DLZRequestMT;
constexpr auto encode = sc::encode_DLZRequestMT;
constexpr auto field_path = "DLZ_RequestMT.MessageData.WeaponTargetPairing.ApproachConditions.ApproachAngle.Relative.X";
constexpr std::string_view prefix =
    R"({"RequestID":{"UUID":"550e8400-e29b-41d4-a716-446655440000"},"RequestState":"NEW",)"
    R"("SystemID":{"UUID":"550e8400-e29b-41d4-a716-446655440000"},"ResultsInNativeMessage":false,"DLZ_Type":["DLZ_STAPLE"],)"
    R"("WeaponTargetPairing":{"ApproachConditions":{"ApproachAngle":{"Relative":{"X":)";
constexpr std::string_view suffix =
    R"(,"Y":-1,"Z":-0}}},"Target":{"SystemID":{"UUID":"550e8400-e29b-41d4-a716-446655440000"}}}})";

float stored(const api::Payload& payload) {
    const auto& conditions = payload.messagedata.weapontargetpairing.approachconditions;
    require(conditions && conditions->approachangle, "missing approach angle");
    const auto& vector = std::get<m::ApproachAngleType::Relative>(conditions->approachangle->value).value;
    require(bits(vector.y.value()) == 0xbf800000U && bits(vector.z.value()) == 0x80000000U, "other vector members");
    return vector.x.value();
}

constexpr auto canonical_input = "1";
constexpr auto canonical_bits = 0x3f800000U;
constexpr auto rounding_input = "1.000000059604644775390625";
constexpr auto rounding_output = "1";
constexpr auto rounding_bits = canonical_bits;
constexpr std::array<std::string_view, 6> bad = {
    "1.00000005960464477539062500001", "-1.00000012", R"("NaN")", R"("Infinity")", "1e100", "null",
};
#else
static_assert(api::message_name == "DiscreteStatus");
static_assert(std::is_same_v<api::Payload, m::DiscreteStatusMT>);
static_assert(std::is_same_v<decltype(m::NameValuePairValueType::FloatValue::value), float>);
constexpr auto decode = sc::decode_DiscreteStatusMT;
constexpr auto encode = sc::encode_DiscreteStatusMT;
constexpr auto field_path = "DiscreteStatusMT.MessageData.DiscreteStatus[1].Value.FloatValue";
constexpr std::string_view prefix =
    R"({"DiscreteStatus":[{"Name":"First","Value":{"BooleanValue":true}},{"Name":"Sample","Value":{"FloatValue":)";
constexpr std::string_view suffix = "}}]}";

float stored(const api::Payload& payload) {
    const auto& pairs = payload.messagedata.discretestatus.values();
    require(pairs.size() == 2 && pairs[1].name.value() == "Sample", "repeated field");
    return std::get<m::NameValuePairValueType::FloatValue>(pairs[1].value.value).value;
}

constexpr auto canonical_input = "-0";
constexpr auto canonical_bits = 0x80000000U;
constexpr auto rounding_input = "1.00000005960464477539062500001";
constexpr auto rounding_output = "1.0000001";
constexpr auto rounding_bits = 0x3f800001U;
constexpr std::array<std::string_view, 6> bad = {"1e100", "-1e100", R"("1")", "true", "null", R"("nan")"};
#endif

std::string document(std::string_view version, std::string_view token) {
    std::string result = R"({"SecurityInformation":{"Classification":"U","OwnerProducer":[{"GovernmentIdentifier":"USA"}]},)"
        R"("MessageHeader":{"SystemID":{"UUID":"550e8400-e29b-41d4-a716-446655440000"},"Timestamp":"2026-01-02T03:04:05Z","SchemaVersion":")";
    result += version;
    result += R"(","Mode":"LIVE"},"MessageData":)";
    result += prefix;
    result += token;
    result += suffix;
    result += '}';
    return result;
}

void verify(const api::Payload& payload, std::uint32_t expected, const std::string& canonical) {
    require(bits(stored(payload)) == expected, "unexpected binary32 bits");
    const auto encoded = encode(payload);
    require(encoded.ok() && encoded.value() == canonical,
            encoded.ok() ? encoded.value() : encoded.error().path + ": " + encoded.error().message);
}

api::Payload read(const std::string& json) {
    const auto decoded = decode(json);
    require(decoded.ok(), decoded.ok() ? "" : decoded.error().path + ": " + decoded.error().message);
    return decoded.value();
}
}  // namespace

int main(int argc, char** argv) {
    require(argc == 2 && (std::string_view(argv[1]) == "002.5.0" || std::string_view(argv[1]) == "002.6.0"), "schema version argument");
    const std::string_view version = argv[1];
    const auto canonical = document(version, canonical_input);
    const auto retained = read(canonical);
    verify(retained, canonical_bits, canonical);
    const auto rounded = document(version, rounding_input);
    const auto rounded_canonical = document(version, rounding_output);
    verify(read(rounded), rounding_bits, rounded_canonical);
    for (const auto token : bad) {
        const auto rejected = decode(document(version, token));
        require(!rejected.ok() && rejected.error().path == field_path && !rejected.error().message.empty(),
                rejected.ok() ? "unexpected acceptance" : rejected.error().path + ": " + rejected.error().message);
        verify(retained, canonical_bits, canonical);
        verify(read(rounded), rounding_bits, rounded_canonical);
    }
    std::array<std::thread, 4> workers;
    for (auto& worker : workers) {
        worker = std::thread([&] {
            for (int i = 0; i < 16; ++i) {
                verify(retained, canonical_bits, canonical);
                verify(read(rounded), rounding_bits, rounded_canonical);
            }
        });
    }
    for (auto& worker : workers) {
        worker.join();
    }
    std::cout << "CPP_OMS_010_AUTHENTIC uci=" << version << " message=" << api::message_name
              << " documents=2 rejections=" << bad.size() << " recovery=" << bad.size()
              << " concurrent_iterations=64\n";
}