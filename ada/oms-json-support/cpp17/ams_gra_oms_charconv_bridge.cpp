// C ABI over the shared C++17 conversion core. No algorithm lives here: this
// file checks the environment, the arguments and the JSON number grammar, then
// calls ams_gra_oms_charconv.hpp.
#include "ams_gra_oms_charconv_bridge.h"

#include "ams_gra_oms_charconv.hpp"

#include <cfenv>
#include <cstdint>
#include <cstring>

#if defined(__FAST_MATH__) || (defined(__FINITE_MATH_ONLY__) && __FINITE_MATH_ONLY__)
#error "the cpp17-charconv-v1 runtime must not be compiled with -ffast-math or -ffinite-math-only"
#endif

// Qualified targets. Other platforms compile but are refused at run time.
#if defined(__linux__) && defined(__LP64__) && defined(__x86_64__)
#define AMS_GRA_CHARCONV_X86_64 1
#include <xmmintrin.h>
#elif defined(__linux__) && defined(__LP64__) && defined(__aarch64__) && defined(__AARCH64EL__)
#define AMS_GRA_CHARCONV_AARCH64 1
#endif

namespace {

namespace core = ams_gra_oms_charconv;

static_assert(sizeof(float) == sizeof(std::uint32_t) && sizeof(double) == sizeof(std::uint64_t));
static_assert(core::is_oms_float<float> && core::is_oms_float<double>);
static_assert(AMS_GRA_CHARCONV_MAX_TOKEN <= sizeof(core::FloatToken::text));

// Conversions are correctly rounded only under round-to-nearest with gradual
// underflow. The controls are inspected, never changed.
bool environment_is_supported() noexcept {
#if defined(AMS_GRA_CHARCONV_X86_64)
    // Intel SDM Vol. 1, MXCSR: bit 6 denormals-are-zero, bits 13-14 rounding
    // control (00 = nearest), bit 15 flush-to-zero. fegetround() reads the
    // independent x87 control word on this ABI.
    constexpr unsigned controls = (1U << 6) | (3U << 13) | (1U << 15);
    return (_mm_getcsr() & controls) == 0 && std::fegetround() == FE_TONEAREST;
#elif defined(AMS_GRA_CHARCONV_AARCH64)
    // Arm ARM, FPCR: bit 0 FIZ (flush inputs to zero), bit 1 AH (alternate
    // handling), bits 22-23 RMode (00 = nearest), bit 24 FZ (flush to zero).
    // DN (bit 25) only selects NaN payloads, which OMS JSON does not carry.
    std::uint64_t fpcr = 0;
    __asm__ volatile("mrs %0, fpcr" : "=r"(fpcr));
    constexpr std::uint64_t controls = (1U << 0) | (1U << 1) | (3U << 22) | (1U << 24);
    return (fpcr & controls) == 0 && std::fegetround() == FE_TONEAREST;
#else
    return false;
#endif
}

bool is_digit(char c) noexcept { return c >= '0' && c <= '9'; }

// Exactly one RFC 8259 number. std::from_chars alone also takes "inf", "nan",
// ".5", "1." and leading zeros.
bool is_json_number(std::string_view text) noexcept {
    std::size_t at = 0;
    const auto digits = [&]() noexcept {
        const std::size_t start = at;
        while (at < text.size() && is_digit(text[at])) {
            ++at;
        }
        return at - start;
    };
    if (at < text.size() && text[at] == '-') {
        ++at;
    }
    const std::size_t whole = at;
    const std::size_t whole_digits = digits();
    if (whole_digits == 0 || (whole_digits > 1 && text[whole] == '0')) {
        return false;
    }
    if (at < text.size() && text[at] == '.') {
        ++at;
        if (digits() == 0) {
            return false;
        }
    }
    if (at < text.size() && (text[at] == 'e' || text[at] == 'E')) {
        ++at;
        if (at < text.size() && (text[at] == '+' || text[at] == '-')) {
            ++at;
        }
        if (digits() == 0) {
            return false;
        }
    }
    return at == text.size();
}

template <typename Float, typename Bits>
int parse(const char* text, std::size_t length, Bits* bits) noexcept {
    if (!environment_is_supported()) {
        return AMS_GRA_CHARCONV_UNSUPPORTED_ENVIRONMENT;
    }
    if (text == nullptr || bits == nullptr) {
        return AMS_GRA_CHARCONV_INTERNAL;
    }
    const std::string_view lexeme(text, length);
    if (length > AMS_GRA_CHARCONV_MAX_INPUT || !is_json_number(lexeme)) {
        return AMS_GRA_CHARCONV_INVALID_TOKEN;
    }
    Float value = Float(0);
    switch (core::parse_finite_lexeme(lexeme, value)) {
        case core::FloatParse::Ok:
            std::memcpy(bits, &value, sizeof value);
            return AMS_GRA_CHARCONV_OK;
        case core::FloatParse::Overflow:
            return AMS_GRA_CHARCONV_OVERFLOW;
        case core::FloatParse::Incomplete:
        case core::FloatParse::Failed:
            break;
    }
    return AMS_GRA_CHARCONV_INTERNAL;
}

template <typename Float, typename Bits>
int special(const char* text, std::size_t length, Bits* bits) noexcept {
    if (!environment_is_supported()) {
        return AMS_GRA_CHARCONV_UNSUPPORTED_ENVIRONMENT;
    }
    if (text == nullptr || bits == nullptr) {
        return AMS_GRA_CHARCONV_INTERNAL;
    }
    Float value = Float(0);
    if (!core::parse_special_string(std::string_view(text, length), value)) {
        return AMS_GRA_CHARCONV_INVALID_TOKEN;
    }
    std::memcpy(bits, &value, sizeof value);
    return AMS_GRA_CHARCONV_OK;
}

template <typename Float, typename Bits>
int format(Bits bits, char* text, std::size_t capacity, std::size_t* length) noexcept {
    if (!environment_is_supported()) {
        return AMS_GRA_CHARCONV_UNSUPPORTED_ENVIRONMENT;
    }
    if (text == nullptr || length == nullptr) {
        return AMS_GRA_CHARCONV_INTERNAL;
    }
    Float value = Float(0);
    std::memcpy(&value, &bits, sizeof value);
    core::FloatToken token;
    if (!core::format_float_token(value, token) || token.size > capacity) {
        return AMS_GRA_CHARCONV_INTERNAL;
    }
    std::memcpy(text, token.text, token.size);
    *length = token.size;
    return AMS_GRA_CHARCONV_OK;
}

}  // namespace

extern "C" {

int ams_gra_oms_charconv_environment(void) noexcept {
    return environment_is_supported() ? AMS_GRA_CHARCONV_OK : AMS_GRA_CHARCONV_UNSUPPORTED_ENVIRONMENT;
}

int ams_gra_oms_charconv_parse_f32(const char* text, std::size_t length, std::uint32_t* bits) noexcept {
    return parse<float>(text, length, bits);
}

int ams_gra_oms_charconv_parse_f64(const char* text, std::size_t length, std::uint64_t* bits) noexcept {
    return parse<double>(text, length, bits);
}

int ams_gra_oms_charconv_special_f32(const char* text, std::size_t length, std::uint32_t* bits) noexcept {
    return special<float>(text, length, bits);
}

int ams_gra_oms_charconv_special_f64(const char* text, std::size_t length, std::uint64_t* bits) noexcept {
    return special<double>(text, length, bits);
}

int ams_gra_oms_charconv_format_f32(std::uint32_t bits, char* text, std::size_t capacity,
                                    std::size_t* length) noexcept {
    return format<float>(bits, text, capacity, length);
}

int ams_gra_oms_charconv_format_f64(std::uint64_t bits, char* text, std::size_t capacity,
                                    std::size_t* length) noexcept {
    return format<double>(bits, text, capacity, length);
}

}  // extern "C"
