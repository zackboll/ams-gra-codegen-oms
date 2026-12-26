// CPP-OMS-016. Independent wire and typed-value expectations for the three
// Unicode 3.1 String profiles, authored from the XSD facets and Unicode 3.1.0,
// not produced by the codec under test.
//
//   argv[1]  Unicode 3.1.0 Nd ranges (tests/fixtures/string/task066-unicode31-nd.tsv)
//   argv[2]  frozen Task 066 corpus  (tests/fixtures/string/task066-corpus.tsv)
//   argv[3]  optional rows from unicode31_oracle.py, in the corpus format
//
// Non-ASCII text is spelled with explicit UTF-8 bytes or JSON escapes.
#include "oam.hpp"
#include "service_api.hpp"
#include "service_codec.hpp"

#include <array>
#include <atomic>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <optional>
#include <string>
#include <string_view>
#include <thread>
#include <type_traits>
#include <utility>
#include <variant>
#include <vector>

namespace m = programs::oam;
namespace sc = service_codec;

static_assert(!std::is_default_constructible_v<m::StampValue>);
static_assert(!std::is_default_constructible_v<m::DayValue>);
static_assert(!std::is_default_constructible_v<m::LocationValue>);
static_assert(!std::is_constructible_v<m::DayValue, std::string>, "only the checked factory");

namespace {
std::atomic<std::size_t> rejected{0};

void require(bool ok, std::string_view what) {
    if (!ok) {
        std::cerr << "unicode31 codec check failed: " << what << '\n';
        std::exit(1);
    }
}

// Scalar counts: stamp 12, day 8, location 21.
const std::string stamp_ascii = "202612252359";
const std::string day_ascii = "20261225";
const std::string location_dms = "395959.99N1045959.99W";
const std::string location_decimal = "+39.123456-104.123456";
// U+0661 (2 bytes), U+0966 (3 bytes), U+1D7CE (4 bytes, supplementary).
const std::string day_multi = "2\xD9\xA1\xE0\xA5\xA6\xF0\x9D\x9F\x8E" "1225";
// U+06F9, U+1369 (Nd in Unicode 3.1, reclassified later), U+FF19.
const std::string stamp_multi = "1\xDB\xB9\xE1\x8D\xA9\xEF\xBC\x99" "01010000";
// U+0661, U+1D7FF, U+FF12, U+0BE7.
const std::string location_multi =
    "+1\xD9\xA1.12345\xF0\x9D\x9F\xBF+01\xEF\xBC\x92.00000\xE0\xAF\xA7";
const std::string stamp_blank(12, ' ');
const std::string day_blank(8, ' ');

std::string quoted(const std::string& text) { return '"' + text + '"'; }

/// The three required members, in schema order, without braces.
std::string required_members() {
    return "\"Stamp\":" + quoted(stamp_ascii) + ",\"Day\":" + quoted(day_ascii) +
           ",\"Location\":" + quoted(location_dms);
}

std::string canonical_document() {
    return "{\"Stamp\":" + quoted(stamp_multi) + ",\"Day\":" + quoted(day_multi) +
           ",\"Location\":" + quoted(location_multi) + ",\"MaybeStamp\":" + quoted(stamp_blank) +
           ",\"MaybeDay\":" + quoted(day_blank) + ",\"MaybeLocation\":" + quoted(location_dms) +
           ",\"Stamps\":[" + quoted(stamp_ascii) + "," + quoted(stamp_multi) + "]" +
           ",\"Locations\":[" + quoted(location_decimal) + "," + quoted(location_multi) + "," +
           quoted(location_dms) + "]" +
           ",\"Picks\":[{\"Stamp\":" + quoted(stamp_multi) + "},{\"Day\":" + quoted(day_multi) +
           "},{\"Location\":" + quoted(location_multi) + "},{\"Days\":[" + quoted(day_multi) + "," +
           quoted(day_blank) + "]},{\"Days\":[]}]}";
}

template <typename T>
T take(sc::CodecResult<T> result) {
    require(result.ok(), result.error().path + ": " + result.error().message);
    return std::move(result).value();
}

void round_trip() {
    const std::string canonical = canonical_document();
    const m::ReportType value = take(sc::decode_ReportType(canonical));
    // Preserved byte for byte: no normalization and no digit folding.
    require(value.stamp.value() == stamp_multi && value.day.value() == day_multi &&
                value.location.value() == location_multi, "required values");
    require(value.day.value().size() == 14, "8 scalar values in 14 bytes");
    require(value.maybestamp && value.maybestamp->value() == stamp_blank && value.maybeday &&
                value.maybeday->value() == day_blank && value.maybelocation, "optional values");
    require(value.stamps.values().size() == 2 && value.locations.values().size() == 3, "repeated values");
    const auto& picks = value.picks.values();
    require(picks.size() == 5 && std::get<m::Pick::Stamp>(picks[0].value).value.value() == stamp_multi &&
                std::get<m::Pick::Day>(picks[1].value).value.value() == day_multi &&
                std::get<m::Pick::Location>(picks[2].value).value.value() == location_multi &&
                std::get<m::Pick::Days>(picks[3].value).value.values().size() == 2 &&
                std::get<m::Pick::Days>(picks[4].value).value.values().empty(), "Choice alternatives");
    require(take(sc::encode_ReportType(value)) == canonical, "canonical round trip");
    require(take(sc::encode_ReportType(value)) == canonical, "deterministic encoding");

    // A carrier declares no move operations, so a moved-from source stays valid.
    m::ReportType source = value;
    const m::ReportType moved = std::move(source);
    require(moved.day.value() == day_multi && source.day.value() == day_multi, "no hollow carrier");

    const std::string minimal = "{" + required_members() + "}";
    const m::ReportType small = take(sc::decode_ReportType(minimal));
    require(!small.maybestamp && !small.maybeday && !small.maybelocation && small.stamps.values().empty() &&
                small.locations.values().empty() && small.picks.values().empty(), "optional absence");
    require(take(sc::encode_ReportType(small)) == minimal, "absent members are not emitted");
}

/// Equivalent JSON spellings decode to one value and encode as raw UTF-8.
std::size_t escapes() {
    const std::vector<std::pair<std::string, std::string>> spellings = {
        {R"(2\u0661\u0966\ud835\udfce1225)", day_multi},
        {R"(\u0032\u0661\u0966\uD835\uDFCE\u0031\u0032\u0032\u0035)", day_multi},
        {R"(\u0020\u0020\u0020\u0020\u0020\u0020\u0020\u0020)", day_blank},
    };
    std::size_t documents = 0;
    for (const auto& [wire, expected] : spellings) {
        const std::string json = "{\"Stamp\":" + quoted(stamp_ascii) + ",\"Day\":\"" + wire +
                                 "\",\"Location\":" + quoted(location_dms) + "}";
        const m::ReportType value = take(sc::decode_ReportType(json));
        require(value.day.value() == expected, "escaped spelling: " + wire);
        require(take(sc::encode_ReportType(value)) == "{\"Stamp\":" + quoted(stamp_ascii) + ",\"Day\":" +
                    quoted(expected) + ",\"Location\":" + quoted(location_dms) + "}", "canonical spelling");
        ++documents;
    }
    // Member names may be escaped too.
    const std::string escaped_key = "{\"\\u0053tamp\":" + quoted(stamp_ascii) + ",\"Day\":" +
                                    quoted(day_ascii) + ",\"Location\":" + quoted(location_dms) + "}";
    require(sc::decode_ReportType(escaped_key).ok(), "escaped member name");
    return documents + 1;
}

void reject(const std::string& json, const std::string& path, const std::string& message = {}) {
    const auto result = sc::decode_ReportType(json);
    require(!result.ok(), "accepted: " + json);
    require(result.error().path == path, json + " at " + result.error().path);
    require(message.empty() || result.error().message == message, json + ": " + result.error().message);
    ++rejected;
}

void rejections() {
    const std::string check_day = "value rejected by the generated model's DayValue check";
    const std::string check_stamp = "value rejected by the generated model's StampValue check";
    const std::string check_location = "value rejected by the generated model's LocationValue check";
    // Bad Day literals as they appear between the quotes on the wire. Each
    // repertoire or class case has exactly 8 scalar values.
    const std::vector<std::string> days = {
        "",                                  // empty
        "2026122", "202612250",              // one below and one above the exact length
        "2\\u066100010", "2\\u06610001010",  // 7 and 9 scalar values, 8 or more bytes
        " 20261225", "20261225 ", "\\t20261225", "20261225\\n", "2026122\\u0000",
        "       ", "         ",              // blank of the wrong length
        "2\\u0BE6261225",                    // Tamil zero: added after Unicode 3.1
        "2\\u1372261225",                    // Ethiopic ten is not Nd
        "2\\u07C0261225", "2\\u1946261225",  // N'Ko and Limbu digits: later versions
        "2\\ud801\\udca0261225",             // Osmanya digit (U+104A0): later version
        "2\\ud83a\\udd50261225",             // Adlam digit (U+1E950): later version
        "2\\u00b2261225", "2\\u2160261225",  // other numeric characters
        "\\u0662" "0261225",                 // Nd in an explicit ASCII class
        "2026\\u0661\\u0662" "25",
        "2026\\uff11" "225",
        "20260025", "20261300", "20261232",
    };
    for (const std::string& day : days) {
        reject("{\"Stamp\":" + quoted(stamp_ascii) + ",\"Day\":\"" + day + "\",\"Location\":" +
                   quoted(location_dms) + "}", "ReportType.Day", check_day);
    }
    const std::string base = required_members();
    for (const char* stamp : {"", "20261225235", "2026122523590", "202612252400", "202612252360",
                              "20261225\\u066123 ", "           "}) {
        reject("{\"Stamp\":\"" + std::string(stamp) + "\",\"Day\":" + quoted(day_ascii) +
                   ",\"Location\":" + quoted(location_dms) + "}", "ReportType.Stamp", check_stamp);
    }
    for (const char* location : {"", "395959.99N1045959.99", "395959.99N1045959.99WW",
                                 "395959.99n1045959.99W", "995959.99N1045959.99W",
                                 "395959,99N1045959.99W", "+39.123456-184.123456",
                                 "                     ", "395959.99\\uff2e1045959.99W"}) {
        reject("{\"Stamp\":" + quoted(stamp_ascii) + ",\"Day\":" + quoted(day_ascii) +
                   ",\"Location\":\"" + location + "\"}", "ReportType.Location", check_location);
    }
    // Only a JSON string is a String value.
    for (const char* value : {"null", "20261225", "true", "[]", "{}", "[\"20261225\"]"}) {
        reject("{" + base + ",\"MaybeDay\":" + value + "}", "ReportType.MaybeDay");
    }
    // Optional, repeated, bounded and Choice placements validate too.
    reject("{" + base + ",\"MaybeStamp\":\"\"}", "ReportType.MaybeStamp", check_stamp);
    reject("{" + base + ",\"MaybeDay\":\"2026122\"}", "ReportType.MaybeDay", check_day);
    reject("{" + base + ",\"MaybeLocation\":\"x\"}", "ReportType.MaybeLocation", check_location);
    reject("{" + base + ",\"Stamps\":[" + quoted(stamp_ascii) + ",\"\"]}", "ReportType.Stamps[1]", check_stamp);
    reject("{" + base + ",\"Locations\":[\"\"]}", "ReportType.Locations[0]", check_location);
    const std::string one = quoted(location_dms);
    reject("{" + base + ",\"Locations\":[" + one + "," + one + "," + one + "," + one + "]}",
           "ReportType.Locations");
    reject("{" + base + ",\"Picks\":[{\"Stamp\":\"\"}]}", "ReportType.Picks[0].Stamp", check_stamp);
    reject("{" + base + ",\"Picks\":[{\"Day\":\"2026122\"}]}", "ReportType.Picks[0].Day", check_day);
    reject("{" + base + ",\"Picks\":[{\"Location\":\"\"}]}", "ReportType.Picks[0].Location", check_location);
    reject("{" + base + ",\"Picks\":[{\"Days\":[\"\"]}]}", "ReportType.Picks[0].Days[0]", check_day);
    reject("{" + base + ",\"Picks\":[{}]}", "ReportType.Picks[0]");
    reject("{" + base + ",\"Picks\":[{\"Day\":" + quoted(day_ascii) + ",\"Days\":[]}]}", "ReportType.Picks[0]");
    reject("{\"Day\":" + quoted(day_ascii) + ",\"Location\":" + one + "}", "ReportType",
           "missing required member \"Stamp\"");
    // Ill-formed text never reaches the validator: raw bytes and bad escapes.
    for (const char* bad : {"\x80", "\xC0\xB2", "\xE0\x80\xB2", "\xED\xA0\x80", "\xF4\x90\x80\x80", "\xD9",
                            "\\ud835", "\\udfce", "\\ud835\\u0030", "\\u12g4", "\\x32"}) {
        reject("{" + base + ",\"MaybeDay\":\"2" + bad + "261225\"}", "$");
    }
}

/// A strict UTF-8 decoder of the test's own; nullopt for ill-formed input.
std::optional<std::vector<std::uint32_t>> scalars(const std::string& text) {
    std::vector<std::uint32_t> out;
    for (std::size_t at = 0; at < text.size();) {
        const auto lead = static_cast<unsigned char>(text[at]);
        const std::size_t length = lead < 0x80 ? 1 : (lead & 0xE0) == 0xC0 ? 2 : (lead & 0xF0) == 0xE0 ? 3
                                   : (lead & 0xF8) == 0xF0 ? 4 : 0;
        if (length == 0 || text.size() - at < length) return std::nullopt;
        std::uint32_t point = length == 1 ? lead : static_cast<std::uint32_t>(lead) & (0x7FU >> length);
        for (std::size_t i = 1; i < length; ++i) {
            const auto next = static_cast<unsigned char>(text[at + i]);
            if ((next & 0xC0) != 0x80) return std::nullopt;
            point = (point << 6) | (next & 0x3FU);
        }
        const std::uint32_t lowest = length == 1 ? 0U : length == 2 ? 0x80U : length == 3 ? 0x800U : 0x10000U;
        if (point < lowest || point > 0x10FFFF || (point >= 0xD800 && point <= 0xDFFF)) return std::nullopt;
        out.push_back(point);
        at += length;
    }
    return out;
}

std::string utf8(std::uint32_t point) {
    std::string out;
    const auto put = [&out](std::uint32_t byte) { out += static_cast<char>(byte); };
    if (point < 0x80) {
        put(point);
    } else if (point < 0x800) {
        put(0xC0U | (point >> 6));
        put(0x80U | (point & 0x3FU));
    } else if (point < 0x10000) {
        put(0xE0U | (point >> 12));
        put(0x80U | ((point >> 6) & 0x3FU));
        put(0x80U | (point & 0x3FU));
    } else {
        put(0xF0U | (point >> 18));
        put(0x80U | ((point >> 12) & 0x3FU));
        put(0x80U | ((point >> 6) & 0x3FU));
        put(0x80U | (point & 0x3FU));
    }
    return out;
}

std::string unicode_escape(std::uint32_t unit) {
    static const char hex[] = "0123456789abcdef";
    std::string out = "\\u";
    for (int shift = 12; shift >= 0; shift -= 4) out += hex[(unit >> shift) & 0xFU];
    return out;
}

/// Put one literal in the required member of its profile (0 Stamp, 1 Day, 2 Location).
std::string placed(std::size_t profile, const std::string& literal) {
    const std::array<std::string, 3> values = {quoted(stamp_ascii), quoted(day_ascii), quoted(location_dms)};
    const std::array<const char*, 3> names = {"Stamp", "Day", "Location"};
    std::string json = "{";
    for (std::size_t i = 0; i < 3; ++i) {
        json += std::string(i == 0 ? "" : ",") + '"' + names[i] + "\":" + (i == profile ? literal : values[i]);
    }
    return json + "}";
}

bool model_accepts(std::size_t profile, const std::string& text) {
    switch (profile) {
        case 0: return m::StampValue::create(text).has_value();
        case 1: return m::DayValue::create(text).has_value();
        default: return m::LocationValue::create(text).has_value();
    }
}

const std::string& member(const m::ReportType& value, std::size_t profile) {
    return profile == 0 ? value.stamp.value() : profile == 1 ? value.day.value() : value.location.value();
}

/// Reference rows: `profile <tab> 0|1 <tab> UTF-8 bytes in hex [<tab> note]`.
/// Model and codec must give the row's verdict for the raw UTF-8 spelling and,
/// for well-formed text, for the all-`\u` spelling.
std::pair<std::size_t, std::size_t> reference(const char* path) {
    std::ifstream file(path);
    require(file.good(), std::string("cannot read ") + path);
    std::size_t cases = 0;
    std::size_t accepted = 0;
    for (std::string line; std::getline(file, line);) {
        if (line.empty() || line[0] == '#') continue;
        const std::size_t first = line.find('\t');
        const std::size_t second = line.find('\t', first + 1);
        require(first != std::string::npos && second != std::string::npos, "reference row: " + line);
        const auto profile = static_cast<std::size_t>(std::stoul(line.substr(0, first)));
        const bool expected = line.substr(first + 1, second - first - 1) == "1";
        std::string hex = line.substr(second + 1);
        hex = hex.substr(0, hex.find('\t'));
        std::string text;
        for (std::size_t i = 0; i + 1 < hex.size(); i += 2) {
            text += static_cast<char>(std::stoul(hex.substr(i, 2), nullptr, 16));
        }
        require(model_accepts(profile, text) == expected, "model: " + line);

        const auto points = scalars(text);
        require(points.has_value() || !expected, "ill-formed row marked valid: " + line);
        std::string raw = "\"";
        for (const char c : text) {
            const auto byte = static_cast<unsigned char>(c);
            if (byte < 0x20) {
                raw += unicode_escape(byte);
            } else {
                if (c == '"' || c == '\\') raw += '\\';
                raw += c;
            }
        }
        raw += '"';
        std::vector<std::string> spellings = {raw};
        if (points) {
            std::string escaped = "\"";
            for (const std::uint32_t point : *points) {
                if (point < 0x10000) {
                    escaped += unicode_escape(point);
                } else {
                    escaped += unicode_escape(0xD800U + ((point - 0x10000U) >> 10));
                    escaped += unicode_escape(0xDC00U + ((point - 0x10000U) & 0x3FFU));
                }
            }
            spellings.push_back(escaped + '"');
        }
        for (const std::string& literal : spellings) {
            const auto decoded = sc::decode_ReportType(placed(profile, literal));
            require(decoded.ok() == expected, "codec: " + line);
            if (decoded.ok()) {
                require(member(decoded.value(), profile) == text, "value changed: " + line);
                const auto encoded = sc::encode_ReportType(decoded.value());
                require(encoded.ok(), "encode: " + line);
                const auto again = sc::decode_ReportType(encoded.value());
                require(again.ok() && member(again.value(), profile) == text, "round trip: " + line);
            }
        }
        ++cases;
        if (expected) ++accepted;
    }
    return {cases, accepted};
}

/// Every Unicode scalar value in one authored `\d` slot of each profile: the
/// model accepts exactly the Unicode 3.1.0 Nd set, whatever the host knows.
std::size_t repertoire(const char* path) {
    std::ifstream file(path);
    require(file.good(), std::string("cannot read ") + path);
    std::vector<std::pair<std::uint32_t, std::uint32_t>> ranges;
    for (std::string line; std::getline(file, line);) {
        if (line.empty() || line[0] == '#') continue;
        ranges.emplace_back(static_cast<std::uint32_t>(std::stoul(line.substr(0, 6), nullptr, 16)),
                            static_cast<std::uint32_t>(std::stoul(line.substr(7, 6), nullptr, 16)));
    }
    require(ranges.size() == 21, "21 Nd ranges");
    const std::array<std::pair<std::string, std::size_t>, 3> slots = {
        {{stamp_ascii, 1}, {day_ascii, 1}, {location_decimal, 2}}};
    std::size_t checked = 0;
    for (std::size_t profile = 0; profile < slots.size(); ++profile) {
        const auto& [base, at] = slots[profile];
        std::size_t accepted = 0;
        for (std::uint32_t point = 0; point <= 0x10FFFF; ++point) {
            if (point >= 0xD800 && point <= 0xDFFF) continue;
            bool nd = false;
            for (const auto& [low, high] : ranges) nd = nd || (point >= low && point <= high);
            const std::string text = base.substr(0, at) + utf8(point) + base.substr(at + 1);
            require(model_accepts(profile, text) == nd, "scalar " + std::to_string(point));
            accepted += nd ? 1U : 0U;
            ++checked;
        }
        require(accepted == 248, "248 Nd code points");
    }
    return checked;
}
}  // namespace

int main(int argc, char** argv) {
    require(argc == 3 || argc == 4, "usage: ranges corpus [reference]");
    round_trip();
    const std::size_t documents = 1 + escapes();
    rejections();
    const std::size_t per_pass = rejected.load();
    round_trip();
    const std::size_t checked = repertoire(argv[1]);
    const std::size_t corpus = reference(argv[2]).first;

    std::atomic<std::size_t> iterations{0};
    std::vector<std::thread> workers;
    for (int worker = 0; worker < 8; ++worker) {
        workers.emplace_back([&iterations] {
            for (int i = 0; i < 8; ++i) {
                round_trip();
                rejections();
                ++iterations;
            }
        });
    }
    for (std::thread& worker : workers) worker.join();
    require(rejected.load() == per_pass * (iterations.load() + 1), "every rejection counted");

    std::cout << "CPP_OMS_016_UNICODE31 documents=" << documents << " rejections=" << per_pass
              << " scalars=" << checked << " corpus=" << corpus << " concurrent=" << iterations.load() << '\n';
    if (argc == 4) {
        const auto [cases, accepted] = reference(argv[3]);
        std::cout << "CPP_OMS_016_REFERENCE cases=" << cases << " accepted=" << accepted << '\n';
    }
}
