// Authored against the pinned UCI DLZ and DLZ_RequestStatus declarations.
#include "oam.hpp"
#include "service_api.hpp"
#include "service_codec.hpp"

#include <array>
#include <cstdlib>
#include <iostream>
#include <string>
#include <string_view>
#include <utility>

namespace m = programs::oam;
namespace sc = service_codec;

namespace {
void require(bool ok, std::string_view what) {
    if (!ok) {
        std::cerr << "Authentic Time codec failure: " << what << '\n';
        std::exit(1);
    }
}

void replace(std::string& text, std::string_view old, std::string_view replacement) {
    const auto pos = text.find(old);
    require(pos != std::string::npos && text.find(old, pos + old.size()) == std::string::npos, old);
    text.replace(pos, old.size(), replacement);
}

std::string document(std::string_view release, std::string_view time) {
    std::string header = R"({"SecurityInformation":{"Classification":"U","OwnerProducer":[{"GovernmentIdentifier":"USA"}]},"MessageHeader":{"SystemID":{"UUID":"550e8400-e29b-41d4-a716-446655440000"},"Timestamp":"2026-01-02T03:04:05Z","SchemaVersion":"RELEASE","Mode":"LIVE"},"MessageData":)";
    replace(header, "RELEASE", release);
    std::string data = R"({"DLZ_ID":{"UUID":"550e8400-e29b-41d4-a716-446655440001"},"CapabilityID":{"UUID":"550e8400-e29b-41d4-a716-446655440002"},"DLZ_Type":"DLZ_STAPLE","GeneratedByWeapon":false,"DLZ_Data":{"RangeMinimum":1,"RangeTurnAndRun":2.5,"RangeProbabilityOfIntercept":3,"RangeMaxGuidance":100,"RangeOptimal":50,"RangeMaxAero":75,"TargetClosureRate":{"NorthSpeed":-12.5,"EastSpeed":0.25},"TargetRange":30,"TimeOfIntercept":INTERCEPT,"TimeToRelease":"24:00:00.000Z","TimeOfActivation":"23:59:60.00Z","TimeOfMPRF":"00:00:00Z"}})";
    replace(data, "INTERCEPT", time);
#ifdef DLZ_STATUS
    auto first = data;
    replace(first, time, R"("01:02:03.0040Z")");
    return header + R"({"RequestID":{"UUID":"550e8400-e29b-41d4-a716-446655440003"},"RequestProcessingState":"COMPLETED","DynamicLaunchZone":[)"
        + first + ',' + data + "]}}";
#else
    return header + data + '}';
#endif
}

#ifdef DLZ_STATUS
constexpr auto decode = sc::decode_DLZRequestStatusMT;
constexpr auto encode = sc::encode_DLZRequestStatusMT;
constexpr auto message = "DLZ_RequestStatus";
constexpr auto path = "DLZ_RequestStatusMT.MessageData.DynamicLaunchZone[1].DLZ_Data.TimeOfIntercept";

const m::DLZDataType& inspect(const m::DLZRequestStatusMT& result) {
    const auto& zones = result.messagedata.dynamiclaunchzone.values();
    require(zones.size() == 2 && zones[0].dlz_data.timeofintercept.value() == "01:02:03.0040Z", "ordered DLZ results");
    return zones[1].dlz_data;
}
#else
constexpr auto decode = sc::decode_DLZMT;
constexpr auto encode = sc::encode_DLZMT;
constexpr auto message = "DLZ";
constexpr auto path = "DLZ_MT.MessageData.DLZ_Data.TimeOfIntercept";

const m::DLZDataType& inspect(const m::DLZMT& result) { return result.messagedata.dlz_data; }
#endif

void valid(std::string_view release, std::string_view wire, std::string_view expected) {
    const auto decoded = decode(document(release, wire));
    require(decoded.ok(), decoded.error().path + ": " + decoded.error().message);
    const auto& time = inspect(decoded.value());
    require(time.timeofintercept.value() == expected && time.timetorelease.value() == "24:00:00.000Z" &&
            time.timeofactivation && time.timeofactivation->value() == "23:59:60.00Z" &&
            time.timeofmprf && time.timeofmprf->value() == "00:00:00Z" && !time.timeofautonomous, "checked times");
    const auto encoded = encode(decoded.value());
    require(encoded.ok(), encoded.error().path + ": " + encoded.error().message);
    require(encoded.value() == document(release, '"' + std::string(expected) + '"'), "exact encoded document");
}
} // namespace

int main(int argc, char** argv) {
    require(argc == 2, "expected UCI release string");
    const std::string_view release = argv[1];
    valid(release, R"("12:34:56.500Z")", "12:34:56.500Z");
    valid(release, R"(" \t12:34:56.123456789012345678901234567890Z\n")", "12:34:56.123456789012345678901234567890Z");
    constexpr std::array<std::pair<std::string_view, std::string_view>, 8> rejected{{
        {R"("12:34:56+00:00")", "TimeType"}, {R"("12:34:56")", "TimeType"},
        {R"("24:00:00.001Z")", "TimeType"}, {R"("12:34:61Z")", "TimeType"},
        {R"("12:34:56.Z")", "TimeType"}, {R"("12: 34:56Z")", "TimeType"},
        {"null", "string"}, {"123456", "string"},
    }};
    for (const auto& entry : rejected) {
        const auto bad = decode(document(release, entry.first));
        require(!bad && bad.error().path == path && bad.error().message.find(entry.second) != std::string::npos,
                "expected " + std::string(path) + "; got " + bad.error().path + ": " + bad.error().message);
        valid(release, R"("12:34:56.500Z")", "12:34:56.500Z");
    }
    std::cout << "CPP_OMS_013_AUTHENTIC uci=" << release << " message=" << message
              << " documents=2 rejections=" << rejected.size() << " recovery=" << rejected.size() << '\n';
}
