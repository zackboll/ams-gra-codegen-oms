// CPP-OMS-015. Independent wire and typed-value expectations from the synthetic
// schema: an optional member of an abstract type with no concrete descendants
// has one legal state, absence. None of these was produced by the codec.
#include "oam.hpp"
#include "service_api.hpp"
#include "service_codec.hpp"

#include <array>
#include <cstdlib>
#include <iostream>
#include <optional>
#include <string>
#include <string_view>
#include <type_traits>
#include <utility>
#include <variant>
#include <vector>

namespace m = programs::oam;
namespace sc = service_codec;

namespace {
// The model has no storage for an uninhabited member, so no caller can set one.
#define ABSENT_MEMBER(member)                                                              \
    template <typename T, typename = void> struct has_##member : std::false_type {};        \
    template <typename T>                                                                  \
    struct has_##member<T, std::void_t<decltype(std::declval<T>().member)>> : std::true_type {}
ABSENT_MEMBER(head);
ABSENT_MEMBER(middle);
ABSENT_MEMBER(tail);
ABSENT_MEMBER(only);
ABSENT_MEMBER(extension);
ABSENT_MEMBER(name);
static_assert(has_name<m::Holder>::value, "the detector must see a stored member");
static_assert(!has_head<m::Holder>::value && !has_middle<m::Holder>::value && !has_tail<m::Holder>::value);
static_assert(!has_only<m::Hollow>::value && std::is_empty_v<m::Hollow>);
static_assert(!has_extension<m::Leaf>::value && !has_extension<m::Bare>::value);

void require(bool ok, std::string_view what) {
    if (!ok) {
        std::cerr << "uninhabited codec check failed: " << what << '\n';
        std::exit(1);
    }
}

template <typename T>
T take(sc::CodecResult<T> result) {
    require(result.ok(), result.error().path + ": " + result.error().message);
    return std::move(result).value();
}

constexpr auto canonical =
    R"({"Required":{"Name":"n","Note":""},"Optional":{},)"
    R"("Items":[{"$type":"Leaf","Count":3},{"$type":"Bare"}],)"
    R"("Picks":[{"Held":{"Name":"h"}},{"Void":{}}]})";

void round_trip() {
    const m::ReportType value = take(sc::decode_ReportType(canonical));
    require(value.required.name == "n" && value.required.note == std::optional<std::string>(""), "required");
    require(value.optional.has_value(), "a present empty object stays present");
    const auto& items = value.items.values();
    require(items.size() == 2 && std::get<m::Leaf>(items[0].value).count.value() == 3 &&
                std::holds_alternative<m::Bare>(items[1].value), "items");
    require(value.picks.values().size() == 2, "picks");
    require(take(sc::encode_ReportType(value)) == canonical, "canonical round trip");

    // Every position elided: no leading, doubled or trailing separator.
    const std::string minimal = R"({"Required":{"Name":""}})";
    const m::ReportType small = take(sc::decode_ReportType(minimal));
    require(!small.optional && small.items.values().empty() && !small.required.note, "minimal");
    require(take(sc::encode_ReportType(small)) == minimal, "minimal round trip");

    require(take(sc::encode_Hollow(take(sc::decode_Hollow("{}")))) == "{}", "hollow payload");
    require(take(sc::encode_Hollow(take(sc::decode_Hollow(R"({"$type":"Hollow"})")))) == "{}",
            "own $type is accepted and not re-emitted");
}

struct Rejection {
    std::string json;
    std::string path;
};

std::size_t rejections() {
    std::size_t count = 0;
    // Whatever JSON value it carries, a present uninhabited member is refused.
    for (const char* member : {"Head", "Middle", "Tail"}) {
        for (const char* text : {"null", "{}", "[]", "\"\"", "0", "false", R"({"$type":"Sealed","Secret":"s"})",
                                 R"({"$type":"Reserved"})"}) {
            const std::string json = std::string(R"({"Required":{"Name":"n",")") + member + "\":" + text + "}}";
            const auto result = sc::decode_ReportType(json);
            require(!result.ok() && result.error().path == "ReportType.Required", json);
            require(result.error().message == std::string("unknown member \"") + member + "\"", json);
            ++count;
        }
    }
    const std::vector<Rejection> others = {
        {R"({"Required":{"Name":"n"},"Optional":{"Only":{}}})", "ReportType.Optional"},
        {R"({"Required":{"Name":"n"},"Items":[{"$type":"Leaf","Count":1,"Extension":{}}]})", "ReportType.Items[0]"},
        {R"({"Required":{"Name":"n"},"Items":[{"$type":"Bare","Extension":null}]})", "ReportType.Items[0]"},
        {R"({"Required":{"Name":"n"},"Picks":[{"Held":{"Name":"h","Head":{}}}]})", "ReportType.Picks[0].Held"},
        // No concrete type is invented for the uninhabited declarations.
        {R"({"Required":{"Name":"n"},"Items":[{"$type":"Sealed"}]})", "ReportType.Items[0].$type"},
        {R"({"Required":{"Name":"n"},"Items":[{"$type":"Base"}]})", "ReportType.Items[0].$type"},
        // Required members are still required.
    };
    for (const Rejection& entry : others) {
        const auto result = sc::decode_ReportType(entry.json);
        require(!result.ok(), entry.json);
        require(result.error().path == entry.path, entry.json + " at " + result.error().path);
        ++count;
    }
    // Required members are still required.
    for (const auto& [json, path, member] :
         {std::array<const char*, 3>{R"({"Required":{}})", "ReportType.Required", "Name"},
          std::array<const char*, 3>{R"({"Required":{"Name":"n"},"Items":[{"$type":"Leaf"}]})", "ReportType.Items[0]",
                                     "Count"}}) {
        const auto result = sc::decode_ReportType(json);
        require(!result.ok() && result.error().path == path, json);
        require(result.error().message == std::string("missing required member \"") + member + "\"", json);
        ++count;
    }
    const auto hollow = sc::decode_Hollow(R"({"Only":{}})");
    require(!hollow.ok() && hollow.error().path == "Hollow", "payload member");
    return count + 1;
}
}  // namespace

int main() {
    round_trip();
    const std::size_t rejected = rejections();
    round_trip();
    std::cout << "CPP_OMS_015_UNINHABITED rejections=" << rejected << '\n';
    return 0;
}
