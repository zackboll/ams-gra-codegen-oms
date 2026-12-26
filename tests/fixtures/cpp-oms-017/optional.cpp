#include "support.hpp"

struct Node {
    bool flag;
    OptionalBox<Node> next;
};

bool operator==(const Node& left, const Node& right) {
    return left.flag == right.flag && left.next == right.next;
}

void write(Writer& out, const Node& value, std::size_t depth) {
    out.visit(depth);
    out.flag(value.flag);
    out.flag(value.next.has_value());
    if (value.next.has_value()) {
        write(out, *value.next, depth + 1);
    }
}

Node read(Reader& in, std::size_t depth) {
    in.visit(depth);
    const bool flag = in.flag();
    if (in.flag()) {
        return {flag, OptionalBox<Node>(read(in, depth + 1))};
    }
    return {flag, {}};
}

int main() {
    const Node leaf{false, {}};
    const Node head{true, OptionalBox<Node>(leaf)};
    check_value(leaf, "00", write, read);
    check_value(head, "1100", write, read);
    Node copy = head;
    (*copy.next).flag = true;
    check(!(copy == head) && !(*head.next).flag, "optional copy shares storage");
    rejects([] { decode("11", read); }, "missing token");
    rejects([] { decode("00x", read); }, "trailing tokens");
    rejects([] { decode("0x", read); }, "bad flag");
    Node chain = leaf;
    std::string tokens = "00";
    for (std::size_t i = 1; i < Budget::max_depth; ++i) {
        chain = {false, OptionalBox<Node>(std::move(chain))};
        tokens.insert(0, "01");
    }
    check_value(chain, tokens, write, read);
    chain = {false, OptionalBox<Node>(std::move(chain))};
    tokens.insert(0, "01");
    rejects([&] { encode(chain, write); }, "value budget");
    rejects([&] { decode(tokens, read); }, "value budget");
    rejects([] { decode(std::string(Budget::max_bytes + 1, '0'), read); }, "input budget");
}