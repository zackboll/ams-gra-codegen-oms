// CPP-OMS-015. Documents and typed expectations authored against the pinned UCI
// 2.5 / 2.6 declarations, not produced by the codec under test. Each message has
// an optional member whose abstract type has no concrete descendants in the
// pinned schema. One message per build:
//   default                 CommSupportStatus         MessageData.ExtensionData
//   -DABSENT_COMMAND        CommSupportCommandStatus  MessageData.ExtensionData
//   -DABSENT_NOTIFICATION   OpNotification            MessageData.Extension
#include "oam.hpp"
#include "service_api.hpp"
#include "service_codec.hpp"

#include <cstdlib>
#include <iostream>
#include <string>
#include <string_view>
#include <type_traits>
#include <utility>

namespace m = programs::oam;
namespace sc = service_codec;

namespace {
void require(bool ok, std::string_view what) {
    if (!ok) {
        std::cerr << "Authentic uninhabited codec failure: " << what << '\n';
        std::exit(1);
    }
}

#define ABSENT_MEMBER(member)                                                              \
    template <typename T, typename = void> struct has_##member : std::false_type {};        \
    template <typename T>                                                                  \
    struct has_##member<T, std::void_t<decltype(std::declval<T>().member)>> : std::true_type {}

#if defined(ABSENT_NOTIFICATION)
constexpr auto message = "OpNotification";
constexpr auto root = "OpNotificationMT";
constexpr auto member = "Extension";
constexpr auto decode = sc::decode_OpNotificationMT;
constexpr auto encode = sc::encode_OpNotificationMT;
ABSENT_MEMBER(extension);
ABSENT_MEMBER(scheduleactive);
static_assert(has_scheduleactive<m::OpNotificationMDT>::value);
static_assert(!has_extension<m::OpNotificationMDT>::value);
constexpr std::string_view data = R"({"NotificationID":{"UUID":"550e8400-e29b-41d4-a716-446655440001"},"NotificationState":"ACTIVE","Timestamp":"2026-01-02T03:04:05Z","Source":{"SystemID":{"UUID":"550e8400-e29b-41d4-a716-446655440002"}},"Severity":"CAUTION","OpSubject":{"OpZoneID":{"UUID":"550e8400-e29b-41d4-a716-446655440003"}},"ScheduleActive":true})";
#elif defined(ABSENT_COMMAND)
constexpr auto message = "CommSupportCommandStatus";
constexpr auto root = "CommSupportCommandStatusMT";
constexpr auto member = "ExtensionData";
constexpr auto decode = sc::decode_CommSupportCommandStatusMT;
constexpr auto encode = sc::encode_CommSupportCommandStatusMT;
ABSENT_MEMBER(extensiondata);
ABSENT_MEMBER(commandid);
static_assert(has_commandid<m::CommSupportCommandStatusMDT>::value);
static_assert(!has_extensiondata<m::CommSupportCommandStatusMDT>::value);
constexpr std::string_view data = R"({"CommandID":{"UUID":"550e8400-e29b-41d4-a716-446655440001"},"CommandProcessingState":"ACCEPTED"})";
#else
constexpr auto message = "CommSupportStatus";
constexpr auto root = "CommSupportStatusMT";
constexpr auto member = "ExtensionData";
constexpr auto decode = sc::decode_CommSupportStatusMT;
constexpr auto encode = sc::encode_CommSupportStatusMT;
ABSENT_MEMBER(extensiondata);
ABSENT_MEMBER(commsupportid);
static_assert(has_commsupportid<m::CommSupportStatusMDT>::value);
static_assert(!has_extensiondata<m::CommSupportStatusMDT>::value);
constexpr std::string_view data = R"({"ExecutingSystemID":{"UUID":"550e8400-e29b-41d4-a716-446655440001"},"ExecutionState":"EXECUTING","CommSupportID":{"UUID":"550e8400-e29b-41d4-a716-446655440002"}})";
#endif

std::string document(std::string_view release, std::string_view body) {
    std::string text = R"({"SecurityInformation":{"Classification":"U","OwnerProducer":[{"GovernmentIdentifier":"USA"}]},"MessageHeader":{"SystemID":{"UUID":"550e8400-e29b-41d4-a716-446655440000"},"Timestamp":"2026-01-02T03:04:05Z","SchemaVersion":")";
    text += release;
    text += R"(","Mode":"LIVE"},"MessageData":)";
    text += body;
    text += '}';
    return text;
}
}  // namespace

int main(int argc, char** argv) {
    require(argc == 2, "expected UCI release string");
    const std::string good = document(argv[1], data);
    const auto valid = [&good] {
        const auto decoded = decode(good);
        require(decoded.ok(), decoded.error().path + ": " + decoded.error().message);
        const auto encoded = encode(decoded.value());
        require(encoded.ok() && encoded.value() == good, "exact encoded document");
    };
    valid();

    const std::string path = std::string(root) + ".MessageData";
    const std::string reason = std::string("unknown member \"") + member + "\"";
    std::size_t rejections = 0;
    for (const char* value : {"null", "{}", "[]", R"("x")", R"({"$type":"Invented"})"}) {
        std::string body(data.substr(0, data.size() - 1));
        body += std::string(",\"") + member + "\":" + value + "}";
        const auto result = decode(document(argv[1], body));
        require(!result && result.error().path == path && result.error().message == reason,
                "expected " + path + "; got " + result.error().path + ": " + result.error().message);
        ++rejections;
        valid();
    }
    std::cout << "CPP_OMS_015_AUTHENTIC uci=" << argv[1] << " message=" << message
              << " documents=1 rejections=" << rejections << " recovery=" << rejections << '\n';
}
