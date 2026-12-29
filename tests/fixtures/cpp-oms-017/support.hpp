#pragma once

#include <cstddef>
#include <cstdlib>
#include <iostream>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

// Prototype only: one allocation per engaged occurrence, no sharing.
template <class T>
class OptionalBox {
public:
    OptionalBox() noexcept = default;
    explicit OptionalBox(T value) : value_(std::make_unique<T>(std::move(value))) {}
    OptionalBox(const OptionalBox& other) {
        if (other.value_) {
            value_ = std::make_unique<T>(*other.value_);
        }
    }
    OptionalBox& operator=(const OptionalBox& other) {
        OptionalBox copy(other);
        value_.swap(copy.value_);
        return *this;
    }
    OptionalBox(OptionalBox&&) noexcept = default;
    OptionalBox& operator=(OptionalBox&&) noexcept = default;
    ~OptionalBox() = default;

    bool has_value() const noexcept { return static_cast<bool>(value_); }
    T& operator*() noexcept { return *value_; }
    const T& operator*() const noexcept { return *value_; }

    friend bool operator==(const OptionalBox& left, const OptionalBox& right) {
        return left.has_value() == right.has_value() &&
               (!left.has_value() || *left == *right);
    }

private:
    std::unique_ptr<T> value_;
};

// A fixture-only prefix format: ASCII flags/tags/counts, not OMS JSON. Each
// model provides the token grammar. Bound bytes, depth and visits independently.
class Budget {
public:
    static constexpr std::size_t max_depth = 8;
    static constexpr std::size_t max_nodes = 12;
    static constexpr std::size_t max_bytes = 32;

    void visit(std::size_t depth) {
        if (depth >= max_depth || used_ == max_nodes) {
            throw std::invalid_argument("value budget");
        }
        ++used_;
    }

private:
    std::size_t used_ = 0;
};

struct Writer : Budget {
    void put(char token) {
        if (text.size() == max_bytes) {
            throw std::invalid_argument("output budget");
        }
        text.push_back(token);
    }
    void flag(bool value) { put(value ? '1' : '0'); }

    std::string text;
};

class Reader : public Budget {
public:
    explicit Reader(std::string_view text) : text_(text) {
        if (text.size() > max_bytes) {
            throw std::invalid_argument("input budget");
        }
    }

    char take() {
        if (text_.empty()) {
            throw std::invalid_argument("missing token");
        }
        const char token = text_.front();
        text_.remove_prefix(1);
        return token;
    }

    bool flag() {
        const char token = take();
        if (token != '0' && token != '1') {
            throw std::invalid_argument("bad flag");
        }
        return token == '1';
    }

    void finish() const {
        if (!text_.empty()) {
            throw std::invalid_argument("trailing tokens");
        }
    }

private:
    std::string_view text_;
};

inline void check(bool condition, const char* reason) {
    if (!condition) {
        std::cerr << reason << '\n';
        std::abort();
    }
}

template <class Operation>
void rejects(Operation operation, std::string_view reason) {
    try {
        operation();
    } catch (const std::invalid_argument& error) {
        check(error.what() == reason, "wrong rejection");
        return;
    }
    check(false, "expected rejection");
}

template <class T>
std::string encode(const T& value, void (*write)(Writer&, const T&, std::size_t)) {
    Writer out;
    write(out, value, 0);
    return out.text;
}

template <class T>
T decode(std::string_view text, T (*read)(Reader&, std::size_t)) {
    Reader in(text);
    T result = read(in, 0);
    in.finish();
    return result;
}

template <class T>
void check_value(const T& value, std::string_view expected,
                 void (*write)(Writer&, const T&, std::size_t),
                 T (*read)(Reader&, std::size_t)) {
    T decoded = decode(expected, read);
    check(decoded == value && encode(value, write) == expected, "round trip");
    {
        T copy(decoded);
        T assigned(value);
        assigned = copy;
        T moved(std::move(copy));
        assigned = std::move(moved);
        check(assigned == decoded && encode(assigned, write) == expected, "copy/move");
    }
    check(decoded == value, "value survives destruction of copies");
}