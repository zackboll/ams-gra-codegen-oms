# CPP-OMS-016 — Unicode 3.1 String profiles in the C++ OMS JSON codec

The C++ model has carried checked types for the three Task 066 profiles since
[Task 066](task-066-unicode-string-profiles.md). The codec did not admit them.
It now does, through the same checked factories. No validator, table, public
model type or service API signature is added or changed.

## Supported profiles

Exactly the three rows of the shared classifier, matched on the complete
effective facet set and never on a declaration name. In the pinned releases they
are:

| Pinned declaration | `length` | Alternatives |
|---|---:|---|
| `NITF_DateType` | 8 | `CCYYMMDD` shape, or eight spaces |
| `NITF_DateAndTimeType` | 12 | `CCYYMMDDhhmm` shape, or twelve spaces |
| `NITF_MSTGTA_TargetLocationType` | 21 | degrees-minutes-seconds, or signed decimal degrees |

- **Repertoire:** `\d` is Unicode **3.1.0** `General_Category=Nd` (248 code
  points, 21 ranges, including the supplementary U+1D7CE..U+1D7FF). Every other
  position is an authored ASCII set or literal. Digits assigned after 3.1 are
  rejected; U+1369..U+1371, `Nd` in 3.1 only, are accepted.
- **Authority:** `UnicodeData-3.1.0.txt`,
  <https://www.unicode.org/Public/3.1-Update/UnicodeData-3.1.0.txt>, SHA-256
  `8e57884da0da3a66782b8a6332a601fccbcae9ed0060e12501aca02fa56ffecd`. The ranges
  are compiled into the generated model. No host Unicode data or locale is read.
- **Length:** Unicode scalar values, not UTF-8 bytes or UTF-16 units.
- **Text:** no `whiteSpace` facet, so the String default `preserve` applies.
  Nothing is trimmed, collapsed, normalized or digit-folded.
- **JSON:** any JSON spelling of a value (raw UTF-8 or `\u` escapes, including
  surrogate pairs) decodes to the same scalar values. Encode writes raw UTF-8
  with only the mandatory escapes. Ill-formed UTF-8 and lone surrogates are
  rejected before validation.
- **Semantics:** these are lexical profiles. A date such as `20260230` is
  accepted; no calendar or coordinate interpretation is performed.

## Limitations

- Any neighbouring facet set stays `NOT READY` and writes nothing: a different
  `length`, `minLength`/`maxLength` instead of `length`, an explicit
  `whiteSpace`, or a changed, missing or extra alternative.
- This is not general `\d`, `\p{...}` or regular-expression support.
- The only XSD class escapes in either pinned release are in these three types.
- No broker, transport or interoperability claim is made.

## Generated output

`service_codec.hpp` gains, for these declarations, the ordinary checked-text
pair preceded by a three-line provenance comment. `oam.hpp` and
`service_api.hpp` are unchanged.

## Tests

- Synthetic fixture: `tests/fixtures/cpp-codec/unicode31/`. Its restrictions are
  the pinned ones under generic names, in required, optional, repeated and
  Choice placements.
- `tests/cpp-codec/unicode31_consumer.cpp`: authored documents and rejections,
  the frozen Task 066 corpus (560 rows), every Unicode scalar value in one `\d`
  slot of each profile, and concurrent use.
- `tests/cpp-codec/unicode31_oracle.py`: 43,768 reference verdicts derived from
  the XSD facets and the frozen `Nd` set with Python's regex engine.
- `tests/cpp-codec/authentic_unicode31_consumer.cpp`: hand-authored documents
  for four authentic messages.
- PR smoke runs the synthetic consumer and oracle offline with `g++`.

## Reproduce

```sh
python3 -B scripts/check-cpp-oms-016-unicode31.py \
  --cli "$CANDIDATE_CLI" --baseline "$BASELINE_CLI" \
  --uci-2-5 "$AMS_GRA_UCI_2_5_ROOT" --uci-2-6 "$AMS_GRA_UCI_2_6_ROOT" \
  --ucd UnicodeData-3.1.0.txt --scratch "$(mktemp -d)/qualification"
```
