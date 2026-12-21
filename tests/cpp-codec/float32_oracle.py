"""Independent exact-rational binary32 witnesses, with no host float conversions."""

import argparse
from fractions import Fraction
from pathlib import Path
import random

SIGN = 0x80000000
INF = 0x7F800000
MAX = INF - 1


def exact(raw):
    exponent, fraction = divmod(raw, 1 << 23)
    significand = fraction | (1 << 23) if exponent else fraction
    # At INF this is the hypothetical next finite value, 2**128, used
    # to specify the exact overflow midpoint independently of C++.
    return significand * Fraction(2) ** (max(exponent, 1) - 150)


def nearest(value):
    """Find the closest positive binary32 by bracketing ordered bit patterns."""
    lo, hi = 0, INF
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if exact(mid) <= value:
            lo = mid
        else:
            hi = mid
    distance = 2 * value - (exact(lo) + exact(hi))
    return hi if distance > 0 or (distance == 0 and lo % 2) else lo


def decimal(value):
    """Exact decimal for a nonnegative rational with a power-of-two denominator."""
    places = value.denominator.bit_length() - 1
    assert value.denominator == 1 << places
    digits = str(value.numerator * 5**places).zfill(places + 1)
    return digits if not places else digits[:-places] + "." + digits[-places:]


def shortest(raw):
    """Find the shortest/closest decimal in this encoding's rounding interval."""
    value = exact(raw)
    lower = (exact(raw - 1) + value) / 2
    upper = (value + exact(raw + 1)) / 2
    exponent = len(str(value.numerator)) - len(str(value.denominator))
    while value < Fraction(10) ** exponent:
        exponent -= 1
    # Nearest candidates on each decimal grid. A midpoint is included only
    # when this bit pattern has an even significand.
    for width in range(1, 10):
        shift = exponent + 1 - width
        scale = Fraction(10) ** shift
        floor = value // scale
        candidates = []
        for n in (floor, floor + 1):
            trial = n * scale
            if lower < trial < upper or (raw % 2 == 0 and trial in (lower, upper)):
                candidates.append(n)
        if candidates:
            best = min(candidates, key=lambda n: (abs(n * scale - value), n % 2))
            text = str(best)
            return text.rstrip("0"), len(text) + shift
    raise AssertionError(f"no shortest token for {raw:08X}")


def canonical(bits):
    raw = bits & (SIGN - 1)
    negative = bool(bits & SIGN)
    sign = "-" if negative else ""
    if raw > INF:
        return '"NaN"'
    if raw == INF:
        return f'"{sign}Infinity"'
    if raw == 0:
        return sign + "0"
    digits, point = shortest(raw)
    if len(digits) <= point <= 21:
        return sign + digits.ljust(point, "0")
    if 0 < point <= 21:
        return sign + digits[:point] + "." + digits[point:]
    if -6 < point <= 0:
        return sign + "0." + "0" * -point + digits
    significand = digits[0] + ("." + digits[1:] if len(digits) > 1 else "")
    return f"{sign}{significand}e{point - 1:+d}"


def reference(token):
    rounded = nearest(abs(Fraction(token)))
    if rounded == INF:
        return "overflow"
    return f"{rounded | (SIGN if token.startswith('-') else 0):08X}"


def selftest():
    conversions = {
        "0": "00000000", "-0.0e+12": "80000000", "0.1": "3DCCCCCD",
        "-1e-46": "80000000", "1e-45": "00000001", "1.17549435e-38": "00800000",
        "1.000000059604644775390625": "3F800000",
        "1.00000005960464477539062500001": "3F800001",
        "1.000000178813934326171875": "3F800002",
        "3.4028235e38": "7F7FFFFF", "3.4028236e38": "overflow",
        "-3.4028236e38": "overflow",
    }
    encodings = {
        0: "0", SIGN: "-0", 1: "1e-45", 0x3DCCCCCD: "0.1",
        0x3F800001: "1.0000001", MAX: "3.4028235e+38", INF: '"Infinity"',
        SIGN | INF: '"-Infinity"', SIGN | (INF + 3): '"NaN"',
    }
    for token, expected in conversions.items():
        assert reference(token) == expected, token
    for bits, expected in encodings.items():
        assert canonical(bits) == expected, f"{bits:08X}"
    print(f"CPP_OMS_010_ORACLE_SELFTEST cases={len(conversions) + len(encodings)}")


def corpus(out):
    rng = random.Random(0xC0DE32)
    edges = (0, 1, 2, 3, 0x007FFFFE, 0x007FFFFF, 0x00800000, 0x00800001,
             0x3DCCCCCD, 0x3F7FFFFF, 0x3F800000, 0x3F800001, MAX - 1, MAX)
    points = set(edges)
    for exponent in range(255):
        for significand in (0, 1, (1 << 22) - 1, (1 << 23) - 1, rng.randrange(1 << 23)):
            points.add((exponent << 23) | significand)
    points.update(rng.sample(range(INF), 4096))
    midpoints = set(edges) | set(rng.sample(sorted(points), 1024))
    tokens = {"1e-500", "-1e-500", "1e+500", "-1e+500", "0e+500", "-0e+500"}
    for raw in points:
        number = decimal(exact(raw))
        tokens.update((number, "-" + number))
    for raw in midpoints:
        mid = (exact(raw) + exact(raw + 1)) / 2
        # The perturbation is small enough to defeat conversion via double,
        # including at the subnormal and overflow rounding thresholds.
        epsilon = (exact(raw + 1) - exact(raw)) / (1 << 40)
        for value in (mid - epsilon, mid, mid + epsilon):
            number = decimal(value)
            tokens.update((number, "-" + number))
    out.mkdir(parents=True, exist_ok=True)
    conversions = [(reference(token), token) for token in sorted(tokens)]
    encodings = []
    for raw in sorted(points | {INF, INF + 1, 0x7FC12345}):
        for bits in (raw, SIGN | raw):
            token = canonical(bits)
            expected = f"{bits:08X}"
            if raw < INF:
                assert reference(token) == expected, (expected, token)
            encodings.append((expected, token))
    for name, rows in (("decode", conversions), ("encode", encodings)):
        (out / f"{name}.tsv").write_text("".join(f"{bits}\t{token}\n" for bits, token in rows))
    overflow = sum(bits == "overflow" for bits, _ in conversions)
    print(f"CPP_OMS_010_ORACLE decode={len(conversions)} encode={len(encodings)} overflow={overflow}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, nargs="?")
    args = parser.parse_args()
    selftest()
    if args.out:
        corpus(args.out)