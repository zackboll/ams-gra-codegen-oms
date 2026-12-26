// CPP-OMS-016. Documents and typed expectations authored against the pinned UCI
// 2.5 / 2.6 declarations, not produced by the codec under test. Each message
// reaches all three Unicode 3.1 profiles through `DefaultPackingPlan`, a closed
// abstract value. One message per build:
//   default                  AO_CapabilityStatus
//   -DUNICODE_SAR_STATUS     SAR_CapabilityStatus
//   -DUNICODE_AO_SETTINGS    AO_SettingsCommand
//   -DUNICODE_SAR_SETTINGS   SAR_SettingsCommand
#include "oam.hpp"
#include "service_api.hpp"
#include "service_codec.hpp"

#include <cstdlib>
#include <iostream>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace sc = service_codec;

namespace {
void require(bool ok, std::string_view what) {
    if (!ok) {
        std::cerr << "Authentic Unicode 3.1 codec failure: " << what << '\n';
        std::exit(1);
    }
}

#define UUID_1 R"({"UUID":"550e8400-e29b-41d4-a716-446655440001"})"
#define STATUS_DATA R"("CapabilityStatus":[{"CapabilityID":)" UUID_1 R"(,"Availability":"AVAILABLE"}])"
#define COMMAND_DATA R"("CommandID":)" UUID_1 R"(,"CommandState":"NEW","SubsystemID":)" UUID_1

#if defined(UNICODE_SAR_STATUS)
constexpr auto message = "SAR_CapabilityStatus";
constexpr auto root = "SAR_CapabilityStatusMT";
constexpr auto decode = sc::decode_SARCapabilityStatusMT;
constexpr auto encode = sc::encode_SARCapabilityStatusMT;
constexpr std::string_view data = STATUS_DATA;
#elif defined(UNICODE_AO_SETTINGS)
constexpr auto message = "AO_SettingsCommand";
constexpr auto root = "AO_SettingsCommandMT";
constexpr auto decode = sc::decode_AOSettingsCommandMT;
constexpr auto encode = sc::encode_AOSettingsCommandMT;
constexpr std::string_view data = COMMAND_DATA;
#elif defined(UNICODE_SAR_SETTINGS)
constexpr auto message = "SAR_SettingsCommand";
constexpr auto root = "SAR_SettingsCommandMT";
constexpr auto decode = sc::decode_SARSettingsCommandMT;
constexpr auto encode = sc::encode_SARSettingsCommandMT;
constexpr std::string_view data = COMMAND_DATA;
#else
constexpr auto message = "AO_CapabilityStatus";
constexpr auto root = "AO_CapabilityStatusMT";
constexpr auto decode = sc::decode_AOCapabilityStatusMT;
constexpr auto encode = sc::encode_AOCapabilityStatusMT;
constexpr std::string_view data = STATUS_DATA;
#endif

// U+0661 (2 bytes), U+1369 (3 bytes), U+1D7CE (4 bytes) in `\d` positions.
const std::string day = "2\xD9\xA1\xE1\x8D\xA9\xF0\x9D\x9F\x8E" "1225";
const std::string stamp = "2\xD9\xA1\xE1\x8D\xA9\xF0\x9D\x9F\x8E" "12252359";
const std::string location = "+3\xD9\xA1.123456-104.12345\xF0\x9D\x9F\x8E";
const std::string day_blank(8, ' ');

std::string document(std::string_view release, const std::string& plan) {
    std::string text = R"({"SecurityInformation":{"Classification":"U","OwnerProducer":[{"GovernmentIdentifier":"USA"}]},"MessageHeader":{"SystemID":{"UUID":"550e8400-e29b-41d4-a716-446655440000"},"Timestamp":"2026-01-02T03:04:05Z","SchemaVersion":")";
    text += release;
    text += R"(","Mode":"LIVE"},"MessageData":{)";
    text += data;
    text += R"(,"DefaultPackingPlan":)" + plan + "}}";
    return text;
}

/// The revised plan: every Unicode profile, `TGT_LOC` required.
std::string revised(const std::string& file_date, const std::string& image_date,
                    const std::string& time, const std::string& place) {
    return R"({"$type":"NITF_PackingPlanRevA_Type","FileHeader":{"FileSecurityClassification":"U","FileSecuritySourceDate":")" +
           file_date + R"("},"ImageSubheader":{"ImageSecurityClassification":"U","ImageDowngradeDate":")" +
           image_date + R"("},"MSTGTA":{"TGT_LTIOV":")" + time + R"(","TGT_LOC":")" + place + R"("}})";
}

std::string basic(const std::string& file_date, const std::string& time) {
    return R"({"$type":"NITF_PackingPlanType","FileHeader":{"FileSecuritySourceDate":")" + file_date +
           R"("},"ACFTB":{"AC_TO":")" + time + R"("}})";
}
}  // namespace

int main(int argc, char** argv) {
    require(argc == 2, "expected UCI release string");
    const std::vector<std::string> documents = {
        document(argv[1], revised(day, day_blank, stamp, location)),
        document(argv[1], revised(day_blank, day, std::string(12, ' '), "395959.99N1045959.99W")),
        document(argv[1], basic(day, stamp)),
    };
    const auto valid = [&documents] {
        for (const std::string& good : documents) {
            const auto decoded = decode(good);
            require(decoded.ok(), decoded.error().path + ": " + decoded.error().message);
            const auto encoded = encode(decoded.value());
            require(encoded.ok() && encoded.value() == good, "exact encoded document");
        }
    };
    valid();

    const std::string plan = std::string(root) + ".MessageData.DefaultPackingPlan";
    struct Rejection {
        std::string plan;
        std::string path;
        std::string type;
    };
    const std::vector<Rejection> table = {
        // U+0BE6 is Nd only after Unicode 3.1.
        {revised("2\xE0\xAF\xA6" "261225", day, stamp, location), ".FileHeader.FileSecuritySourceDate",
         "NITF_DateType"},
        {revised(day, "2026122", stamp, location), ".ImageSubheader.ImageDowngradeDate", "NITF_DateType"},
        {revised(day, day, "\xD9\xA2" "02612252359", location), ".MSTGTA.TGT_LTIOV", "NITF_DateAndTimeType"},
        {revised(day, day, stamp, "395959.99N1045959.99"), ".MSTGTA.TGT_LOC",
         "NITF_MSTGTA_TargetLocationType"},
        {basic("", stamp), ".FileHeader.FileSecuritySourceDate", "NITF_DateType"},
        {basic(day, "20261225235"), ".ACFTB.AC_TO", "NITF_DateAndTimeType"},
    };
    std::size_t rejections = 0;
    for (const Rejection& entry : table) {
        const auto result = decode(document(argv[1], entry.plan));
        require(!result && result.error().path == plan + entry.path &&
                    result.error().message == "value rejected by the generated model's " + entry.type + " check",
                "expected " + plan + entry.path + "; got " + result.error().path + ": " + result.error().message);
        ++rejections;
        valid();
    }
    std::cout << "CPP_OMS_016_AUTHENTIC uci=" << argv[1] << " message=" << message
              << " documents=" << documents.size() << " rejections=" << rejections
              << " recovery=" << rejections << '\n';
}
