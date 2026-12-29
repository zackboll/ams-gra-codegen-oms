#include "support.hpp"

struct Alpha;

struct Beta {
    bool flag;
    OptionalBox<Alpha> next;
};

struct Alpha {
    Beta nested;
};

// Define uses of the box, including the recursive equality, only once both
// payload definitions are visible. The required Alpha -> Beta field stays inline.
bool operator==(const Alpha& left, const Alpha& right) {
    return left.nested.flag == right.nested.flag && left.nested.next == right.nested.next;
}

void write(Writer& out, const Alpha& value, std::size_t depth) {
    out.visit(depth);
    out.visit(depth + 1); // required inline Beta is also a value node
    out.flag(value.nested.flag);
    out.flag(value.nested.next.has_value());
    if (value.nested.next.has_value()) {
        write(out, *value.nested.next, depth + 2);
    }
}

Alpha read(Reader& in, std::size_t depth) {
    in.visit(depth);
    in.visit(depth + 1);
    const bool flag = in.flag();
    if (in.flag()) {
        return {{flag, OptionalBox<Alpha>(read(in, depth + 2))}};
    }
    return {{flag, {}}};
}

int main() {
    const Alpha leaf{{true, {}}};
    const Alpha head{{false, OptionalBox<Alpha>(leaf)}};
    check_value(leaf, "10", write, read);
    check_value(head, "0110", write, read);
    Alpha copy = head;
    (*copy.nested.next).nested.flag = false;
    check(!(copy == head) && (*head.nested.next).nested.flag, "mutual copy shares storage");
    rejects([] { decode("01", read); }, "missing token");
}