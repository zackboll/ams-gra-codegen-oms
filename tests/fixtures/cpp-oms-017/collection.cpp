#include "support.hpp"

#include <vector>

// Same storage and construction pattern as the emitted BoundedVector, but
// local to this fixture. The default allocator supports incomplete elements.
template <class T, std::size_t Min, std::size_t Max>
class BoundedVector {
public:
    static std::optional<BoundedVector> create(std::vector<T> values) {
        if (values.size() < Min || values.size() > Max) {
            return std::nullopt;
        }
        return BoundedVector(std::move(values));
    }
    const std::vector<T>& values() const noexcept { return values_; }

private:
    explicit BoundedVector(std::vector<T> values) : values_(std::move(values)) {}
    std::vector<T> values_;
};

struct Tree {
    bool flag;
    BoundedVector<Tree, 0, 2> children;
};

bool operator==(const Tree& left, const Tree& right) {
    return left.flag == right.flag && left.children.values() == right.children.values();
}

Tree make_tree(bool flag, std::vector<Tree> children) {
    auto bounded = BoundedVector<Tree, 0, 2>::create(std::move(children));
    if (!bounded) {
        throw std::invalid_argument("collection cardinality");
    }
    return {flag, std::move(*bounded)};
}

void write(Writer& out, const Tree& value, std::size_t depth) {
    out.visit(depth);
    out.flag(value.flag);
    out.put(static_cast<char>('0' + value.children.values().size()));
    for (const Tree& child : value.children.values()) {
        write(out, child, depth + 1);
    }
}

Tree read(Reader& in, std::size_t depth) {
    in.visit(depth);
    const bool flag = in.flag();
    const char count = in.take();
    if (count < '0' || count > '2') {
        throw std::invalid_argument("collection cardinality");
    }
    std::vector<Tree> children;
    for (char i = '0'; i < count; ++i) {
        children.push_back(read(in, depth + 1));
    }
    return make_tree(flag, std::move(children));
}

int main() {
    const Tree leaf = make_tree(false, {});
    const Tree other = make_tree(true, {});
    const Tree branch = make_tree(true, {leaf, other});
    check_value(leaf, "00", write, read);
    check_value(branch, "120010", write, read);
    const Tree copy = branch;
    check(&copy.children.values().front() != &branch.children.values().front(), "shared vector");
    const Tree reversed = make_tree(true, {other, leaf});
    check(!(branch == reversed) && encode(reversed, write) == "121000", "order was lost");
    rejects([&] { make_tree(false, {leaf, leaf, leaf}); }, "collection cardinality");
    rejects([] { decode("03", read); }, "collection cardinality");
    // Fifteen visits, four levels, thirty bytes: only the node budget trips.
    const Tree seven = make_tree(false, {branch, branch});
    const Tree fifteen = make_tree(false, {seven, seven});
    rejects([&] { encode(fifteen, write); }, "value budget");
    rejects([] { decode("020212001012001002120010120010", read); }, "value budget");
}