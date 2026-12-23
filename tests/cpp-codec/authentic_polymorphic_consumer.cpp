// CPP-OMS-014. Documents and typed expectations authored against the pinned UCI
// 2.5 / 2.6 declarations (member order, type names and facets), not produced by
// the codec under test. One message per build:
//   default             SystemMetadata   repeated, positive minimum
//   -DPOLY_SUBSYSTEM    SubsystemStatus  optional, nested, abstract-under-abstract
//   -DPOLY_OPZONE       OpZone           unbounded, and inside a Choice
#include "oam.hpp"
#include "service_api.hpp"
#include "service_codec.hpp"

#include <cstdlib>
#include <iostream>
#include <string>
#include <string_view>
#include <utility>
#include <variant>
#include <vector>

namespace m = programs::oam;
namespace sc = service_codec;

namespace {
void require(bool ok, std::string_view what) {
    if (!ok) {
        std::cerr << "Authentic polymorphic codec failure: " << what << '\n';
        std::exit(1);
    }
}

void replace(std::string& text, std::string_view old, std::string_view replacement) {
    const auto pos = text.find(old);
    require(pos != std::string::npos && text.find(old, pos + old.size()) == std::string::npos, old);
    text.replace(pos, old.size(), replacement);
}

struct Rejection {
    std::string_view old;
    std::string_view replacement;
    std::string_view path;
    std::string_view reason;
};

std::string document(std::string_view release, std::string_view data) {
    std::string header = R"({"SecurityInformation":{"Classification":"U","OwnerProducer":[{"GovernmentIdentifier":"USA"}]},"MessageHeader":{"SystemID":{"UUID":"550e8400-e29b-41d4-a716-446655440000"},"Timestamp":"2026-01-02T03:04:05Z","SchemaVersion":"RELEASE","Mode":"LIVE"},"MessageData":)";
    replace(header, "RELEASE", release);
    return header + std::string(data) + '}';
}

#if defined(POLY_SUBSYSTEM)
constexpr auto message = "SubsystemStatus";
constexpr auto decode = sc::decode_SubsystemStatusMT;
constexpr auto encode = sc::encode_SubsystemStatusMT;
constexpr std::string_view data = R"({"SubsystemID":{"UUID":"550e8400-e29b-41d4-a716-446655440001"},"SubsystemState":"OPERATE","About":{"Model":"pod"},"ExtendedStatus":{"$type":"FuelSubsystemExtendedStatusType","RefuelingStatus":{"RefuelingLatched":""}},"SubsystemComponent":[{"ComponentID":{"UUID":"550e8400-e29b-41d4-a716-446655440002"},"ComponentState":"OPERATIONAL","ExtendedStatus":{"$type":"FuelTankComponentExtendedStatusType","FuelQuantity":12.5,"PumpData":[{"FlowRate":1.5}]}},{"ComponentID":{"UUID":"550e8400-e29b-41d4-a716-446655440003"},"ComponentState":"DEGRADED","ExtendedStatus":{"$type":"PumpComponentExtendedStatusType","Direction":"inbound"}},{"ComponentID":{"UUID":"550e8400-e29b-41d4-a716-446655440004"},"ComponentState":"OFF","ExtendedStatus":{"$type":"FuelSubsystemExtendedStatusType"}}]})";

void inspect(const m::SubsystemStatusMT& value) {
    const auto& body = value.messagedata;
    const auto& fuel = std::get<m::FuelSubsystemExtendedStatusType>(body.extendedstatus.value().value);
    require(fuel.refuelingstatus.value().refuelinglatched.has_value() && !fuel.fuelcenterofgravity, "subsystem");
    const auto& components = body.subsystemcomponent.values();
    require(components.size() == 3, "components");
    const auto& tank = std::get<m::FuelTankComponentExtendedStatusType>(components[0].extendedstatus.value().value);
    require(tank.fuelquantity.value() == 12.5 && !tank.fuelpercent && tank.pumpdata.values().size() == 1 &&
                tank.pumpdata.values()[0].flowrate == 1.5, "tank");
    const auto& pump = std::get<m::PumpComponentExtendedStatusType>(components[1].extendedstatus.value().value);
    require(pump.direction.value().value() == "inbound", "pump");
    require(std::holds_alternative<m::FuelSubsystemExtendedStatusType>(components[2].extendedstatus.value().value),
            "inherited-branch alternative");
}

#define EXT "SubsystemStatusMT.MessageData.ExtendedStatus"
#define PART "SubsystemStatusMT.MessageData.SubsystemComponent"
const std::vector<Rejection> rejections{
    {R"("ExtendedStatus":{"$type":"FuelSubsystemExtendedStatusType","RefuelingStatus")",
     R"("ExtendedStatus":{"RefuelingStatus")", EXT, "requires a \"$type\" member"},
    // A sibling under the wider base is not a SubsystemExtendedStatusPET.
    {R"("$type":"FuelSubsystemExtendedStatusType","RefuelingStatus")",
     R"("$type":"PumpComponentExtendedStatusType","RefuelingStatus")", EXT ".$type", "not a concrete"},
    {R"("$type":"PumpComponentExtendedStatusType")", R"("$type":"SubsystemExtendedStatusPET")",
     PART "[1].ExtendedStatus.$type", "not a concrete"},
    {R"("$type":"PumpComponentExtendedStatusType")",
     R"("$type":"PumpComponentExtendedStatusType","$type":"PumpComponentExtendedStatusType")", "$", "duplicate"},
    {R"("FuelQuantity":12.5)", R"("FuelQuantity":-1)", PART "[0].ExtendedStatus.FuelQuantity", "check"},
    {R"("FuelQuantity":12.5,)", "", PART "[0].ExtendedStatus", "missing required member"},
    {R"("FlowRate":1.5)", R"("FlowRate":"1.5")", PART "[0].ExtendedStatus.PumpData[0].FlowRate", "Float64"},
    {R"("Direction":"inbound")", R"("FuelQuantity":1)", PART "[1].ExtendedStatus", "unknown member"},
};

std::string typed(m::SubsystemStatusMT value) {
    value.messagedata.extendedstatus = m::SubsystemExtendedStatusPET{m::FuelSubsystemExtendedStatusType{}};
    value.messagedata.subsystemcomponent = decltype(value.messagedata.subsystemcomponent)::create({}).value();
    return R"({"SubsystemID":{"UUID":"550e8400-e29b-41d4-a716-446655440001"},"SubsystemState":"OPERATE","About":{"Model":"pod"},"ExtendedStatus":{"$type":"FuelSubsystemExtendedStatusType"}})" +
           std::string("\n") + encode(value).value();
}
#elif defined(POLY_OPZONE)
constexpr auto message = "OpZone";
constexpr auto decode = sc::decode_OpZoneMT;
constexpr auto encode = sc::encode_OpZoneMT;
constexpr std::string_view data = R"({"DataLinkIdentifier":[{"$type":"DiscreteDataLinkIdentifierType","LocalDiscreteIdentifier":7},{"$type":"SpecialCodeDataLinkIdentifierType"},{"$type":"Link11_DataLinkIdentifierType","TrackNumber":"1234"}],"OpZoneID":{"UUID":"550e8400-e29b-41d4-a716-446655440001"},"Category":"FILTER_AREA","CategoryUniqueData":{"FilterArea":[{"$type":"MTI_OpZoneFilterAreaType","FilterType":"INCLUSION","MinimumSNR":2.5},{"$type":"MTI_STANAG_4607_OpZoneFilterAreaType","FilterType":"BOTH","Job":[4,5],"TargetClassification":["TRACKED_VEHICLE_LIVE_TARGET"]},{"$type":"TrackingOpZoneFilterAreaType","FilterType":"EXCLUSION","Ranking":{"Priority":3}}]},"Zone":{"Shape":{"Ellipse":{"SemiMajorAxisLength":100,"SemiMinorAxisLength":50,"Orientation":0.25,"CenterPointChoice":{"AbsolutePoint":{"Latitude":0.5,"Longitude":-1.25}}}}},"SituationalAwareness":true})";

void inspect(const m::OpZoneMT& value) {
    const auto& links = value.messagedata.datalinkidentifier.values();
    require(links.size() == 3 &&
                std::get<m::DiscreteDataLinkIdentifierType>(links[0].value).localdiscreteidentifier.value() == 7 &&
                !std::get<m::SpecialCodeDataLinkIdentifierType>(links[1].value).specialcode2 &&
                std::get<m::Link11DataLinkIdentifierType>(links[2].value).tracknumber.value() == "1234",
            "data link identifiers");
    const auto& areas = std::get<m::OpZoneCategoryType::FilterArea>(
                            value.messagedata.categoryuniquedata.value().value).value.values();
    require(areas.size() == 3 && std::get<m::MTIOpZoneFilterAreaType>(areas[0].value).minimumsnr == 2.5, "MTI");
    const auto& stanag = std::get<m::MTISTANAG4607OpZoneFilterAreaType>(areas[1].value);
    require(stanag.job.values().size() == 2 && stanag.job.values()[1].value() == 5 && !stanag.minimumsnr &&
                stanag.targetclassification.values().size() == 1,
            "derived from a concrete type");
    require(std::get<m::TrackingOpZoneFilterAreaType>(areas[2].value).ranking.value().priority.value() == 3,
            "tracking");
}

#define LINK "OpZoneMT.MessageData.DataLinkIdentifier"
#define AREA "OpZoneMT.MessageData.CategoryUniqueData.FilterArea"
const std::vector<Rejection> rejections{
    {R"({"$type":"SpecialCodeDataLinkIdentifierType"})", "{}", LINK "[1]", "requires a \"$type\" member"},
    {R"("$type":"Link11_DataLinkIdentifierType")", R"("$type":"Link11DataLinkIdentifierType")",
     LINK "[2].$type", "not a concrete"},
    {R"("$type":"DiscreteDataLinkIdentifierType")", R"("$type":"DataLinkIdentifierPET")", LINK "[0].$type",
     "not a concrete"},
    {R"("$type":"TrackingOpZoneFilterAreaType")", R"("$type":"SpecialCodeDataLinkIdentifierType")",
     AREA "[2].$type", "not a concrete"},
    {R"("$type":"MTI_STANAG_4607_OpZoneFilterAreaType")", R"("$type":"MTI_OpZoneFilterAreaType")", AREA "[1]",
     "unknown member"},
    {R"("TrackNumber":"1234")", R"("TrackNumber":"9999")", LINK "[2].TrackNumber", "check"},
    {R"("Job":[4,5])", R"("Job":[4,false])", AREA "[1].Job[1]", "number"},
    {R"("Priority":3)", R"("Priority":65536)", AREA "[2].Ranking.Priority", "domain"},
};

std::string typed(m::OpZoneMT value) {
    using Links = decltype(value.messagedata.datalinkidentifier);
    value.messagedata.datalinkidentifier =
        Links::create({m::DataLinkIdentifierPET{m::SpecialCodeDataLinkIdentifierType{}}}).value();
    value.messagedata.categoryuniquedata.reset();
    return R"({"DataLinkIdentifier":[{"$type":"SpecialCodeDataLinkIdentifierType"}],"OpZoneID":{"UUID":"550e8400-e29b-41d4-a716-446655440001"},"Category":"FILTER_AREA","Zone":{"Shape":{"Ellipse":{"SemiMajorAxisLength":100,"SemiMinorAxisLength":50,"Orientation":0.25,"CenterPointChoice":{"AbsolutePoint":{"Latitude":0.5,"Longitude":-1.25}}}}},"SituationalAwareness":true})" +
           std::string("\n") + encode(value).value();
}
#else
constexpr auto message = "SystemMetadata";
constexpr auto decode = sc::decode_SystemMetadataMT;
constexpr auto encode = sc::encode_SystemMetadataMT;
constexpr std::string_view data = R"({"MetadataID":{"UUID":"550e8400-e29b-41d4-a716-446655440001"},"SystemID":{"UUID":"550e8400-e29b-41d4-a716-446655440002"},"Metadata":[{"$type":"Link16_SystemMetadataType","Data":{}},{"$type":"Link16_SystemMetadataType","Data":{"Airborne":""}}]})";

void inspect(const m::SystemMetadataMT& value) {
    const auto& items = value.messagedata.metadata.values();
    require(items.size() == 2 && !std::get<m::Link16SystemMetadataType>(items[0].value).data.airborne &&
                std::get<m::Link16SystemMetadataType>(items[1].value).data.airborne.has_value(), "metadata");
}

#define ITEM "SystemMetadataMT.MessageData.Metadata"
const std::vector<Rejection> rejections{
    {R"({"$type":"Link16_SystemMetadataType","Data":{}})", R"({"Data":{}})", ITEM "[0]",
     "requires a \"$type\" member"},
    {R"("$type":"Link16_SystemMetadataType","Data":{}})", R"("$type":"SystemMetadataPET","Data":{}})",
     ITEM "[0].$type", "not a concrete"},
    {R"("$type":"Link16_SystemMetadataType","Data":{}})", R"("$type":"Link16_MetadataType","Data":{}})",
     ITEM "[0].$type", "not a concrete"},
    {R"("$type":"Link16_SystemMetadataType","Data":{}})", R"("$type":7,"Data":{}})", ITEM "[0].$type",
     "expected string"},
    {R"("Data":{}})", R"("Data":{},"Extra":1})", ITEM "[0]", "unknown member"},
    {R"(,"Data":{}})", "}", ITEM "[0]", "missing required member"},
    {R"("Airborne":"")", R"("Airborne":"x")", ITEM "[1].Data.Airborne", "check"},
    {R"("Metadata":[{"$type":"Link16_SystemMetadataType","Data":{}},{"$type":"Link16_SystemMetadataType","Data":{"Airborne":""}}])",
     R"("Metadata":[])", ITEM, "0 occurrence(s)"},
};

std::string typed(m::SystemMetadataMT value) {
    using Items = decltype(value.messagedata.metadata);
    // Drop the second item and keep the first, through the checked container.
    value.messagedata.metadata = Items::create({value.messagedata.metadata.values()[0]}).value();
    return R"({"MetadataID":{"UUID":"550e8400-e29b-41d4-a716-446655440001"},"SystemID":{"UUID":"550e8400-e29b-41d4-a716-446655440002"},"Metadata":[{"$type":"Link16_SystemMetadataType","Data":{}}]})" +
           std::string("\n") + encode(value).value();
}
#endif

}  // namespace

int main(int argc, char** argv) {
    require(argc == 2, "expected UCI release string");
    const std::string_view release = argv[1];
    const std::string good = document(release, data);
    const auto valid = [&good] {
        const auto decoded = decode(good);
        require(decoded.ok(), decoded.error().path + ": " + decoded.error().message);
        inspect(decoded.value());
        const auto encoded = encode(decoded.value());
        require(encoded.ok() && encoded.value() == good, "exact encoded document");
    };
    valid();

    // A typed value edited through the model alone, against an authored body.
    const std::string both = typed(decode(good).value());
    const auto split = both.find('\n');
    require(document(release, std::string_view(both).substr(0, split)) == both.substr(split + 1),
            "independent typed encode");

    for (const Rejection& entry : rejections) {
        std::string bad = good;
        replace(bad, entry.old, entry.replacement);
        const auto result = decode(bad);
        require(!result && result.error().path == entry.path &&
                    result.error().message.find(entry.reason) != std::string::npos,
                "expected " + std::string(entry.path) + "; got " + result.error().path + ": " + result.error().message);
        valid();
    }
    std::cout << "CPP_OMS_014_AUTHENTIC uci=" << release << " message=" << message
              << " documents=2 rejections=" << rejections.size() << " recovery=" << rejections.size() << '\n';
}
