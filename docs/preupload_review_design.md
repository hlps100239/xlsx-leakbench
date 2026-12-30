# Proposed pre-upload privacy review / 上傳前個資審查（設計提案）

**Status: design only.** This is a proposed user experience, not a feature available in the published alpha. The current project offers local scan/review and verified-copy workflows; it does not automatically intercept a ChatGPT or other provider upload. Any future integration must use a documented, authorized attachment workflow. The local review must finish before the destination receives any original content.

## User journey / 三步操作

1. **Choose or stage / 選取附件。** A supported local input is selected (XLSX, DOCX, PPTX, supported PDF, or plain-text prompt). Scan locally. When candidates are found, open a review dialog immediately; no network call or original-file upload. If the product has no authorized attachment integration, the user selects the file in the local app instead.
2. **Review / 逐項決定。** A compact table groups candidates with evidence, impact, candidate location, and action. The user can click a row to toggle masking, choose "Keep this value" for appropriate ordinary information, or use a single batch action for recommended candidates. Show only a masked preview by default. Local reveal is deliberate and never logged.
3. **Finish / 完成。** Freeze the selected decisions, create a separate privacy-reviewed copy, then independently re-check the selected values and relevant output coverage. Display the exact result and what remains, including any intentionally retained values. Only a successfully checked copy is eligible for handoff. An authorized, supported attachment integration may offer that copy as the new attachment; otherwise the user manually attaches the copy. For an explicitly selected, authorized destination, the final button can be labeled “Finish & attach to [destination]” or “Finish & send to [destination]” so the user does not need a fourth step; it must identify the recipient/provider and indicate that only the checked copy will be shared. If verification fails, the action stops before any transfer. Without that integration, the final action only exports locally. Never upload an original or a vault automatically.

## Review dialog / 視窗

![Static GUI concept with fictional categories and example risk scores; no actual document processing](assets/preupload-review-concept.svg)

This static concept depicts the planned local review state, not a running UI. The selected-for-masking statuses do not imply a completed or verified transformation.

Illustrative synthetic categories and **example** scores only. They are not measured recognition results or calibrated probabilities.

| Item | Confidence (evidence) | Sensitivity (impact) | Risk | Selected action |
|---|---|---|---|---|
| Name | Medium | Ordinary | 55 | Keep (user choice) |
| Student identifier | High | Elevated | 82 | Mask |
| Payment card number | High | High | 98 | Mask irreversibly |
| Ambiguous identifier | Low | Unknown | 42 | Review |

The table must distinguish **selected for masking** from **mask verified**. Clicking a row previews its replacement and changes the planned action immediately; show the confirmed "Masked" state only after a verified output was created. The user may undo a selection before Finish. Show duplicate occurrences grouped by value when safe, with an expandable location list, so a user can act once rather than repeatedly click identical entries. Keep the category and reason visible, not merely a score.

### Score meaning / 評分定義

- Confidence represents strength of evidence that a candidate has the stated category.
- Sensitivity represents likely consequences if that category is disclosed, independently of confidence.
- A displayed risk index of 0–100 is an ordinal prioritization heuristic, **not** a percentage probability. Keep both contributing dimensions and the reason visible. Explicit matches and highly sensitive verified categories get priority; a weak match to a highly sensitive category must not be silently downgraded or lost.
- Proposed defaults: 80–100 preselect masking when the evidence supports it; 60–79 provide one-click group masking; lower scores remain visible for manual selection. This is a UX proposal, not a replacement for the existing verifier's evidence score. Calibrate with fictional labeled cases; do not invent measured accuracy.
- Unknown/unreadable material has a separate coverage warning, not a fake numeric score. Incomplete verification is not clearance.

### User control and boundaries / 使用者選擇

- Ordinary, intentionally shareable personal details (e.g. the user's display name) may be deliberately kept. Clearly mark "kept by your choice" and retain the relevant risk notice; do not silently reset the selection or advertise the result as anonymous.
- Recognized authentication secrets, private keys and similarly sensitive credentials are never eligible for automatic sharing or reversible token storage. Payment-card information is prioritized for irreversible masking. A user may cancel instead of sharing. The review does not disable or override a destination's own protections.
- If supported, reversible placeholders are a separate explicit mode, with encrypted local mapping, no credential restoration and no mapping sent to an external model. The output can still reveal context or facts that were not detected.
- For unsupported structures, incomplete coverage, failed generation, or failed independent verification, do not offer the copy as verified. Give a clear explanation and offer local safe export where supported (including a clearly described lossy option) or cancellation. The original remains unchanged. No hidden upload or fallback to original.

## Acceptance checklist / 驗收條件（planned）

- A supported attachment selected locally triggers the dialog when candidates exist, without sending input to a provider.
- A synthetic three-category sample supports keep-one/mask-two and reports the intentional keep correctly after finishing.
- Every selected mask applies to supported occurrences, with verification and an unchanged original. Failed verification cannot result in a verified shareable handoff.
- Keyboard navigation, screen-reader labels, focus order, high contrast, clear localized labels, undo, cancel and responsive behavior are checked.
- An empty or ambiguous scan shows its scope limits; an unsupported format shows the reason rather than inventing a clean score.
- No raw values, credential literals, vault contents, user filenames or private paths appear in public telemetry or logs.
- Four-format tests use synthetic documents, distinct versions and documented coverage limits; PDF layout/structure limitations remain explicit.
- A live integration test is separate from GUI tests and is only possible when the destination provides an authorized attachment mechanism. Verify the exact staged copy, explicit user choice and no upload of originals. No automatic interception, arbitrary-provider integration or universal anonymization is promised.

See the current [installation guide](INSTALL.md), [Office scope](office_formats.md), [PDF scope](pdf_format.md), and [local prompt workflow](token_vault.md).
