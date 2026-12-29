#include "support.hpp"

#include <type_traits>
#include <variant>

class Term {
    struct Nested {
        explicit Nested(Term value);
        OptionalBox<Term> child;
    };
    std::variant<bool, Nested> value_;

    explicit Term(bool flag) noexcept : value_(flag) {}
    explicit Term(Nested nested) noexcept : value_(std::move(nested)) {}

public:
    static Term leaf(bool flag) noexcept { return Term(flag); }
    static Term nested(Term value) { return Term(Nested(std::move(value))); }

    bool is_leaf() const noexcept { return std::holds_alternative<bool>(value_); }
    bool flag() const { return std::get<bool>(value_); }
    const Term& child() const {
        const auto& nested = std::get<Nested>(value_);
        if (!nested.child.has_value()) {
            throw std::invalid_argument("moved-from nested term");
        }
        return *nested.child;
    }
};

Term::Nested::Nested(Term value) : child(std::move(value)) {}

static_assert(!std::is_default_constructible_v<Term>);

bool operator==(const Term& left, const Term& right) {
    return left.is_leaf() == right.is_leaf() &&
           (left.is_leaf() ? left.flag() == right.flag() : left.child() == right.child());
}

void write(Writer& out, const Term& value, std::size_t depth) {
    out.visit(depth);
    if (value.is_leaf()) {
        out.put('L');
        out.flag(value.flag());
    } else {
        out.put('N');
        write(out, value.child(), depth + 1);
    }
}

Term read(Reader& in, std::size_t depth) {
    in.visit(depth);
    switch (in.take()) {
    case 'L': return Term::leaf(in.flag());
    case 'N': return Term::nested(read(in, depth + 1));
    default: throw std::invalid_argument("unknown tag");
    }
}

int main() {
    const Term leaf = Term::leaf(true);
    const Term branch = Term::nested(Term::nested(leaf));
    check_value(leaf, "L1", write, read);
    check_value(branch, "NNL1", write, read);
    Term copy = branch;
    check(&copy.child() != &branch.child(), "tagged copy shares storage");
    const Term moved = std::move(copy);
    check(moved == branch, "tagged move loses payload");
    rejects([&] { encode(copy, write); }, "moved-from nested term");
    copy = leaf;
    check(copy == leaf, "assignment does not restore moved-from term");
    rejects([] { decode("N", read); }, "missing token");
    rejects([] { decode("X1", read); }, "unknown tag");
}