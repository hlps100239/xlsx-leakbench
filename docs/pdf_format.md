# PDF-specific protection (experimental, local, explicitly lossy)

The optional PDF adapter requires Python 3.11+ and the exact locally tested
pypdf 6.21.4 (BSD-3-Clause) and pdfminer.six 20251230 (MIT), installed from
their official PyPI packages. No cloud API, LLM, OCR upload, or user credentials
are used. The default XLSX core remains dependency-free. ReportLab and Pillow
are only used by the independent synthetic test-fixture generator.

- [pypdf](https://github.com/py-pdf/pypdf), BSD-3-Clause. Thank you to the
  maintainers and contributors for structured PDF parsing.
- [pdfminer.six](https://github.com/pdfminer/pdfminer.six), MIT. Thank you to
  the maintainers and contributors for independent text extraction and Unicode
  CMap data. These packages are dependencies, not copied source; retain all
  upstream licenses/notices in redistributed installers.

Dependency pins address known published issues at the time of implementation:
[pypdf advisory 1](https://github.com/py-pdf/pypdf/security/advisories/GHSA-mfr5-77xh-9j7h),
[advisory 2](https://github.com/advisories/GHSA-5849-834g-hvw5),
[advisory 3](https://github.com/advisories/GHSA-cggf-277g-3q54);
[pdfminer CMap advisory](https://github.com/pdfminer/pdfminer.six/security/advisories/GHSA-wf5f-4jwr-ppcp),
[additional advisory](https://github.com/advisories/GHSA-8x2r-v9x5-3qgh), and
[release notes](https://github.com/pdfminer/pdfminer.six/releases). A fixed
version is not proof of no other parser vulnerabilities; recheck advisories
with every dependency update.

## Operation

`inspect_document(path, known_values=())` reads a regular, size-bounded PDF
and reports candidate categories and fixed location types/ordinal page numbers,
never source values or filenames. It scans extracted text and readable strings
in indexed PDF objects using the existing automatic recognizers and optional
exact targets. Raw/decoded byte checks provide additional explicit-target
evidence; normalized or whitespace-split target matches are conservatively
blocked unless extractable as exact literals. Bounded adjacent-line joins also
flag obvious split automatic candidates. Unknown PII can still escape
automatic recognition. SCANNED means no detected candidate in this supported
scope, never proof of anonymous or safe data. LEAK may coexist with blockers.

`extract_candidate_values(path, known_values=())` is private internal memory
only: it returns raw literals to the local consent/tokenization controller
and refuses incomplete coverage by default. The explicit, separate text-only
route can use `allow_lossy=True` only when `text_only_eligible` is true.
Never serialize these values in public
reports, telemetry, issue reports, or console logs.

`transform_document(path, out, replacements=..., allow_lossy=True)` requires
an explicit separate confirmation that formatting will be lost. It does
**not** draw black rectangles or copy source PDF objects. Instead it builds
a new text-only PDF from supported, extracted text after replacing exact
selected strings (including reversible opaque tokens created by the caller).
Original layout, page numbering, object structure, vector art, forms,
annotations, images, fonts, metadata, and signatures are not carried forward.
Metadata is scanned when supported and discarded, not inserted into the
reconstructed visible text. Values only in metadata will intentionally have
no corresponding token in the visible output.

The reconstruction uses a standard, non-embedded Adobe CNS1 CID font
(MSung-Light) with a fresh ToUnicode mapping containing only output text
characters. Independent pypdf and pdfminer extraction must agree on supported
source text; both readers then re-extract the new PDF and must match the
expected transformed text. Exact output tokens, selected-value raw/decoded
checks and source-file identity are verified. The portable viewer may use a
font substitute; text outside supported BMP CNS1 glyphs (including emoji)
is refused. Line wrapping and page breaks can change. PDF viewer layout
fidelity and text selection semantics are not guaranteed.

A verified-copy result pertains only to the selected targets and supported
text. Automatic residual recognition may still find other candidates;
`remaining_candidate_count` is a warning count, not a guarantee. It is
important to inspect results independently and mask or withhold unresolved
content. The original remains unchanged; output paths must be new PDF files
and must not contain exact known targets in the basename. The adapter does
not transmit or release any file.

## Conservative refusal policy

The adapter does not claim full PDF coverage. It marks encrypted files,
multiple/incremental revisions, compressed object/xref streams, unindexed or
duplicate objects, active features, JavaScript, attachments, forms, annotations,
unknown and opaque streams (including images or unsupported embedded font types), signatures,
unknown tagged/alternate text structures, nontrivial geometry, arbitrary clipping, common hidden modes (invisible/white/tiny or off-page text origins),
vector operators, unsupported filters, source extraction disagreement, and
ambiguous normalized/split matches as incomplete. A narrow recognized subset of optional structures (bounded TrueType glyph
programs, UTF-8 XMP XML metadata without DTD/entities, ordinary tagged structure,
and initial near-exact full-page clipping) can be discarded for explicit
text-only output if no hard blocker remains and both source text extractors
agree. This marks `text_only_eligible=True`, but leaves original
`coverage_complete=False` and `source_coverage_complete=False` and lists
`discarded_structures`. The new copy may pass its own checks, while still
reporting the original coverage gap. No font glyph programs or source
structure are claimed inspected. These are conservative checks, not an
exact renderer: overlap, unusual glyph metrics and arbitrary visual hiding
mechanisms are not proven absent. A real synthetic LibreOffice text-only
export was tested this way; a more complex tagged file with drawing and
transform operators remains refused. Other ordinary Word/PowerPoint exports
may also be too complex. The source metadata and hidden/opaque features are
never copied.
Image-only and scanned PDFs are not OCR'ed by this adapter. Unexpected
content, parser errors or limits must never lead to an optimistic export.

Limits: 8 MiB source, 16 MiB reconstructed output, 200 pages, 3,000 indexed
objects, bounded object/decode/text work, 30-second local helper timeout.
A separate local process with a minimal OS/temp/locale environment (no
PYTHONPATH, CMAP_PATH, proxy credentials, or API-key environment variables)
suppresses parser diagnostics, accepts source bytes
and replacement values only through anonymous standard-input pipes (not
argv), and has additional POSIX memory/CPU resource caps. Windows has the
same parser caps and timeout but no POSIX process-memory limit. This
subprocess is not an OS security sandbox; even on POSIX, resource limits
do not prove that an adversarial PDF cannot exploit a parser. Avoid treating
the adapter as a safe-analysis sandbox for arbitrary untrusted PDF files. For frozen
windowed Windows distributions dispatch the fixed `--pdf-worker` startup
argument to `_worker()` before GUI initialization; metadata/code/data must
be bundled for both pinned dependencies. Test that exact executable on
Windows with no Python on PATH before advertising standalone PDF support.

## Reproduce

Using the optional PDF extras and test-only reportlab/Pillow:
```sh
python -m unittest discover -s tests -p test_pdf_format.py -v
```

The synthetic tests exercise compressed source text, automatic candidate
detection, exact token round-trip, original bytes preserved, refusal without
explicit loss consent, no overwrite, metadata detection/discarding, annotations,
images, inactive/hidden text, attachments, encryption, malformed input,
non-regular files, normalized-split matches, filename protection and Chinese
text round-trip, recognized-but-discarded source structures, and arbitrary
clipping refusal. No real personal information is required.
