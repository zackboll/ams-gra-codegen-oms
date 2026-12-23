
// ---- closed abstract values: the "$type" discriminator ----------------------

/// The `"$type"` string of an abstract value's object. It is required: a
/// concrete type is never inferred from the members that happen to be present.
inline const std::string* get_type(const Value& value, CodecError& error, const Path* path) {
    if (!expect_kind(value, Value::Kind::Object, error, path)) {
        return nullptr;
    }
    const Value* member = find_member(value, "$type");
    if (member == nullptr) {
        fail(error, path, "abstract value requires a \"$type\" member");
        return nullptr;
    }
    const Path p{path, "$type", 0, false};
    return get_text(*member, error, &p);
}

/// Make `member` (`"$type":"..."`) the first member of the object that the
/// concrete type's encoder has just appended at `out[start]`.
inline void put_type(std::string& out, std::size_t start, std::string_view member) {
    const std::size_t at = start + 1;
    const bool has_members = out[at] != '}';
    out.insert(at, member.data(), member.size());
    if (has_members) {
        out.insert(at + member.size(), 1, ',');
    }
}

/// Decode the alternative that "$type" selected, with that concrete type's own
/// decoder, into the model's closed sum `Wrapper`. A separate frame per
/// alternative: one abstract type may admit hundreds of concrete types.
template <typename Wrapper, typename Concrete>
std::optional<Wrapper> decode_alternative(std::optional<Concrete> (*decode)(const Value&, CodecError&, const Path*),
                                          const Value& value, CodecError& error, const Path* path) {
    std::optional<Concrete> concrete = decode(value, error, path);
    if (!concrete) {
        return std::nullopt;
    }
    return Wrapper{decltype(Wrapper::value){std::in_place_type<Concrete>, std::move(*concrete)}};
}
