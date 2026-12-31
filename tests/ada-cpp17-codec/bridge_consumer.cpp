// ADA-OMS-CODEC-001: the private C ABI, driven only through its C header.
//
//   bridge_consumer edges
//   bridge_consumer decode 32|64 TSV    rows EXPECTED_BITS|OVERFLOW <TAB> TOKEN
//   bridge_consumer encode 32|64 TSV    rows BITS <TAB> EXPECTED_TOKEN
//   bridge_consumer locale
//   bridge_consumer environment
#include "ams_gra_oms_charconv_bridge.h"

#include <cfenv>
#include <clocale>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <limits>
#include <string>
#include <string_view>
#if defined(__x86_64__)
#include <xmmintrin.h>
#endif

namespace {
int checks = 0;
void require(bool ok, std::string_view what) {
    ++checks;
    if (!ok) {
        std::cerr << "bridge check failed: " << what.substr(0, 120) << '\n';
        std::exit(1);
    }
}

struct F32 {
    using Bits = std::uint32_t;
    static constexpr auto parse = ams_gra_oms_charconv_parse_f32;
    static constexpr auto special = ams_gra_oms_charconv_special_f32;
    static constexpr auto format = ams_gra_oms_charconv_format_f32;
};
struct F64 {
    using Bits = std::uint64_t;
    static constexpr auto parse = ams_gra_oms_charconv_parse_f64;
    static constexpr auto special = ams_gra_oms_charconv_special_f64;
    static constexpr auto format = ams_gra_oms_charconv_format_f64;
};

template <typename W>
void parses(std::string_view token, typename W::Bits expected) {
    typename W::Bits bits = 0x5A5A5A5A;
    require(W::parse(token.data(), token.size(), &bits) == AMS_GRA_CHARCONV_OK && bits == expected, token);
}

template <typename W>
void refuses(std::string_view token, int status) {
    typename W::Bits bits = 0x5A5A5A5A;
    require(W::parse(token.data(), token.size(), &bits) == status && bits == 0x5A5A5A5A, token);
}

template <typename W>
std::string formats(typename W::Bits bits) {
    char text[AMS_GRA_CHARCONV_MAX_TOKEN];
    std::size_t length = 0;
    require(W::format(bits, text, sizeof text, &length) == AMS_GRA_CHARCONV_OK && length <= sizeof text, "format");
    return std::string(text, length);
}

template <typename W>
void common_edges() {
    using namespace std::string_view_literals;
    using Bits = typename W::Bits;
    for (const auto token : {""sv, "-"sv, "+1"sv, "01"sv, "-01"sv, "1."sv, ".1"sv, "-.1"sv, "1e"sv, "1e+"sv, "1.e1"sv,
                             "--1"sv, "1,5"sv, "1 "sv, " 1"sv, "1\n"sv, "1\0"sv, "1\0002"sv, "0x1p0"sv, "nan"sv, "NaN"sv,
                             "inf"sv, "-inf"sv, "Infinity"sv, "\"1\""sv, "1f"sv, "1e1.0"sv, "1_0"sv, "\xD9\xA1"sv}) {
        refuses<W>(token, AMS_GRA_CHARCONV_INVALID_TOKEN);
    }
    const Bits sign = Bits(1) << (sizeof(Bits) * 8 - 1);
    parses<W>("0", 0);
    parses<W>("-0", sign);
    parses<W>("-0e999999999999999999999", sign);
    parses<W>("-1e-999999999999999999999", sign);
    parses<W>("1e-999999999999999999999", 0);
    refuses<W>("1e999999999999999999999", AMS_GRA_CHARCONV_OVERFLOW);
    refuses<W>("-1e999999999999999999999", AMS_GRA_CHARCONV_OVERFLOW);
    // Input bound: the largest accepted length, and one more.
    std::string longest = "0." + std::string(AMS_GRA_CHARCONV_MAX_INPUT - 3, '0') + "1";
    parses<W>(longest, 0);
    refuses<W>(longest + "1", AMS_GRA_CHARCONV_INVALID_TOKEN);
    refuses<W>(std::string(AMS_GRA_CHARCONV_MAX_INPUT, '9'), AMS_GRA_CHARCONV_OVERFLOW);
    // `length` bounds the read; the text needs no terminator.
    parses<W>(std::string_view("0junk", 1), 0);

    for (const auto text : {""sv, "nan"sv, "NAN"sv, "inf"sv, "INF"sv, "+Infinity"sv, "-NaN"sv, "infinity"sv, "NaN "sv,
                            "NaN\0"sv, "1"sv, "\"NaN\""sv}) {
        Bits bits = 7;
        require(W::special(text.data(), text.size(), &bits) == AMS_GRA_CHARCONV_INVALID_TOKEN && bits == 7, text);
    }
    Bits infinity = 0, negative = 0, nan = 0;
    require(W::special("Infinity", 8, &infinity) == 0 && W::special("-Infinity", 9, &negative) == 0 &&
                W::special("NaN", 3, &nan) == 0 && negative == (infinity | sign) && (nan & ~sign) > infinity,
            "specials");
    require(formats<W>(infinity) == "\"Infinity\"" && formats<W>(negative) == "\"-Infinity\"", "format infinities");
    for (const Bits payload : {infinity | Bits(1), infinity | Bits(0x12345), nan, static_cast<Bits>(nan | sign)}) {
        require(formats<W>(payload) == "\"NaN\"", "format NaN");
    }

    // Contract violations are reported and never write.
    Bits bits = 7;
    char text[AMS_GRA_CHARCONV_MAX_TOKEN];
    std::size_t length = 99;
    require(W::parse(nullptr, 1, &bits) == AMS_GRA_CHARCONV_INTERNAL && W::parse("1", 1, nullptr) == AMS_GRA_CHARCONV_INTERNAL &&
                W::special(nullptr, 1, &bits) == AMS_GRA_CHARCONV_INTERNAL &&
                W::format(0, nullptr, 32, &length) == AMS_GRA_CHARCONV_INTERNAL &&
                W::format(0, text, 32, nullptr) == AMS_GRA_CHARCONV_INTERNAL && bits == 7,
            "null arguments");
    text[0] = '#';
    require(W::format(sign, text, 1, &length) == AMS_GRA_CHARCONV_INTERNAL && length == 99 && text[0] == '#', "capacity");
    require(W::format(sign, text, 2, &length) == AMS_GRA_CHARCONV_OK && length == 2, "exact capacity");
}

void edges() {
    common_edges<F32>();
    common_edges<F64>();
    // Binary32 must be rounded once, not through binary64.
    parses<F32>("1.000000059604644775390625", 0x3F800000);
    parses<F32>("1.00000005960464477539062500001", 0x3F800001);
    parses<F32>("1.000000178813934326171875", 0x3F800002);
    parses<F32>("1e-45", 1);
    parses<F32>("-1e-46", 0x80000000);
    parses<F32>("3.4028235e38", 0x7F7FFFFF);
    refuses<F32>("3.4028236e38", AMS_GRA_CHARCONV_OVERFLOW);
    parses<F64>("1.00000000000000011102230246251565404236316680908203125", 0x3FF0000000000000);
    parses<F64>("1.00000000000000011102230246251565404236316680908203126", 0x3FF0000000000001);
    parses<F64>("5e-324", 1);
    parses<F64>("2e-324", 0);
    parses<F64>("1.7976931348623157e308", 0x7FEFFFFFFFFFFFFF);
    refuses<F64>("1.7976931348623159e308", AMS_GRA_CHARCONV_OVERFLOW);
    require(formats<F32>(0x3DCCCCCD) == "0.1" && formats<F32>(1) == "1e-45", "binary32 layout");
    require(formats<F64>(0x444B1AE4D6E2EF50) == "1e+21" && formats<F64>(0x3E7AD7F29ABCAF48) == "1e-7" &&
                formats<F64>(1) == "5e-324" && formats<F64>(0x7FEFFFFFFFFFFFFF) == "1.7976931348623157e+308",
            "binary64 layout");
    std::cout << "ADA_OMS_CODEC_001_BRIDGE_EDGES checks=" << checks << '\n';
}

template <typename W>
void corpus(const char* path, bool decoding) {
    using Bits = typename W::Bits;
    std::ifstream input(path);
    std::size_t rows = 0, overflow = 0, mismatches = 0;
    for (std::string line; std::getline(input, line); ++rows) {
        const auto tab = line.find('\t');
        require(tab != std::string::npos, line);
        const std::string first = line.substr(0, tab), token = line.substr(tab + 1);
        const bool overflows = first == "OVERFLOW";
        const Bits expected = overflows ? 0 : static_cast<Bits>(std::stoull(first, nullptr, 16));
        if (decoding) {
            Bits bits = 0;
            const int status = W::parse(token.data(), token.size(), &bits);
            const bool ok = overflows ? status == AMS_GRA_CHARCONV_OVERFLOW
                                      : status == AMS_GRA_CHARCONV_OK && bits == expected;
            mismatches += ok ? 0U : 1U;
            overflow += overflows ? 1U : 0U;
        } else {
            const std::string text = formats<W>(expected);
            Bits back = 0;
            const bool number = text[0] != '"';
            const bool ok = text == token &&
                            (!number || (W::parse(text.data(), text.size(), &back) == 0 && back == expected));
            mismatches += ok ? 0U : 1U;
        }
    }
    std::cout << "ADA_OMS_CODEC_001_BRIDGE_" << (decoding ? "DECODE" : "ENCODE") << " width=" << sizeof(Bits) * 8
              << " rows=" << rows << " overflow=" << overflow << " mismatches=" << mismatches << '\n';
    if (rows == 0 || mismatches != 0) {
        std::exit(1);
    }
}

int locale() {
    // The global C locale of the process, with a decimal comma.
    for (const char* name : {"de_DE.UTF-8", "de_DE.utf8"}) {
        if (std::setlocale(LC_ALL, name) != nullptr) {
            require(std::string_view(std::localeconv()->decimal_point) == ",", "comma locale");
            parses<F64>("-2.5e-3", 0xBF647AE147AE147B);
            parses<F32>("0.1", 0x3DCCCCCD);
            refuses<F64>("0,1", AMS_GRA_CHARCONV_INVALID_TOKEN);
            require(formats<F64>(0x3FB999999999999A) == "0.1" && formats<F32>(0x3DCCCCCD) == "0.1", "format in locale");
            require(std::string_view(std::localeconv()->decimal_point) == ",", "locale preserved");
            std::cout << "ADA_OMS_CODEC_001_BRIDGE_LOCALE decimal=comma\n";
            return 0;
        }
    }
    std::cout << "ADA_OMS_CODEC_001_BRIDGE_LOCALE SKIPPED (de_DE.UTF-8 not installed)\n";
    return 77;
}

#if defined(__x86_64__)
std::uint64_t control() { return _mm_getcsr() & ~0x3FU; }  // without sticky status flags
void set_control(std::uint64_t value) { _mm_setcsr(static_cast<unsigned>(value)); }
constexpr std::uint64_t refused_bits[] = {1U << 6, 1U << 15, 1U << 13, 2U << 13, 3U << 13};
constexpr std::uint64_t accepted_bits[] = {0};
#elif defined(__aarch64__)
std::uint64_t control() {
    std::uint64_t value = 0;
    __asm__ volatile("mrs %0, fpcr" : "=r"(value));
    return value;
}
void set_control(std::uint64_t value) { __asm__ volatile("msr fpcr, %0" : : "r"(value)); }
constexpr std::uint64_t refused_bits[] = {1U << 24, 1U << 22, 2U << 22, 3U << 22};
constexpr std::uint64_t accepted_bits[] = {0, 1U << 25};  // default-NaN mode only affects payloads
#endif

template <typename W>
void expect_environment(bool supported) {
    const int status = supported ? AMS_GRA_CHARCONV_OK : AMS_GRA_CHARCONV_UNSUPPORTED_ENVIRONMENT;
    typename W::Bits bits = 7;
    char text[AMS_GRA_CHARCONV_MAX_TOKEN];
    std::size_t length = 99;
    const std::uint64_t before = control();
    const int results[] = {ams_gra_oms_charconv_environment(), W::parse("0.1", 3, &bits), W::special("NaN", 3, &bits),
                           W::format(1, text, sizeof text, &length)};
    const bool written = bits != 7 || length != 99;
    const bool preserved = control() == before;
    std::fesetenv(FE_DFL_ENV);
    for (const int result : results) {
        require(result == status, "environment status");
    }
    require(written == supported && preserved, "environment outputs and preservation");
}

int environment() {
    const std::uint64_t original = control();
    int refused = 0, accepted = 0;
    const auto both = [&](std::uint64_t bits, bool supported) {
        set_control(original | bits);
        require(control() == (original | bits), "control bit is not implemented");
        expect_environment<F32>(supported);
        set_control(original | bits);
        expect_environment<F64>(supported);
        ++(supported ? accepted : refused);
    };
    for (const std::uint64_t bits : accepted_bits) {
        both(bits, true);
    }
    for (const std::uint64_t bits : refused_bits) {
        both(bits, false);
    }
    for (const int mode : {FE_DOWNWARD, FE_UPWARD, FE_TOWARDZERO}) {
        std::fesetround(mode);
        expect_environment<F64>(false);
        ++refused;
    }
    expect_environment<F64>(true);
    std::cout << "ADA_OMS_CODEC_001_BRIDGE_ENVIRONMENT accepted=" << accepted << " refused=" << refused << '\n';
    return 0;
}
}  // namespace

int main(int argc, char** argv) {
    const std::string_view mode = argc > 1 ? argv[1] : "";
    if (mode == "edges") {
        edges();
    } else if (mode == "locale") {
        return locale();
    } else if (mode == "environment") {
        return environment();
    } else if (argc == 4 && (mode == "decode" || mode == "encode")) {
        std::string_view(argv[2]) == "32" ? corpus<F32>(argv[3], mode == "decode") : corpus<F64>(argv[3], mode == "decode");
    } else {
        return 2;
    }
    return 0;
}
