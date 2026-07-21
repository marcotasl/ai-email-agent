#!/usr/bin/env python3
"""Small IMAP/SMTP bridge with fail-closed sender authentication."""
import html
import hmac
import imaplib
import json
import os
import re
import smtplib
import stat
import sys
from email import message_from_bytes, policy
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate, getaddresses, make_msgid
from pathlib import Path


def required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"missing required environment variable: {name}")
    return value


def configured_address(name):
    value = required(name)
    addresses = [address for _, address in getaddresses([value]) if address]
    if (
        len(addresses) != 1
        or addresses[0].lower() != value.lower()
        or not re.fullmatch(r"[^@\s]+@[^@\s]+", addresses[0])
    ):
        raise RuntimeError(f"{name} must be one bare email address")
    return addresses[0]


def positive_int(name, default, maximum=None):
    raw = os.environ.get(name, str(default))
    try:
        value = int(raw)
    except ValueError as error:
        raise RuntimeError(f"{name} must be an integer") from error
    if value <= 0 or (maximum is not None and value > maximum):
        limit = f" no greater than {maximum}" if maximum is not None else ""
        raise RuntimeError(f"{name} must be positive and{limit}")
    return value


ADDRESS = configured_address("BRIDGE_ADDRESS")
MESSAGE_ID_DOMAIN = ADDRESS.rsplit("@", 1)[1]
ALLOWED_SENDER = configured_address("BRIDGE_ALLOWED_SENDER").lower()
PASSWORD_FILE = Path(required("BRIDGE_PASSWORD_FILE"))
COMMAND_SECRET_FILE = Path(required("BRIDGE_COMMAND_SECRET_FILE"))
IMAP_HOST = required("BRIDGE_IMAP_HOST")
SMTP_HOST = required("BRIDGE_SMTP_HOST")
AUTH_SERVER_REGEX = re.compile(required("BRIDGE_AUTH_SERVER_REGEX"), re.I)
DKIM_DOMAIN = required("BRIDGE_DKIM_DOMAIN").lower()
SPF_MAILFROM = configured_address("BRIDGE_SPF_MAILFROM").lower()
DMARC_DOMAIN = required("BRIDGE_DMARC_DOMAIN").lower()
IMAP_PORT = positive_int("BRIDGE_IMAP_PORT", 993, 65535)
SMTP_PORT = positive_int("BRIDGE_SMTP_PORT", 465, 65535)
BRIDGE_HEADER = os.environ.get("BRIDGE_HEADER", "X-AI-Email-Agent")
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,77}", BRIDGE_HEADER):
    raise RuntimeError("BRIDGE_HEADER must be a valid email header field name")
SIGNATURE_NAME = os.environ.get("BRIDGE_SIGNATURE_NAME", "AI Email Agent")
SIGNATURE_ORGANIZATION = os.environ.get("BRIDGE_SIGNATURE_ORGANIZATION", "")
if not SIGNATURE_NAME.strip() or len(SIGNATURE_NAME) > 200 or "\n" in SIGNATURE_NAME or "\r" in SIGNATURE_NAME:
    raise RuntimeError("BRIDGE_SIGNATURE_NAME is invalid")
if len(SIGNATURE_ORGANIZATION) > 200 or "\n" in SIGNATURE_ORGANIZATION or "\r" in SIGNATURE_ORGANIZATION:
    raise RuntimeError("BRIDGE_SIGNATURE_ORGANIZATION is invalid")
ICON_PATH = Path(os.environ["BRIDGE_ICON_PATH"]) if os.environ.get("BRIDGE_ICON_PATH") else None
NET_TIMEOUT = positive_int("BRIDGE_NET_TIMEOUT", 20, 300)
MAX_BODY_BYTES = positive_int("BRIDGE_MAX_BODY_BYTES", 262144, 10 * 1024 * 1024)
MAX_REPLY_BYTES = positive_int("BRIDGE_MAX_REPLY_BYTES", 262144, 10 * 1024 * 1024)
MAX_MESSAGE_BYTES = positive_int("BRIDGE_MAX_MESSAGE_BYTES", 5 * 1024 * 1024, 50 * 1024 * 1024)
MAX_INBOX_MESSAGES = positive_int("BRIDGE_MAX_INBOX_MESSAGES", 1000, 10000)


def authentication_results_valid(msg):
    """Accept only the first trusted server verdict and aligned identifiers."""
    headers = msg.get_all("Authentication-Results", [])
    if not headers:
        return False
    clauses = [item.strip() for item in str(headers[0]).split(";")]
    if not clauses or len(clauses[0]) > 255 or not AUTH_SERVER_REGEX.fullmatch(clauses[0]):
        return False

    def aligned(mechanism, property_name, expected):
        result = re.compile(rf"^\s*{re.escape(mechanism)}\s*=\s*pass(?:\s|$)", re.I)
        property_value = re.compile(
            rf"\b{re.escape(property_name)}\s*=\s*{re.escape(expected)}(?:\s|$)", re.I
        )
        return any(result.search(item) and property_value.search(item) for item in clauses[1:])

    return (
        aligned("dkim", "header.d", DKIM_DOMAIN)
        and aligned("spf", "smtp.mailfrom", SPF_MAILFROM)
        and aligned("dmarc", "header.from", DMARC_DOMAIN)
    )


def _single_from_address(msg):
    headers = msg.get_all("From", [])
    if len(headers) != 1:
        return ""
    addresses = [address.lower() for _, address in getaddresses([str(headers[0])]) if address]
    return addresses[0] if len(addresses) == 1 else ""


def _message_id(msg):
    headers = msg.get_all("Message-ID", [])
    if len(headers) != 1:
        return ""
    value = str(headers[0]).strip()
    return value if re.fullmatch(r"<[^<>\s]{1,998}>", value) else ""


def _read_private_file(path, label, maximum_bytes=4096):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise PermissionError(f"{label} path must be a regular file")
        if hasattr(os, "getuid") and metadata.st_uid != os.getuid():
            raise PermissionError(f"{label} file must be owned by the service user")
        if stat.S_IMODE(metadata.st_mode) & 0o077:
            raise PermissionError(f"{label} file must not be accessible by group or others")
        if metadata.st_size > maximum_bytes:
            raise ValueError(f"{label} file is unexpectedly large")
        with os.fdopen(descriptor, encoding="utf-8") as handle:
            descriptor = None
            value = handle.read().rstrip("\r\n")
    finally:
        if descriptor is not None:
            os.close(descriptor)
    if not value:
        raise ValueError(f"{label} file is empty")
    return value


def _password():
    return _read_private_file(PASSWORD_FILE, "password")


def _command_secret():
    secret = _read_private_file(COMMAND_SECRET_FILE, "command secret", 256)
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", secret):
        raise ValueError("command secret must be 32-128 URL-safe characters")
    return secret


def _subject_without_secret(msg):
    subject = str(msg.get("Subject") or "").strip()
    if len(subject) > 998:
        return None
    reply_prefix = re.match(r"^((?:(?:re|fw|fwd)\s*:\s*)*)", subject, re.I).group(1)
    remainder = subject[len(reply_prefix):]
    prefix = f"[{_command_secret()}]"
    if len(remainder) < len(prefix) or not hmac.compare_digest(remainder[:len(prefix)], prefix):
        return None
    visible_subject = remainder[len(prefix):].lstrip()
    return f"{reply_prefix}{visible_subject}".strip()


def message_is_trusted(msg):
    return (
        _single_from_address(msg) == ALLOWED_SENDER
        and bool(_message_id(msg))
        and _subject_without_secret(msg) is not None
        and not bool((msg.get(BRIDGE_HEADER) or "").strip())
        and authentication_results_valid(msg)
    )


def _imap_connect():
    client = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=NET_TIMEOUT)
    client.login(ADDRESS, _password())
    client.select("INBOX", readonly=True)
    return client


def _fetch(client, uid, section):
    status, data = client.uid("fetch", uid, section)
    if status != "OK" or not data or data[0] is None:
        return None
    return data[0][1]


def _extract_text(msg):
    if msg.is_multipart():
        for content_type in ("text/plain", "text/html"):
            for part in msg.walk():
                if (
                    part.get_content_type() == content_type
                    and part.get_content_disposition() != "attachment"
                    and not part.get_filename()
                ):
                    return _cap_body(part.get_content())
        return ""
    return _cap_body(msg.get_content())


def _cap_body(text):
    encoded = text.encode("utf-8")
    if len(encoded) <= MAX_BODY_BYTES:
        return text
    return encoded[:MAX_BODY_BYTES].decode("utf-8", errors="ignore") + "\n[message truncated]"


def cmd_inbox():
    client = _imap_connect()
    try:
        status, data = client.uid("search", None, "ALL")
        uids = data[0].split() if status == "OK" and data and data[0] else []
        if len(uids) > MAX_INBOX_MESSAGES:
            raise RuntimeError(
                f"inbox contains {len(uids)} messages; archive mail or raise "
                "BRIDGE_MAX_INBOX_MESSAGES explicitly"
            )
        messages = []
        for raw_uid in uids:
            uid = raw_uid.decode()
            raw = _fetch(client, uid, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
            if raw:
                msg = message_from_bytes(raw, policy=policy.default)
                messages.append({
                    "uid": uid,
                    "message_id": _message_id(msg),
                })
        print(json.dumps(messages))
    finally:
        client.logout()


def _load_message(uid):
    client = _imap_connect()
    try:
        raw = _fetch(client, uid, "(BODY.PEEK[])")
        if raw is None:
            raise ValueError(f"message uid not found: {uid}")
        if len(raw) > MAX_MESSAGE_BYTES:
            raise ValueError("message exceeds BRIDGE_MAX_MESSAGE_BYTES")
        return message_from_bytes(raw, policy=policy.default)
    finally:
        client.logout()


def cmd_message(uid):
    msg = _load_message(uid)
    trusted = message_is_trusted(msg)
    print(json.dumps({
        "uid": uid,
        "message_id": _message_id(msg),
        "subject": _subject_without_secret(msg) if trusted else "",
        "trusted": trusted,
        "body": _extract_text(msg) if trusted else "",
    }))


def _signature_plain():
    lines = ["Regards,", "", SIGNATURE_NAME]
    if SIGNATURE_ORGANIZATION:
        lines.append(SIGNATURE_ORGANIZATION)
    lines.append(ADDRESS)
    return "\n".join(lines)


def _signature_html(cid):
    avatar = (
        f'<img src="cid:{cid}" width="64" height="64" alt="{html.escape(SIGNATURE_NAME)}" />'
        if cid else '<div style="width:64px;height:64px;border-radius:50%;background:#666"></div>'
    )
    organization = f"<div>{html.escape(SIGNATURE_ORGANIZATION)}</div>" if SIGNATURE_ORGANIZATION else ""
    return (
        '<table style="font-family:Arial,sans-serif"><tr><td>' + avatar + '</td><td style="padding-left:10px">'
        f'<div>Regards,</div><div><strong>{html.escape(SIGNATURE_NAME)}</strong></div>{organization}'
        f'<div><a href="mailto:{html.escape(ADDRESS)}">{html.escape(ADDRESS)}</a></div></td></tr></table>'
    )


def _icon_bytes():
    if ICON_PATH is None:
        return None
    metadata = ICON_PATH.lstat()
    if ICON_PATH.is_symlink() or not stat.S_ISREG(metadata.st_mode):
        raise ValueError("BRIDGE_ICON_PATH must be a regular, non-symlink PNG file")
    if ICON_PATH.suffix.lower() != ".png" or metadata.st_size > 1024 * 1024:
        raise ValueError("BRIDGE_ICON_PATH must be a PNG no larger than 1 MiB")
    data = ICON_PATH.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("BRIDGE_ICON_PATH does not contain a PNG image")
    return data


def build_reply(original, body):
    icon = _icon_bytes()
    cid = make_msgid(domain=MESSAGE_ID_DOMAIN)[1:-1] if icon else None
    original_id = _message_id(original)
    subject = (original.get("Subject") or "").strip()
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"
    reply = EmailMessage()
    reply["From"] = Address(display_name=SIGNATURE_NAME, addr_spec=ADDRESS)
    reply["To"] = Address(addr_spec=ALLOWED_SENDER)
    reply["Subject"] = subject
    reply["Date"] = formatdate(localtime=True)
    reply["Message-ID"] = make_msgid(domain=MESSAGE_ID_DOMAIN)
    reply[BRIDGE_HEADER] = "1"
    if original_id:
        reply["In-Reply-To"] = original_id
        references = (original.get("References") or "").strip()
        reply["References"] = f"{references} {original_id}".strip()
    plain = f"{body.rstrip()}\n\n-- \n{_signature_plain()}\n"
    escaped = html.escape(body.rstrip()).replace("\n", "<br>\n")
    reply.set_content(plain)
    reply.add_alternative(f"<div>{escaped}<br><br>{_signature_html(cid)}</div>", subtype="html")
    if icon:
        reply.get_payload()[1].add_related(icon, maintype="image", subtype="png", cid=f"<{cid}>", disposition="inline")
    return reply


def cmd_reply(uid, body_file):
    original = _load_message(uid)
    if not message_is_trusted(original):
        raise PermissionError("refusing reply: message is not trusted")
    body_path = Path(body_file)
    if body_path.stat().st_size > MAX_REPLY_BYTES:
        raise ValueError("reply body exceeds BRIDGE_MAX_REPLY_BYTES")
    reply = build_reply(original, body_path.read_text(encoding="utf-8"))
    with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=NET_TIMEOUT) as client:
        client.login(ADDRESS, _password())
        client.send_message(reply)
    print(json.dumps({"message_id": reply["Message-ID"]}))


def cmd_check():
    _password()
    _command_secret()
    _icon_bytes()
    print(json.dumps({"ok": True}))


def main(argv):
    if len(argv) < 2:
        raise ValueError("usage: mail_api.py check | inbox | message <uid> | reply <uid> <body_file>")
    if argv[1] == "inbox":
        cmd_inbox()
    elif argv[1] == "check" and len(argv) == 2:
        cmd_check()
    elif argv[1] == "message" and len(argv) == 3:
        cmd_message(argv[2])
    elif argv[1] == "reply" and len(argv) == 4:
        cmd_reply(argv[2], argv[3])
    else:
        raise ValueError("usage: mail_api.py check | inbox | message <uid> | reply <uid> <body_file>")


if __name__ == "__main__":
    try:
        main(sys.argv)
    except Exception as error:
        sys.stderr.write(f"mail_api.py: {error}\n")
        sys.exit(1)
