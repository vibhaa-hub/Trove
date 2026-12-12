"""Fake mail + SMS + cloud provider API, the relevance filter, and the connector that uses both."""

from __future__ import annotations

import base64
import dataclasses
import io
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

os.environ.setdefault("TROVE_ENCODER", "hashing")

from pypdf import PdfReader  # noqa: E402

from trove_agent import config  # noqa: E402
from trove_agent.core.store import IntegrationError, TroveService, ValidationError  # noqa: E402
from trove_agent.discovery import fake_provider as fp  # noqa: E402
from trove_agent.discovery import relevance  # noqa: E402
from trove_agent.discovery.bootstrap import DiscoveryBootstrap  # noqa: E402
from trove_agent.discovery.connectors import ConnectorHub  # noqa: E402
from trove_agent.discovery.fake_docs import document_pdf, png  # noqa: E402

AUTH = f"Bearer {fp.DEFAULT_TOKEN}"
MAIL_BASE = f"/v1/mail/{fp.MAILBOX}/messages"
SMS_BASE = f"/v1/sms/{fp.PHONE}/messages"
FILES_BASE = f"/v1/cloud/{fp.MAILBOX}/files"
COUNTS = {"mail": (len(fp.MAIL), 13), "sms": (len(fp.SMS), 12), "cloud": (len(fp.FILES), 11)}


def pdf_text(data: bytes) -> str:
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data), strict=True).pages)


class FakeDocumentTests(unittest.TestCase):
    def test_generated_pdf_is_valid_and_readable(self) -> None:
        data = document_pdf("Test Bank", "Branch", (0.1, 0.2, 0.5), "Statement",
                            fields=[("Account No", "XX1234")],
                            table=(["A", "B"], [["1", "2"]] * 80, [1, 1]))
        text = pdf_text(data)
        self.assertIn("XX1234", text)
        self.assertIn("Page 2 of", text)  # long tables break onto a new page

    def test_every_fixture_pdf_parses_and_says_specimen(self) -> None:
        pdfs = [base64.b64decode(f["data_base64"]) for f in fp.FILES if f["mime"] == "application/pdf"]
        pdfs += [base64.b64decode(a["data_base64"]) for m in fp.MAIL for a in m["attachments"]
                 if a["mime"] == "application/pdf"]
        self.assertGreater(len(pdfs), 20)
        for data in pdfs:
            self.assertTrue(pdf_text(data).strip())
        # emails and the bank-style documents all carry the specimen notice
        self.assertTrue(all("SPECIMEN" in m["body"] for m in fp.MAIL if m["html"]))

    def test_png_is_a_real_png(self) -> None:
        data = png(20, 10, (0, 0, 0), (1, 1, 1), sun=True)
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(int.from_bytes(data[16:20], "big"), 20)


class RelevanceFilterTests(unittest.TestCase):
    def mail_verdict(self, item: dict) -> relevance.Verdict:
        names = [a["filename"] for a in item["attachments"]]
        verdict = relevance.screen_header(item["from"], item["subject"], names)
        if not verdict.relevant:
            return verdict
        text = item["body"] + "".join(pdf_text(base64.b64decode(a["data_base64"]))
                                      for a in item["attachments"] if a["mime"] == "application/pdf")
        return relevance.classify_message(item["from"], item["subject"], text, names)

    def by_id(self, item_id: str) -> relevance.Verdict:
        if item_id.startswith("m"):
            return self.mail_verdict(next(m for m in fp.MAIL if m["id"] == item_id))
        sms = next(s for s in fp.SMS if s["id"] == item_id)
        return relevance.classify(sms["sender"], "", sms["body"])

    def test_storyline_is_classified_exactly(self) -> None:
        wrong = [m["id"] for m in fp.MAIL if self.mail_verdict(m).relevant != (m["id"] in fp.EXPECTED_RELEVANT)]
        wrong += [s["id"] for s in fp.SMS
                  if relevance.classify(s["sender"], "", s["body"]).relevant != (s["id"] in fp.EXPECTED_RELEVANT)]
        for f in fp.FILES:
            if f["mime"].startswith("image/"):
                kept = False
            else:
                raw = base64.b64decode(f["data_base64"])
                text = pdf_text(raw) if f["mime"] == "application/pdf" else raw.decode()
                kept = relevance.classify_file(f["folder"], f["name"], text).relevant
            if kept != (f["id"] in fp.EXPECTED_RELEVANT):
                wrong.append(f["id"])
        self.assertEqual(wrong, [])

    def test_finance_looking_noise_is_rejected_for_the_right_reason(self) -> None:
        self.assertEqual(self.by_id("s13").reason, relevance.ONE_TIME_CODE)  # OTP from a real bank
        self.assertEqual(self.by_id("m14").reason, relevance.ONE_TIME_CODE)
        self.assertEqual(self.by_id("m16").reason, relevance.PHISHING)       # look-alike bank domain
        self.assertEqual(self.by_id("m24").reason, relevance.PHISHING)       # tax refund scam
        self.assertEqual(self.by_id("s16").reason, relevance.PHISHING)       # KYC + link
        self.assertEqual(self.by_id("m15").reason, relevance.MARKETING)      # loan offer from a real bank
        self.assertEqual(self.by_id("m21").reason, relevance.NO_OWNERSHIP)   # job ad naming Groww

    def test_detail_only_in_the_attachment_is_found(self) -> None:
        m03 = next(m for m in fp.MAIL if m["id"] == "m03")
        self.assertIsNone(relevance.ACCOUNT_PATTERN.search(m03["body"]))  # body says "attached"
        self.assertTrue(self.mail_verdict(m03).relevant)                  # the CAS PDF has the folios

    def test_attachment_name_opens_a_personal_looking_email(self) -> None:
        self.assertEqual(relevance.screen_header("Nisha <n@mail.example>", "Papers").reason,
                         relevance.NOT_OPENED)
        self.assertTrue(relevance.screen_header("Nisha <n@mail.example>", "Papers",
                                                ["Plot118_Khata_Certificate.pdf"]).relevant)
        self.assertTrue(self.by_id("m12").relevant)

    def test_will_is_kept_but_a_will_in_a_scam_is_not(self) -> None:
        self.assertEqual(self.by_id("m11").reason, "will_or_testament")
        scam = relevance.classify_message("x@prize.example", "You have won",
                                          "Congratulations, you have won a lottery", ["will.pdf"])
        self.assertEqual(scam.reason, relevance.PHISHING)

    def test_security_footer_is_not_mistaken_for_a_code(self) -> None:
        self.assertTrue(relevance.classify(
            "alerts@hdfcbank.example", "Statement",
            "Statement for A/c XX4821. We never ask for your OTP or password.").relevant)


class ProviderApiTests(unittest.TestCase):
    def test_requires_token_but_health_is_open(self) -> None:
        self.assertEqual(fp.route("GET", "/health", "")[0], 200)
        self.assertEqual(fp.route("GET", "/v1/accounts", "")[0], 401)
        self.assertEqual(fp.route("GET", "/v1/accounts", "Bearer wrong")[0], 401)

    def test_browser_friendly_root_and_query_token(self) -> None:
        status, index = fp.route("GET", "/", "")
        self.assertEqual(status, 200)
        self.assertNotIn("messages", index)
        self.assertEqual(fp.route("GET", index["try_in_browser"]["sms"], "")[0], 200)

    def test_mail_list_has_headers_and_attachment_names_only(self) -> None:
        status, page = fp.route("GET", f"{MAIL_BASE}?limit=10", AUTH)
        self.assertEqual(status, 200)
        self.assertEqual((len(page["messages"]), page["total"], page["next_offset"]), (10, len(fp.MAIL), 10))
        first = page["messages"][0]
        self.assertNotIn("body", first)
        self.assertNotIn("html", first)
        dates = [m["date"] for m in page["messages"]]
        self.assertEqual(dates, sorted(dates, reverse=True))

    def test_message_and_attachment(self) -> None:
        status, message = fp.route("GET", f"{MAIL_BASE}/m03", AUTH)
        self.assertEqual(status, 200)
        self.assertIn("<table", message["html"])
        self.assertNotIn("data_base64", json.dumps(message))  # attachment bytes not inline
        attachment = message["attachments"][0]
        status, blob = fp.route("GET", f"{MAIL_BASE}/m03/attachments/{attachment['id']}", AUTH)
        self.assertEqual(status, 200)
        self.assertIn("1029XXXX/45", pdf_text(base64.b64decode(blob["data_base64"])))
        self.assertEqual(fp.route("GET", f"{MAIL_BASE}/m03/attachments/a9", AUTH)[0], 404)

    def test_cloud_listing_and_content(self) -> None:
        status, page = fp.route("GET", FILES_BASE, AUTH)
        self.assertEqual((status, page["total"]), (200, len(fp.FILES)))
        self.assertNotIn("data_base64", page["files"][0])
        status, raw = fp.route("GET", f"{FILES_BASE}/c07/content", AUTH)
        self.assertEqual(status, 200)
        self.assertIsInstance(raw, fp.Raw)
        self.assertEqual(raw.mime, "application/pdf")
        self.assertIn("executor", pdf_text(raw.body))
        self.assertEqual(fp.route("GET", "/v1/cloud/other@mail.example/files", AUTH)[0], 404)

    def test_unknown_accounts_and_methods(self) -> None:
        self.assertEqual(fp.route("GET", "/v1/mail/someone@else.example/messages", AUTH)[0], 404)
        self.assertEqual(fp.route("GET", "/v1/sms/+15550000000/messages", AUTH)[0], 404)
        self.assertEqual(fp.route("POST", "/v1/accounts", AUTH)[0], 405)
        self.assertEqual(fp.route("GET", f"{SMS_BASE}?limit=x", AUTH)[0], 400)

    def test_answer_key_is_never_served(self) -> None:
        _, page = fp.route("GET", f"{SMS_BASE}?limit=100", AUTH)
        self.assertNotIn("relevant", json.dumps(page))

    def test_refuses_non_loopback(self) -> None:
        with self.assertRaises(ValueError):
            fp.make_server("0.0.0.0", 0)


class ProviderWriteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "added.json")
        self.store = fp.Store(self.path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def call(self, method: str, path: str, data: dict | None = None) -> tuple[int, dict]:
        body = json.dumps(data).encode() if data is not None else b""
        return fp.route(method, path, AUTH, body, store=self.store)  # type: ignore[return-value]

    def test_add_view_delete_and_persist(self) -> None:
        status, created = self.call("POST", SMS_BASE, {"sender": "VM-SBIBNK", "body": "FD A/c XX9911 renewed."})
        self.assertEqual(status, 201)
        self.assertTrue(created["id"].startswith("u"))
        self.assertEqual(self.call("GET", f"{SMS_BASE}?limit=100")[1]["total"], len(fp.SMS) + 1)
        self.assertEqual(fp.Store(self.path).added["sms"][0]["body"], "FD A/c XX9911 renewed.")
        self.assertEqual(self.call("DELETE", f"{SMS_BASE}/{created['id']}")[0], 200)
        self.assertEqual(self.call("DELETE", f"{SMS_BASE}/s01")[0], 403)
        self.assertEqual(fp.Store(self.path).added["sms"], [])

    def test_mail_with_pdf_attachment_and_uploaded_file(self) -> None:
        pdf = document_pdf("SBI", "x", (0, 0, 0), "FD receipt", fields=[("Deposit account no", "XX5050")])
        encoded = base64.b64encode(pdf).decode()
        status, created = self.call("POST", MAIL_BASE, {
            "from": "SBI <fd@sbi.example>", "subject": "FD receipt", "body": "Attached.",
            "attachments": [{"filename": "FD.pdf", "data_base64": encoded}]})
        self.assertEqual(status, 201)
        _, blob = self.call("GET", f"{MAIL_BASE}/{created['id']}/attachments/a1")
        self.assertEqual(base64.b64decode(blob["data_base64"]), pdf)
        status, upload = self.call("POST", FILES_BASE, {"folder": "Bank", "name": "FD.pdf", "data_base64": encoded})
        self.assertEqual(status, 201)
        _, raw = fp.route("GET", f"{FILES_BASE}/{upload['id']}/content", AUTH, store=self.store)
        self.assertEqual(raw.body, pdf)  # type: ignore[union-attr]

    def test_validation_and_reset(self) -> None:
        self.assertEqual(self.call("POST", FILES_BASE, {"name": "a.txt"})[0], 400)            # no content
        self.assertEqual(self.call("POST", FILES_BASE, {"name": "../x.txt", "content": "x"})[0], 400)
        self.assertEqual(self.call("POST", FILES_BASE, {"name": "page.html", "content": "x"})[0], 400)
        self.assertEqual(self.call("POST", FILES_BASE, {"name": "a.pdf", "data_base64": "%%%"})[0], 400)
        self.assertEqual(self.call("POST", FILES_BASE, {"name": "a.txt", "content": "x",
                                                        "date": "yesterday"})[0], 400)
        self.assertEqual(self.call("POST", MAIL_BASE, {"from": "a"})[0], 400)
        self.assertEqual(fp.route("POST", FILES_BASE, AUTH, b"not json", store=self.store)[0], 400)
        self.assertEqual(self.call("POST", FILES_BASE, {"name": "a.txt", "content": "hello"})[0], 201)
        self.assertEqual(self.call("POST", "/v1/reset")[0], 200)
        self.assertEqual(self.store.added["files"], [])

    def test_writes_need_the_token(self) -> None:
        status, _ = fp.route("POST", SMS_BASE, "", json.dumps({"sender": "X", "body": "y"}).encode(),
                             store=self.store)
        self.assertEqual(status, 401)


class FakeProviderConnectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = fp.make_server("127.0.0.1", 0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["TROVE_VAULT_DIR"] = str(Path(self.tmp.name) / "vault")
        os.environ["TROVE_FAKE_PROVIDER_URL"] = f"http://127.0.0.1:{self.server.server_port}"
        self.service = TroveService(str(Path(self.tmp.name) / "f.db"), llm_agent=object(),
                                    assistant_agent=object())
        self.hub = ConnectorHub(self.service, DiscoveryBootstrap(self.service))
        self.case_id = self.service.create_case({"mode": "discovery", "subject_name": "Asha Rao",
                                                 "jurisdiction": "India"})["id"]

    def tearDown(self) -> None:
        fp.STORE.reset()
        for name in ("TROVE_VAULT_DIR", "TROVE_FAKE_PROVIDER_URL"):
            os.environ.pop(name, None)
        self.tmp.cleanup()

    def test_scans_all_three_channels(self) -> None:
        result = self.hub.run(self.case_id, "fake_provider",
                              {"mailbox": fp.MAILBOX, "phone": "+91 98000 00001", "cloud": fp.MAILBOX})
        filters = result["relevance_filter"]
        for channel, (listed, kept) in COUNTS.items():
            self.assertEqual((filters[channel]["listed"], filters[channel]["relevant"]), (listed, kept), channel)
            self.assertEqual(sum(filters[channel]["skipped"].values()), listed - kept, channel)
        mail = filters["mail"]
        self.assertLess(mail["opened"], mail["listed"])         # personal mail never downloaded
        self.assertGreaterEqual(mail["attachments_read"], 10)   # statements read from PDFs
        self.assertEqual(filters["cloud"]["skipped"].get(relevance.MEDIA), 3)  # photos and a scan, not opened
        self.assertEqual(result["scan"]["items_scanned"], sum(k for _, k in COUNTS.values()))
        institutions = {lead["institution"] for lead in result["leads"]}
        for expected in ("HDFC Bank", "LIC", "Zerodha", "EPFO (provident fund)", "CoinDCX",
                         "CAMS (mutual fund registrar)", "Star Health", "ICICI Bank"):
            self.assertIn(expected, institutions)
        self.assertEqual({s["source_type"] for s in result["sources"]},
                         {"email_export", "sms_export", "cloud_export"})
        dump = json.dumps(result)
        for secret in ("482913", "731905", "rasam", "kyc-verify"):
            self.assertNotIn(secret, dump.casefold())  # skipped items leave no trace

    def test_items_added_in_the_browser_are_scanned(self) -> None:
        fp.STORE.add("sms", {"sender": "VM-SBIBNK", "body": "Your SBI FD A/c XX9911 is renewed."})
        fp.STORE.add("sms", {"sender": "VM-SBIBNK", "body": "OTP 771204 for login. Do not share."})
        pdf = document_pdf("SBI", "x", (0, 0, 0), "PPF passbook", fields=[("PPF account no", "XX6060")])
        fp.STORE.add("files", {"folder": "Bank", "name": "PPF_Passbook.pdf",
                               "data_base64": base64.b64encode(pdf).decode()})
        result = self.hub.run(self.case_id, "fake_provider", {"phone": fp.PHONE, "cloud": fp.MAILBOX})
        sms, cloud = result["relevance_filter"]["sms"], result["relevance_filter"]["cloud"]
        self.assertEqual((sms["listed"], sms["relevant"]), (COUNTS["sms"][0] + 2, COUNTS["sms"][1] + 1))
        self.assertEqual(cloud["relevant"], COUNTS["cloud"][1] + 1)
        self.assertNotIn("771204", json.dumps(result))

    def test_browser_page_is_served(self) -> None:
        with urlopen(f"http://127.0.0.1:{self.server.server_port}/ui", timeout=5) as response:
            page = response.read().decode()
        self.assertIn("Drive", page)
        self.assertIn(json.dumps(fp.DEFAULT_TOKEN), page)

    def test_file_content_is_served_inert(self) -> None:
        request = Request(f"http://127.0.0.1:{self.server.server_port}{FILES_BASE}/c14/content",
                          headers={"Authorization": AUTH})
        with urlopen(request, timeout=5) as response:
            self.assertEqual(response.headers["Content-Security-Policy"], "sandbox")
            self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
            self.assertIn(b"Rasam", response.read())

    def test_one_channel_only(self) -> None:
        result = self.hub.run(self.case_id, "fake_provider", {"phone": fp.PHONE})
        self.assertEqual(list(result["relevance_filter"]), ["sms"])

    def test_errors_are_clear(self) -> None:
        with self.assertRaises(ValidationError):
            self.hub.run(self.case_id, "fake_provider", {})
        with self.assertRaises(ValidationError):
            self.hub.run(self.case_id, "fake_provider", {"mailbox": "nobody@mail.example"})
        os.environ["TROVE_FAKE_PROVIDER_URL"] = "http://127.0.0.1:9"  # nothing listens here
        with self.assertRaises(IntegrationError):
            self.hub.run(self.case_id, "fake_provider", {"mailbox": fp.MAILBOX})

    def test_disabled_in_production(self) -> None:
        previous = config.current()
        config.set_current(dataclasses.replace(previous, env="production"))
        try:
            with self.assertRaises(ValidationError):
                self.hub.run(self.case_id, "fake_provider", {"mailbox": fp.MAILBOX})
            entry = next(c for c in self.hub.catalog() if c["id"] == "fake_provider")
            self.assertNotEqual(entry["status"], "available")
        finally:
            config.set_current(previous)

    def test_real_http_round_trip(self) -> None:
        request = Request(f"http://127.0.0.1:{self.server.server_port}/v1/accounts",
                          headers={"Authorization": AUTH})
        with urlopen(request, timeout=5) as response:
            self.assertEqual(json.loads(response.read())["mailboxes"], [fp.MAILBOX])
        with self.assertRaises(HTTPError) as caught:
            urlopen(f"http://127.0.0.1:{self.server.server_port}/v1/accounts", timeout=5)
        self.assertEqual(caught.exception.code, 401)


if __name__ == "__main__":
    unittest.main()
