// Independent wire expectations from Task 061 and OMSC-SPC-013 Rev B.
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

namespace m = programs::oam;
namespace sc = service_codec;

namespace {
void require(bool ok, std::string_view what) {
    if (!ok) {
        std::cerr << "Time codec check failed: " << what << '\n';
        std::exit(1);
    }
}

template <typename T>
T take(sc::CodecResult<T> result) {
    require(result.ok(), result.error().path + ": " + result.error().message);
    return std::move(result).value();
}

void reject(std::string_view wire, std::string_view path, std::string_view reason) {
    const auto result = sc::decode_ClockReportType(wire);
    require(!result && result.error().path == path && result.error().message.find(reason) != std::string::npos,
            std::string(wire) + ": expected " + std::string(path) + ", got " + result.error().path + ": " +
                result.error().message);
}

std::string document(std::string_view token) {
    return "{\"Required\":" + std::string(token) + "}";
}

void valid(std::string_view token, std::string_view expected) {
    const auto result = take(sc::decode_ClockReportType(document(token)));
    require(result.required.value() == expected && !result.optional && result.rows.values().empty(), token);
    require(take(sc::encode_ClockReportType(result)) == document('"' + std::string(expected) + '"'), expected);
}

constexpr std::array<std::pair<std::string_view, std::string_view>, 9> accepted{{
    {R"("00:00:00Z")", "00:00:00Z"},
    {R"("12:34:56Z")", "12:34:56Z"},
    {R"("24:00:00Z")", "24:00:00Z"},
    {R"(" \t24:00:00.000Z\n\r ")", "24:00:00.000Z"},
    {R"("12:34:56.1Z")", "12:34:56.1Z"},
    {R"("23:59:60Z")", "23:59:60Z"},
    {R"("03:04:60.5000Z")", "03:04:60.5000Z"},
    {R"("12:34:56.12345678901234567890123456789012345678901234567890Z")",
        "12:34:56.12345678901234567890123456789012345678901234567890Z"},
    {R"("12:34:56\u005a")", "12:34:56Z"},
}};

constexpr std::array<std::string_view, 21> bad_lexical{{
    R"("24:00:00.00000000000000000000000000000000000000000000000001Z")",
    R"("24:01:00Z")", R"("24:00:01Z")", R"("24:00:60Z")", R"("25:00:00Z")",
    R"("00:60:00Z")", R"("23:59:61Z")", R"("12:34:56.Z")", R"("12:34:56,1Z")",
    R"("12:34:56")", R"("12:34:56z")", R"("12:34:56+00:00")", R"("12:34:56-05:00")",
    R"("1:34:56Z")", R"("12:34Z")", R"("garbageZ")", R"("")", R"("12: 34:56Z")",
    R"("\u00a012:34:56Z")", R"("\u06612:34:56Z")", R"("12:34:56\u0000Z")",
}};
constexpr std::array<std::string_view, 5> bad_kind{{"0", "true", "null", "[]", "{}"}};

constexpr auto authored = R"({"Rows":[{"Pick":{"At":"00:00:00Z"},"Samples":["\t04:05:06.0100Z","23:59:60Z"]},
    {"Pick":{"Times":["24:00:00.000Z","12:30:00Z"]}}, {"Pick":{"OptionalAt":"04:05:06Z"}}],
    "Optional":"11:22:33.000Z","Required":"\r\n12:34:56.500Z "})";
constexpr auto canonical = R"({"Required":"12:34:56.500Z","Optional":"11:22:33.000Z","Rows":[{"Pick":{"At":"00:00:00Z"},"Samples":["04:05:06.0100Z","23:59:60Z"]},{"Pick":{"Times":["24:00:00.000Z","12:30:00Z"]}},{"Pick":{"OptionalAt":"04:05:06Z"}}]})";

void placements() {
    using P = m::ClockPick;
    const auto result = take(sc::decode_ClockReportType(authored));
    const auto& rows = result.rows.values();
    require(result.required.value() == "12:34:56.500Z" && result.optional &&
            result.optional->value() == "11:22:33.000Z" && rows.size() == 3, "root values");
    const auto& at = std::get<P::At>(rows[0].pick.value).value;
    const auto& samples = rows[0].samples.values();
    const auto& times = std::get<P::Times>(rows[1].pick.value).value.values();
    const auto& optional_at = std::get<P::OptionalAt>(rows[2].pick.value).value;
    require(at.value() == "00:00:00Z" && samples.size() == 2 && samples[0].value() == "04:05:06.0100Z" &&
            samples[1].value() == "23:59:60Z", "required Choice and unbounded times");
    require(times.size() == 2 && times[0].value() == "24:00:00.000Z" && times[1].value() == "12:30:00Z" &&
            optional_at && optional_at->value() == "04:05:06Z", "bounded and optional Choice times");
    require(take(sc::encode_ClockReportType(result)) == canonical, "authored placements");

    const auto clock = m::Clock::create("\t24:00:00.000Z ").value();
    const m::ClockReportType typed{clock, m::DerivedClock::create("23:59:60.00Z").value(),
        decltype(m::ClockReportType::rows)::create({}).value()};
    require(take(sc::encode_ClockReportType(typed)) ==
        R"({"Required":"24:00:00.000Z","Optional":"23:59:60.00Z"})", "independent typed encode");

    const auto empty = R"({"Required":"00:00:00Z","Rows":[{"Pick":{"Times":[]}}]})";
    require(take(sc::encode_ClockReportType(take(sc::decode_ClockReportType(empty)))) == empty,
            "selected empty Time array retains its key");
}
} // namespace

int main() {
    for (const auto& entry : accepted) valid(entry.first, entry.second);
    placements();

    unsigned rejections = 0;
    const auto fails_then_recovers = [&rejections](std::string_view wire, std::string_view path, std::string_view reason) {
        reject(wire, path, reason);
        valid(accepted[0].first, accepted[0].second);
        ++rejections;
    };
    for (auto token : bad_lexical) fails_then_recovers(document(token), "ClockReportType.Required", "Clock check");
    for (auto token : bad_kind) fails_then_recovers(document(token), "ClockReportType.Required", "string");
    fails_then_recovers(R"({"Required":"00:00:00Z","Optional":"badZ"})", "ClockReportType.Optional", "DerivedClock");
    fails_then_recovers(R"({"Required":"00:00:00Z","Rows":[{"Pick":{"At":"00:00:00Z"}},{"Pick":{"Times":["00:00:00Z","24:00:00.1Z"]}}]})",
                        "ClockReportType.Rows[1].Pick.Times[1]", "DerivedClock");
    fails_then_recovers(R"({"Required":"00:00:00Z","Rows":[{"Pick":{"At":"00:00:00Z"},"Samples":["00:00:00Z",false]}]})",
                        "ClockReportType.Rows[0].Samples[1]", "string");
    fails_then_recovers("{\"Required\":\"00:00:00Z", "$", "unterminated");

    std::array<std::thread, 4> threads;
    for (std::size_t t = 0; t < threads.size(); ++t) {
        threads[t] = std::thread([t] {
            for (std::size_t i = 0; i < 16; ++i) {
                reject(document(bad_lexical[(t + i) % bad_lexical.size()]), "ClockReportType.Required", "Clock");
                const auto& entry = accepted[(t + i) % accepted.size()];
                valid(entry.first, entry.second);
            }
        });
    }
    for (auto& thread : threads) thread.join();
    std::cout << "CPP_OMS_013_TIME values=" << accepted.size() << " placements=3 rejections=" << rejections
              << " recovery=" << rejections << " concurrent=" << threads.size() * 16 << '\n';
}
