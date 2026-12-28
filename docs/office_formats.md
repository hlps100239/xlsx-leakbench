# DOCX and PPTX supported scope (local alpha)

The Office-format engine processes transitional OOXML Word (.docx) and
PowerPoint (.pptx) packages locally. It neither opens Office applications
nor follows links, executes code, downloads models, or sends content anywhere.

## APIs

- `inspect_document(path, known_values=())`: read-only, categorized findings
  with ordinal evidence scores and a bounded coverage report. Reports contain
  no source strings or source-controlled filenames/part names. `CLEAN` means
  nothing was detected within this engine's documented textual scope; it
  is not a promise that a workbook or document contains no private information.
- `extract_candidate_values(path, known_values=())`: local in-process
  values only, for explicitly authorized masking/tokenization. Never log,
  serialize, display or upload these literals; a blocked scan raises a fixed
  safe exception code. Values detected only in an unrewritable structural
  field block the extraction. Supplied known values and automatic candidates
  are separate evidence, not probabilities.
- `transform_document(path, out, replacements={source: replacement, ...},
  remove_printer_settings=False)`: explicit literal replacement, creating
  a new copy only after independent verification. Each source in the map must
  be observed and transformed; a source matching only the original filename
  may be neutralized by a distinct output name. For a PowerPoint document
  with optional printer settings, this must be explicitly opted in with
  `remove_printer_settings=True` after showing the user what will be removed.
  It never overwrites the input or any existing destination. An empty mapping
  is refused. The operation can apply the reverse of an earlier exact token
  mapping to restore text values when it is independently provable, but does
  not promise byte-for-byte restoration or original per-run formatting.

## What is scanned and transformed

The engine inspects every XML part, including paragraph text across adjacent
formatting runs, hidden and deleted text, headers/footers, notes, classic
comments, core document properties, ordinary extended/custom property strings,
and selected author and shape metadata attributes. It scans XML names,
namespaces, attributes, comments, processing instructions, ZIP member names,
and the input filename. Sensitive structural names or unknown attributes are
reported but not rewritten blindly. Known-value matches are checked in
additional concatenated text projections and in the independent postcheck.
Automatic cross-structure scanning is necessarily conservative: text merged
across unrelated structures can give ambiguous candidates. Exact source
literals missed during transformation are never accepted by the postcheck.

Word numbering IDs in the actual Word numbering XML part are typed 32-bit
hexadecimal identifiers (`w:tmpl/w:nsid @w:val`), not ordinary numeric text;
automatic taxpayer-number detection excludes those exact schema locations.
An explicitly supplied known value is still checked there and a structural
match blocks the copy. This is not a blanket exception for attributes named
`val`, for foreign namespaces or for arbitrary 8-digit strings.

Valid optional Office thumbnail parts are discarded, not analyzed pixel by
pixel. The preflight explicitly reports `THUMBNAIL_UNINSPECTED`; the copy
reports `removed_thumbnails`. Only the exact package-level thumbnail
relationship, permitted image MIME/magic and singular inbound relationship
qualify. Other images and embedded content remain blockers.

An ordinary PPTX may also contain an opaque printer-setting part. Microsoft
ECMA-376 Part 1 §15.2.14 describes this as optional, with at most one
implicit relationship from Presentation and no outbound part relationships.
The implementation accepts only an exact PresentationML printer MIME, the
expected `ppt/printerSettings/printerSettingsN.bin` path, one proper
Presentation relationship, no other inbound or outbound relationship, and
no explicit presentation or direct path reference. The preflight reports
`PRINTER_SETTINGS_UNINSPECTED` and
`coverage.safe_to_rewrite=true` (but `coverage.complete=false`).
A caller must explicitly consent to removing this cache, potentially losing
custom print presets. Source text and layout are retained, but page-printing
preferences may change. The output report counts `removed_printer_settings`,
and package relationships and content type declarations are revalidated after
removal. The opaque cache has not been recognized or reconstructed. A known
literal present only in the uninspected binary cannot be certified as a
successful token replacement. There is no general binary deletion exemption.

Word's canonical **empty** built-in bibliography from python-docx may include
three custom XML parts. Only that exact semantics (empty Sources, fixed style,
fixed standard item properties and relationship; no extra nodes, attributes,
or namespaces) is allowed. Those XML parts are still scanned, and known
literals there still block structural modifications. Arbitrary, populated,
modified, or active custom XML is refused.

## Fail closed

- No legacy DOC/PPT, macro-enabled or encrypted Office files, external
  relationships, active/embedded relationships, dynamic Word fields or
  bound data, arbitrary binary parts, arbitrary custom XML, ordinary
  raster images, VML, or digital signatures. Unsupported content is not
  silently certified clean.
- ZIP size/member/ratio limits; bounded XML parse depth, element count and
  total scan work; no DTD, entity definitions, duplicate/unsafe ZIP names,
  ambiguous local/central entries, ignored data between records or trailing
  compressed-stream payloads. Non-regular files and changing inputs refuse.
- Exact quoted/escaped/NFKC candidates whose physical representation cannot
  be changed safely refuse. Literal maps with ambiguous normalized keys,
  empty values, invalid XML characters, overlapping/unobserved sources or
  replacements containing a source can refuse. `CLEAN` only means no
  candidate under the documented rules, not no unknown PII or covert encoding.
- Text split across formatting runs is placed in the first affected run;
  surrounding text and other runs are retained. This can change wrapping,
  visual sizing, or the formatting distribution inside replaced text.
- New packages retain unchanged XML bytes wherever possible; changed XML
  parts are parsed and reserialized with namespace prefixes preserved.
  An independent Expat-based check verifies raw literals, decoded views,
  XML surface strings and text concatenations. Source input is rehashed
  before publication and the new ZIP package is structurally reparsed,
  including known explicit relationship IDs and missing internal targets.
  These are package-level and literal-residue checks, not complete OOXML
  schema or Office render equivalence validation.
- Successful explicit transform does **not** claim that every other
  automatically recognized candidate, unknown identifier, arbitrary encoded
  payload, or image disappeared. A code placed in an author or credential
  context may itself look sensitive to a later automatic scan; the
  independent postcheck verifies the original supplied literals, not
  a false claim of perfect anonymity.
- Unverified copies are written only into a private local temporary directory;
  the destination is staged only after verification. Use a private,
  non-synchronized local temporary/output location. Sharing a verified
  copy still requires a human decision about scope; cloud-synced folders,
  backups and operating-system persistence are not controlled by this tool.

## Synthetic verification

Run:

```
python -m unittest discover -s tests -p test_office_formats.py -v
```

Tests use invented data only. Coverage includes Word formatting runs, headers,
comments, metadata, PowerPoint hidden slide, speaker notes, comments, exact
token roundtrip, known filenames, malformed XML/ZIP/FIFO, typed structural
attributes, namespace markers, cross-structure residues, opaque blockers,
printer setting consent and refusal variants, optional thumbnail stripping,
private source preservation, no output on failure/no overwrite, and
compressed-stream padding refusal. Optional tests use installed python-docx
and python-pptx to generate normal synthetic Office documents and reopen
the sanitized outputs; these writers are **not** dependencies of the engine.
The cloud run had 24 passing tests, including the two optional native-writer
roundtrips. Microsoft Word and PowerPoint desktop open/repair/layout fidelity
have not been validated by this engine's test run; independent integration
QA may perform further tests separately.

Reference: Microsoft-hosted ECMA-376 Part 1 Fundamentals, §15.2.14 Printer
Settings Part:
https://download.microsoft.com/download/e/1/4/e14fb96f-83b8-4a2a-84db-7fa8acbe061a/Office%20Open%20XML%20Part%201%20-%20Fundamentals.pdf
