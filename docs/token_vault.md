# Reversible local prompt pseudonymization (experimental)

This independent local workflow is **reversible pseudonymization**, not anonymization or end-to-end encryption of a remote model's conversation. The model receives your chosen masked text, including remaining ordinary content and randomly generated opaque placeholders; the mapping is never automatically sent. Equal original values in one session share one placeholder, so their repetition and context remain visible. No API or browser integration, automatic uploads, interception, or remote model calls are performed. An AI can change, repeat, invent or omit placeholders, and you must review its response locally before relying on it. No guarantee applies to facts inferable from the remaining context, undiscovered sensitive values, or an AI/provider's retention/training settings.

**First remove credentials irreversibly.** Reversible mode refuses recognized password assignments, API keys, secret/access tokens, bearer tokens, private-key markers and other recognized authentication secrets rather than storing or later resurrecting them. This credential check runs even for known-values-only prompts. Unknown/unlabelled secrets can evade any detector; do not put authentication credentials in prompts, value lists, or this vault. File adapters should also check contextual classifications (e.g. a password-column value may not look like a credential in isolation) before creating reversible substitutions. Irreversible redaction and the reversible mode are separate operations.

## Local workflow

1. Select a local UTF-8 original prompt in a non-synced directory. Optionally create a local UTF-8 JSON string array containing additional **invented** test or known sensitive values. Do not include credentials. In production, manually review uncertain candidates and remaining context. Unlabelled names and unfamiliar identifier patterns may not be recognized.
2. Mask the prompt, review the *masked copy* locally, and share **only** the masked text if it is appropriate. The original is never overwritten. The `.lbvault` file is the local encrypted vault, not the shareable copy. Keep it private even though it is encrypted.
3. Save the returned AI text in a fresh local UTF-8 file, then restore exact tokens locally using the same vault. The restored output can contain private information again; do not send it to the AI. Review it before using it in any other work. Never execute or automatically act on restored AI text.

The pure-Python analysis uses the existing local detector (Taiwan/international scoped patterns). Literal matches are replaced together; overlapping spans are merged to avoid exposing fragments. Normalized/encoded detections that cannot be safely reconciled with literal input, recognized incomplete credentials, unsafe token boundaries, resource limits, or detected residuals refuse creation of a masked copy. The second detection pass happens after masking. This is scoped recognition and exact-value verification, **not** a complete PII guarantee or a claim that no data leaves the device if the user later shares the file. A `NO_MATCHES` status is not a privacy clearance.

### Optional encrypted storage

Install the optional token dependency using the hash-pinned privacy requirements in [the installation guide](INSTALL.md). It uses the established `cryptography` project (Apache-2.0 OR BSD-3-Clause, https://cryptography.io/ and https://github.com/pyca/cryptography). This project does not copy its implementation. We appreciate the cryptography maintainers for their audited primitive APIs. If the library is absent or the operation is unsupported, encrypted storage refuses; there is no plaintext file fallback. In-memory Python API does not require the optional cryptography dependency.

CLI (example neutral filenames, using only fictitious test data):

```console
python -m leakbench.prompt_tokens mask original.txt --out masked.txt --vault local-map.lbvault
# Optional: --values-file known-local.json
# Optional: --only-known (automatic PII recognition is off; credential check remains on)
python -m leakbench.prompt_tokens restore ai-response.txt --out restored-local.txt --vault local-map.lbvault
```

Prompt outputs must be plain `.txt` files; the CLI never creates active script, HTML or document output and never renders or opens any output automatically. The commands require an interactive terminal to collect the vault passphrase without echo; a new vault asks for confirmation. Never enter the passphrase as a CLI argument or environment variable, or paste it into AI chat. Use a strong, long, unique passphrase (the UI minimum of 12 characters is only a length floor, not a strength assessment). No passphrase recovery is available. Masking publishes the encrypted vault before the masked output, so a failure to create the output can leave a private encrypted vault, not an unprotected mapping. Files are atomically published with exclusive creation and no overwrite. On filesystems without exclusive hard-link support, publication fails rather than weakens the policy. Links/reparse points in input/output path ancestry and non-regular inputs are refused. POSIX temporary and output file permissions are restrictive; Windows permissions follow filesystem ACLs. This is not protection against an adversary who can read/modify your account's process memory or race file operations in your local directory. Backups, swap, application history, clipboard tools, screenshots and OS cloud synchronization may retain plaintext; do not use OneDrive/Dropbox/shared/network folders for vaults or private outputs. No secure erasure or memory zeroization is promised.

V1 vault format uses a random 16-byte salt and 12-byte nonce per encrypted save, AES-256-GCM authenticated encryption over the JSON mapping, and scrypt (`N=2^17, r=8, p=1`, ~128 MiB working memory) for the password-derived 256-bit key. Version, salt and nonce are authenticated as associated data. KDF parameters are fixed for the format to avoid attacker-selected excessive cost. A wrong password, corrupted ciphertext/header, invalid schema or duplicate entries fails closed. The file does not reveal original plaintext values or actual token strings by design; it still reveals an approximate encrypted payload size, and passwords remain subject to offline guessing. Never store vaults in the public repository or send them even if encrypted. Do not assume rollback protection or proof of who created a separately valid vault.

## Integration API (all locally sensitive data stays local)

```python
from leakbench.token_vault import TokenVault, VaultError, TOKEN_RE
from leakbench.prompt_tokens import mask_text, MaskError

vault = TokenVault()
r = mask_text("Contact fictitious@example.invalid for the synthetic demo", vault)
# r.text is the masked local content; review before sharing.
# Only r.summary() is safe diagnostic data by design; never log dataclass/asdict contents.
vault.save("local-map.lbvault", "a-test-only-long-passphrase")  # new file only
local = TokenVault.load("local-map.lbvault", "a-test-only-long-passphrase")
restored = local.restore(r.text)
assert restored.text == "Contact fictitious@example.invalid for the synthetic demo"
assert restored.complete
```

For a trusted local format adapter, `vault.replacements(values)` returns a private dictionary mapping exact sensitive strings to session tokens. `vault.restoration_replacements()` returns the inverse private dictionary. Neither dictionary can be included in logs, reports, subprocess arguments, public fixtures, or remote requests. Such adapters must reject or remove credential categories, resolve overlaps safely, check exact token boundaries and known target residuals, and fail closed on unparsed/unknown portions. `TOKEN_RE` matches case-sensitive `[[LB1_` followed by 32 lowercase hexadecimal characters and `]]` only, excluding extra adjacent brackets. Mapping tokens are cryptographically random 128-bit values, collisions checked, and stable only inside one vault. Different new vaults create independent token namespaces. The session can be held in memory without saving; `save` persists a new encrypted snapshot, never updates or overwrites an older vault. The object is not thread-safe and deliberately rejects pickle serialization.

`RestoreResult` stores the restored local `.text` separately from `.summary()`. Only exact known tokens are replaced **in supported plain-text contexts**. By default, recognized URL/link/path, HTML/active-tag, code-fence/inline-code, common shell-command, email-header and structured-JSON contexts withhold tokens rather than reinsert private values, and report `risky_count`. These are conservative bounded heuristics, not complete language parsers or guarantees. Unknown valid tokens and recognizable malformed/encoded/zero-width-edited tokens are left untouched and counted; no decoding, case/spacing correction or guessing occurs. CLI by default refuses output when such unresolved or risky tokens occur (exit 2); `--allow-unresolved` explicitly creates a new **local** output while retaining them. Some altered tokens cannot be recognized at all. Counts of repeats and unused mappings are informational, not correctness guarantees; a response with no exact known token returns `NO_EXACT_TOKENS`. Review added/omitted/repeated/relocated tokens and the semantic response. A remote model that saw an opaque token could intentionally repeat it, and the tool cannot infer whether its placement is trustworthy. Restoration is an explicit local operation, not a validation or execution primitive.

Input/output and work limits are deliberate. Prompts up to 512 Ki Unicode code points, at most 1,000 distinct mappings, up to 16,384 code points per value, and at most 4 MiB combined UTF-8 mapping bytes. Larger requests, complex escaped values or too many matches refuse rather than silently sample. Encrypted-file authentication is checked before JSON decoding, and output expansion is capped. Synthetic tests exercise success and safe refusal, not real identifying data. Scope/limits remain mandatory when used with document adapters; a valid vault mapping is not evidence of successful document sanitization.

Run synthetic tests (with cryptography installed, no optional crypto-test skips):

```console
python -m unittest discover -s tests -p test_token_vault.py -v
```

### References

- `cryptography` AEAD documentation: https://cryptography.io/en/latest/hazmat/primitives/aead/
- `cryptography` scrypt documentation: https://cryptography.io/en/latest/hazmat/primitives/key-derivation-functions/#scrypt
- Python `secrets`: https://docs.python.org/3/library/secrets.html
