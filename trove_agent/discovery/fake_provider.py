"""Fake mail + SMS + cloud drive provider: a local HTTP API for one fictional person.

Run it next to Trove in development:

    python -m trove_agent fake-provider            # http://127.0.0.1:8025/ui

It plays three services for Asha Rao (see ``fake_provider_data.py`` for the
story): a mail provider in the style of Gmail or Outlook (list headers, fetch a
message, fetch an attachment), an SMS store, and a cloud drive (list files,
fetch metadata, download content). Her assets show up across all three, mixed
with the noise a real account has. Trove's ``fake_provider`` connector must
pick out only the relevant items (see ``discovery/relevance.py``).

Open ``/ui`` in a browser to read the mail (HTML and attachments), the SMS and
the drive (PDFs and photos), and to add or delete your own test items.

API (JSON unless stated; ``Authorization: Bearer <token>``, or ``?access_token=``):

    GET  /health
    GET  /v1/accounts
    GET  /v1/mail/{address}/messages?offset=&limit=           headers, newest first
    GET  /v1/mail/{address}/messages/{id}                     message + attachment list
    GET  /v1/mail/{address}/messages/{id}/attachments/{aid}   {filename, mime, size, data_base64}
    GET  /v1/sms/{phone}/messages[/{id}]
    GET  /v1/cloud/{address}/files?offset=&limit=             metadata, newest first
    GET  /v1/cloud/{address}/files/{id}                       metadata
    GET  /v1/cloud/{address}/files/{id}/content               the raw file bytes
    POST a list address with JSON to add an item; DELETE .../{id} removes an item
    you added; POST /v1/reset removes everything you added.

Everything is fictional; ``EXPECTED_RELEVANT`` is the answer key for tests
and is never served.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import json
import os
import re
import threading
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, NamedTuple
from urllib.parse import parse_qs, quote, unquote, urlparse

from trove_agent.discovery import fake_provider_data as data
from trove_agent.discovery.fake_provider_data import EXPECTED_RELEVANT, MAILBOX, PHONE  # noqa: F401

DEFAULT_PORT = 8025
DEFAULT_TOKEN = "fake-provider-dev-token"
DEFAULT_DATA_FILE = os.path.join(".trove-local", "fake-provider-added.json")
MAX_PAGE = 100
MAX_TEXT = 20_000
MAX_FILE = 3 * 1024 * 1024
ALLOWED_MIME = {".pdf": "application/pdf", ".txt": "text/plain", ".png": "image/png",
                ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}

# built once: PDFs and pictures are generated in memory
MAIL = data.build_mail()
SMS = data.build_sms()
FILES = data.build_files()


def token() -> str:
    return os.getenv("TROVE_FAKE_PROVIDER_TOKEN") or DEFAULT_TOKEN


class Raw(NamedTuple):
    """A non-JSON reply (file content)."""
    body: bytes
    mime: str
    filename: str


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _size(b64: str) -> int:
    return len(b64) * 3 // 4 - b64[-2:].count("=")


def _decode_file(item: dict[str, Any], name_key: str) -> tuple[str, str, str]:
    """Validate an uploaded file: returns (name, mime, data_base64)."""
    name = item.get(name_key, "")
    if not isinstance(name, str) or not name.strip() or len(name) > 200:
        raise ValueError(f"{name_key} is required (at most 200 characters)")
    name = name.strip()
    if "/" in name or "\\" in name or name.startswith("."):
        raise ValueError(f"{name_key} must be a plain file name")
    mime = ALLOWED_MIME.get(os.path.splitext(name)[1].casefold())
    if not mime:
        raise ValueError("files must be .pdf, .txt, .png or .jpg")
    encoded = item.get("data_base64")
    if isinstance(encoded, str) and encoded:
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("data_base64 is not valid base64") from exc
    elif isinstance(item.get("content"), str) and item["content"].strip() and mime == "text/plain":
        raw = item["content"].encode("utf-8")
    else:
        raise ValueError("give data_base64 (or content, for a .txt file)")
    if not raw or len(raw) > MAX_FILE:
        raise ValueError("a file must be between 1 byte and 3 MB")
    return name, mime, base64.b64encode(raw).decode("ascii")


class Store:
    """Fixtures plus anything a developer adds from the browser page.

    Added items get ids starting with ``u`` and, when a data file is set,
    survive restarts. Fixtures cannot be deleted; reset() removes additions.
    """

    KINDS = ("mail", "sms", "files")

    def __init__(self, path: str | None = None) -> None:
        self.path = path
        self.lock = threading.Lock()
        self.added: dict[str, list[dict[str, Any]]] = {k: [] for k in self.KINDS}
        if path and os.path.exists(path):
            with open(path, encoding="utf-8") as handle:
                saved = json.load(handle)
            for kind in self.KINDS:
                self.added[kind] = [x for x in saved.get(kind, []) if isinstance(x, dict) and "id" in x]

    def _save(self) -> None:
        if not self.path:
            return
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(self.added, handle)

    def items(self, kind: str) -> list[dict[str, Any]]:
        fixtures = {"mail": MAIL, "sms": SMS, "files": FILES}[kind]
        with self.lock:
            return fixtures + list(self.added[kind])

    def add(self, kind: str, item: dict[str, Any]) -> dict[str, Any]:
        def text(key: str, limit: int, required: bool = True) -> str:
            value = item.get(key, "")
            if not isinstance(value, str) or (required and not value.strip()):
                raise ValueError(f"{key} is required")
            if len(value) > limit:
                raise ValueError(f"{key} must not exceed {limit} characters")
            return value.strip()

        when = text("date", 40, required=False)
        if not when:
            when = _now()
        elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", when):
            when += "T09:00:00+05:30"
        elif not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)?", when):
            raise ValueError("date must look like 2026-12-31 or 2026-12-31T09:30:00+05:30")
        new_id = f"u{kind[0]}{uuid.uuid4().hex[:8]}"
        if kind == "mail":
            attachments = item.get("attachments") or []
            if not isinstance(attachments, list) or len(attachments) > 5:
                raise ValueError("attachments must be a list of at most 5 files")
            stored = []
            for number, attachment in enumerate(attachments, 1):
                if not isinstance(attachment, dict):
                    raise ValueError("each attachment must be an object")
                name, mime, encoded = _decode_file(attachment, "filename")
                stored.append({"id": f"a{number}", "filename": name, "mime": mime, "data_base64": encoded})
            record = {"id": new_id, "from": text("from", 200), "to": f"Asha Rao <{MAILBOX}>",
                      "date": when, "subject": text("subject", 300), "body": text("body", MAX_TEXT),
                      "html": "", "attachments": stored}
        elif kind == "sms":
            record = {"id": new_id, "sender": text("sender", 40), "date": when, "body": text("body", 2000)}
        else:
            name, mime, encoded = _decode_file(item, "name")
            record = {"id": new_id, "folder": text("folder", 200, required=False).strip("/") or "Uploads",
                      "name": name, "mime": mime, "modified": when[:10], "data_base64": encoded}
        with self.lock:
            self.added[kind].append(record)
            self._save()
        return record

    def delete(self, kind: str, item_id: str) -> bool:
        with self.lock:
            before = len(self.added[kind])
            self.added[kind] = [x for x in self.added[kind] if x["id"] != item_id]
            if len(self.added[kind]) == before:
                return False
            self._save()
            return True

    def reset(self) -> None:
        with self.lock:
            self.added = {k: [] for k in self.KINDS}
            self._save()


STORE = Store()


# ------------------------------------------------------------------ views
def _mail_header(item: dict[str, Any]) -> dict[str, Any]:
    snippet = re.sub(r"\s+", " ", item["body"])[:140]
    return {"id": item["id"], "from": item["from"], "date": item["date"], "subject": item["subject"],
            "snippet": snippet, "attachments": [a["filename"] for a in item["attachments"]]}


def _mail_full(item: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in item.items() if k != "attachments"}
    out["attachments"] = [{"id": a["id"], "filename": a["filename"], "mime": a["mime"],
                           "size": _size(a["data_base64"])} for a in item["attachments"]]
    return out


def _file_entry(item: dict[str, Any]) -> dict[str, Any]:
    return {"id": item["id"], "folder": item["folder"], "name": item["name"], "mime": item["mime"],
            "modified": item["modified"], "size": _size(item["data_base64"])}


def _page(items: list[dict[str, Any]], query: dict[str, list[str]], key: str = "messages") -> dict[str, Any]:
    try:
        offset = max(0, int(query.get("offset", ["0"])[0]))
        limit = max(1, min(int(query.get("limit", ["50"])[0]), MAX_PAGE))
    except ValueError as exc:
        raise ValueError("offset and limit must be integers") from exc
    chunk = items[offset:offset + limit]
    following = offset + limit
    return {key: chunk, "total": len(items),
            "next_offset": following if following < len(items) else None}


def _newest_first(items: list[dict[str, Any]], field: str = "date") -> list[dict[str, Any]]:
    return sorted(items, key=lambda m: (m[field], m["id"]), reverse=True)


def _browser_links(base: str = "") -> dict[str, str]:
    key = f"access_token={quote(token())}"
    return {"page": f"{base}/ui",
            "accounts": f"{base}/v1/accounts?{key}",
            "mail": f"{base}/v1/mail/{MAILBOX}/messages?{key}",
            "one_mail": f"{base}/v1/mail/{MAILBOX}/messages/m01?{key}",
            "sms": f"{base}/v1/sms/{quote(PHONE)}/messages?{key}",
            "cloud": f"{base}/v1/cloud/{MAILBOX}/files?{key}"}


def route(method: str, raw_path: str, auth_header: str, body: bytes = b"",
          store: Store | None = None) -> tuple[int, dict[str, Any] | Raw]:
    """Pure request handler, so tests can call it without sockets."""
    store = store or STORE
    parsed = urlparse(raw_path)
    path = parsed.path.rstrip("/")
    query = parse_qs(parsed.query)
    if method == "GET" and path == "/health":
        return 200, {"status": "ok", "service": "trove-fake-provider", "fictional": True}
    if method == "GET" and path == "":
        return 200, {"service": "trove-fake-provider (fictional data)",
                     "open_in_browser": "/ui",
                     "auth": "send 'Authorization: Bearer <token>', or add ?access_token=<token>",
                     "try_in_browser": _browser_links()}
    supplied = auth_header or f"Bearer {query.get('access_token', [''])[0]}"
    if not hmac.compare_digest(supplied.encode(), f"Bearer {token()}".encode()):
        return 401, {"error": "missing or wrong token",
                     "help": "open /ui to look around, or add ?access_token=<token> to the address"}
    parts = [unquote(p) for p in path.strip("/").split("/")]
    try:
        payload: dict[str, Any] = {}
        if method == "POST" and body:
            try:
                payload = json.loads(body)
            except ValueError as exc:
                raise ValueError("body must be JSON") from exc
            if not isinstance(payload, dict):
                raise ValueError("body must be a JSON object")
        if parts == ["v1", "accounts"]:
            if method != "GET":
                return 405, {"error": "method not allowed here"}
            return 200, {"mailboxes": [MAILBOX], "phones": [PHONE], "cloud_drives": [MAILBOX],
                         "fictional": True}
        if parts == ["v1", "reset"]:
            if method != "POST":
                return 405, {"error": "method not allowed here"}
            store.reset()
            return 200, {"status": "added items removed"}
        kind = {"mail": "mail", "sms": "sms", "cloud": "files"}.get(parts[1] if len(parts) > 1 else "")
        collection = {"mail": "messages", "sms": "messages", "files": "files"}.get(kind or "")
        if parts[0] != "v1" or not kind or len(parts) < 4 or parts[3] != collection:
            return 404, {"error": "route not found"}
        owner = parts[2]
        if kind == "sms":
            if re.sub(r"[^\d+]", "", owner) != PHONE:
                return 404, {"error": "phone not found"}
        elif owner.casefold() != MAILBOX:
            return 404, {"error": "mailbox not found" if kind == "mail" else "cloud drive not found"}
        items = store.items(kind)
        if len(parts) == 4:
            if method == "GET":
                if kind == "mail":
                    return 200, _page([_mail_header(m) for m in _newest_first(items)], query)
                if kind == "sms":
                    return 200, _page(_newest_first(items), query)
                return 200, _page([_file_entry(f) for f in _newest_first(items, "modified")],
                                  query, key="files")
            if method == "POST":
                return 201, {"id": store.add(kind, payload)["id"]}
            return 405, {"error": "method not allowed here"}
        found = next((x for x in items if x["id"] == parts[4]), None)
        if len(parts) == 5:
            if method == "GET":
                if not found:
                    return 404, {"error": "not found"}
                return 200, (_mail_full(found) if kind == "mail"
                             else _file_entry(found) if kind == "files" else found)
            if method == "DELETE":
                if not parts[4].startswith("u"):
                    return 403, {"error": "built-in items cannot be deleted; only items you added"}
                return (200, {"deleted": parts[4]}) if store.delete(kind, parts[4]) \
                    else (404, {"error": "not found"})
            return 405, {"error": "method not allowed here"}
        if method != "GET":
            return 405, {"error": "method not allowed here"}
        if not found:
            return 404, {"error": "not found"}
        if kind == "mail" and len(parts) == 7 and parts[5] == "attachments":
            attachment = next((a for a in found["attachments"] if a["id"] == parts[6]), None)
            if not attachment:
                return 404, {"error": "attachment not found"}
            return 200, {"filename": attachment["filename"], "mime": attachment["mime"],
                         "size": _size(attachment["data_base64"]),
                         "data_base64": attachment["data_base64"]}
        if kind == "files" and len(parts) == 6 and parts[5] == "content":
            return 200, Raw(base64.b64decode(found["data_base64"]), found["mime"], found["name"])
        return 404, {"error": "route not found"}
    except ValueError as exc:
        return 400, {"error": str(exc)}


# ----------------------------------------------------------------- server
def ui_page() -> bytes:
    from trove_agent.discovery.fake_provider_ui import UI_PAGE

    return UI_PAGE.replace("__TOKEN__", json.dumps(token())).encode("utf-8")


class _Handler(BaseHTTPRequestHandler):
    server_version = "TroveFakeProvider"
    MAX_BODY = 20 * 1024 * 1024  # five 3 MB attachments, base64-encoded

    def _send(self, status: int, body: bytes, content_type: str,
              extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _reply(self) -> None:
        path = urlparse(self.path).path.rstrip("/")
        if self.command == "GET" and (path == "/ui" or (
                path == "" and "text/html" in self.headers.get("Accept", ""))):
            self._send(200, ui_page(), "text/html; charset=utf-8")
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length > self.MAX_BODY:
            status, payload = 413, {"error": "body too large"}
        else:
            body = self.rfile.read(length) if length else b""
            status, payload = route(self.command, self.path,
                                    self.headers.get("Authorization", ""), body)
        if isinstance(payload, Raw):
            # uploaded bytes are served inert: no sniffing, no scripts
            self._send(status, payload.body, payload.mime,
                       {"Content-Disposition": f"inline; filename*=UTF-8''{quote(payload.filename)}",
                        "Content-Security-Policy": "sandbox"})
            return
        self._send(status, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _reply

    def log_message(self, format: str, *args: Any) -> None:
        pass


def make_server(host: str = "127.0.0.1", port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("The fake provider is a development fixture and only listens on loopback")
    server = ThreadingHTTPServer((host, port), _Handler)
    server.daemon_threads = True
    return server


def run(host: str = "127.0.0.1", port: int = DEFAULT_PORT) -> None:
    global STORE
    STORE = Store(os.getenv("TROVE_FAKE_PROVIDER_DATA") or DEFAULT_DATA_FILE)
    server = make_server(host, port)
    base = f"http://{host}:{server.server_port}"
    added = sum(len(v) for v in STORE.added.values())
    print(f"Fake mail + SMS + cloud provider at {base} "
          f"({len(MAIL)} emails, {len(SMS)} SMS, {len(FILES)} cloud files, {added} added by you; "
          "all fictional)")
    print(f"  mailbox {MAILBOX}   phone {PHONE}   token {token()}")
    print(f"\n  >> Open {base}/ui to read the mail, SMS and cloud drive, and add your own items.\n")
    print("  Raw API links:")
    for name, link in _browser_links(base).items():
        if name != "page":
            print(f"    {name:9} {link}")
    print(f"  Items you add are saved in {STORE.path}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping fake provider")
    finally:
        server.server_close()
