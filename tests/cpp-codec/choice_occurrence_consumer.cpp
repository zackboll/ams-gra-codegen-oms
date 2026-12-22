// CPP-OMS-012: independent wire documents and public model/codec interfaces.
#include "oam.hpp"
#include "service_api.hpp"
#include "service_codec.hpp"

#include <array>
#include <cstdlib>
#include <iostream>
#include <iterator>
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
        std::cerr << "Choice occurrence check failed: " << what << '\n';
        std::exit(1);
    }
}

template <typename T>
T take(sc::CodecResult<T> result) {
    require(result.ok(), result.error().path + ": " + result.error().message);
    return std::move(result).value();
}

template <typename T>
void reject(const sc::CodecResult<T>& result, std::string_view path, std::string_view reason) {
    const auto expected = path == "$" ? "$" : path.empty() ? "ChoiceReportType" : "ChoiceReportType." + std::string(path);
    require(!result && result.error().path == expected && result.error().message.find(reason) != std::string::npos,
            "expected error at " + expected + ", got " + result.error().path + ": " + result.error().message);
}

constexpr std::string_view canonical =
    R"({"Rows":[{"Selection":{"Flag":false}},{"Selection":{"Digits":[9,0]}}],"Pick":{"Items":[{"Selection":{"Bits":[true,false,true]}},{"Selection":{"Digits":[2,4,3]}}]},"OptionalPick":{"Code":0}})";
constexpr std::string_view authored = R"({
  "OptionalPick": {"Code": 0},
  "Pick": {"Items": [{"Selection":{"Bits": [true,false,true]}}, {"Selection":{"Digits":[2,4,3]}}]},
  "Rows": [{"Selection":{"Flag":false}}, {"Selection":{"Digits":[9,0]}}]
})";

m::DigitType digit(std::int64_t value) {
    return m::DigitType::create(value).value();
}

void ordered_document() {
    using I = m::InnerType;
    using S = m::SelectionType;
    const m::ChoiceReportType expected{
        decltype(m::ChoiceReportType::rows)::create({
            {I{I::Flag{false}}}, {I{I::Digits{decltype(I::Digits::value)::create({digit(9), digit(0)}).value()}}}
        }).value(),
        S{S::Items{decltype(S::Items::value)::create({
            {I{I::Bits{decltype(I::Bits::value)::create({true, false, true}).value()}}},
            {I{I::Digits{decltype(I::Digits::value)::create({digit(2), digit(4), digit(3)}).value()}}}
        }).value()}},
        S{S::Code{digit(0)}}
    };
    require(take(sc::encode_ChoiceReportType(expected)) == canonical, "typed canonical document");
    const auto result = take(sc::decode_ChoiceReportType(authored));
    const auto& rows = result.rows.values();
    require(rows.size() == 2 && !std::get<I::Flag>(rows[0].selection.value).value, "required Flag");
    const auto& min = std::get<I::Digits>(rows[1].selection.value).value.values();
    require(min.size() == 2 && min[0].value() == 9 && min[1].value() == 0, "minimum, in order");
    const auto& items = std::get<S::Items>(result.pick.value).value.values();
    require(items.size() == 2, "repeated record alternative");
    const auto& bits = std::get<I::Bits>(items[0].selection.value).value.values();
    require(bits.size() == 3 && bits[0] && !bits[1] && bits[2], "ordered Boolean values");
    const auto& max = std::get<I::Digits>(items[1].selection.value).value.values();
    require(max.size() == 3 && max[0].value() == 2 && max[1].value() == 4 && max[2].value() == 3,
            "maximum, in order");
    require(result.optionalpick && std::get<S::Code>(result.optionalpick->value).value.value().value() == 0,
            "engaged optional carrier");
    require(take(sc::encode_ChoiceReportType(result)) == canonical, "re-encoded authored document");
}

constexpr std::array<std::string_view, 5> small_documents{{
    R"({"Pick":{"Labels":[]}})",
    R"({"Pick":{"Nested":{"Bits":[]}}})",
    R"({"Pick":{"Note":""}})",
    R"({"Pick":{"Items":[{"Selection":{"Flag":true}}]}})",
    R"({"Pick":{"Labels":["second","first"]}})"
}};

void small_document(std::size_t n) {
    using S = m::SelectionType;
    const auto value = take(sc::decode_ChoiceReportType(small_documents[n]));
    require(value.rows.values().empty() && !value.optionalpick, "absent enclosing optional Choice");
    switch (n) {
        case 0: require(std::get<S::Labels>(value.pick.value).value.values().empty(), "empty bounded"); break;
        case 1: require(std::get<m::InnerType::Bits>(std::get<S::Nested>(value.pick.value).value.value)
                            .value.values().empty(), "empty nested unbounded"); break;
        case 2: require(std::get<S::Note>(value.pick.value).value.value().empty(), "present empty string"); break;
        case 3: require(std::get<S::Items>(value.pick.value).value.values().size() == 1, "unbounded minimum"); break;
        case 4: require(std::get<S::Labels>(value.pick.value).value.values() ==
                            std::vector<std::string>{"second", "first"}, "bounded string order"); break;
        default: require(false, "bad case index");
    }
    require(take(sc::encode_ChoiceReportType(value)) == small_documents[n], "canonical small document");
}

struct Invalid { std::string_view doc; std::string_view path; std::string_view reason; };
constexpr Invalid invalid[] = {
    {R"({})", "", "missing required member"},
    {R"({"Pick":{}})", "Pick", "exactly one"},
    {R"({"Pick":{"$type":"SelectionType"}})", "Pick", "exactly one"},
    {R"({"Pick":{"$type":"Other","Note":"x"}})", "Pick", "$type"},
    {R"({"Pick":{"Code":0,"Labels":[]}})", "Pick", "exactly one"},
    {R"({"Pick":{"Labels":[],"Items":[]}})", "Pick", "exactly one"},
    {R"({"Pick":{"Never":[]}})", "Pick", "unknown member"},
    {R"({"Pick":{"Code":0,"Never":true}})", "Pick", "unknown member"},
    {R"({"Pick":{"Note":"a","Note":"b"}})", "$", "duplicate"},
    {R"({"Pick":[]})", "Pick", "object"},
    {R"({"Pick":{"Code":null}})", "Pick.Code", "number"},
    {R"({"Pick":{"Code":[]}})", "Pick.Code", "number"},
    {R"({"Pick":{"Code":10}})", "Pick.Code", "domain check"},
    {R"({"Pick":{"Note":false}})", "Pick.Note", "string"},
    {R"({"Pick":{"Labels":"x"}})", "Pick.Labels", "array"},
    {R"({"Pick":{"Labels":["x",null]}})", "Pick.Labels[1]", "string"},
    {R"({"Pick":{"Labels":["x","y","z"]}})", "Pick.Labels", "3 occurrence"},
    {R"({"Pick":{"Items":[]}})", "Pick.Items", "0 occurrence"},
    {R"({"Pick":{"Nested":{"Digits":[1]}}})", "Pick.Nested.Digits", "1 occurrence"},
    {R"({"Pick":{"Nested":{"Digits":[1,2,3,4]}}})", "Pick.Nested.Digits", "4 occurrence"},
    {R"({"Pick":{"Nested":{"Bits":[true,1]}}})", "Pick.Nested.Bits[1]", "boolean"},
    {R"({"Pick":{"Items":[{"Selection":{"Flag":true}},{"Selection":{"Digits":[1,-1]}}]}})",
        "Pick.Items[1].Selection.Digits[1]", "domain check"},
    {R"({"Rows":[{"Selection":{"Flag":true}},{"Selection":{}}],"Pick":{"Labels":[]}})",
        "Rows[1].Selection", "exactly one"},
    {R"({"Pick":{"Labels":[]},"OptionalPick":{}})", "OptionalPick", "exactly one"},
};

void encoder_rejections() {
    using S = m::SelectionType;
    auto value = take(sc::decode_ChoiceReportType(authored));
    value.optionalpick = S{S::Code{std::nullopt}};
    reject(sc::encode_ChoiceReportType(value), "OptionalPick.Code", "no value");
    value.pick = S{S::Note{std::nullopt}};
    reject(sc::encode_ChoiceReportType(value), "Pick.Note", "no value");
    auto source = take(sc::decode_ChoiceReportType(small_documents[3]));
    const auto moved = std::move(std::get<S::Items>(source.pick.value).value);
    require(moved.values().size() == 1, "moved sequence destination");
    // Do not assume a specific C++ moved-from state.
    if (std::get<S::Items>(source.pick.value).value.values().empty()) {
        reject(sc::encode_ChoiceReportType(source), "Pick.Items", "0 occurrence");
    }
}
}  // namespace

int main() {
    ordered_document();
    for (std::size_t n = 0; n < small_documents.size(); ++n) {
        small_document(n);
    }
    std::size_t recoveries = 0;
    for (const auto& row : invalid) {
        reject(sc::decode_ChoiceReportType(row.doc), row.path, row.reason);
        small_document(recoveries % small_documents.size());
        ++recoveries;
    }
    encoder_rejections();
    std::array<std::thread, 4> workers;
    constexpr std::size_t iterations = 16;
    for (std::size_t worker = 0; worker < workers.size(); ++worker) {
        workers[worker] = std::thread([worker] {
            for (std::size_t step = 0; step < iterations; ++step) {
                const auto& row = invalid[(worker + step) % std::size(invalid)];
                reject(sc::decode_ChoiceReportType(row.doc), row.path, row.reason);
                ordered_document();
                small_document((worker + step) % small_documents.size());
            }
        });
    }
    for (auto& worker : workers) {
        worker.join();
    }
    std::cout << "CPP_OMS_012_CHOICE documents=" << 1 + small_documents.size()
              << " rejections=" << std::size(invalid) << " recovery=" << recoveries
              << " concurrent_iterations=" << workers.size() * iterations << '\n';
}