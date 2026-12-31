// The single authoritative OMS binary32/binary64 <-> decimal conversion core.
//
// Two consumers use this one file:
//
//   * crates/backend-cpp embeds the text between the BEGIN/END markers below
//     in every generated `service_codec.hpp` that needs a floating value;
//   * ams_gra_oms_charconv_bridge.cpp includes it for the Ada
//     `cpp17-charconv-v1` codec runtime.
//
// Do not copy the algorithms elsewhere. A change here changes both languages,
// so it needs both the C++ and the Ada numerical qualification.
#ifndef AMS_GRA_OMS_CHARCONV_HPP
#define AMS_GRA_OMS_CHARCONV_HPP

#include <charconv>
#include <cmath>
#include <cstddef>
#include <limits>
#include <string_view>
#include <system_error>

namespace ams_gra_oms_charconv {

// BEGIN SHARED CORE
// Toolchain: requires the C++17 floating-point <charconv> (`__cpp_lib_to_chars
// >= 201611L`). The `result_out_of_range` behavior relied on below (only an
// infinite or zero correctly rounded result is reported, subnormal results are
// returned) is the qualified libstdc++ >= 12 implementation; any other
// standard library is refused at compile time unless the integrator defines
// SERVICE_CODEC_ASSUME_CONFORMING_CHARCONV after qualifying it.
#if !defined(__cpp_lib_to_chars) || __cpp_lib_to_chars < 201611L
#error "OMS floating-point codecs require C++17 floating-point std::from_chars/std::to_chars (__cpp_lib_to_chars >= 201611L)"
#endif
#if !defined(SERVICE_CODEC_ASSUME_CONFORMING_CHARCONV)
#if !defined(__GLIBCXX__) || !defined(_GLIBCXX_RELEASE) || _GLIBCXX_RELEASE < 12
#error "OMS floating-point codecs are qualified only with libstdc++ >= 12 <charconv>; define SERVICE_CODEC_ASSUME_CONFORMING_CHARCONV after qualifying another library"
#endif
#endif

/// IEEE binary32 or binary64, the only formats this core converts.
template <typename Float>
inline constexpr bool is_oms_float =
    std::numeric_limits<Float>::is_iec559 && std::numeric_limits<Float>::radix == 2 &&
    ((sizeof(Float) == 4 && std::numeric_limits<Float>::digits == 24) ||
     (sizeof(Float) == 8 && std::numeric_limits<Float>::digits == 53));

/// True when a JSON number lexeme's decimal magnitude is below one (its first
/// significant digit lies right of the decimal point after applying the
/// exponent). Linear in the lexeme; the exponent saturates, so arbitrarily
/// long digit or exponent strings are handled in bounded arithmetic.
inline bool lexeme_magnitude_below_one(std::string_view lexeme) {
    std::size_t at = (!lexeme.empty() && lexeme[0] == '-') ? 1 : 0;
    long long adjusted = 0;  // decimal exponent of the first significant digit
    bool found = false;
    long long integer_digits = 0;
    while (at < lexeme.size() && lexeme[at] >= '0' && lexeme[at] <= '9') {
        if (!found && lexeme[at] != '0') {
            found = true;
            integer_digits = 0;
        }
        if (found && integer_digits < (1LL << 50)) {
            ++integer_digits;
        }
        ++at;
    }
    if (found) {
        adjusted = integer_digits - 1;
    }
    if (at < lexeme.size() && lexeme[at] == '.') {
        ++at;
        long long position = 0;
        while (at < lexeme.size() && lexeme[at] >= '0' && lexeme[at] <= '9') {
            if (position < (1LL << 50)) {
                ++position;
            }
            if (!found && lexeme[at] != '0') {
                found = true;
                adjusted = -position;
            }
            ++at;
        }
    }
    if (!found) {
        return true;  // every digit is zero
    }
    if (at < lexeme.size() && (lexeme[at] == 'e' || lexeme[at] == 'E')) {
        ++at;
        bool negative = false;
        if (at < lexeme.size() && (lexeme[at] == '+' || lexeme[at] == '-')) {
            negative = lexeme[at] == '-';
            ++at;
        }
        long long exponent = 0;
        while (at < lexeme.size() && lexeme[at] >= '0' && lexeme[at] <= '9') {
            if (exponent < (1LL << 52)) {
                exponent = exponent * 10 + (lexeme[at] - '0');
            }
            ++at;
        }
        adjusted += negative ? -exponent : exponent;
    }
    return adjusted < 0;
}

enum class FloatParse { Ok, Incomplete, Overflow, Failed };

/// Convert one JSON number lexeme (the caller has already checked the RFC 8259
/// grammar) with a single correctly rounded, locale-independent conversion.
/// A result that rounds to zero keeps the lexeme's sign; one that rounds to
/// infinity is Overflow. `value` is written only for Ok.
template <typename Float>
FloatParse parse_finite_lexeme(std::string_view lexeme, Float& value) {
    static_assert(is_oms_float<Float>, "OMS codecs require IEEE binary32 float and binary64 double");
    const char* const first = lexeme.data();
    const char* const last = first + lexeme.size();
    Float result = Float(0);
    const std::from_chars_result parsed = std::from_chars(first, last, result, std::chars_format::general);
    if (parsed.ptr != last) {
        return FloatParse::Incomplete;
    }
    if (parsed.ec == std::errc()) {
        value = result;
        return FloatParse::Ok;
    }
    if (parsed.ec == std::errc::result_out_of_range) {
        if (lexeme_magnitude_below_one(lexeme)) {
            // Correctly rounded to zero: keep the lexeme's sign.
            value = lexeme[0] == '-' ? -Float(0) : Float(0);
            return FloatParse::Ok;
        }
        return FloatParse::Overflow;
    }
    return FloatParse::Failed;
}

/// The three OMS special strings, spelled exactly. `value` is written only on
/// success.
template <typename Float>
bool parse_special_string(std::string_view text, Float& value) {
    static_assert(is_oms_float<Float>, "OMS codecs require IEEE binary32 float and binary64 double");
    if (text == "NaN") {
        value = std::numeric_limits<Float>::quiet_NaN();
        return true;
    }
    if (text == "Infinity") {
        value = std::numeric_limits<Float>::infinity();
        return true;
    }
    if (text == "-Infinity") {
        value = -std::numeric_limits<Float>::infinity();
        return true;
    }
    return false;
}

/// A complete JSON token. The longest is 25 characters
/// ("-0.0000012345678901234567").
struct FloatToken {
    char text[40];
    std::size_t size;

    void put(char c) { text[size++] = c; }
    void put(std::string_view chars) {
        for (const char c : chars) {
            put(c);
        }
    }
    void zeros(int count) {
        for (; count > 0; --count) {
            put('0');
        }
    }
};

/// Write one value as its OMS JSON token: a quoted special string, or the
/// shortest round-tripping digits in the ECMAScript layout. False only if the
/// standard library cannot format the value.
template <typename Float>
bool format_float_token(Float value, FloatToken& out) {
    static_assert(is_oms_float<Float>, "OMS codecs require IEEE binary32 float and binary64 double");
    out.size = 0;
    if (std::isnan(value)) {
        out.put("\"NaN\"");
        return true;
    }
    if (std::isinf(value)) {
        out.put(value > Float(0) ? "\"Infinity\"" : "\"-Infinity\"");
        return true;
    }
    // Longest shortest-scientific form is 24 characters
    // ("-2.2250738585072014e-308").
    char buffer[40];
    const std::to_chars_result written =
        std::to_chars(buffer, buffer + sizeof buffer, value, std::chars_format::scientific);
    if (written.ec != std::errc()) {
        return false;
    }
    const std::string_view text(buffer, static_cast<std::size_t>(written.ptr - buffer));
    std::size_t at = 0;
    const bool negative = text[0] == '-';
    if (negative) {
        at = 1;
    }
    char digit_buffer[40];
    std::size_t digit_count = 0;
    while (at < text.size() && text[at] != 'e') {
        if (text[at] != '.') {
            digit_buffer[digit_count++] = text[at];
        }
        ++at;
    }
    const std::string_view digits(digit_buffer, digit_count);
    ++at;  // 'e'
    const bool exponent_negative = text[at] == '-';
    ++at;  // sign (always present)
    int exponent = 0;
    for (; at < text.size(); ++at) {
        exponent = exponent * 10 + (text[at] - '0');
    }
    if (exponent_negative) {
        exponent = -exponent;
    }
    // ECMA-262 Number::toString: k significant digits, point position n.
    const int k = static_cast<int>(digits.size());
    const int n = exponent + 1;
    if (negative) {
        out.put('-');
    }
    if (k <= n && n <= 21) {
        out.put(digits);
        out.zeros(n - k);
    } else if (0 < n && n <= 21) {
        out.put(digits.substr(0, static_cast<std::size_t>(n)));
        out.put('.');
        out.put(digits.substr(static_cast<std::size_t>(n)));
    } else if (-6 < n && n <= 0) {
        out.put("0.");
        out.zeros(-n);
        out.put(digits);
    } else {
        out.put(digits[0]);
        if (k > 1) {
            out.put('.');
            out.put(digits.substr(1));
        }
        out.put(n - 1 < 0 ? "e-" : "e+");
        const int magnitude = n - 1 < 0 ? 1 - n : n - 1;  // at most 324
        if (magnitude >= 100) {
            out.put(static_cast<char>('0' + magnitude / 100));
        }
        if (magnitude >= 10) {
            out.put(static_cast<char>('0' + magnitude / 10 % 10));
        }
        out.put(static_cast<char>('0' + magnitude % 10));
    }
    return true;
}
// END SHARED CORE

}  // namespace ams_gra_oms_charconv

#endif  // AMS_GRA_OMS_CHARCONV_HPP
