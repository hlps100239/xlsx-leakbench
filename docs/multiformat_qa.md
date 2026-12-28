# Independent synthetic multi-format QA

This is an independent adversarial regression corpus and test protocol, not an
estimate of field accuracy or a certificate that all personal data was removed.
The tests use invented markers (including an address under the reserved
`.invalid` TLD). They never read the user's documents, credentials, prompts,
or cloud conversations.

## Run

From a checkout containing all new engines and the workflow:

```sh
python -m unittest discover -s tests -p test_multiformat_adversarial.py -v
python -m tools.make_multiformat_fixtures /some/disposable/new/folder
```

Independent optional fixture writers used in the QA environment: python-docx
1.2.0, python-pptx 1.0.2, reportlab 4.4.10, pypdf 6.21.4, cryptography 50.0.0,
openpyxl and Pillow. Those writer libraries are developer test dependencies,
not a claim that every one is required by the runtime. Optional missing engines
or fixture dependencies cause explicit test skips; count these separately and
never interpret them as passed coverage. Poppler's `pdftotext` if installed
is an extra independent PDF extraction check.

## Cases and acceptance gates

| Fixture / attack | Expected safety property |
|---|---|
| DOCX basic: visible synthetic address + ordinary control | Verified new copy, target gone, control retained |
| PPTX basic: visible synthetic address + ordinary control | Verified new copy, target gone, control retained |
| DOCX split runs, hidden run, header/footer, author metadata, tracked deletion and real comment | Verified copy only if every planted target is absent including joined XML text; otherwise no output and explicit refusal |
| PPTX split runs, hidden slide, speaker notes, alternative text, author metadata | Same condition; hidden/metadata targets must not be ignored |
| Opaque Office ZIP member, unusual namespace URI (with target), external link, DTD | Refuse opaque/invalid content; otherwise a successful output must not retain planted targets anywhere |
| Unmodified ordinary Office writer template auxiliary parts | Exact canonical empty Word bibliography allowed; arbitrary custom XML refused. Validated optional PowerPoint printer binary requires separate explicit removal; expanded cases test both refusal and success. |
| Duplicate ZIP members, truncated bytes | Refusal, no output, original hash unchanged |
| PDF plain text | Explicitly lossy fresh text copy; independent PDF parser re-extracts exact replacement and control |
| PDF separate text operations, metadata, invisible text | Remove planted targets from all checked output streams/objects/text or fail closed |
| PDF attachment, encrypted PDF, annotation, image, malformed bytes | Refusal/no output |
| Existing output or output equal to source | Existing bytes and original unchanged |
| Prompt token mapping | Stable within one vault, independent between vaults, exact restoration; foreign/malformed and recognized unsafe URL/HTML/code/header contexts remain unchanged with counters; complete recognized credentials refused. |
| Encrypted local vault | Roundtrip, wrong password, tampered ciphertext, symlink/overwrite refusal, no raw values or mapping in on-disk bytes |
| Unified four-format tokenization | Independently open generated output; token decodes using only local encrypted vault; source unchanged |
| Source changed or replaced after review | Refuse stale review, including identical bytes with different file identity; no output |
| Final basename collision with supplied target | Refuse; no secret in output or public report |
| Real Writer export (optional LibreOffice installed) | Supported simple exported text can be reconstructed; complex tagged export may safely refuse. |
| CLI scan | No output files, no raw values emitted |

The basic DOCX/PPTX examples are valid Office files created using separate
document-writer libraries. To isolate the supported subset, the generator
removes the default synthetic Word template's custom XML bibliography and the
default synthetic PowerPoint template's opaque printer-settings binary along
with their OPC declarations/references. These are not silently discarded
from users' actual files. The final adapter allows the exact canonical empty
Word bibliography and scans it; noncanonical or modified custom XML blocks.
A validated optional PowerPoint printerSettings binary may be completely
discarded only with separate explicit consent. A planted known value confined
to opaque printer data is not claimed observed or transformed. The generator also separately creates versions with
normal default template auxiliary parts intact. Success on the reduced subset
does not imply all common Office templates work; if practical support is
blocked by those parts, the product should clearly say so.

## Independent verification

For Office outputs, the test reads every decompressed ZIP member in multiple
encodings and independently collects XML tag and attribute names, values,
per-node and joined text to check split runs. It checks source hashes and
ordinary non-sensitive controls. For PDF it walks reachable object dictionaries
and decoded streams, extracts page text, and uses available independent Poppler
text extraction. The fresh output must contain no known target in these
inspected representations. These are independent checks of seeded targets,
not proof of unknown PII absence, visually identical rendering, every hidden
object, locale coverage, or support for all malformed files.

The vault is tested using disposable encrypted files and invented values; no
actual prompt is sent to an AI provider. Passing exact restoration says only
that the opaque token survived unchanged; arbitrary edits, paraphrase, semantic
correlation, external metadata and unmatched identifiers remain outside this
guarantee. The mapping itself contains personal data in a real session and
must be protected locally. Never present a reversible tokenized copy as
irreversibly anonymized.

Record which cases generated validated copies versus safely refused. An
explicit, conservative refusal is not counted as a successful redaction,
and a passing test must not be interpreted as a certified product claim.


## Measured synthetic results (development QA snapshot)

Environment: Linux cloud, Python 3.12; no private user files. Independent
final engine integration snapshot: 28 test methods, zero skips, all passing
(40.952 seconds), including explicit printer-settings and actual Writer cases. Office
engine final adapter targeted retest: 4/4 reduced-scope ordinary+extended
Word/PPT files produced copies and passed independent residual and control
checks; 2/2 ordinary+extended native Word default templates also did so; 1/1
modified Word custom XML refused. Native PPT default-template basic and
extended both refused without consent, then 2/2 succeeded with explicit
printerSettings removal and passed independent residual and control checks.
Known marker solely in printer binary was refused even with consent. A separate
synthetic altered printer binary with unknown embedded bytes was entirely
discarded under explicit opt-in, not scanned for PII; resulting slide reopened.

PDF adapter integration snapshot: 9 synthetic/Writer cases, 3 confirmed
verified data-only outputs (basic reportlab, split/metadata reportlab,
actual LibreOffice native-basic Writer export), 6 safe refusals (attachment,
annotation, encrypted, raster image, invisible text rendering, and complex
LibreOffice native-extended Writer export). An extra Traditional Chinese
ReportLab MSung-Light CID-font source with invented text safely refused due
to EXTRACTION_DISAGREEMENT; not all CJK font encodings are supported. For the Writer basic output,
pypdf object/stream inspection plus Poppler extraction found no planted
email; replacement and ordinary control were both present. Complex Writer
export was refused for unsupported text transform/operator. Layout fidelity
is not asserted; PDF output is a separate lossy text copy.

Independent prompt CLI mask and restore ran with a POSIX PTY and a synthetic
non-echoed password; exact reply restored, foreign token default produced no
new output. Recognized complete synthetic credentials were blocked in
automatic and supplied-known reversible mode, and risky contexts containing
known tokens were left unresolved. No external AI service received any test
content or mappings.

These snapshot results are not a claim that an untested final package or
Windows portable artifact passes, and must be supplemented by final release/CI results. The dedicated
portable smoke's API-only mode passed independently on Linux; Windows
frozen binary/GUI/anonymous-pipe behavior is not established by this run. Safe refusal counts remain distinct from verified copies.
