# Additional bounded opaque-content evidence

The optional opaque inspector now recovers contiguous UTF-8 strings and
printable-ASCII-range UTF-16LE/BE strings from rejected/malformed XML,
unreadable declared archives, unsupported text encodings, compound files,
images and otherwise opaque binary members. The combined guard also applies
its local recognizer to these recovered strings. Positive evidence is
reported by fixed category and ordinal location; strings are never printed.

Explicit XML elements named DataMashup, binaryData or binData additionally
receive a conservative standard Base64 decode (ASCII whitespace allowed,
canonical encoding required). Decoded bytes are checked against supplied
known markers, and the bounded string recovery runs on the result. This
does **not** decode Power Query's internal container, decompress arbitrary
data, recursively interpret encoded attachments, or parse OLE/EXIF/VBA.
The original opaque/semantic gap remains, even if detection succeeds. No
new result can turn an otherwise incomplete opaque member into a safe one.
Do not use absence of matches as a universal privacy guarantee.

Bounds (lowerable via inspector limits): 2 MiB per binary member, 16 MiB
aggregate forensic input, 65,536 characters per recovered run, 1 MiB input
per encoded payload, plus existing total decoded bytes, text-work, event,
unit and time bounds. Oversized members or runs produce explicit gaps.
This does not recover fragmented strings, non-ASCII UTF-16 text (except
existing exact known-value byte checks), compressed, encrypted, encoded
non-Base64 formats, rendered glyphs, arbitrary identifiers or unknown names.
Random binary can produce false positives; review candidates locally.
Nothing invokes an external process, network, model or new dependency.

## Upstream evaluation and thanks

- [olefile](https://github.com/decalage2/olefile), [license](https://github.com/decalage2/olefile/blob/master/LICENSE.txt)
  and [parser guidance](https://github.com/decalage2/olefile/blob/master/doc/Howto.rst):
  BSD/PIL-style permissive terms and read-only compound-file parsing are
  promising for a later separately bounded OLE analysis adapter. The
  parser's documented permissive defaults and additional malicious-input
  considerations make adoption inappropriate without dedicated resource
  and malformed-file tests. No source or dependency imported here.
- [GNU binutils strings](https://sourceware.org/binutils/docs/binutils/strings.html):
  established forensic printable-string concept and encoding options.
  This implementation is independently written Python; no GNU code,
  executable, or dependency is used.
- [Python base64 documentation](https://docs.python.org/3/library/base64.html):
  uses the standard library validation API plus a canonical roundtrip.
  No copied third-party code or new dependency.

Thanks to these projects and maintainers for documenting relevant
capabilities and formats. The implementation changes are independent,
not claims of upstream functionality or endorsement.

## Synthetic validation

25 opaque tests, including three new groups. Verified unknown synthetic
email in UTF-8 and ASCII-range UTF-16 LE/BE within a dummy OLE-signature
part; known and unknown synthetic markers in a Base64 XML element; malformed
XML fallback; invalid/oversized payloads and per-member/aggregate/run
limits. Reports exclude raw markers; source package byte identity checked.
No real user information or credentials are used.
