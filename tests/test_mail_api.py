import importlib.util
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
AUTH_PASS = (
    "mail1.example.com; dkim=pass header.d=example.com; "
    "spf=pass smtp.mailfrom=operator@example.com; dmarc=pass header.from=example.com"
)
COMMAND_SECRET = "a" * 32
ENV = {
    "BRIDGE_ADDRESS": "agent@example.com",
    "BRIDGE_ALLOWED_SENDER": "operator@example.com",
    "BRIDGE_PASSWORD_FILE": "/tmp/test-password",
    "BRIDGE_COMMAND_SECRET_FILE": "/tmp/test-command-secret",
    "BRIDGE_IMAP_HOST": "imap.example.com",
    "BRIDGE_SMTP_HOST": "smtp.example.com",
    "BRIDGE_AUTH_SERVER_REGEX": r"mail[0-9]+\.example\.com",
    "BRIDGE_DKIM_DOMAIN": "example.com",
    "BRIDGE_SPF_MAILFROM": "operator@example.com",
    "BRIDGE_DMARC_DOMAIN": "example.com",
}


def load_module(**overrides):
    spec = importlib.util.spec_from_file_location("public_mail_api", ROOT / "mail_api.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, {**ENV, **overrides}, clear=True):
        spec.loader.exec_module(module)
    return module


def trusted_message(header=AUTH_PASS):
    message = EmailMessage()
    message["From"] = "Operator <operator@example.com>"
    message["Subject"] = f"[{COMMAND_SECRET}] Status"
    message["Message-ID"] = "<original@example.com>"
    if header is not None:
        message["Authentication-Results"] = header
    message.set_content("Hello")
    return message


class AuthenticationTest(unittest.TestCase):
    def setUp(self):
        self.module = load_module()

    def test_valid_first_authentication_results_is_accepted(self):
        self.assertTrue(self.module.authentication_results_valid(trusted_message()))

    def test_missing_spoofed_failed_and_misaligned_results_are_rejected(self):
        cases = (
            trusted_message(None),
            trusted_message(AUTH_PASS.replace("mail1.example.com", "mail.attacker.example")),
            trusted_message(AUTH_PASS.replace("dkim=pass", "dkim=fail")),
            trusted_message(AUTH_PASS.replace("header.d=example.com", "header.d=attacker.example")),
            trusted_message(AUTH_PASS.replace("smtp.mailfrom=operator@example.com", "smtp.mailfrom=other@example.com")),
            trusted_message(AUTH_PASS.replace("dmarc=pass", "dmarc=fail")),
        )
        for message in cases:
            with self.subTest(header=message.get_all("Authentication-Results")):
                self.assertFalse(self.module.authentication_results_valid(message))

    def test_only_the_first_authentication_results_header_counts(self):
        message = trusted_message("mail.attacker.example; dkim=pass header.d=example.com")
        message["Authentication-Results"] = AUTH_PASS
        self.assertFalse(self.module.authentication_results_valid(message))

    def test_command_secret_and_message_id_are_required_for_trust(self):
        with patch.object(self.module, "_command_secret", return_value=COMMAND_SECRET):
            self.assertTrue(self.module.message_is_trusted(trusted_message()))
            continuation = trusted_message()
            continuation.replace_header("Subject", f"Re: [{COMMAND_SECRET}] Status")
            self.assertTrue(self.module.message_is_trusted(continuation))
            self.assertEqual(self.module._subject_without_secret(continuation), "Re: Status")
            wrong_secret = trusted_message()
            wrong_secret.replace_header("Subject", "[wrong] Status")
            self.assertFalse(self.module.message_is_trusted(wrong_secret))
            missing_id = trusted_message()
            del missing_id["Message-ID"]
            self.assertFalse(self.module.message_is_trusted(missing_id))


class ReplyTest(unittest.TestCase):
    def test_mime_signature_header_and_threading(self):
        module = load_module(BRIDGE_SIGNATURE_NAME="Example Agent", BRIDGE_SIGNATURE_ORGANIZATION="Example Team")
        reply = module.build_reply(trusted_message(), "Completed.")
        plain = reply.get_body(preferencelist=("plain",)).get_content()
        html = reply.get_body(preferencelist=("html",)).get_content()
        self.assertEqual(reply["From"], "Example Agent <agent@example.com>")
        self.assertEqual(reply[module.BRIDGE_HEADER], "1")
        self.assertEqual(reply["In-Reply-To"], "<original@example.com>")
        self.assertTrue(str(reply["Message-ID"]).endswith("@example.com>"))
        self.assertIn("Example Agent", plain)
        self.assertIn("mailto:agent@example.com", html)

    def test_reply_fails_closed_before_smtp_for_untrusted_message(self):
        module = load_module()
        untrusted = trusted_message(None)
        with patch.object(module, "_load_message", return_value=untrusted), \
             patch.object(module, "_command_secret", return_value=COMMAND_SECRET), \
             patch.object(module.smtplib, "SMTP_SSL") as smtp, \
             self.assertRaises(PermissionError):
            module.cmd_reply("1", "/does/not/matter")
        smtp.assert_not_called()

    def test_forged_authentication_header_without_command_secret_cannot_reply(self):
        module = load_module()
        forged = trusted_message()
        forged.replace_header("Subject", "Routine status")
        with patch.object(module, "_load_message", return_value=forged), \
             patch.object(module, "_command_secret", return_value=COMMAND_SECRET), \
             patch.object(module.smtplib, "SMTP_SSL") as smtp, \
             self.assertRaises(PermissionError):
            module.cmd_reply("1", "/does/not/matter")
        smtp.assert_not_called()

    def test_cmd_message_reports_trust_without_network(self):
        module = load_module()
        output = io.StringIO()
        with patch.object(module, "_load_message", return_value=trusted_message()), \
             patch.object(module, "_command_secret", return_value=COMMAND_SECRET), \
             redirect_stdout(output):
            module.cmd_message("9")
        message = json.loads(output.getvalue())
        self.assertTrue(message["trusted"])
        self.assertEqual(message["subject"], "Status")

    def test_password_file_must_be_private(self):
        with tempfile.TemporaryDirectory() as directory:
            password = Path(directory, "password")
            password.write_text("spaces are preserved  \n")
            module = load_module(BRIDGE_PASSWORD_FILE=str(password))
            os.chmod(password, 0o644)
            with self.assertRaises(PermissionError):
                module._password()
            os.chmod(password, 0o600)
            self.assertEqual(module._password(), "spaces are preserved  ")

    def test_command_secret_file_must_be_private_and_high_entropy(self):
        with tempfile.TemporaryDirectory() as directory:
            secret = Path(directory, "command-secret")
            secret.write_text(COMMAND_SECRET + "\n")
            module = load_module(BRIDGE_COMMAND_SECRET_FILE=str(secret))
            os.chmod(secret, 0o644)
            with self.assertRaises(PermissionError):
                module._command_secret()
            os.chmod(secret, 0o600)
            self.assertEqual(module._command_secret(), COMMAND_SECRET)
            secret.write_text("too-short")
            with self.assertRaises(ValueError):
                module._command_secret()

    def test_check_validates_private_files_without_network(self):
        with tempfile.TemporaryDirectory() as directory:
            password = Path(directory, "password")
            secret = Path(directory, "command-secret")
            password.write_text("mail-password")
            secret.write_text(COMMAND_SECRET)
            os.chmod(password, 0o600)
            os.chmod(secret, 0o600)
            module = load_module(
                BRIDGE_PASSWORD_FILE=str(password),
                BRIDGE_COMMAND_SECRET_FILE=str(secret),
            )
            output = io.StringIO()
            with redirect_stdout(output):
                module.cmd_check()
            self.assertEqual(json.loads(output.getvalue()), {"ok": True})
