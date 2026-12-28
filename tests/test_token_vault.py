"""Synthetic-only security and round-trip tests for local token workflow."""
import builtins
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import pickle
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from leakbench.prompt_tokens import MaskError, mask_text, main
from leakbench.token_vault import TokenVault, VaultError, TOKEN_RE
from leakbench import token_vault as tv

FAKE = "fictional-private-value-XYZ"
PASSWORD = "Testing-only passphrase 2026!"
EMAIL = "synthetic@example.invalid"


class TokenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_stable_random_opaque_session_tokens(self):
        a, b = TokenVault(), TokenVault()
        one = a.token_for(FAKE)
        self.assertEqual(one, a.token_for(FAKE))
        self.assertIsNotNone(TOKEN_RE.fullmatch(one))
        self.assertNotEqual(one, b.token_for(FAKE))
        self.assertNotEqual(one, a.token_for(EMAIL))
        self.assertNotIn(FAKE, repr(a))
        self.assertNotIn(one, repr(a))
        self.assertRaises(VaultError, pickle.dumps, a)

    def test_collision_limited_without_partial_commit(self):
        v = TokenVault()
        with patch.object(tv.secrets, "token_hex", return_value="a" * 32):
            v.token_for("invented alpha")
            with self.assertRaises(VaultError):
                v.replacements(["invented beta", "invented gamma"])
        self.assertEqual(len(v), 1)

    def test_roundtrip_known_and_automatic_duplicate_value(self):
        source = f"Send {EMAIL}; repeat {EMAIL}. 姓名: 王測試; {FAKE}"
        v = TokenVault()
        r = mask_text(source, v, [FAKE])
        for literal in (EMAIL, "王測試", FAKE):
            self.assertNotIn(literal, r.text)
            self.assertNotIn(literal, repr(r))
            self.assertNotIn(literal, json.dumps(r.summary()))
        self.assertEqual(r.masked_occurrences, 4)
        tokens = TOKEN_RE.findall(r.text)
        self.assertEqual(tokens[0], tokens[1])
        rr = v.restore(r.text)
        self.assertTrue(rr.complete)
        self.assertEqual(rr.text, source)
        self.assertEqual(rr.restored_count, 4)
        self.assertEqual(rr.repeated_count, 1)
        self.assertNotIn(FAKE, repr(rr))
        self.assertNotIn(EMAIL, json.dumps(rr.summary()))

    def test_overlapping_spans_do_not_leave_sensitive_fragment(self):
        source = "xx inventedOverlap yy"
        v = TokenVault()
        r = mask_text(source, v, ["inventedO", "edOverlap"], auto=False)
        self.assertNotIn("invented", r.text)
        self.assertNotIn("Overlap", r.text)
        self.assertEqual(r.masked_occurrences, 1)
        self.assertEqual(v.restore(r.text).text, source)

    def test_encoded_duplicate_residual_refusal_without_mutation(self):
        v = TokenVault()
        v.token_for(FAKE)
        original_count = len(v)
        with self.assertRaises(MaskError):
            mask_text(f"{EMAIL}; synthetic%40example.invalid", v)
        self.assertEqual(len(v), original_count)
        with self.assertRaises(MaskError):
            mask_text("synthetic%40example.invalid", v)

    def test_incomplete_credential_refused(self):
        for source in ("password: 'fake unclosed", "-----BEGIN PRIVATE KEY-----\nFAKE\n-----END PRIVATE KEY-----"):
            v = TokenVault()
            with self.subTest(), self.assertRaises(MaskError):
                mask_text(source, v)
            self.assertEqual(len(v), 0)

    def test_authentication_credentials_not_reversible_even_known_only(self):
        cases = ('password: "invented passphrase"', "api_key: invented-credential", "ghp_" + "Z"*36,
                 "Bearer " + "A"*25, "sk-proj-" + "X"*30)
        for text in cases:
            for auto in (True, False):
                v = TokenVault()
                with self.subTest(), self.assertRaises(MaskError):
                    mask_text(text, v, auto=auto)
                self.assertEqual(len(v), 0)
        with self.assertRaises(VaultError): TokenVault().token_for("ghp_" + "Z"*36)

    def test_existing_and_ambiguous_tokens_fail_closed(self):
        v = TokenVault()
        token = v.token_for(FAKE)
        for source in (token, token.upper(), "[" + FAKE + "]"):
            with self.subTest(), self.assertRaises(MaskError):
                mask_text(source, v, [FAKE], auto=False)
        self.assertEqual(len(v), 1)

    def test_unknown_and_malformed_not_guessed(self):
        v = TokenVault()
        token = v.token_for(FAKE)
        other = TokenVault().token_for(FAKE)
        mutated = token.replace("LB1", "lb1")
        extra_brackets = "[" + token + "]"
        truncated = token[:-1]
        text = "|".join((token, other, mutated, extra_brackets, truncated))
        result = v.restore(text)
        self.assertEqual(result.text, "|".join((FAKE, other, mutated, extra_brackets, truncated)))
        self.assertEqual(result.unknown_count, 1)
        self.assertEqual(result.malformed_count, 3)
        self.assertFalse(result.complete)
        self.assertNotIn(other, json.dumps(result.summary()))
        self.assertNotIn(FAKE, repr(result))

    def test_risky_contexts_are_withheld_and_never_reinserted(self):
        v = TokenVault(); token = v.token_for(FAKE)
        contexts = (
            f"https://example.invalid/track?q={token}", f"[click](./{token}.txt)",
            f"<img src='https://example.invalid/{token}'>", f"<a title=\"x > y\n{token}\">more</a>",
            f"<script>\n{token}\n</script>", f"```sh\ncurl {token}\n```",
            f"Use `{token}` as code", f"To: {token}", f"From: example.invalid\n {token}",
            f"curl {token}", "curl " + "\\" + "\n" + token, f"/private/{token}/file.txt",
            f"{{\"recipient\":\"{token}\"}}", f"{token}.json",
            "https://example.invalid/" + "x"*700 + "?key=" + token,
        )
        for context in contexts:
            with self.subTest():
                result = v.restore(context)
                self.assertEqual(result.text, context)
                self.assertEqual(result.risky_count, 1)
                self.assertFalse(result.complete)
                self.assertNotIn(FAKE, json.dumps(result.summary()))
        mixed = v.restore(f"Ordinary: {token}\nhttps://example.invalid/{token}")
        self.assertEqual(mixed.restored_count, 1)
        self.assertEqual(mixed.risky_count, 1)
        self.assertIn(FAKE, mixed.text)
        self.assertTrue(mixed.text.endswith(token))

    def test_encoded_and_zero_width_edits_remain_unresolved(self):
        v = TokenVault(); token = v.token_for(FAKE)
        from urllib.parse import quote
        edits = [quote(token, safe=""), token.replace("[", "\\u005b").replace("]", "\\u005d"),
                 token.replace("[", "&#91;").replace("]", "&#93;"), token.replace("LB1", "L\u200bB1")]
        for text in edits:
            with self.subTest():
                r = v.restore(text)
                self.assertEqual(text, r.text)
                self.assertGreaterEqual(r.malformed_count, 1)
                self.assertFalse(r.complete)
                with self.assertRaises(MaskError): mask_text(text, v)

    def test_adjacent_tokens_roundtrip(self):
        v = TokenVault()
        r = mask_text("synthA" + "synthB", v, ["synthA", "synthB"], auto=False)
        self.assertEqual(r.masked_occurrences, 2)
        self.assertEqual(v.restore(r.text).text, "synthAsynthB")

    def test_unrecognized_edit_or_omission_reports_no_exact_tokens(self):
        v = TokenVault()
        v.token_for(FAKE)
        rr = v.restore("ordinary response with no token")
        self.assertEqual(rr.summary()["status"], "NO_EXACT_TOKENS")
        self.assertEqual(rr.unused_count, 1)
        self.assertEqual(rr.text, "ordinary response with no token")

    def test_pathological_bracket_run_is_not_quadratic(self):
        self.assertFalse(tv.contains_token_marker("[" * tv.MAX_TEXT_CHARS))

    def test_no_match_status_does_not_claim_anonymity(self):
        v = TokenVault()
        r = mask_text("Unlabeled invented name", v)
        self.assertEqual(r.summary()["status"], "NO_MATCHES")
        self.assertIn("review", r.summary()["note"])
        self.assertEqual(len(v), 0)

    def test_bounds_and_invalid_unicode(self):
        v = TokenVault()
        with self.assertRaises(MaskError): mask_text("x" * (512*1024+1), v)
        with self.assertRaises(VaultError): v.token_for("\ud800")
        with self.assertRaises(VaultError): v.token_for("x" * (tv.MAX_VALUE_CHARS+1))
        with self.assertRaises(VaultError): v.replacements(str(i) for i in range(tv.MAX_VALUES+1))
        self.assertEqual(len(v), 0)
        with self.assertRaises(VaultError): v.replacements("not iterable of values")
        with self.assertRaises(MaskError): mask_text("x", v, "invalid known list")

    def test_large_restore_expansion_refused(self):
        v = TokenVault()
        token = v.token_for("x" * tv.MAX_VALUE_CHARS)
        repetitions = tv.MAX_RESTORE_OUTPUT_CHARS // tv.MAX_VALUE_CHARS + 1
        with self.assertRaises(VaultError): v.restore((token + " ") * repetitions)

    def test_symlinks_special_inputs_and_existing_targets(self):
        regular = self.root / "original"
        regular.write_bytes(b"invented original")
        with self.assertRaises(VaultError): tv.write_new_local_bytes(regular, b"overwrite")
        self.assertEqual(regular.read_bytes(), b"invented original")
        link = self.root / "linked"
        try:
            link.symlink_to(regular)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation not permitted on this platform")
        with self.assertRaises(VaultError): tv.read_local_bytes(link, 100)
        with self.assertRaises(VaultError): tv.write_new_local_bytes(link, b"overwrite")
        sub = self.root / "sub"
        sub.mkdir()
        alias = self.root / "alias"
        alias.symlink_to(sub, target_is_directory=True)
        with self.assertRaises(VaultError): tv.write_new_local_bytes(alias / "new", b"not written")
        if hasattr(os, "mkfifo"):
            fifo = self.root / "pipe"
            os.mkfifo(fifo)
            with self.assertRaises(VaultError): tv.read_local_bytes(fifo, 100)

    def test_read_limit(self):
        p = self.root / "oversized"
        p.write_bytes(b"x" * 5)
        with self.assertRaises(VaultError): tv.read_local_bytes(p, 4)

    def test_cli_errors_never_echo_unknown_args(self):
        proc = subprocess.run([sys.executable, "-m", "leakbench.prompt_tokens", "mask", "x", "--out", "y", "--vault", "z", "--password", FAKE],
                              capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn(FAKE, proc.stdout + proc.stderr)

    def test_missing_crypto_fails_closed_and_inmemory_still_works(self):
        v = TokenVault()
        token = v.token_for(FAKE)
        p = self.root / "vault"
        orig_import = builtins.__import__
        def deny(name, *args, **kwargs):
            if name.startswith("cryptography"):
                raise ImportError("synthetic missing dependency")
            return orig_import(name, *args, **kwargs)
        with patch("builtins.__import__", side_effect=deny):
            with self.assertRaises(VaultError): v.save(p, PASSWORD)
        self.assertFalse(p.exists())
        self.assertEqual(v.restore(token).text, FAKE)


try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    HAVE_CRYPTO = True
except ImportError:
    HAVE_CRYPTO = False


@unittest.skipUnless(HAVE_CRYPTO, "optional cryptography unavailable")
class EncryptedVaultTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_encrypted_save_roundtrip_no_overwrite_and_random_cipher(self):
        p, q = self.dir / "a", self.dir / "b"
        vault = TokenVault()
        token = vault.token_for(FAKE)
        vault.save(p, PASSWORD)
        vault.save(q, PASSWORD)
        raw = p.read_bytes()
        self.assertNotIn(FAKE.encode(), raw)
        self.assertNotIn(token.encode(), raw)
        self.assertNotIn(PASSWORD.encode(), raw)
        self.assertNotEqual(raw, q.read_bytes())
        self.assertEqual(TokenVault.load(p, PASSWORD).restore(token).text, FAKE)
        with self.assertRaises(VaultError): vault.save(p, PASSWORD)
        self.assertEqual(p.read_bytes(), raw)
        if os.name == "posix": self.assertEqual(p.stat().st_mode & 0o777, 0o600)

    def test_tampered_header_ciphertext_and_wrong_password(self):
        p = self.dir / "a"
        v = TokenVault()
        v.token_for(FAKE)
        v.save(p, PASSWORD)
        with self.assertRaises(VaultError) as cm: TokenVault.load(p, "Wrong synthetic passphrase!")
        self.assertNotIn(FAKE, str(cm.exception))
        for i in (0, len(tv._MAGIC), tv._HEADER_BYTES-1, -1):
            raw = bytearray(p.read_bytes()); raw[i] ^= 1
            q = self.dir / f"tampered{i}"
            q.write_bytes(raw)
            with self.subTest(), self.assertRaises(VaultError): TokenVault.load(q, PASSWORD)

    def test_duplicate_plaintext_and_malformed_token_payload_refused(self):
        salt = b"A" * tv._SALT_BYTES; nonce = b"B" * tv._NONCE_BYTES
        header = tv._MAGIC + salt + nonce
        token_one = "[[LB1_" + "0"*32 + "]]"
        token_two = "[[LB1_" + "1"*32 + "]]"
        cases = ["{\"version\":1,\"version\":1,\"entries\":[]}",
                 json.dumps({"version": 1, "entries": [[token_one, FAKE], [token_two, FAKE]]}),
                 json.dumps({"version": 1, "entries": [["bad", FAKE]]})]
        aead = tv._aead(PASSWORD, salt)
        for i, payload in enumerate(cases):
            p = self.dir / f"bad{i}"; p.write_bytes(header + aead.encrypt(nonce, payload.encode(), header))
            with self.subTest(), self.assertRaises(VaultError): TokenVault.load(p, PASSWORD)

    def test_cli_flow_no_overwrite_unknown_default_and_redacted_diagnostics(self):
        inp = self.dir / "input.txt"; masked = self.dir / "masked.txt"; recovered = self.dir / "recovered.txt"
        vault_path = self.dir / "vault.enc"; response = self.dir / "response.txt"
        source = f"Hello {EMAIL}"; inp.write_text(source, encoding="utf-8")
        out = io.StringIO(); err = io.StringIO()
        with patch("leakbench.prompt_tokens._password", return_value=PASSWORD), redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(main(["mask", str(inp), "--out", str(masked), "--vault", str(vault_path)]), 0)
            self.assertNotIn(EMAIL, masked.read_text())
            self.assertEqual(main(["restore", str(masked), "--out", str(recovered), "--vault", str(vault_path)]), 0)
            self.assertEqual(recovered.read_text(), source)
            self.assertEqual(main(["restore", str(masked), "--out", str(inp), "--vault", str(vault_path)]), 2)
            token = TokenVault().token_for(FAKE)
            response.write_text(masked.read_text() + token)
            refused = self.dir / "refused.txt"
            self.assertEqual(main(["restore", str(response), "--out", str(refused), "--vault", str(vault_path)]), 2)
            self.assertFalse(refused.exists())
            self.assertEqual(main(["restore", str(response), "--out", str(refused), "--vault", str(vault_path), "--allow-unresolved"]), 0)
            self.assertTrue(refused.read_text().endswith(token))
            unsafe = self.dir / "unsafe.html"
            self.assertEqual(main(["restore", str(masked), "--out", str(unsafe), "--vault", str(vault_path)]), 2)
            self.assertFalse(unsafe.exists())
        self.assertNotIn(EMAIL, out.getvalue()+err.getvalue())
        self.assertNotIn(PASSWORD, out.getvalue()+err.getvalue())
        self.assertNotIn(token, out.getvalue()+err.getvalue())
        self.assertEqual(inp.read_text(), source)


if __name__ == "__main__":
    unittest.main()
