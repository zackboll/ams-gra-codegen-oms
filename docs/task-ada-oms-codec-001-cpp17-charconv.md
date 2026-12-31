# ADA-OMS-CODEC-001 — portable floating-point conversion for Ada codecs through C++17

The Ada OMS JSON codecs could carry Float32 and Float64 only on Linux x86-64 with
exactly glibc 2.41. The new opt-in profile `cpp17-charconv-v1` removes that
restriction by using the numerical conversions the C++ codecs already use. It
admits the same messages as the existing lossless profile. It is not a wider
codec.

## Profiles

| `--ada-codec-runtime` | Float32 | Float64 | Conversion | Runs on |
|---|---|---|---|---|
| *(omitted)*, portable | no | no | none; pure Ada | any GNAT target |
| `linux-x86_64-glibc-2.41` | yes | no | glibc C | Linux x86-64, exactly glibc 2.41 |
| `linux-x86_64-glibc-2.41-lossless-v1` | yes | yes | glibc C | Linux x86-64, exactly glibc 2.41 |
| `cpp17-charconv-v1` | yes | yes | C++17 `<charconv>` | Linux x86-64 and AArch64 |

The first three are unchanged. Nothing selects the new profile implicitly. When
a selected service has no floating value, every profile generates the portable
codec.

## Structure

```
generated Service_Codec            no foreign interface, same public spec
  AMS_GRA_OMS_JSON_Lossless_Ingress, _Emitter, _Guard     existing sources
  AMS_GRA_OMS_JSON_Float32, _Float64                      existing specs, new bodies
    AMS_GRA_OMS_Float_Conversion                          private Ada layer
      ams_gra_oms_charconv_bridge                         noexcept C interface
        ams_gra_oms_charconv.hpp                          the conversions
generated service_codec.hpp (C++) embeds the same ams_gra_oms_charconv.hpp
```

**One implementation.** The algorithms moved out of
`crates/backend-cpp/src/codec_float.hpp` into
`ada/oms-json-support/cpp17/ams_gra_oms_charconv.hpp`. The C++ backend embeds the
marked part of that file, and the bridge includes it. It sits with the Ada
support sources because that directory is distributed on its own.

**C interface.** Values cross as IEEE bit patterns, with explicit lengths and a
status: success, unsupported environment, invalid token, overflow, internal
failure. Every function is `noexcept`, allocates nothing and writes its outputs
only on success. The bridge checks the RFC 8259 number grammar itself, because
`std::from_chars` also accepts `inf`, `nan`, `.5` and leading zeros.

**Errors.** Invalid tokens and overflow become `Codec_Error`, as in the lossless
profile. An unsupported environment raises `Unsupported_Platform`. An internal
failure is a defect and raises `Program_Error`.

## Numerical behavior

- Decoding is one correctly rounded conversion at the target width. Float32 is
  not rounded through Float64.
- Every finite value round-trips bit for bit, including subnormals and both zeros.
- A result that rounds to infinity is rejected. One that rounds to zero keeps the
  token's sign.
- `"NaN"`, `"Infinity"` and `"-Infinity"` are the only special spellings. NaN
  payload and sign are not carried.
- Neither direction reads the locale.

**Output differs from the lossless profile in spelling, not value.** This profile
writes the shortest digits that convert back, in the ECMAScript layout, exactly
like the C++ codecs: Float32 `0.1` is `0.1`. The glibc profiles write 17
significant digits for Float64 and widen Float32 to Float64 first. Code that
compares encoded text across profiles will see this.

## Requirements

- libstdc++ 12 or later and a C++17 compiler. This is the existing C++ codec
  gate, still enforced by `#error`.
- Linux on x86-64 or little-endian AArch64, LP64. Elsewhere the library compiles
  but every operation raises `Unsupported_Platform`.
- Round-to-nearest with gradual underflow, checked on every call and never
  changed: MXCSR rounding, DAZ and FTZ plus the x87 rounding mode on x86-64; FPCR
  `RMode`, `FZ`, `FIZ` and `AH` on AArch64.
- No `-ffast-math` or `-ffinite-math-only`; the bridge refuses to compile.
- The C++ standard library becomes a link and run-time dependency.

The [support README](../ada/oms-json-support/cpp17/README.md) covers GPRbuild use.
