#!/usr/bin/env python3
"""CPP-OMS-016: independent reference verdicts for the Unicode 3.1 String profiles.

The expected result comes from the XSD text, not from the generator: the
`length` and `pattern` facets are read from the synthetic schema and matched
with Python's regex engine against whole strings, counting code points. `\\d`
is replaced by an explicit class of Unicode 3.1.0 `Nd` code points, taken from
the frozen range table, or re-derived from the hash-checked authority file
with --ucd. `str.isdigit`, `\\d` and `unicodedata` are never consulted.

    unicode31_oracle.py OUTPUT [--ucd UnicodeData-3.1.0.txt]

OUTPUT rows are `profile <tab> 0|1 <tab> UTF-8 hex`, in the Task 066 format.
"""
import argparse
import hashlib
from pathlib import Path
import random
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "tests/fixtures/cpp-codec/unicode31/unicode31.xsd"
RANGES = ROOT / "tests/fixtures/string/task066-unicode31-nd.tsv"
UCD_SHA256 = "8e57884da0da3a66782b8a6332a601fccbcae9ed0060e12501aca02fa56ffecd"
XS = "{http://www.w3.org/2001/XMLSchema}"
PROFILES = ("StampValue", "DayValue", "LocationValue")


def nd_points(ucd):
    if ucd:
        data = ucd.read_bytes()
        if hashlib.sha256(data).hexdigest() != UCD_SHA256:
            raise SystemExit("unicode31_oracle: not the pinned UnicodeData-3.1.0.txt")
        points = {int(row.split(";")[0], 16) for row in data.decode("ascii").splitlines()
                  if row.split(";")[2] == "Nd"}
    else:
        points = set()
        for row in RANGES.read_text().splitlines():
            if not row.startswith("#"):
                first, last = (int(cell, 16) for cell in row.split("\t"))
                points.update(range(first, last + 1))
    if len(points) != 248:
        raise SystemExit("unicode31_oracle: expected 248 Unicode 3.1.0 Nd code points")
    return points


def profiles(digits):
    types = {node.get("name"): node.find(XS + "restriction")
             for node in ET.parse(SCHEMA).getroot().findall(XS + "simpleType")}
    result = []
    for name in PROFILES:
        rule = types[name]
        length = int(rule.find(XS + "length").get("value"))
        # XSD patterns of one restriction step are alternatives.
        patterns = [re.compile(node.get("value").replace(r"\d", digits))
                    for node in rule.findall(XS + "pattern")]
        result.append((length, patterns))
    return result


def accepts(profile, text):
    length, patterns = profile
    return len(text) == length and any(pattern.fullmatch(text) for pattern in patterns)


SEEDS = (
    ("199901312359", "200010100000", "210002292005", " " * 12),
    ("19990131", "20001010", "21000229", " " * 8),
    ("000000.00N0000000.00E", "895959.99S1795959.99W", "+00.000000+000.000000",
     "-89.999999-179.999999"),
)


def candidates(nd):
    ordered = sorted(nd)
    points = set(range(0x20, 0x7F)) | {0, 9, 10, 13, 0x7F, 0x80, 0xA0, 0xE9, 0x301, 0x7FF,
                                       0x800, 0x3000, 0xFFFD, 0xFFFF, 0x10000, 0x10FFFF}
    # One Nd per encoded width, plus the edges of every run and their neighbours.
    for point in ordered:
        if point - 1 not in nd or point + 1 not in nd:
            points.update((point - 1, point, point + 1))
    # Digits assigned after 3.1, and numeric characters that are not Nd.
    points.update((0x07C0, 0x0BE6, 0x1946, 0x19D0, 0x1D00, 0xA8D0, 0x104A0, 0x1E950, 0x1FBF0,
                   0x00B2, 0x00BD, 0x1372, 0x2160, 0x2460, 0x3007, 0x4E00))
    return [chr(point) for point in sorted(points) if not 0xD800 <= point <= 0xDFFF]


def corpus(nd):
    pool = candidates(nd)
    digits = [chr(point) for point in sorted(nd)]
    generator = random.Random(20261225)
    for index, seeds in enumerate(SEEDS):
        values = {""}
        for seed in seeds:
            values.add(seed)
            for at in range(len(seed)):
                values.update(seed[:at] + other + seed[at + 1:] for other in pool)
                values.add(seed[:at] + seed[at + 1:])
                values.add(seed[:at] + seed[at] + seed[at:])
            for other in (" ", "0", "\n"):
                values.update((seed + other, other + seed))
            # Several digits at once, so multibyte Nd meet at every position.
            for _ in range(200):
                values.add("".join(generator.choice(digits) if c.isascii() and "0" <= c <= "9"
                                   and generator.random() < 0.5 else c for c in seed))
        for _ in range(500):
            size = len(seeds[0]) + generator.choice((-1, 0, 0, 0, 1))
            values.add("".join(generator.choice(" +-.ENSW0123456789\u0661\uff12\U0001d7d1")
                               for _ in range(size)))
        for value in sorted(values):
            yield index, value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ucd", type=Path)
    args = parser.parse_args()
    nd = nd_points(args.ucd)
    rules = profiles("[" + "".join(f"\\U{point:08x}" for point in sorted(nd)) + "]")
    rows = [(index, int(accepts(rules[index], value)), value) for index, value in corpus(nd)]
    args.output.write_text("".join(f"{index}\t{valid}\t{value.encode().hex()}\n"
                                   for index, valid, value in rows))
    print(f"CPP_OMS_016_ORACLE cases={len(rows)} accepted={sum(row[1] for row in rows)}")


if __name__ == "__main__":
    main()
