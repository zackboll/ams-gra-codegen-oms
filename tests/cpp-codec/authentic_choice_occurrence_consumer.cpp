// Offline witnesses for both pinned UCI releases. Wire text is handwritten.
#include "oam.hpp"
#include "service_api.hpp"
#include "service_codec.hpp"

#include <array>
#include <cstdlib>
#include <iostream>
#include <string>
#include <string_view>
#include <type_traits>
#include <variant>

namespace m = programs::oam;
namespace sc = service_codec;
namespace api = service_api::function_f::exchange_out;

namespace {
void require(bool ok, std::string_view context) {
    if (!ok) {
        std::cerr << "Authentic Choice occurrence check failed: " << context << '\n';
        std::exit(1);
    }
}

#if defined(CHOICE_BOUNDED)
static_assert(api::message_name == "NavigationCapability");
static_assert(std::is_same_v<api::Payload, m::NavigationCapabilityMT>);
using Option = m::PlannedNavigationCapabilityOptionEnum;
using Choice = m::NavigationCapabilityOptionsChoiceType;
using Branch = Choice::MissionPlanNavigation;
constexpr auto decode = sc::decode_NavigationCapabilityMT;
constexpr auto encode = sc::encode_NavigationCapabilityMT;
constexpr std::string_view site = "NavigationCapabilityMT.MessageData.Capability[0].CapabilityOptions";
constexpr std::string_view key = "MissionPlanNavigation";
constexpr std::string_view prefix =
    R"({"Capability":[{"CapabilityID":{"UUID":"550e8400-e29b-41d4-a716-446655440000"},)"
    R"("AcceptedInterface":["CAPABILITY_COMMAND"],"CapabilityType":"MISSION_PLAN_NAVIGATION","CapabilityOptions":)";
constexpr std::string_view suffix = R"(,"RelativePointSupport":true,"MovingPointSupport":false,"ConstraintSupport":["ALTITUDE"]}]})";
constexpr std::string_view minimum = R"({"MissionPlanNavigation":["MISSION_ID"]})";
constexpr std::string_view multiple = R"({"MissionPlanNavigation":["ROUTE_ID","MISSION_ID","PATH_ID","SEGMENT_ID"]})";
constexpr std::string_view too_many = R"({"MissionPlanNavigation":["ROUTE_ID","MISSION_ID","PATH_ID","SEGMENT_ID","ROUTE_ID"]})";
constexpr std::string_view bad_item = R"({"MissionPlanNavigation":["ROUTE_ID","INVALID"]})";
constexpr std::string_view conflict = R"({"MissionPlanNavigation":["ROUTE_ID"],"LoiterNavigation":[]})";

auto& selection(api::Payload& value) {
    auto& capabilities = value.messagedata.capability.values();
    require(capabilities.size() == 1 && capabilities[0].relativepointsupport && !capabilities[0].movingpointsupport,
            "capability record contents");
    // The enclosing carrier exposes a const view, even for a mutable payload.
    return capabilities[0].capabilityoptions;
}

void verify(api::Payload& value, bool multi) {
    const auto& selected = selection(value);
    require(selected && std::holds_alternative<Branch>(selected->value), "bounded branch");
    const auto& values = std::get<Branch>(selected->value).value.values();
    require(multi ? values.size() == 4 && values[0] == Option::ROUTEID && values[1] == Option::MISSIONID &&
                        values[2] == Option::PATHID && values[3] == Option::SEGMENTID
                  : values.size() == 1 && values[0] == Option::MISSIONID,
            "bounded count, typed values and order");
}
#else
static_assert(api::message_name == "ServiceConfigurationParams");
static_assert(std::is_same_v<api::Payload, m::ServiceConfigurationParamsMT>);
using Choice = m::ConfigurationParameterValueRestrictionsType;
using Branch = Choice::Enumeration;
constexpr auto decode = sc::decode_ServiceConfigurationParamsMT;
constexpr auto encode = sc::encode_ServiceConfigurationParamsMT;
constexpr std::string_view site = "ServiceConfigurationParamsMT.MessageData.Category[0].Parameter[0].TypeSpecificRestrictions";
constexpr std::string_view key = "Enumeration";
constexpr std::string_view prefix =
    R"({"ServiceID":{"UUID":"550e8400-e29b-41d4-a716-446655440000"},)"
    R"("Category":[{"Category":"Display","Parameter":[{"ParameterID":{"UUID":"550e8400-e29b-41d4-a716-446655440000"},)"
    R"("Name":"Theme","Value":"Mono","DefaultValue":"Mono","UserModifiable":true,"Type":"ENUM","TypeSpecificRestrictions":)";
constexpr std::string_view suffix = "}]}]}";
constexpr std::string_view minimum = R"({"Enumeration":["Mono"]})";
constexpr std::string_view multiple = R"({"Enumeration":["Mono","Colour","HighContrast"]})";
constexpr std::string_view bad_item = R"({"Enumeration":["Mono","123456789012345678901234567890123"]})";
constexpr std::string_view conflict = R"({"Enumeration":["Mono"],"Range":{"Min":0}})";

void verify(const api::Payload& value, bool multi) {
    const auto& categories = value.messagedata.category.values();
    require(categories.size() == 1 && categories[0].category.value() == "Display", "category contents");
    const auto& parameters = categories[0].parameter.values();
    require(parameters.size() == 1 && parameters[0].name.value() == "Theme" && parameters[0].usermodifiable,
            "parameter contents");
    const auto& selected = parameters[0].typespecificrestrictions;
    require(selected && std::holds_alternative<Branch>(selected->value), "unbounded branch");
    const auto& values = std::get<Branch>(selected->value).value.values();
    require(values.size() == (multi ? 3U : 1U) && values[0].value() == "Mono" &&
                (!multi || (values[1].value() == "Colour" && values[2].value() == "HighContrast")),
            "unbounded count, checked values and order");
}
#endif

std::string document(std::string_view version, std::string_view selection, bool reordered = false) {
    std::string header = R"("SecurityInformation":{"Classification":"U","OwnerProducer":[{"GovernmentIdentifier":"USA"}]},)"
        R"("MessageHeader":{"SystemID":{"UUID":"550e8400-e29b-41d4-a716-446655440000"},"Timestamp":"2026-01-02T03:04:05Z","SchemaVersion":")";
    header += version;
    header += R"(","Mode":"LIVE"})";
    const std::string data = "\"MessageData\":" + std::string(prefix) + std::string(selection) + std::string(suffix);
    return reordered ? "{ " + data + ", " + header + " }" : '{' + header + ',' + data + '}';
}

void accept(std::string_view version, std::string_view text, bool multi) {
    auto result = decode(document(version, text, true));
    require(result.ok(), result.error().path + ": " + result.error().message);
    require(result.value().messageheader.schemaversion.value() == version, "schema version");
    verify(result.value(), multi);
    const auto encoded = encode(result.value());
    require(encoded.ok() && encoded.value() == document(version, text), "canonical authentic encoding");
}
}  // namespace

int main(int argc, char** argv) {
    require(argc == 2, "expected release version argument");
    const std::string_view version(argv[1]);
    accept(version, minimum, false);
    accept(version, multiple, true);
    const std::string member_path = std::string(site) + '.' + std::string(key);
    const std::string bad_item_path = member_path + "[1]";
    const std::string empty = "{\"" + std::string(key) + "\":[]}";
    const std::string scalar = "{\"" + std::string(key) + "\":\"sample\"}";
    struct Invalid { std::string_view selection; std::string_view path; std::string_view reason; };
    const Invalid invalid[] = {
        {"{}", site, "exactly one"}, {conflict, site, "exactly one"},
        {empty, member_path, "0 occurrence"}, {scalar, member_path, "array"},
        {bad_item, bad_item_path, ""},
#if defined(CHOICE_BOUNDED)
        {too_many, member_path, "5 occurrence"},
#endif
    };
    std::size_t rejected = 0;
    for (const auto& row : invalid) {
        const auto failure = decode(document(version, row.selection));
        require(!failure && failure.error().path == row.path && !failure.error().message.empty() &&
                    failure.error().message.find(row.reason) != std::string::npos,
                failure.error().path + ": " + failure.error().message);
        accept(version, multiple, true);
        ++rejected;
    }
    std::cout << "CPP_OMS_012_AUTHENTIC uci=" << version << " message=" << api::message_name
              << " documents=2 rejections=" << rejected << " recovery=" << rejected << '\n';
}