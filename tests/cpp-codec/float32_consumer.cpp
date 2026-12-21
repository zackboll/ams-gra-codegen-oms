// Offline CPP-OMS-010: public generated interfaces only.
#include "oam.hpp"
#include "service_api.hpp"
#include "service_codec.hpp"

#include <array>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <string>
#include <string_view>
#include <thread>
#include <type_traits>
#include <variant>

namespace m = programs::oam;
namespace sc = service_codec;

static_assert(std::is_same_v<decltype(m::FloatPayloadType::direct), float>);
static_assert(std::is_same_v<decltype(m::SingleType(0.0f).value()), float>);
static_assert(!std::is_constructible_v<m::UnitType, float>);

namespace {
void require(bool ok, std::string_view context) {
    if (!ok) {
        std::cerr << "Float32 check failed: " << context << '\n';
        std::exit(1);
    }
}

std::uint32_t bits(float value) {
    std::uint32_t result = 0;
    std::memcpy(&result, &value, sizeof(result));
    return result;
}

float from_bits(std::uint32_t value) {
    float result = 0.0f;
    std::memcpy(&result, &value, sizeof(result));
    return result;
}

std::string document(std::string_view number) {
    return "{\"Direct\":" + std::string(number) + '}';
}

void expect_decode(std::string_view number, std::uint32_t expected) {
    const auto result = sc::decode_FloatPayloadType(document(number));
    require(result.ok() && bits(result.value().direct) == expected, number);
}

void expect_encode(std::uint32_t value, std::string_view expected) {
    auto result = sc::decode_FloatPayloadType(document("0"));
    require(result.ok(), "construct baseline payload");
    result.value().direct = from_bits(value);
    const auto encoded = sc::encode_FloatPayloadType(result.value());
    require(encoded.ok() && encoded.value() == document(expected), expected);
}

void reject(std::string_view json, std::string_view path, std::string_view reason = "") {
    const auto result = sc::decode_FloatPayloadType(json);
    require(!result.ok() && !static_cast<bool>(result) && result.error().path == path &&
                !result.error().message.empty() && result.error().message.find(reason) != std::string::npos,
            json);
}

void edges() {
    // Exact binary32 midpoint at 1 + 2^-24, and both sides within one
    // binary64 rounding interval. A double-then-float decoder fails here.
    expect_decode("1.00000005960464477539062499999", 0x3f800000U);
    expect_decode("1.000000059604644775390625", 0x3f800000U);
    expect_decode("1.00000005960464477539062500001", 0x3f800001U);
    expect_decode("1.000000178813934326171875", 0x3f800002U);
    expect_decode("-0e999999999999999999999", 0x80000000U);
    expect_decode("-1e-999999999999999999999", 0x80000000U);
    expect_decode("1e-46", 0U);
    expect_decode("1e-45", 1U);
    expect_decode("-1e-45", 0x80000001U);
    expect_decode("1.17549435e-38", 0x00800000U);
    expect_decode("3.4028235e38", 0x7f7fffffU);
    expect_decode("-3.4028235e38", 0xff7fffffU);
    expect_encode(0x80000000U, "-0");
    expect_encode(0x3dcccccdU, "0.1");
    expect_encode(1U, "1e-45");
    expect_encode(0x7f7fffffU, "3.4028235e+38");
    expect_encode(0x7fc12345U, R"("NaN")");
    expect_encode(0xff800000U, R"("-Infinity")");
    expect_encode(0x7f800000U, R"("Infinity")");

    const auto nan = sc::decode_FloatPayloadType(document(R"("NaN")"));
    require(nan.ok() && std::isnan(nan.value().direct), "decode NaN");
    expect_decode(R"("Infinity")", 0x7f800000U);
    expect_decode(R"("-Infinity")", 0xff800000U);

    constexpr auto mixed = R"({"Direct":-0,"Named":"NaN","Unit":1,"Positive":"Infinity","BelowOne":"-Infinity","Samples":[0,-0,1e-45],"CheckedSamples":[-0,1],"Inner":{"Value":3.4028235e+38},"Pick":{"Single":0.1},"Wide":1.0000000596046448})";
    const auto all = sc::decode_FloatPayloadType(mixed);
    require(all.ok(), mixed);
    const auto& value = all.value();
    require(value.named && std::isnan(value.named->value()) && value.unit &&
                bits(value.unit->value()) == 0x3f800000U && value.positive &&
                bits(value.positive->value()) == 0x7f800000U && value.belowone &&
                bits(value.belowone->value()) == 0xff800000U, "named/optional carriers");
    require(value.samples.values().size() == 3 && bits(value.samples.values()[1]) == 0x80000000U &&
                bits(value.samples.values()[2]) == 1U && value.checkedsamples.values().size() == 2 &&
                bits(value.checkedsamples.values()[0].value()) == 0x80000000U, "repeated carriers");
    require(value.inner && bits(value.inner->value) == 0x7f7fffffU && value.pick &&
                bits(std::get<m::PickType::Single>(value.pick->value).value) == 0x3dcccccdU &&
                value.wide && *value.wide == 0x1.000001p0, "nested, Choice and mixed width");
    const auto canonical = sc::encode_FloatPayloadType(value);
    require(canonical.ok() && canonical.value() == mixed, "canonical mixed document");
    constexpr auto boundaries = R"({"Direct":0,"Unit":-0,"Positive":1e-45,"BelowOne":0.99999994,"Pick":{"Checked":1}})";
    const auto valid = sc::decode_FloatPayloadType(boundaries);
    require(valid.ok() && valid.value().pick &&
                bits(std::get<m::PickType::Checked>(valid.value().pick->value).value.value()) == 0x3f800000U,
            boundaries);
    const auto encoded = sc::encode_FloatPayloadType(valid.value());
    require(encoded.ok() && encoded.value() == boundaries, "canonical checked Choice");
    const auto rounded = sc::decode_FloatPayloadType(R"({"Direct":0,"Unit":1.000000059604644775390625})");
    require(rounded.ok() && rounded.value().unit && bits(rounded.value().unit->value()) == 0x3f800000U,
            "constraints apply after binary32 rounding");

    for (const auto* token : {"3.4028236e38", "-3.4028236e38", "1e999999999999999999999"}) {
        reject(document(token), "FloatPayloadType.Direct", "overflows binary32");
    }
    for (const auto* token : {"null", "true", "[]", "{}", R"("1")", R"("nan")", R"("+Infinity")", R"("INF")"}) {
        reject(document(token), "FloatPayloadType.Direct");
    }
    for (const auto* token : {"+1", "01", "1.", ".1", "1e", "1e+", "--1", "1,5", "NaN", "Infinity", "0x1p0"}) {
        reject(document(token), "$");
    }
    const std::array<std::pair<std::string_view, std::string_view>, 13> bad = {{
        {R"({"Direct":0,"Unit":1.00000005960464477539062500001})", "Unit"},
        {R"({"Direct":0,"Unit":-1e-45})", "Unit"},
        {R"({"Direct":0,"Unit":"NaN"})", "Unit"},
        {R"({"Direct":0,"Unit":"Infinity"})", "Unit"},
        {R"({"Direct":0,"Positive":0})", "Positive"},
        {R"({"Direct":0,"Positive":-0})", "Positive"},
        {R"({"Direct":0,"Positive":1e-46})", "Positive"},
        {R"({"Direct":0,"Positive":"-Infinity"})", "Positive"},
        {R"({"Direct":0,"BelowOne":0.99999999})", "BelowOne"},
        {R"({"Direct":0,"Samples":[1,1e99]})", "Samples[1]"},
        {R"({"Direct":0,"CheckedSamples":[0,2]})", "CheckedSamples[1]"},
        {R"({"Direct":0,"Inner":{"Value":false}})", "Inner.Value"},
        {R"({"Direct":0,"Pick":{"Checked":-1}})", "Pick.Checked"},
    }};
    for (const auto& row : bad) {
        reject(row.first, "FloatPayloadType." + std::string(row.second));
        const auto retained = sc::encode_FloatPayloadType(value);
        require(retained.ok() && retained.value() == mixed, "failed decode cannot alter retained payload");
        expect_decode("-0", 0x80000000U);
    }

    // The existing checked-carrier encode guard must reject a corrupted
    // trivially copyable carrier without exposing partial JSON.
    static_assert(std::is_trivially_copyable_v<m::UnitType> && sizeof(m::UnitType) == sizeof(float));
    auto forged = m::UnitType::create(0.0f);
    const float outside = 2.0f;
    std::memcpy(static_cast<void*>(&*forged), &outside, sizeof(outside));
    auto invalid = sc::decode_FloatPayloadType(document("0"));
    require(invalid.ok(), "construct payload with forged carrier");
    invalid.value().unit = forged;
    const auto failed = sc::encode_FloatPayloadType(invalid.value());
    require(!failed.ok() && failed.error().path == "FloatPayloadType.Unit", "atomic checked encode");

    std::array<std::thread, 4> workers;
    for (auto& worker : workers) {
        worker = std::thread([&value] {
            for (int i = 0; i < 16; ++i) {
                expect_decode("1.00000005960464477539062500001", 0x3f800001U);
                const auto concurrent = sc::encode_FloatPayloadType(value);
                require(concurrent.ok() && concurrent.value() == mixed, "concurrent checked encoding");
            }
        });
    }
    for (auto& worker : workers) {
        worker.join();
    }
    std::cout << "CPP_OMS_010_FLOAT32 edges=22 documents=3 rejections=36 encode_rejections=1 recovery=13 concurrent_iterations=64\n";
}

std::uint32_t parse_bits(const std::string& text) {
    require(text.size() == 8, text);
    return static_cast<std::uint32_t>(std::stoul(text, nullptr, 16));
}

void corpus(const char* path, bool decoding) {
    std::ifstream input(path);
    require(input.is_open(), path);
    std::size_t rows = 0;
    std::size_t overflow = 0;
    for (std::string line; std::getline(input, line); ++rows) {
        const auto tab = line.find('\t');
        require(tab != std::string::npos, line);
        const auto expected = line.substr(0, tab);
        const auto token = line.substr(tab + 1);
        if (!decoding) {
            expect_encode(parse_bits(expected), token);
        } else if (expected == "overflow") {
            reject(document(token), "FloatPayloadType.Direct", "overflows binary32");
            ++overflow;
        } else {
            expect_decode(token, parse_bits(expected));
        }
    }
    require(input.eof() && rows != 0, path);
    std::cout << "CPP_OMS_010_" << (decoding ? "DECODE" : "ENCODE")
              << " rows=" << rows << " overflow=" << overflow << '\n';
}
}  // namespace

int main(int argc, char** argv) {
    if (argc == 1) {
        edges();
    } else if (argc == 3 && (std::string_view(argv[1]) == "decode" || std::string_view(argv[1]) == "encode")) {
        corpus(argv[2], std::string_view(argv[1]) == "decode");
    } else {
        return 2;
    }
}