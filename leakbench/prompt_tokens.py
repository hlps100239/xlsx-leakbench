"""Local prompt pseudonymization: no transport integration or automatic upload."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import getpass
import json
from pathlib import Path
import sys
import warnings
from typing import Iterable

from .discovery import recognize
from .token_vault import (
    MAX_VALUES, MAX_VALUE_CHARS, MAX_TEXT_CHARS, TOKEN_RE, TokenVault, CREDENTIAL_KINDS,
    VaultError, _safe_value, contains_token_marker, read_local_bytes, write_new_local_bytes,
)

MAX_PROMPT_CHARS = 512 * 1024
MAX_INPUT_BYTES = MAX_TEXT_CHARS * 4
MAX_ANALYSIS_WORK = 64 * 2**20
MAX_SPANS = 20000
MAX_KNOWN_VALUES_BYTES = 4 * 2**20


class MaskError(VaultError):
    """A safe, fixed-message failure; never embeds sensitive material."""


@dataclass(frozen=True)
class MaskResult:
    text: str = field(repr=False)
    candidate_count: int
    replacements_count: int
    masked_occurrences: int
    automatic: bool

    def summary(self) -> dict:
        return {"status": "MASKED" if self.masked_occurrences else "NO_MATCHES",
                "candidate_count": self.candidate_count,
                "replacements_count": self.replacements_count,
                "masked_occurrences": self.masked_occurrences,
                "automatic_detection": self.automatic,
                "note": "Only supported automatic candidates and exact supplied values are masked; review context and remaining content before sharing."}


def _known_values(values: Iterable[str]) -> set[str]:
    if isinstance(values, (str, bytes)):
        raise MaskError("Pass an iterable of individual known values.")
    output = set()
    try:
        for i, value in enumerate(values):
            if i >= MAX_VALUES * 4:
                raise MaskError("Known-value list size limit.")
            _safe_value(value)
            output.add(value)
            if len(output) > MAX_VALUES:
                raise MaskError("Known-value list size limit.")
    except (TypeError, UnicodeError):
        raise MaskError("Invalid known-value list.") from None
    return output


def _automatic_values(text: str, *, allowed_tokens=frozenset(), credentials_only=False) -> set[str]:
    values = set()
    steps = 0
    for kind, value in recognize(text):
        steps += 1
        if steps > MAX_SPANS:
            raise MaskError("Automatic detection work limit.")
        if value in allowed_tokens and TOKEN_RE.fullmatch(value):
            continue
        if kind in CREDENTIAL_KINDS:
            raise MaskError("Authentication credential detected; irreversibly remove it before reversible sharing.")
        if credentials_only:
            continue
        _safe_value(value)
        values.add(value)
        if len(values) > MAX_VALUES:
            raise MaskError("Automatic candidate size limit.")
    return values


def _literal_spans(text: str, values: set[str]):
    if len(values) > MAX_VALUES or len(text) * max(1, len(values)) > MAX_ANALYSIS_WORK:
        raise MaskError("Prompt analysis work limit.")
    spans = []
    for value in values:
        index = 0
        while True:
            found = text.find(value, index)
            if found < 0:
                break
            spans.append((found, found + len(value)))
            if len(spans) > MAX_SPANS:
                raise MaskError("Prompt match count limit.")
            index = found + 1  # detect overlaps, not just non-overlapping hits
    # Overlapping sensitive candidates must not leave an unmasked fragment.
    merged = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _literal_in_non_tokens(text: str, values: set[str], allowed_tokens: set[str]) -> bool:
    if len(text) * max(1, len(values)) > MAX_ANALYSIS_WORK:
        raise MaskError("Prompt residual verification work limit.")
    # Exact issued tokens are randomly generated surrogates; incidental short
    # substrings within those tokens are not original plaintext. Unknown or
    # malformed token syntax does not receive this exemption.
    start = 0
    for match in TOKEN_RE.finditer(text):
        if match.group() not in allowed_tokens:
            raise MaskError("Unissued token appeared in masked output.")
        segment = text[start:match.start()]
        if any(value in segment for value in values):
            return True
        start = match.end()
    return any(value in text[start:] for value in values)


def mask_text(text: str, vault: TokenVault, known_values: Iterable[str] = (), *, auto: bool = True) -> MaskResult:
    """Return sensitive local text with random substitutions, or fail closed.

    The caller chooses when/where to share the resulting text. No network,
    file writes, or mapping persistence occur here. Explicitly bounded inputs,
    literal span merging, and a second recognition pass prevent partial masking
    of recognized encoded or overlapping candidates. Unknown PII remains a
    limitation: the result is never an assertion that a prompt is anonymous.
    """
    if type(text) is not str or len(text) > MAX_PROMPT_CHARS or not isinstance(vault, TokenVault):
        raise MaskError("Invalid prompt or prompt size limit.")
    try:
        text.encode("utf-8", "strict")
    except UnicodeError:
        raise MaskError("Prompt is not valid Unicode.") from None
    if contains_token_marker(text):
        raise MaskError("Prompt contains reserved token syntax; start with original text.")
    candidates = _known_values(known_values)
    detected = _automatic_values(text, credentials_only=not auto)
    if any(value not in text for value in detected):
        raise MaskError("Encoded or normalized candidate requires manual review; no shareable copy created.")
    candidates.update(detected)
    spans = _literal_spans(text, candidates)
    actual_values = list(dict.fromkeys(text[start:end] for start, end in spans))
    if any(len(value) > MAX_VALUE_CHARS for value in actual_values):
        raise MaskError("Overlapping sensitive spans exceed a safe value limit.")
    if len(actual_values) > MAX_VALUES:
        raise MaskError("Prompt value count limit.")
    # Stage in memory: a failed residual check must not add private entries to
    # the caller's vault. This class is designed for one local owner/thread.
    staged = TokenVault()
    staged._by_value = dict(vault._by_value)
    staged._by_token = dict(vault._by_token)
    staged._mapping_bytes = vault._mapping_bytes
    replacements = staged.replacements(actual_values)
    pieces = []
    last = 0
    for start, end in spans:
        pieces.extend((text[last:start], replacements[text[start:end]]))
        last = end
    pieces.append(text[last:])
    output = "".join(pieces)
    if len(output) > MAX_TEXT_CHARS:
        raise MaskError("Masked prompt size limit.")
    allowed_tokens = set(replacements.values())
    # If the source surrounded a sensitive value with additional brackets, the
    # surrogate would no longer be an exact restorable token. Detect and refuse.
    exact = list(TOKEN_RE.finditer(output))
    if len(exact) != len(spans) or any(m.group() not in allowed_tokens for m in exact):
        raise MaskError("Generated token boundaries are ambiguous; no shareable copy created.")
    if _literal_in_non_tokens(output, candidates, allowed_tokens):
        raise MaskError("Residual exact sensitive value detected; no shareable copy created.")
    if _automatic_values(output, allowed_tokens=allowed_tokens, credentials_only=not auto):
        raise MaskError("Residual automatic candidate requires manual review; no shareable copy created.")
    vault._by_value = staged._by_value
    vault._by_token = staged._by_token
    vault._mapping_bytes = staged._mapping_bytes
    return MaskResult(output, len(candidates), len(replacements), len(spans), bool(auto))


def _password(confirm=False):
    # Refuse non-interactive input; never expose password through arguments,
    # environment variables, piped standard input, logs, or fallback echo.
    if not sys.stdin.isatty():
        raise VaultError("Interactive terminal required for vault password.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("Local vault passphrase: ")
            if confirm and password != getpass.getpass("Repeat local vault passphrase: "):
                raise VaultError("Vault passphrases do not match.")
    except getpass.GetPassWarning:
        raise VaultError("Cannot safely collect a vault passphrase without echoed input.") from None
    return password


def _read_text(path):
    try:
        return read_local_bytes(path, MAX_INPUT_BYTES).decode("utf-8", "strict")
    except UnicodeError:
        raise VaultError("Input must be a UTF-8 text file.") from None


def _read_values(path):
    if path is None:
        return ()
    try:
        values = json.loads(read_local_bytes(path, MAX_KNOWN_VALUES_BYTES).decode("utf-8", "strict"))
        if type(values) is not list:
            raise ValueError
        return _known_values(values)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise VaultError("Known-values input must be a bounded JSON array of strings.") from None


class _SafeArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's default error embeds unexpected command line strings.
        # Do not inadvertently log a password or private value pasted as an arg.
        self.exit(2, "Invalid command arguments; consult --help.\n")


def _parser():
    parser = _SafeArgumentParser(description="Local prompt pseudonymization; never upload or transmit the vault.")
    subs = parser.add_subparsers(dest="command", required=True)
    mask = subs.add_parser("mask", help="create masked copy and encrypted local vault")
    mask.add_argument("input", type=Path)
    mask.add_argument("--out", type=Path, required=True)
    mask.add_argument("--vault", type=Path, required=True)
    mask.add_argument("--values-file", type=Path, help="private local UTF-8 JSON string array (never upload)")
    mask.add_argument("--only-known", action="store_true", help="disable automatic candidate recognition")
    restore = subs.add_parser("restore", help="restore exact local tokens in an AI response file")
    restore.add_argument("input", type=Path)
    restore.add_argument("--out", type=Path, required=True)
    restore.add_argument("--vault", type=Path, required=True)
    restore.add_argument("--allow-unresolved", action="store_true", help="explicitly retain unknown/malformed tokens in local output")
    return parser


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.out.suffix.lower() != ".txt":
            raise VaultError("Prompt output must have a .txt extension; never create active HTML, script or document content.")
        data = _read_text(args.input)
        if args.command == "mask":
            vault = TokenVault()
            result = mask_text(data, vault, _read_values(args.values_file), auto=not args.only_known)
            password = _password(confirm=True)
            vault.save(args.vault, password)
            # Never publish a transformed prompt without the encrypted mapping
            # successfully saved first. If second publication fails, the local
            # vault can safely remain; neither input is overwritten.
            write_new_local_bytes(args.out, result.text.encode("utf-8", "strict"))
        else:
            vault = TokenVault.load(args.vault, _password())
            result = vault.restore(data)
            if not result.complete and not args.allow_unresolved:
                print(json.dumps(result.summary(), ensure_ascii=False))
                return 2
            write_new_local_bytes(args.out, result.text.encode("utf-8", "strict"))
        print(json.dumps(result.summary(), ensure_ascii=False))
        return 0
    except VaultError as exc:
        # VaultError/MaskError have fixed messages; never pass source strings.
        print(json.dumps({"status": "REFUSED", "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    except (OSError, UnicodeError, MemoryError, EOFError, KeyboardInterrupt):
        print(json.dumps({"status": "REFUSED", "reason": "Invalid, unsupported, or unsafe local operation; no result confirmed."}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
