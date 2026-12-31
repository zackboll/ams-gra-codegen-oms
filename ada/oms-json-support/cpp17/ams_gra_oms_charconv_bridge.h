/* Private C ABI of the Ada `cpp17-charconv-v1` codec runtime.
 *
 * Only the body of AMS_GRA_OMS_Float_Conversion imports these functions. They
 * are not a public or stable interface of generated code.
 *
 * Values cross as IEEE bit patterns, so no floating argument-passing
 * convention is involved and NaNs cannot be altered in transit. Every function
 * is noexcept, allocates nothing, keeps no state and never touches the locale
 * or the floating-point environment. Outputs are written only when
 * AMS_GRA_CHARCONV_OK is returned.
 */
#ifndef AMS_GRA_OMS_CHARCONV_BRIDGE_H
#define AMS_GRA_OMS_CHARCONV_BRIDGE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
#define AMS_GRA_CHARCONV_NOEXCEPT noexcept
extern "C" {
#else
#define AMS_GRA_CHARCONV_NOEXCEPT
#endif

enum {
    AMS_GRA_CHARCONV_OK = 0,
    /* Unqualified target, or a floating-point control state in which correct
       rounding is not guaranteed. Checked on every call. */
    AMS_GRA_CHARCONV_UNSUPPORTED_ENVIRONMENT = 1,
    /* Not exactly one RFC 8259 number, or not an OMS special spelling. */
    AMS_GRA_CHARCONV_INVALID_TOKEN = 2,
    /* The correctly rounded result would be infinite. */
    AMS_GRA_CHARCONV_OVERFLOW = 3,
    /* Null pointer, short output buffer or unexpected library failure:
       a defect in the caller or toolchain, never a property of the input. */
    AMS_GRA_CHARCONV_INTERNAL = 4
};

enum {
    AMS_GRA_CHARCONV_MAX_INPUT = 1048576, /* the JSON document limit */
    AMS_GRA_CHARCONV_MAX_TOKEN = 32       /* longest output is 25 */
};

int ams_gra_oms_charconv_environment(void) AMS_GRA_CHARCONV_NOEXCEPT;

/* `text` is `length` bytes and need not be NUL-terminated. */
int ams_gra_oms_charconv_parse_f32(const char *text, size_t length, uint32_t *bits) AMS_GRA_CHARCONV_NOEXCEPT;
int ams_gra_oms_charconv_parse_f64(const char *text, size_t length, uint64_t *bits) AMS_GRA_CHARCONV_NOEXCEPT;

/* The decoded string content NaN, Infinity or -Infinity, without quotes. */
int ams_gra_oms_charconv_special_f32(const char *text, size_t length, uint32_t *bits) AMS_GRA_CHARCONV_NOEXCEPT;
int ams_gra_oms_charconv_special_f64(const char *text, size_t length, uint64_t *bits) AMS_GRA_CHARCONV_NOEXCEPT;

/* A complete JSON token: a number, or a quoted special string. No NUL. */
int ams_gra_oms_charconv_format_f32(uint32_t bits, char *text, size_t capacity,
                                    size_t *length) AMS_GRA_CHARCONV_NOEXCEPT;
int ams_gra_oms_charconv_format_f64(uint64_t bits, char *text, size_t capacity,
                                    size_t *length) AMS_GRA_CHARCONV_NOEXCEPT;

#ifdef __cplusplus
}
#endif

#endif
