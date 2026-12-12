"""Discovery connectors (Trove.txt mechanisms 2-4).

Implemented, working connectors:

* ``imap``   any mailbox over IMAPS (Gmail / Outlook.com / Yahoo / Zoho / ISP)
             using an app password. Read-only: the folder is opened with
             ``readonly=True`` and messages are fetched with BODY.PEEK so
             nothing is marked as read. Headers are fetched first; only
             messages whose sender/subject look financial are downloaded.
             The password is used for this one scan and never stored.
* ``folder`` device / USB / NAS scan of a directory mounted under
             ``TROVE_IMPORT_ROOT`` (path traversal blocked, size-limited).

Every connector yields ``(descriptor, text, hint)`` items into the same
extraction pipeline as uploaded exports, so raw content is never stored.
OAuth connectors (Gmail API, Microsoft Graph, Google Drive, Dropbox) plug in
the same way; they need an OAuth client registered by the operator.
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import imaplib
import os
import re
import ssl
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

from trove_agent.discovery.bootstrap import INSTITUTION_PATTERNS, CUE_PATTERNS, DiscoveryBootstrap, _message_text, _norm
from trove_agent.core.store import TroveService, ValidationError

MAX_IMAP_MESSAGES = 500
MAX_FOLDER_FILES = 2000
MAX_FOLDER_FILE_BYTES = 3 * 1024 * 1024
TEXT_SUFFIXES = {".txt", ".csv", ".eml", ".json", ".pdf"}
FINANCIAL_HINT = re.compile(
    r"statement|premium|policy|folio|account|deposit|dividend|contract note|pension|"
    r"provident|insurance|invest|demat|loan|emi|credit card|tax|portfolio|nav|sip|wallet",
    re.IGNORECASE)

KNOWN_IMAP_HOSTS = {
    "gmail.com": "imap.gmail.com", "googlemail.com": "imap.gmail.com",
    "outlook.com": "outlook.office365.com", "hotmail.com": "outlook.office365.com",
    "live.com": "outlook.office365.com", "yahoo.com": "imap.mail.yahoo.com",
    "yahoo.co.in": "imap.mail.yahoo.com", "icloud.com": "imap.mail.me.com",
    "zoho.com": "imap.zoho.com",
}


def looks_financial(header_text: str) -> bool:
    haystack = _norm(header_text)
    return bool(FINANCIAL_HINT.search(header_text)
                or any(p.search(haystack) for _, _, p in INSTITUTION_PATTERNS)
                or any(p.search(haystack) for p in CUE_PATTERNS.values()))


class ImapConnector:
    id = "imap"
    source_type = "email_export"

    def __init__(self, factory: Callable[..., Any] | None = None) -> None:
        self._factory = factory or (lambda host, port: imaplib.IMAP4_SSL(
            host, port, ssl_context=ssl.create_default_context(), timeout=30))

    def scan(self, params: dict[str, Any]) -> tuple[str, Iterator[tuple[str, str, str]]]:
        username = params.get("username")
        password = params.get("app_password")
        if not isinstance(username, str) or "@" not in username:
            raise ValidationError("username (the mailbox email address) is required")
        if not isinstance(password, str) or not password:
            raise ValidationError("app_password is required (never your normal password)")
        host = params.get("host") or KNOWN_IMAP_HOSTS.get(username.split("@")[-1].casefold())
        if not isinstance(host, str) or not re.fullmatch(r"[A-Za-z0-9.-]{3,253}", host):
            raise ValidationError("host is required for this email provider (e.g. imap.example.com)")
        port = int(params.get("port") or 993)
        folder = str(params.get("folder") or "INBOX")
        days = max(1, min(int(params.get("since_days") or 730), 3650))
        limit = max(1, min(int(params.get("max_messages") or MAX_IMAP_MESSAGES), MAX_IMAP_MESSAGES))
        since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%d-%b-%Y")

        client = self._factory(host, port)
        try:
            client.login(username, password)
        except imaplib.IMAP4.error as exc:
            raise ValidationError("Mailbox sign-in failed. Use an app password and enable IMAP.") from exc
        status, _ = client.select(f'"{folder}"', readonly=True)
        if status != "OK":
            client.logout()
            raise ValidationError(f"Folder {folder!r} not found")
        status, data = client.search(None, "SINCE", since)
        ids = data[0].split()[-limit * 4:] if status == "OK" and data and data[0] else []
        label = f"IMAP {username.split('@')[-1]} {folder} since {since}"

        def items() -> Iterator[tuple[str, str, str]]:
            try:
                picked = 0
                for message_id in reversed(ids):
                    if picked >= limit:
                        break
                    status, header = client.fetch(message_id, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                    if status != "OK" or not header or not isinstance(header[0], tuple):
                        continue
                    header_text = header[0][1].decode("utf-8", "replace")
                    if not looks_financial(header_text):
                        continue  # data minimisation: skip personal mail entirely
                    status, full = client.fetch(message_id, "(BODY.PEEK[])")
                    if status != "OK" or not full or not isinstance(full[0], tuple):
                        continue
                    picked += 1
                    message = email.message_from_bytes(full[0][1], policy=email.policy.compat32)
                    sender = str(message.get("From", ""))[:120]
                    subject = str(message.get("Subject", ""))[:120]
                    body, attachments = _message_text(message)
                    domain = re.search(r"@([A-Za-z0-9.-]+)", sender)
                    yield (f"Email from {domain.group(1) if domain else sender[:40]} · "
                           f"{str(message.get('Date', ''))[:16]} · “{subject[:70]}”",
                           body, f"{sender} {subject} {' '.join(attachments)}")
            finally:
                try:
                    client.logout()
                except Exception:
                    pass

        return label, items()


class FolderConnector:
    id = "folder"
    source_type = "cloud_export"

    def __init__(self, service: TroveService) -> None:
        self.service = service

    @staticmethod
    def root() -> Path:
        root = os.getenv("TROVE_IMPORT_ROOT")
        if not root:
            raise ValidationError("Folder scanning is disabled: set TROVE_IMPORT_ROOT on the server")
        return Path(root).resolve()

    def scan(self, params: dict[str, Any]) -> tuple[str, Iterator[tuple[str, str, str]]]:
        root = self.root()
        relative = str(params.get("path") or ".")
        target = (root / relative).resolve()
        if target != root and root not in target.parents:
            raise ValidationError("Path must stay inside the import root")
        if not target.is_dir():
            raise ValidationError("Folder not found under the import root")

        def items() -> Iterator[tuple[str, str, str]]:
            count = 0
            for path in sorted(target.rglob("*")):
                if count >= MAX_FOLDER_FILES:
                    break
                if path.is_symlink() or not path.is_file():
                    continue  # never follow links out of the root
                count += 1
                rel = path.relative_to(root).as_posix()
                text = ""
                if path.suffix.lower() in TEXT_SUFFIXES and path.stat().st_size <= MAX_FOLDER_FILE_BYTES:
                    try:
                        text = self.service._document_text(path.name, "", path.read_bytes())
                    except Exception:
                        text = ""
                yield (f"Device file {rel[-90:]}", text, f"file:{rel}")

        return f"Folder {relative}", items()


class FakeProviderConnector:
    """Development connector for the fake mail + SMS + cloud API (discovery/fake_provider.py).

    Mail is screened on sender, subject and attachment names first; only
    promising messages are opened, and then their PDF and text attachments
    are read too. Drive files are downloaded unless they are photos or media.
    Every item goes through ``relevance`` and only relevant ones reach the
    extraction pipeline. Skipped items are counted by reason; their content is
    never kept.
    """

    id = "fake_provider"
    READABLE = ("application/pdf", "text/plain")

    @staticmethod
    def base_url() -> str:
        from trove_agent.discovery.fake_provider import DEFAULT_PORT

        return (os.getenv("TROVE_FAKE_PROVIDER_URL")
                or f"http://127.0.0.1:{DEFAULT_PORT}").rstrip("/")

    @staticmethod
    def available() -> bool:
        from trove_agent import config

        return not config.current().production

    def _fetch(self, path: str) -> bytes:
        import urllib.error
        import urllib.request

        from trove_agent.core.store import IntegrationError
        from trove_agent.discovery.fake_provider import token

        request = urllib.request.Request(self.base_url() + path,
                                         headers={"Authorization": f"Bearer {token()}"})
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                return response.read(8 * 1024 * 1024)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise ValidationError("The fake provider has no mailbox, phone or drive with that address") from exc
            raise IntegrationError(f"Fake provider returned HTTP {exc.code}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise IntegrationError(
                f"Fake provider is not running at {self.base_url()}. "
                "Start it with: python -m trove_agent fake-provider") from exc

    def _get(self, path: str) -> dict[str, Any]:
        import json

        return json.loads(self._fetch(path))

    def _pages(self, path: str, key: str = "messages") -> Iterator[dict[str, Any]]:
        offset: int | None = 0
        while offset is not None:
            page = self._get(f"{path}?offset={offset}&limit=100")
            yield from page.get(key, [])
            offset = page.get("next_offset")

    @staticmethod
    def _text_of(name: str, mime: str, raw: bytes) -> str | None:
        """Text of a PDF or text file, or None if it cannot be read."""
        from trove_agent.core.store import TroveService

        try:
            return TroveService._document_text(name if "." in name else name + ".txt", mime, raw)
        except ValidationError:
            return None

    @staticmethod
    def _skip(stats: dict[str, Any], reason: str) -> None:
        stats["skipped"][reason] = stats["skipped"].get(reason, 0) + 1

    def scans(self, params: dict[str, Any], ai: Any = None
              ) -> list[tuple[str, str, Iterator[tuple[Any, ...]], dict[str, Any]]]:
        """One scan per channel. ``ai`` is an optional ``AiReviewer`` (consent given)."""
        import base64
        from urllib.parse import quote

        from trove_agent.agents.llm_tasks import IMAGE_MIME
        from trove_agent.discovery import relevance

        if not self.available():
            raise ValidationError("The fake provider connector is for development only")
        mailbox = str(params.get("mailbox") or "").strip()
        phone = re.sub(r"[^\d+]", "", str(params.get("phone") or ""))
        cloud = str(params.get("cloud") or "").strip()
        if not mailbox and not phone and not cloud:
            raise ValidationError("Give a mailbox address, a phone number, a cloud drive, or any mix")
        for address in (mailbox, cloud):
            if address and ("@" not in address or len(address) > 254):
                raise ValidationError("mailbox and cloud drive must be email addresses")
        scans = []

        def judged(verdict: Any, text: str, context: str, descriptor: str,
                   stats: dict[str, Any]) -> list[dict[str, Any]] | None:
            """None = drop the item; a list = keep it, with any extra AI signals."""
            if not verdict.relevant:
                extra = ai.second_look(verdict, text, context, descriptor, stats) if ai else None
                if not extra:
                    self._skip(stats, verdict.reason)
                    return None
                return extra
            return ai.name_institutions(text, context, descriptor, stats) if ai else []

        if mailbox:
            path = f"/v1/mail/{quote(mailbox)}/messages"
            self._get(f"{path}?limit=1")  # fail fast on a wrong address or a stopped provider
            stats: dict[str, Any] = {"listed": 0, "opened": 0, "relevant": 0, "attachments_read": 0,
                                     "skipped": {}}

            def mail_items(path: str = path, stats: dict[str, Any] = stats
                           ) -> Iterator[tuple[Any, ...]]:
                for header in self._pages(path):
                    stats["listed"] += 1
                    names = header.get("attachments", [])
                    verdict = relevance.screen_header(header["from"], header["subject"], names)
                    if not verdict.relevant:
                        self._skip(stats, verdict.reason)
                        continue
                    stats["opened"] += 1
                    message_path = f"{path}/{quote(header['id'])}"
                    full = self._get(message_path)
                    texts = [full["body"]]
                    for attachment in full.get("attachments", []):
                        picture = ai is not None and attachment["mime"] in IMAGE_MIME
                        if attachment["mime"] not in self.READABLE and not picture:
                            continue
                        blob = self._get(f"{message_path}/attachments/{quote(attachment['id'])}")
                        raw = base64.b64decode(blob["data_base64"])
                        if picture:
                            text = ai.read_picture(attachment["filename"], attachment["mime"], raw, stats)
                            label = f"[Picture {attachment['filename']}, read by AI]"
                        else:
                            text = self._text_of(attachment["filename"], attachment["mime"], raw)
                            label = f"[Attachment {attachment['filename']}]"
                        if text:
                            stats["attachments_read"] += 1
                            texts.append(f"{label}\n{text}")
                    combined = "\n\n".join(texts)
                    domain = re.search(r"@([A-Za-z0-9.-]+)", full["from"])
                    clip = f" · {len(names)} attachment{'s' if len(names) != 1 else ''}" if names else ""
                    descriptor = (f"Email from {domain.group(1) if domain else full['from'][:40]} · "
                                  f"{full['date'][:10]} · “{full['subject'][:70]}”{clip}")
                    verdict = relevance.classify_message(full["from"], full["subject"], combined, names)
                    extra = judged(verdict, combined, f"Email. Subject: {full['subject']}", descriptor,
                                   stats)
                    if extra is None:
                        continue
                    stats["relevant"] += 1
                    yield (descriptor, f"{full['subject']}\n{combined}",
                           f"{full['from']} {full['subject']} {' '.join(names)}", extra)

            scans.append(("email_export", f"Fake provider mail {mailbox}", mail_items(), stats))

        if phone:
            path = f"/v1/sms/{quote(phone)}/messages"
            self._get(f"{path}?limit=1")
            sms_stats: dict[str, Any] = {"listed": 0, "opened": 0, "relevant": 0, "skipped": {}}

            def sms_items(path: str = path, stats: dict[str, Any] = sms_stats
                          ) -> Iterator[tuple[Any, ...]]:
                for sms in self._pages(path):
                    stats["listed"] += 1
                    stats["opened"] += 1
                    descriptor = f"SMS from {sms['sender'][:40]} · {sms['date'][:10]}"
                    verdict = relevance.classify(sms["sender"], "", sms["body"])
                    extra = judged(verdict, sms["body"], f"SMS from sender ID {sms['sender'][:20]}",
                                   descriptor, stats)
                    if extra is None:
                        continue
                    stats["relevant"] += 1
                    yield (descriptor, sms["body"], sms["sender"], extra)

            scans.append(("sms_export", f"Fake provider SMS {phone[-4:].rjust(len(phone), '•')}",
                          sms_items(), sms_stats))

        if cloud:
            path = f"/v1/cloud/{quote(cloud)}/files"
            self._get(f"{path}?limit=1")
            cloud_stats: dict[str, Any] = {"listed": 0, "opened": 0, "relevant": 0, "skipped": {}}

            def file_items(path: str = path, stats: dict[str, Any] = cloud_stats
                           ) -> Iterator[tuple[Any, ...]]:
                for entry in self._pages(path, "files"):
                    stats["listed"] += 1
                    full_path = f"{entry['folder']}/{entry['name']}"
                    descriptor = f"Cloud file {full_path[:90]} · {entry['modified']}"
                    readable = entry["mime"] in self.READABLE
                    picture = (ai is not None and entry["mime"] in IMAGE_MIME
                               and ai.picture_worth_reading(entry["name"]))
                    text = None
                    if readable or picture:
                        stats["opened"] += 1
                        raw = self._fetch(f"{path}/{quote(entry['id'])}/content")
                        text = (self._text_of(entry["name"], entry["mime"], raw) if readable
                                else ai.read_picture(entry["name"], entry["mime"], raw, stats))
                    if text is None:
                        if relevance.WILL_FILE_PATTERN.search(entry["name"]):
                            stats["relevant"] += 1  # a scanned will: keep the name even unread
                            yield (descriptor, "", full_path, [])
                        else:
                            self._skip(stats, relevance.UNREADABLE if readable else relevance.MEDIA)
                        continue
                    verdict = relevance.classify_file(entry["folder"], entry["name"], text)
                    extra = judged(verdict, text, f"Cloud file {full_path[:90]}", descriptor, stats)
                    if extra is None:
                        continue
                    stats["relevant"] += 1
                    yield (descriptor, text, full_path, extra)

            scans.append(("cloud_export", f"Fake provider cloud drive {cloud}", file_items(),
                          cloud_stats))
        return scans


class ConnectorHub:
    def __init__(self, service: TroveService, discovery: DiscoveryBootstrap,
                 imap_factory: Callable[..., Any] | None = None,
                 llm_factory: Callable[[], Any] | None = None) -> None:
        from trove_agent.agents.llm_tasks import LlmTasks

        self.service = service
        self.discovery = discovery
        self.llm_factory = llm_factory or LlmTasks.from_env
        self.connectors: dict[str, Any] = {"imap": ImapConnector(imap_factory),
                                           "folder": FolderConnector(service),
                                           "fake_provider": FakeProviderConnector()}

    def catalog(self) -> list[dict[str, Any]]:
        folder_enabled = bool(os.getenv("TROVE_IMPORT_ROOT"))
        return [
            {"id": "imap", "name": "Email mailbox (IMAP)", "status": "available",
             "providers": sorted(set(KNOWN_IMAP_HOSTS.values())),
             "needs": ["username", "app_password", "host (optional for known providers)"],
             "stores_credentials": False},
            {"id": "folder", "name": "Device / USB / NAS folder",
             "status": "available" if folder_enabled else "disabled (set TROVE_IMPORT_ROOT)",
             "needs": ["path relative to import root"], "stores_credentials": False},
            {"id": "fake_provider", "name": "Fake mail + SMS + cloud provider (development)",
             "status": "available" if FakeProviderConnector.available() else "disabled in production",
             "needs": ["mailbox, phone and/or cloud drive", "python -m trove_agent fake-provider running"],
             "stores_credentials": False},
            {"id": "gmail_api", "name": "Gmail API (OAuth)", "status": "planned",
             "needs": ["Google OAuth client"]},
            {"id": "microsoft_graph", "name": "Outlook / OneDrive (Microsoft Graph)",
             "status": "planned", "needs": ["Entra ID app registration"]},
            {"id": "google_drive", "name": "Google Drive (OAuth)", "status": "planned",
             "needs": ["Google OAuth client"]},
        ]

    def run(self, case_id: str, connector_id: str, params: dict[str, Any]) -> dict[str, Any]:
        connector = self.connectors.get(connector_id)
        if connector is None:
            raise ValidationError(f"Unknown or unavailable connector: {connector_id}")
        if hasattr(connector, "scans"):  # several channels in one run, each its own source
            from trove_agent.agents.llm_tasks import consent_given
            from trove_agent.discovery.ai_review import AiReviewer

            ai, ai_note = None, None
            if consent_given(params):
                tasks = self.llm_factory()
                if tasks is None:
                    ai_note = "MISTRAL_API_KEY is not set, so only the rules were used."
                else:
                    ai = AiReviewer(tasks, (self.service.get_case(case_id)["subject_name"],))
            result: dict[str, Any] = {}
            relevance_filter: dict[str, Any] = {}
            signals = 0
            for source_type, label, items, stats in connector.scans(params, ai=ai):
                digest = hashlib.sha256(
                    f"{connector_id}:{label}:{datetime.now(timezone.utc).date()}".encode()).hexdigest()
                result = self.discovery.scan_items(case_id, source_type, label, items, digest)
                signals += result["scan"]["signals_found"]
                channel = {"email_export": "mail", "sms_export": "sms"}.get(source_type, "cloud")
                relevance_filter[channel] = stats
            result["scan"] = {
                "items_scanned": sum(s["relevant"] for s in relevance_filter.values()),
                "signals_found": signals}
            result["relevance_filter"] = relevance_filter
            result["connector"] = connector_id
            result["ai"] = ai.summary() if ai else {"used": False, **({"note": ai_note} if ai_note else {})}
            if ai:
                with self.service._connect() as db:
                    self.service._audit(db, case_id, "discovery.ai_review", {
                        "provider": "mistral", "calls": ai.calls, "errors": ai.errors,
                        "redacted": True, "raw_text_stored": False})
            return result
        label, items = connector.scan(params)
        digest = hashlib.sha256(
            f"{connector_id}:{label}:{datetime.now(timezone.utc).date()}".encode()).hexdigest()
        result = self.discovery.scan_items(case_id, connector.source_type, label, items, digest)
        result["connector"] = connector_id
        return result
