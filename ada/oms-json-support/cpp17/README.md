# C++17 conversion runtime for Ada OMS JSON codecs

Support sources for codecs generated with
`--ada-codec-runtime cpp17-charconv-v1`. Design, limits and evidence:
[ADA-OMS-CODEC-001](../../../docs/task-ada-oms-codec-001-cpp17-charconv.md).

## Use

```
ams-gra-codegen-oms service-generate ... --language ada --with-codec \
    --ada-codec-runtime cpp17-charconv-v1 --output generated
```

In the application's project file:

```ada
with "ams_gra_oms_json_cpp17";
```

GPRbuild compiles the one C++ file and links the C++ standard library. The
project needs the same GNATCOLL 26.0.0 dependency as the other profiles, and a
C++17 compiler using libstdc++ 12 or later. By default that is the `g++` beside
GNAT. `-XAMS_GRA_OMS_CXX=clang` selects `clang++`, which must find a libstdc++
no newer than the one the program runs with.

`with` exactly one of `ams_gra_oms_json_cpp17`, `ams_gra_oms_json_float32` and
`ams_gra_oms_json_lossless`: they provide the same Ada units.

## Files

| File | Role |
|---|---|
| `ams_gra_oms_charconv.hpp` | The conversions. Also embedded in generated C++ codecs |
| `ams_gra_oms_charconv_bridge.h`, `.cpp` | Private `noexcept` C interface: environment, argument and grammar checks |
| `ams_gra_oms_float_conversion.ads`, `.adb` | The only Ada unit that imports it |
| `ams_gra_oms_json_float32__cpp17.adb`, `ams_gra_oms_json_float64__cpp17.adb` | Bodies of the existing `Float32` and `Float64` specs |
| `ams_gra_oms_json_emitter-charconv` | Shortest Float32 output |

The ingress, emitter and JSON guard are the existing sources, unmodified.

A change to `ams_gra_oms_charconv.hpp` changes generated C++ codecs. Run both
languages' numerical checks.
