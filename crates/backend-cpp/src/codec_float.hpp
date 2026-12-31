// ---- Float@BITS@ (CPP-OMS-@TAG@) -------------------------------------------------
//
// Emitted only when the selected closure contains a Float@BITS@ value; @NOTE@
//
// OMSC-SPC-013 Rev B 6.1.4 maps `xs:@TYPE@` to a JSON number or to exactly one
// of the strings "NaN", "Infinity", "-Infinity".
//
// Decode: a finite JSON number lexeme (already restricted to the RFC 8259
// grammar by the reader) is converted ONCE by `std::from_chars(...,
// std::chars_format::general)`, which C++17 specifies as correctly rounded
// (round-to-nearest, ties-to-even) and locale-independent. A lexeme whose
// correctly rounded value is +/-infinity is rejected (decimal overflow is not
// a special value); one whose correctly rounded value is zero becomes a zero of
// the lexeme's sign (`from_chars` reports both as `result_out_of_range` and
// leaves the output untouched, so the codec tells them apart from the decimal
// exponent alone). Signed zero, subnormals and every finite binary@BITS@ are kept
// bit for bit. Quoted numbers, other special spellings ("nan", "inf",
// "+Infinity", ...), booleans, null, arrays and objects are rejected.
//
// Encode: NaN (any payload or sign) -> "NaN", +inf -> "Infinity", -inf ->
// "-Infinity". A finite value is written with the SHORTEST decimal digit
// string that converts back to the same binary@BITS@ (the closest such string if
// several exist), obtained from `std::to_chars(..., chars_format::scientific)`
// without a precision, and laid out by the ECMAScript Number::toString rule
// (ECMA-262 6.1.6.1.20) except that a negative zero keeps its sign ("-0").
// Moving decimal digits around a decimal point never changes the value.

@CORE@
/// Decode one Float@BITS@ JSON value (number, or one of the three OMS strings).
inline std::optional<@TYPE@> get_@FN@(const Value& value, CodecError& error, const Path* path) {
    @TYPE@ result = @ZERO@;
    if (value.kind == Value::Kind::String) {
        if (parse_special_string(value.text, result)) {
            return result;
        }
        return fail(error, path,
                    "Float@BITS@ string must be exactly \"NaN\", \"Infinity\" or \"-Infinity\"");
    }
    if (value.kind != Value::Kind::Number) {
        return fail(error, path,
                    std::string("expected a Float@BITS@ number or \"NaN\"/\"Infinity\"/\"-Infinity\", found ") +
                        kind_name(value.kind));
    }
    switch (parse_finite_lexeme(value.text, result)) {
        case FloatParse::Ok:
            return result;
        case FloatParse::Incomplete:
            return fail(error, path, "number is not a complete binary@BITS@ lexeme");
        case FloatParse::Overflow:
            return fail(error, path, "number overflows binary@BITS@ (magnitude exceeds the largest finite @TYPE@)");
        case FloatParse::Failed:
            break;
    }
    return fail(error, path, "number is not a valid binary@BITS@ lexeme");
}

/// A checked named Float@BITS@ carrier (`Carrier::create(@TYPE@)`): the generated
/// model alone decides domain membership.
template <typename Carrier>
std::optional<Carrier> get_checked_@FN@(const Value& value, CodecError& error, const Path* path) {
    const std::optional<@TYPE@> number = get_@FN@(value, error, path);
    if (!number) {
        return std::nullopt;
    }
    std::optional<Carrier> checked = Carrier::create(*number);
    if (!checked) {
        return fail(error, path, "value rejected by the generated model's domain check");
    }
    return checked;
}

/// Write one Float@BITS@ (see the layout rule at the top of this section).
inline bool put_@FN@(std::string& out, @TYPE@ value, CodecError& error, const Path* path) {
    FloatToken token;
    if (!format_float_token(value, token)) {
        return fail_bool(error, path, "Float@BITS@ could not be formatted");
    }
    out.append(token.text, token.size);
    return true;
}

/// Encode a checked named Float@BITS@ carrier, re-validating the stored value
/// through the model's own `create` (a carrier whose bytes were forged cannot
/// leave the process).
template <typename Carrier>
bool put_checked_@FN@(std::string& out, const Carrier& value, CodecError& error, const Path* path) {
    if (!Carrier::create(value.value())) {
        return fail_bool(error, path, "value rejected by the generated model's domain check");
    }
    return put_@FN@(out, value.value(), error, path);
}

