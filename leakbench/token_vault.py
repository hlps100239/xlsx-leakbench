"""Session-local reversible pseudonymization. The vault is never a remote service.

Only use ``summary()`` on result objects for reports. Their ``text`` attribute,
replacement dictionaries, and vault internals contain sensitive local material.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
from typing import Iterable

from .discovery import recognize

# Syntax is intentionally case-sensitive, with no type or source identifiers.
# The two lookarounds reject extra surrounding brackets rather than treating a
# modified token as an exact token embedded in a longer bracket sequence.
TOKEN_RE = re.compile(r"(?<!\[)\[\[LB1_[0-9a-f]{32}\]\](?!\])")
_TOKEN_MATCH = re.compile(r"\[\[LB1_[0-9a-f]{32}\]\]")
# A broad diagnostic ONLY; it is never used to restore or substitute text.
# Edits outside recognizable syntax are inherently undetectable.
_TOKEN_WS = r"[\s\u200b\u200c\u200d\u2060\ufeff]"
_TOKENISH_RE = re.compile(r"(?<!\[)\[+" + _TOKEN_WS + r"*L" + _TOKEN_WS + r"*B" + _TOKEN_WS + r"*1" + _TOKEN_WS + r"*_", re.IGNORECASE)
_ENCODED_OPEN = r"(?:%5b|\\u005b|&#0*91;|&#x0*5b;)"
_ENCODED_TOKENISH_RE = re.compile(_ENCODED_OPEN + r"{1,2}[ \t]{0,16}LB1_", re.IGNORECASE)
_RISK_HEADER = re.compile(r"^[ \t]*(?:from|to|cc|bcc|reply-to|return-path|sender|subject|authorization|proxy-authorization|cookie|set-cookie|content-type|content-disposition|x-[a-z0-9-]{1,64})[ \t]*:", re.IGNORECASE)
_RISK_SHELL = re.compile(r"^[ \t]*(?:[$>#][ \t]*)?(?:sudo[ \t]+)?(?:curl|wget|powershell(?:\.exe)?|pwsh|bash|sh|zsh|cmd(?:\.exe)?|python(?:3)?|node|ruby|perl|git|scp|ssh|sftp|rsync|echo|cat|rm|cp|mv|printf|export|set|Invoke-WebRequest|Invoke-RestMethod|Invoke-Expression|Start-Process|Remove-Item)(?:[ \t]|$)", re.IGNORECASE)
_RISK_JSON = re.compile(r'^[ \t]*(?:\{[ \t]*(?:"|$)|\[[ \t]*(?:"|\{|\d|true\b|false\b|null\b)|"[^"\r\n]{1,128}"[ \t]*:)')
_FENCE = re.compile(r"^[ \t]{0,16}(?:`{3,}|~{3,})")
_HTML_START = re.compile(r"<(?=[A-Za-z!/])")
_HTML_EDGES = re.compile(r"<(?=[A-Za-z!/])|[>\x22\x27]")
_ACTIVE_TAG = re.compile(r"<(/?)(script|style)\b", re.IGNORECASE)
_URL_PREFIX = re.compile(r"(?i)(?:[a-z][a-z0-9+.-]{1,15}://|mailto:|www\.)[^\s<>\x22\x27]{0,512}$")
_LINK_DEST = re.compile(r"\]\([^\s)]{0,512}$")
_QUERY_PREFIX = re.compile(r"[?&][A-Za-z0-9_.%-]{1,128}=$")
_FILENAME_SUFFIX = re.compile(r"^\.[A-Za-z0-9]{1,8}(?=$|[\s,;)])")
_ENCODED_OPEN_END = re.compile(_ENCODED_OPEN + "$", re.IGNORECASE)
_ENCODED_CLOSE_START = re.compile(r"^(?:%5d|\\u005d|&#0*93;|&#x0*5d;)", re.IGNORECASE)

CREDENTIAL_KINDS = frozenset({
    "aws_access_key", "github_token", "openai_anthropic_key", "google_api_key",
    "slack_token", "stripe_key", "jwt", "credential", "credential_incomplete",
    "private_key_marker",
})

MAX_VALUES = 1000
MAX_VALUE_CHARS = 16384
MAX_MAPPING_BYTES = 4 * 2**20
MAX_PAYLOAD_BYTES = 16 * 2**20
MAX_TEXT_CHARS = 2 * 2**20
MAX_RESTORE_OUTPUT_CHARS = 8 * 2**20
MAX_CIPHERTEXT_BYTES = MAX_PAYLOAD_BYTES + 16
_MAGIC = b"LKBV\x01"
_SALT_BYTES = 16
_NONCE_BYTES = 12
_HEADER_BYTES = len(_MAGIC) + _SALT_BYTES + _NONCE_BYTES
MAX_VAULT_BYTES = _HEADER_BYTES + MAX_CIPHERTEXT_BYTES


class VaultError(ValueError):
    """Fixed-message error; no source material, paths, or key data."""


def contains_token_marker(text: str) -> bool:
    return bool(_TOKENISH_RE.search(text) or _ENCODED_TOKENISH_RE.search(text))


def _safe_value(value: str) -> int:
    if type(value) is not str or not value or len(value) > MAX_VALUE_CHARS:
        raise VaultError("Invalid sensitive value or value size limit.")
    if contains_token_marker(value):
        raise VaultError("Sensitive value contains reserved token syntax.")
    try:
        size = len(value.encode("utf-8", "strict"))
        if any(kind in CREDENTIAL_KINDS for kind, _ in recognize(value)):
            raise VaultError("Authentication credentials must be irreversibly removed, not stored in a reversible vault.")
        return size
    except UnicodeError:
        raise VaultError("Sensitive value is not valid Unicode.") from None


def _safe_text(text: str) -> None:
    if type(text) is not str or len(text) > MAX_TEXT_CHARS:
        raise VaultError("Text size limit or invalid text.")
    try:
        text.encode("utf-8", "strict")
    except UnicodeError:
        raise VaultError("Text is not valid Unicode.") from None


def _checked_path(path) -> Path:
    """Reject symlink/reparse ancestry and dot-dot components, even for new files."""
    try:
        target = Path(path)
        if ".." in target.parts:
            raise VaultError("Unsafe local path.")
        target = Path(os.path.abspath(target))
        for part in (*reversed(target.parents), target):
            try:
                info = part.lstat()
            except FileNotFoundError:
                if part != target:
                    raise VaultError("Output directory does not exist.") from None
                continue
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
                raise VaultError("Symlink or reparse point is not supported.")
        return target
    except (OSError, TypeError, ValueError):
        raise VaultError("Unsafe or unavailable local path.") from None


def read_local_bytes(path, limit: int) -> bytes:
    """Bounded regular-file read; reject link/reparse points and special files."""
    target = _checked_path(path)
    try:
        before = target.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
            raise VaultError("Input is not a bounded regular file.")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
        fd = os.open(target, flags)
        with os.fdopen(fd, "rb") as stream:
            initial = os.fstat(stream.fileno())
            identity = lambda x: (x.st_dev, x.st_ino, x.st_size, x.st_mtime_ns, x.st_ctime_ns)
            if not stat.S_ISREG(initial.st_mode) or identity(initial) != identity(before):
                raise VaultError("Input changed or is not a regular file.")
            raw = stream.read(limit + 1)
            if len(raw) > limit or len(raw) != initial.st_size or identity(os.fstat(stream.fileno())) != identity(initial):
                raise VaultError("Input changed or exceeds size limit.")
        return raw
    except (OSError, ValueError):
        raise VaultError("Unable to read bounded regular input.") from None


def write_new_local_bytes(path, data: bytes) -> None:
    """Publish a new complete file atomically without replacing an existing path.

    A same-directory hard link provides exclusive creation of the destination.
    Unsupported filesystems fail closed rather than falling back to overwrite.
    A temporary file has the same POSIX mode; platform ACLs still apply.
    """
    target = _checked_path(path)
    tmp = None
    try:
        if target.exists() or target.is_symlink():
            raise VaultError("Output already exists; refusing overwrite.")
        fd, tmp_name = tempfile.mkstemp(prefix=".leakbench-local-", suffix=".tmp", dir=target.parent)
        tmp = Path(tmp_name)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        # Keep the path checks immediately before publication. os.link itself
        # refuses to replace an existing destination; no pre-check-only rename.
        _checked_path(target)
        os.link(tmp, target)
    except (OSError, ValueError):
        raise VaultError("Unable to publish new local output without overwrite.") from None
    finally:
        if tmp is not None:
            try:
                tmp.unlink()
            except OSError:
                # No raw vault mapping is ever written to a temporary file.
                pass


def _risky_token_offsets(text: str, matches) -> set[int]:
    """Bounded conservative context heuristic; never executes/parses a language.

    Entire code, HTML/active-tag, structured JSON, command and header lines
    are withheld; URL/link/path contexts also receive token-local checks.
    This is a safety brake, not a claim of full language/context coverage.
    """
    if not matches:
        return set()
    offsets = set()
    line_start = 0
    match_ix = 0
    fenced = False
    in_tag = False
    tag_quote = None
    command_continuation = False
    header_continuation = False
    active_tags = set()
    for line in text.splitlines(keepends=True):
        line_end = line_start + len(line)
        fence = bool(_FENCE.match(line))
        # Mark the whole context-bearing line to err on the side of refusing.
        shell_line = bool(command_continuation or _RISK_SHELL.match(line))
        header_line = bool(_RISK_HEADER.match(line) or (header_continuation and line.startswith((" ", "\t"))))
        risky_line = bool(fenced or fence or in_tag or active_tags or "`" in line or
                          _HTML_START.search(line) or header_line or shell_line or _RISK_JSON.match(line))
        command_continuation = shell_line and line.rstrip().endswith(("\\", "`", "^"))
        header_continuation = header_line
        if fence:
            fenced = not fenced
        for edge in _HTML_EDGES.finditer(line):
            char = edge.group()
            if in_tag:
                if tag_quote:
                    if char == tag_quote:
                        tag_quote = None
                elif char in ('"', "'"):
                    tag_quote = char
                elif char == ">":
                    in_tag = False
            elif char == "<":
                in_tag = True
        for tag in _ACTIVE_TAG.finditer(line):
            name = tag.group(2).lower()
            if tag.group(1):
                active_tags.discard(name)
            else:
                active_tags.add(name)
        while match_ix < len(matches) and matches[match_ix].start() < line_end:
            match = matches[match_ix]
            # No repeated whole-text prefix search even for many tokens in a
            # single long line. Adjacent path separators and encoded brackets
            # are conservative signals; relative Markdown destinations too.
            prefix = text[max(line_start, match.start() - 512):match.start()]
            suffix = text[match.end():min(line_end, match.end() + 128)]
            if (risky_line or prefix.endswith(("/", "\\")) or suffix.startswith(("/", "\\")) or
                    _URL_PREFIX.search(prefix) or _LINK_DEST.search(prefix) or _QUERY_PREFIX.search(prefix) or
                    _FILENAME_SUFFIX.match(suffix) or
                    (len(prefix) == 512 and not any(c.isspace() for c in prefix)) or
                    _ENCODED_OPEN_END.search(prefix) or _ENCODED_CLOSE_START.match(suffix)):
                offsets.add(match.start())
            match_ix += 1
        line_start = line_end
        if match_ix >= len(matches):
            break
    return offsets


@dataclass(frozen=True)
class RestoreResult:
    text: str = field(repr=False)
    restored_count: int
    unknown_count: int
    malformed_count: int
    repeated_count: int = 0
    unused_count: int = 0
    risky_count: int = 0

    @property
    def complete(self) -> bool:
        return not (self.unknown_count or self.malformed_count or self.risky_count)

    def summary(self) -> dict:
        return {"status": ("UNRESOLVED_TOKENS" if not self.complete else
                           "RESTORED" if self.restored_count else "NO_EXACT_TOKENS"),
                "restored_count": self.restored_count, "unknown_count": self.unknown_count,
                "malformed_count": self.malformed_count, "repeated_count": self.repeated_count,
                "unused_count": self.unused_count, "risky_count": self.risky_count,
                "note": "Exact local token restoration only; repetitions and omissions are informational. Risky contexts are withheld heuristically; review context and unrecognizable remote modifications."}


def _crypto_password(password):
    if type(password) is not str or not 12 <= len(password) <= 1024:
        raise VaultError("Vault password must contain 12 to 1024 characters.")
    try:
        raw = password.encode("utf-8", "strict")
    except UnicodeError:
        raise VaultError("Vault password is not valid Unicode.") from None
    if len(raw) > 4096:
        raise VaultError("Vault password size limit.")
    return raw


def _aead(password: str, salt: bytes):
    # Optional trusted library. No home-grown cryptographic transformation and
    # never fall back to plaintext if the dependency is unavailable.
    try:
        from cryptography.exceptions import UnsupportedAlgorithm
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    except ImportError:
        raise VaultError("Encrypted vault support requires the optional cryptography dependency.") from None
    try:
        key = Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(_crypto_password(password))
        return AESGCM(key)
    except (ValueError, TypeError, MemoryError, UnsupportedAlgorithm):
        raise VaultError("Encrypted vault key derivation failed.") from None


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise VaultError("Invalid encrypted vault content.")
        result[key] = value
    return result


class TokenVault:
    """Bounded, opaque substitutions stable only inside this vault/session.

    This object contains original sensitive values in RAM. It is intentionally
    not serializable except through authenticated encryption in ``save``.
    """
    def __init__(self):
        self._by_value: dict[str, str] = {}
        self._by_token: dict[str, str] = {}
        self._mapping_bytes = 0

    def __repr__(self) -> str:
        return f"TokenVault(entries={len(self._by_value)})"

    def __reduce__(self):
        raise VaultError("Vault serialization is disabled; use encrypted save.")

    def __len__(self) -> int:
        return len(self._by_value)

    def token_for(self, value: str) -> str:
        return self.replacements((value,))[value]

    def replacements(self, values: Iterable[str]) -> dict[str, str]:
        """PRIVATE local dictionary, not for reports or any remote upload."""
        if isinstance(values, (str, bytes)):
            raise VaultError("Pass an iterable of individual sensitive values.")
        unique: dict[str, int] = {}
        encountered = 0
        extra_bytes = 0
        extra_count = 0
        for value in values:
            encountered += 1
            if encountered > MAX_VALUES * 4:
                raise VaultError("Sensitive-value list size limit.")
            size = _safe_value(value)
            if value not in unique:
                unique[value] = size
                if value not in self._by_value:
                    extra_count += 1
                    extra_bytes += size
                if (len(unique) > MAX_VALUES or len(self) + extra_count > MAX_VALUES or
                        self._mapping_bytes + extra_bytes > MAX_MAPPING_BYTES):
                    raise VaultError("Vault capacity limit.")
        # Build all new tokens first; on a fault, no partial vault mutation.
        new: dict[str, str] = {}
        chosen: set[str] = set()
        for value in unique:
            if value in self._by_value:
                continue
            for _ in range(32):
                token = f"[[LB1_{secrets.token_hex(16)}]]"
                if _TOKEN_MATCH.fullmatch(token) and token not in self._by_token and token not in chosen:
                    chosen.add(token)
                    new[value] = token
                    break
            else:
                raise VaultError("Unable to allocate a unique random token.")
        self._by_value.update(new)
        self._by_token.update((token, value) for value, token in new.items())
        self._mapping_bytes += extra_bytes
        return {value: self._by_value[value] for value in unique}

    def restoration_replacements(self) -> dict[str, str]:
        """PRIVATE local dictionary: only exact literal restoration is supported."""
        return dict(self._by_token)

    def restore(self, text: str) -> RestoreResult:
        _safe_text(text)
        restored_count = unknown_count = risky_count = 0
        matches = list(TOKEN_RE.finditer(text))
        risky_offsets = _risky_token_offsets(text, matches)
        recognized_offsets = set()
        used = set()
        out_len = len(text)
        for match in matches:
            recognized_offsets.add(match.start())
            raw = self._by_token.get(match.group())
            if raw is None:
                unknown_count += 1
            elif match.start() in risky_offsets:
                risky_count += 1
            else:
                restored_count += 1
                used.add(match.group())
                out_len += len(raw) - len(match.group())
                if out_len > MAX_RESTORE_OUTPUT_CHARS:
                    raise VaultError("Restored text size limit.")
        malformed_count = (sum(m.start() not in recognized_offsets for m in _TOKENISH_RE.finditer(text)) +
                           sum(1 for _ in _ENCODED_TOKENISH_RE.finditer(text)))
        output = TOKEN_RE.sub(lambda m: m.group() if m.start() in risky_offsets else self._by_token.get(m.group(), m.group()), text)
        return RestoreResult(output, restored_count, unknown_count, malformed_count,
                             restored_count - len(used), len(self) - len(used), risky_count)

    def save(self, path, password: str) -> None:
        """Save a new encrypted vault only; no plaintext fallback or overwrite."""
        _crypto_password(password)
        try:
            plain = json.dumps({"version": 1, "entries": list(self._by_token.items())},
                               ensure_ascii=False, separators=(",", ":")).encode("utf-8", "strict")
            if len(plain) > MAX_PAYLOAD_BYTES:
                raise VaultError("Encrypted vault size limit.")
            salt = secrets.token_bytes(_SALT_BYTES)
            nonce = secrets.token_bytes(_NONCE_BYTES)
            header = _MAGIC + salt + nonce
            cipher = _aead(password, salt).encrypt(nonce, plain, header)
        except VaultError:
            raise
        except (ValueError, TypeError, UnicodeError, MemoryError):
            raise VaultError("Unable to encrypt vault.") from None
        write_new_local_bytes(path, header + cipher)

    @classmethod
    def load(cls, path, password: str) -> TokenVault:
        _crypto_password(password)
        raw = read_local_bytes(path, MAX_VAULT_BYTES)
        if len(raw) < _HEADER_BYTES + 16 or not raw.startswith(_MAGIC):
            raise VaultError("Unsupported or invalid encrypted vault.")
        salt = raw[len(_MAGIC):len(_MAGIC) + _SALT_BYTES]
        nonce = raw[len(_MAGIC) + _SALT_BYTES:_HEADER_BYTES]
        try:
            from cryptography.exceptions import InvalidTag
        except ImportError:
            raise VaultError("Encrypted vault support requires the optional cryptography dependency.") from None
        try:
            plain = _aead(password, salt).decrypt(nonce, raw[_HEADER_BYTES:], raw[:_HEADER_BYTES])
            if len(plain) > MAX_PAYLOAD_BYTES:
                raise VaultError("Encrypted vault size limit.")
            payload = json.loads(plain.decode("utf-8", "strict"), object_pairs_hook=_strict_object)
            if type(payload) is not dict or set(payload) != {"version", "entries"} or type(payload["version"]) is not int or payload["version"] != 1:
                raise VaultError("Invalid encrypted vault content.")
            entries = payload["entries"]
            if type(entries) is not list or len(entries) > MAX_VALUES:
                raise VaultError("Invalid encrypted vault content.")
            vault = cls()
            for pair in entries:
                if type(pair) is not list or len(pair) != 2:
                    raise VaultError("Invalid encrypted vault content.")
                token, value = pair
                if type(token) is not str or not _TOKEN_MATCH.fullmatch(token):
                    raise VaultError("Invalid encrypted vault token.")
                size = _safe_value(value)
                if token in vault._by_token or value in vault._by_value or vault._mapping_bytes + size > MAX_MAPPING_BYTES:
                    raise VaultError("Invalid encrypted vault content.")
                vault._mapping_bytes += size
                vault._by_token[token] = value
                vault._by_value[value] = token
            return vault
        except (InvalidTag, ValueError, UnicodeError, TypeError, MemoryError, RecursionError):
            raise VaultError("Vault authentication or content validation failed.") from None
