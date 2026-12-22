// CPP-OMS-014. Independent wire and typed-value expectations from the
// synthetic schema and OMSC-SPC-013 Rev B section 6.1.2; none of them was
// produced by the codec under test.
#include "oam.hpp"
#include "service_api.hpp"
#include "service_codec.hpp"

#include <array>
#include <cstdlib>
#include <iostream>
#include <optional>
#include <string>
#include <string_view>
#include <thread>
#include <utility>
#include <variant>
#include <vector>

namespace m = programs::oam;
namespace sc = service_codec;

namespace {
void require(bool ok, std::string_view what) {
    if (!ok) {
        std::cerr << "polymorphic codec check failed: " << what << '\n';
        std::exit(1);
    }
}

template <typename T>
T take(sc::CodecResult<T> result) {
    require(result.ok(), result.error().path + ": " + result.error().message);
    return std::move(result).value();
}

using Int = decltype(m::Circle::radius);
Int number(std::int64_t value) { return Int::create(value).value(); }
m::Percent percent(std::uint64_t value) { return m::Percent::create(value).value(); }

// ---- documents ---------------------------------------------------------------

constexpr auto minimal = R"({"Required":{"$type":"Circle","Tag":"c","Radius":7}})";

// Members reordered, "$type" not first: canonical form is restated below.
constexpr auto authored = R"({
 "Groups":[{"Picks":[
     {"One":{"Radius":1,"$type":"Circle","Tag":"one"}},
     {"Maybe":{"$type":"Box","Tag":"maybe","Sides":4,"Width":1}},
     {"Pair":[{"$type":"Circle","Tag":"p0","Radius":2},{"$type":"Tile","Tag":"p1","Sides":3,"Width":2}]},
     {"Many":[{"$type":"Cluster","Tag":"deep","Signals":[{"$type":"Ping"},{"Count":-5,"$type":"Pong"}]}]},
     {"Many":[]}],
   "Signal":{"$type":"Pong"}},
  {"Signal":{"$type":"Ping"}}],
 "Exact":{"$type":"Box","Tag":"exact","Sides":4,"Width":100},
 "Narrow":{"Width":9,"Sides":6,"Tag":"narrow","Marks":[1,2],"$type":"Tile","Rank":0},
 "Unbounded":[{"$type":"Box","Tag":"u0","Sides":4,"Width":5},{"$type":"Tile","Tag":"u1","Sides":4,"Width":5}],
 "Bounded":[{"$type":"Cluster","Tag":"empty"},{"$type":"Circle","Tag":"b1","Radius":-1}],
 "Optional":{"$type":"Box","Rank":100,"Tag":"opt","Sides":5,"Width":50},
 "Required":{"Sides":3,"Width":10,"Marks":[],"Tag":"req","\u0024type":"Tile"}
})";

constexpr auto canonical =
    R"({"Required":{"$type":"Tile","Tag":"req","Sides":3,"Width":10},)"
    R"("Optional":{"$type":"Box","Tag":"opt","Rank":100,"Sides":5,"Width":50},)"
    R"("Bounded":[{"$type":"Cluster","Tag":"empty"},{"$type":"Circle","Tag":"b1","Radius":-1}],)"
    R"("Unbounded":[{"$type":"Box","Tag":"u0","Sides":4,"Width":5},{"$type":"Tile","Tag":"u1","Sides":4,"Width":5}],)"
    R"("Narrow":{"$type":"Tile","Tag":"narrow","Rank":0,"Sides":6,"Width":9,"Marks":[1,2]},)"
    R"("Exact":{"Tag":"exact","Sides":4,"Width":100},)"
    R"("Groups":[{"Signal":{"$type":"Pong"},"Picks":[)"
    R"({"One":{"$type":"Circle","Tag":"one","Radius":1}},)"
    R"({"Maybe":{"$type":"Box","Tag":"maybe","Sides":4,"Width":1}},)"
    R"({"Pair":[{"$type":"Circle","Tag":"p0","Radius":2},{"$type":"Tile","Tag":"p1","Sides":3,"Width":2}]},)"
    R"({"Many":[{"$type":"Cluster","Tag":"deep","Signals":[{"$type":"Ping"},{"$type":"Pong","Count":-5}]}]},)"
    R"({"Many":[]}]},{"Signal":{"$type":"Ping"}}]})";

void typed_decode() {
    using P = m::ShapePick;
    const m::ReportType value = take(sc::decode_ReportType(authored));

    const auto& required = std::get<m::Tile>(value.required.value);
    require(required.tag == "req" && !required.rank && required.sides.value() == 3 &&
                required.width.value() == 10 && required.marks.values().empty(), "required Tile");
    const auto& optional = std::get<m::Box>(value.optional.value().value);
    require(optional.tag == "opt" && optional.rank.value().value() == 100 && optional.sides.value() == 5 &&
                optional.width.value() == 50, "optional Box with inherited members");
    const auto& bounded = value.bounded.values();
    require(bounded.size() == 2 && std::get<m::Cluster>(bounded[0].value).tag == "empty" &&
                std::get<m::Cluster>(bounded[0].value).signals.values().empty() &&
                std::get<m::Circle>(bounded[1].value).radius.value() == -1, "bounded");
    const auto& unbounded = value.unbounded.values();
    // Identical member sets: only "$type" separates Box from Tile.
    require(unbounded.size() == 2 && std::get<m::Box>(unbounded[0].value).tag == "u0" &&
                std::get<m::Tile>(unbounded[1].value).tag == "u1", "unbounded selection");
    const auto& narrow = std::get<m::Tile>(value.narrow.value().value);
    require(narrow.tag == "narrow" && narrow.rank.value().value() == 0 && narrow.sides.value() == 6 &&
                narrow.width.value() == 9 && narrow.marks.values().size() == 2 &&
                narrow.marks.values()[1].value() == 2, "multi-level members");
    require(value.exact.value().tag == "exact" && value.exact.value().width.value() == 100, "concrete member");

    const auto& groups = value.groups.values();
    require(groups.size() == 2 && !std::get<m::Pong>(groups[0].signal.value).count &&
                std::holds_alternative<m::Ping>(groups[1].signal.value) && groups[1].picks.values().empty(),
            "nested signals");
    const auto& picks = groups[0].picks.values();
    require(picks.size() == 5, "pick count");
    require(std::get<m::Circle>(std::get<P::One>(picks[0].value).value.value).tag == "one", "required Choice");
    require(std::get<m::Box>(std::get<P::Maybe>(picks[1].value).value.value().value).tag == "maybe",
            "optional Choice");
    const auto& pair = std::get<P::Pair>(picks[2].value).value.values();
    require(pair.size() == 2 && std::holds_alternative<m::Circle>(pair[0].value) &&
                std::holds_alternative<m::Tile>(pair[1].value), "positive-minimum Choice");
    const auto& many = std::get<P::Many>(picks[3].value).value.values();
    require(many.size() == 1, "repeated Choice");
    const auto& signals = std::get<m::Cluster>(many[0].value).signals.values();
    require(signals.size() == 2 && std::holds_alternative<m::Ping>(signals[0].value) &&
                std::get<m::Pong>(signals[1].value).count.value().value() == -5,
            "polymorphic inside polymorphic");
    require(std::get<P::Many>(picks[4].value).value.values().empty(), "empty repeated Choice");

    require(take(sc::encode_ReportType(value)) == canonical, "canonical");
    require(take(sc::encode_ReportType(take(sc::decode_ReportType(canonical)))) == canonical, "stable");
}

m::ReportType typed_report(std::string tag) {
    using Marks = decltype(m::Tile::marks);
    m::Tile tile{std::move(tag), percent(1), number(3), percent(2), Marks::create({number(8)}).value()};
    m::Cluster cluster{"k", std::nullopt,
                       decltype(m::Cluster::signals)::create({m::Signal{m::Pong{number(4)}}, m::Signal{m::Ping{}}})
                           .value()};
    return m::ReportType{m::ShapeBase{std::move(tile)},
                         std::nullopt,
                         decltype(m::ReportType::bounded)::create({m::ShapeBase{std::move(cluster)}}).value(),
                         decltype(m::ReportType::unbounded)::create({}).value(),
                         m::Polygon{m::Box{"n", std::nullopt, number(4), percent(3)}},
                         std::nullopt,
                         decltype(m::ReportType::groups)::create({}).value()};
}

void typed_encode() {
    require(take(sc::encode_ReportType(typed_report("t"))) ==
                R"({"Required":{"$type":"Tile","Tag":"t","Rank":1,"Sides":3,"Width":2,"Marks":[8]},)"
                R"("Bounded":[{"$type":"Cluster","Tag":"k","Signals":[{"$type":"Pong","Count":4},{"$type":"Ping"}]}],)"
                R"("Narrow":{"$type":"Box","Tag":"n","Sides":4,"Width":3}})",
            "independent typed encode");

    // Abstract message payload, including a concrete type with no members.
    require(take(sc::encode_Signal(m::Signal{m::Ping{}})) == R"({"$type":"Ping"})", "empty concrete type");
    require(take(sc::encode_Signal(m::Signal{m::Pong{std::nullopt}})) == R"({"$type":"Pong"})", "no members set");
    require(take(sc::encode_Signal(m::Signal{m::Pong{number(2)}})) == R"({"$type":"Pong","Count":2})", "payload");
    require(std::holds_alternative<m::Ping>(take(sc::decode_Signal(R"({"$type":"Ping"})")).value), "Ping payload");
    require(take(sc::decode_Signal(R"({"Count":3,"$type":"Pong"})")).value.index() == 1, "Pong payload");

    // Atomic encode failure, then success.
    const auto failed = sc::encode_ReportType(typed_report("\xff"));
    require(!failed && failed.error().path == "ReportType.Required.Tag", "nested encode failure path");
    require(sc::encode_ReportType(typed_report("t")).ok(), "encode recovers");
}

// ---- rejections --------------------------------------------------------------

struct Rejection {
    std::string wire;
    std::string_view path;
    std::string_view reason;
};

std::string with_required(std::string_view shape) { return "{\"Required\":" + std::string(shape) + "}"; }

std::string with(std::string_view name, std::string_view value) {
    return "{\"Required\":{\"$type\":\"Circle\",\"Tag\":\"c\",\"Radius\":7},\"" + std::string(name) +
           "\":" + std::string(value) + "}";
}

std::vector<Rejection> rejections() {
    constexpr std::string_view unknown = "not a concrete ShapeBase admitted by this schema";
    constexpr std::string_view root = "ReportType.Required";
    constexpr std::string_view type = "ReportType.Required.$type";
    return {
        // Discriminator presence, kind and uniqueness.
        {with_required(R"({"Tag":"c","Radius":7})"), root, "requires a \"$type\" member"},
        {with_required(R"({})"), root, "requires a \"$type\" member"},
        {with_required(R"({"$Type":"Circle","Tag":"c","Radius":7})"), root, "requires a \"$type\" member"},
        {with_required(R"({"$type":1,"Tag":"c","Radius":7})"), type, "expected string"},
        {with_required(R"({"$type":null,"Tag":"c","Radius":7})"), type, "expected string"},
        {with_required(R"({"$type":["Circle"],"Tag":"c","Radius":7})"), type, "expected string"},
        {with_required(R"({"$type":{},"Tag":"c","Radius":7})"), type, "expected string"},
        {with_required(R"({"$type":"Circle","$type":"Circle","Tag":"c","Radius":7})"), "$", "duplicate object member"},
        {with_required(R"({"$type":"Circle","\u0024type":"Box","Tag":"c","Radius":7})"), "$",
         "duplicate object member"},
        // Unknown, incompatible, abstract or misspelled identities.
        {with_required(R"({"$type":"Hexagon","Tag":"c"})"), type, unknown},
        {with_required(R"({"$type":"","Tag":"c"})"), type, unknown},
        {with_required(R"({"$type":"circle","Tag":"c","Radius":7})"), type, unknown},
        {with_required(R"({"$type":"Circle ","Tag":"c","Radius":7})"), type, unknown},
        {with_required(R"({"$type":"{https://www.vdl.afrl.af.mil/programs/oam}Circle","Tag":"c","Radius":7})"), type,
         unknown},
        {with_required(R"({"$type":"ShapeBase","Tag":"c"})"), type, unknown},
        {with_required(R"({"$type":"Polygon","Tag":"c","Sides":3})"), type, unknown},
        {with_required(R"({"$type":"Ping"})"), type, unknown},
        {with_required(R"({"$type":"Group","Signal":{"$type":"Ping"}})"), type, unknown},
        {with("Narrow", R"({"$type":"Circle","Tag":"c","Radius":7})"), "ReportType.Narrow.$type",
         "not a concrete Polygon"},
        // A concrete declared type never carries a derived type.
        {with("Exact", R"({"$type":"Tile","Tag":"c","Sides":4,"Width":1})"), "ReportType.Exact",
         "does not name the concrete type"},
        // The value itself must be an object.
        {with_required(R"("Circle")"), root, "expected object"},
        {with_required("null"), root, "expected object"},
        {with_required("[]"), root, "expected object"},
        {"{}", "ReportType", "missing required member"},
        // Member sets and values belong to the selected concrete type.
        {with_required(R"({"$type":"Box","Tag":"c","Sides":4,"Width":1,"Radius":7})"), root, "unknown member"},
        {with_required(R"({"$type":"Box","Tag":"c","Sides":4,"Width":1,"Marks":[]})"), root, "unknown member"},
        {with_required(R"({"$type":"Circle","Tag":"c"})"), root, "missing required member \"Radius\""},
        {with_required(R"({"$type":"Circle","Radius":7})"), root, "missing required member \"Tag\""},
        {with_required(R"({"$type":"Tile","Tag":"c","Width":1})"), root, "missing required member \"Sides\""},
        {with_required(R"({"$type":"Circle","Tag":"c","Radius":7,"Rank":101})"), "ReportType.Required.Rank", "domain"},
        {with_required(R"({"$type":"Tile","Tag":"c","Sides":3,"Width":101})"), "ReportType.Required.Width", "domain"},
        {with_required(R"({"$type":"Tile","Tag":"c","Sides":3,"Width":1,"Marks":[1,2,3]})"),
         "ReportType.Required.Marks", "3 occurrence(s)"},
        {with_required(R"({"$type":"Tile","Tag":"c","Sides":3,"Width":1,"Marks":[1,true]})"),
         "ReportType.Required.Marks[1]", "number"},
        // Occurrence counts and indexed, nested paths.
        {with("Bounded", R"([{"$type":"Cluster","Tag":"a"},{"$type":"Cluster","Tag":"b"},
            {"$type":"Cluster","Tag":"c"},{"$type":"Cluster","Tag":"d"}])"),
         "ReportType.Bounded", "4 occurrence(s)"},
        {with("Unbounded", R"([{"$type":"Cluster","Tag":"a"},{"Tag":"b"}])"), "ReportType.Unbounded[1]",
         "requires a \"$type\" member"},
        {with("Optional", "null"), "ReportType.Optional", "expected object"},
        {with("Groups", R"([{"Signal":{"$type":"Ping"}},{"Signal":{"$type":"Ping"}},{"Signal":{"$type":"Ping"}}])"),
         "ReportType.Groups", "3 occurrence(s)"},
        {with("Groups", R"([{"Signal":{"$type":"Ping","Count":1}}])"), "ReportType.Groups[0].Signal",
         "unknown member"},
        {with("Groups", R"([{"Signal":{"$type":"Ping"},"Picks":[{"Pair":[{"$type":"Cluster","Tag":"a"}]}]}])"),
         "ReportType.Groups[0].Picks[0].Pair", "1 occurrence(s)"},
        {with("Groups", R"([{"Signal":{"$type":"Ping"},"Picks":[{"One":{"Tag":"a"}}]}])"),
         "ReportType.Groups[0].Picks[0].One", "requires a \"$type\" member"},
        {with("Groups", R"([{"Signal":{"$type":"Ping"},"Picks":[{"One":{"$type":"Ping"}}]}])"),
         "ReportType.Groups[0].Picks[0].One.$type", unknown},
        {with("Groups", R"([{"Signal":{"$type":"Ping"},"Picks":[{"Many":[]},{"Many":[{"$type":"Cluster","Tag":"a",
            "Signals":[{"$type":"Ping"},{"$type":"Pong","Count":"1"}]}]}]}])"),
         "ReportType.Groups[0].Picks[1].Many[0].Signals[1].Count", "number"},
        {"{\"Required\":{\"$type\":\"Circle\"", "$", "unterminated"},
    };
}

void reject(const Rejection& entry) {
    const auto result = sc::decode_ReportType(entry.wire);
    require(!result && result.error().path == entry.path &&
                result.error().message.find(entry.reason) != std::string::npos,
            entry.wire + ": expected " + std::string(entry.path) + ", got " + result.error().path + ": " +
                result.error().message);
}

void recover() {
    require(take(sc::encode_ReportType(take(sc::decode_ReportType(minimal)))) == minimal, "recovery");
}
}  // namespace

int main() {
    typed_decode();
    typed_encode();

    const std::vector<Rejection> cases = rejections();
    unsigned rejected = 0;
    for (const Rejection& entry : cases) {
        reject(entry);
        recover();
        ++rejected;
    }

    std::array<std::thread, 4> threads;
    for (std::size_t t = 0; t < threads.size(); ++t) {
        threads[t] = std::thread([t, &cases] {
            for (std::size_t i = 0; i < 16; ++i) {
                reject(cases[(t * 11 + i) % cases.size()]);
                recover();
                require(take(sc::encode_ReportType(take(sc::decode_ReportType(authored)))) == canonical,
                        "concurrent canonical");
            }
        });
    }
    for (auto& thread : threads) thread.join();
    std::cout << "CPP_OMS_014_POLYMORPHIC documents=4 rejections=" << rejected << " recovery=" << rejected
              << " concurrent=" << threads.size() * 16 << '\n';
}
