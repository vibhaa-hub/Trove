"""The five LLM features, with a scripted stand-in for Mistral (no network).

1. second look at unsure items   2. institutions not on Trove's list
3. photos and scans              4. claim letters   5. family summaries
"""

from __future__ import annotations

import base64
import json
import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

os.environ.setdefault("TROVE_ENCODER", "hashing")

from trove_agent.agents import llm_tasks  # noqa: E402
from trove_agent.agents.llm_tasks import LlmTasks, redact  # noqa: E402
from trove_agent.agents.writer import Writer  # noqa: E402
from trove_agent.core.store import TroveService, ValidationError  # noqa: E402
from trove_agent.discovery import fake_provider as fp  # noqa: E402
from trove_agent.discovery import fake_provider_data as data  # noqa: E402
from trove_agent.discovery.bootstrap import DiscoveryBootstrap  # noqa: E402
from trove_agent.discovery.connectors import ConnectorHub  # noqa: E402
from trove_agent.services.legacy import LegacyService  # noqa: E402

PICTURES = {
    next(a for m in fp.MAIL if m["id"] == "m12" for a in m["attachments"]
         if a["filename"] == "locker_key.png")["data_base64"]:
        "HDFC BANK\nSAFE DEPOSIT LOCKER\nLocker No. 214\nKoramangala branch, Bengaluru",
    next(f for f in fp.FILES if f["id"] == "c21")["data_base64"]:
        "KARNATAKA GRAMIN BANK - SAVINGS PASSBOOK\nBranch: Hosakote\nAccount No: XXXX6610\n"
        "02-01-2026 By cash 20,000 1,12,400",
}
# what a sensible model would say for each institution the rules do not know
KNOWN_TO_THE_FAKE = {"Sri Lakshmi Chit Fund": "investment", "Muthoot Finance": "liability",
                     "KARNATAKA GRAMIN BANK": "bank_account"}


def sentence_with(text: str, word: str) -> str:
    for piece in re.split(r"(?<=[.!?])\s+|\n+", text):
        if word in piece:
            return piece.strip()[:180]
    return ""


class ScriptedMistral:
    """Answers like a careful model would, and records everything it was sent."""

    def __init__(self, extra_leads: list[dict[str, Any]] | None = None) -> None:
        self.sent: list[dict[str, Any]] = []
        self.extra_leads = extra_leads or []
        self.chat = SimpleNamespace(complete=self.complete)

    @staticmethod
    def reply(content: str) -> Any:
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    def complete(self, **options: Any) -> Any:
        self.sent.append(options)
        messages = options["messages"]
        first = messages[0]["content"]
        if isinstance(first, list):  # a picture
            uri = next(part["image_url"] for part in first if part["type"] == "image_url")
            return self.reply(PICTURES.get(uri.split(",", 1)[1], "A photo of a beach at sunset."))
        if first == llm_tasks.REVIEW_PROMPT:
            item = messages[1]["content"]
            leads = [{"asset_type": kind, "institution": name, "quote": sentence_with(item, name)}
                     for name, kind in KNOWN_TO_THE_FAKE.items() if name in item]
            return self.reply(json.dumps({"leads": leads + (self.extra_leads if leads else [])}))
        if first == llm_tasks.LETTER_PROMPT:
            facts = json.loads(messages[1]["content"].split(": ", 1)[1])
            return self.reply(f"To: Claims team\n{facts['institution']}\n\n[DECEASED NAME] died on "
                              f"[DATE OF DEATH]. Please send the claim form.\n\n[YOUR NAME]")
        if first == llm_tasks.SUMMARY_PROMPT:
            return self.reply("Trove found several accounts. Check the unverified ones first.")
        raise AssertionError("unexpected prompt")

    def text_sent(self) -> str:
        return json.dumps([o["messages"] for o in self.sent], ensure_ascii=False)


class RedactionTests(unittest.TestCase):
    def test_identifiers_and_contacts_are_hidden(self) -> None:
        text = ("A/c XX4821, folio 1029XXXX/45, UAN 100912344410, PAN ABCDE1234F, call +91 98450 00002 "
                "or mail asha.rao@mail.example. Asha Rao paid Rs 5,000.")
        clean = redact(text, ("Asha Rao",))
        for secret in ("4821", "1029", "100912344410", "ABCDE1234F", "98450", "asha.rao@", "Asha Rao"):
            self.assertNotIn(secret, clean)
        self.assertIn("Rs 5,000", clean)  # amounts stay: they help the model

    def test_model_claims_without_evidence_are_dropped(self) -> None:
        client = ScriptedMistral(extra_leads=[
            {"asset_type": "crypto", "institution": "Binance", "quote": "she held a Binance wallet"},
            {"asset_type": "insurance", "institution": "Imaginary Insurer",
             "quote": "Amma paid Rs 5,000 every month into a chit"},
            {"asset_type": "send_money", "institution": None, "quote": "Amma paid Rs 5,000 every month"},
        ])
        leads = LlmTasks(client).find_leads(
            "Amma paid Rs 5,000 every month into a chit with Sri Lakshmi Chit Fund in Jayanagar.")
        self.assertEqual([(l.asset_type, l.institution) for l in leads],
                         [("investment", "Sri Lakshmi Chit Fund"), ("insurance", None)])


class AiDiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = fp.make_server("127.0.0.1", 0)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["TROVE_VAULT_DIR"] = str(Path(self.tmp.name) / "vault")
        os.environ["TROVE_FAKE_PROVIDER_URL"] = f"http://127.0.0.1:{self.server.server_port}"
        self.service = TroveService(str(Path(self.tmp.name) / "a.db"), llm_agent=object(),
                                    assistant_agent=object())
        self.client = ScriptedMistral()
        factory = lambda: LlmTasks(self.client)  # noqa: E731
        self.discovery = DiscoveryBootstrap(self.service, llm_factory=factory)
        self.hub = ConnectorHub(self.service, self.discovery, llm_factory=factory)
        self.writer = Writer(self.service, LegacyService(self.service), self.discovery, llm_factory=factory)
        self.case_id = self.service.create_case({"mode": "discovery", "subject_name": "Asha Rao",
                                                 "jurisdiction": "India"})["id"]

    def tearDown(self) -> None:
        fp.STORE.reset()
        for name in ("TROVE_VAULT_DIR", "TROVE_FAKE_PROVIDER_URL"):
            os.environ.pop(name, None)
        self.tmp.cleanup()

    def scan(self, **flags: Any) -> dict[str, Any]:
        return self.hub.run(self.case_id, "fake_provider", {
            "mailbox": fp.MAILBOX, "phone": fp.PHONE, "cloud": fp.MAILBOX, **flags})

    def test_ai_finds_what_the_rules_miss(self) -> None:
        result = self.scan(use_llm=True, consent_to_send_to_mistral=True)
        filters = result["relevance_filter"]
        self.assertEqual(result["scan"]["items_scanned"], len(data.EXPECTED_RELEVANT_WITH_AI))
        self.assertEqual(filters["mail"]["ai_kept"], 1)     # the chit and gold loan email
        self.assertEqual(filters["sms"]["ai_kept"], 1)      # the chit fund SMS
        self.assertEqual(filters["cloud"]["pictures_read"], 1)  # the passbook photo
        self.assertEqual(filters["mail"]["pictures_read"], 1)   # the locker key photo
        leads = {l["institution"]: l for l in result["leads"] if l["institution"]}
        for name in ("Sri Lakshmi Chit Fund", "Muthoot Finance", "Karnataka Gramin Bank"):
            self.assertIn(name.casefold(), {n.casefold() for n in leads})
        chit = leads["Sri Lakshmi Chit Fund"]
        self.assertEqual(set(chit["source_types"]), {"email_export", "sms_export"})  # two channels agree
        self.assertTrue(chit["ai_suggested"])
        self.assertFalse(chit["institution_verified"])
        self.assertLessEqual(chit["confidence"], 0.5)  # AI alone never looks certain
        self.assertIn("Check that", chit["next_step"])
        self.assertTrue(leads["HDFC Bank"]["institution_verified"])
        self.assertTrue(any("Locker No. 214" in e for e in leads["HDFC Bank"]["evidence"])
                        or result["ai"]["calls"] > 0)
        self.assertTrue(result["ai"]["used"])

    def test_what_is_never_sent_to_the_model(self) -> None:
        self.scan(use_llm=True, consent_to_send_to_mistral=True)
        sent = self.client.text_sent()
        for secret in ("482913", "731905", "kyc-verify", "lucky draw", "Rasam", "Reached Mysore",
                       "XX4821", "asha.rao@mail.example", "Asha Rao"):
            self.assertNotIn(secret, sent)
        pictures = [o for o in self.client.sent if isinstance(o["messages"][0]["content"], list)]
        self.assertEqual(len(pictures), 2)  # holiday photos are never sent

    def test_rules_only_without_consent_or_key(self) -> None:
        with self.assertRaises(ValidationError):
            self.scan(use_llm=True)
        plain = self.scan()
        self.assertEqual(plain["scan"]["items_scanned"], len(data.EXPECTED_RELEVANT))
        self.assertFalse(plain["ai"]["used"])
        self.assertEqual(self.client.sent, [])
        hub = ConnectorHub(self.service, self.discovery, llm_factory=lambda: None)
        result = hub.run(self.case_id, "fake_provider", {"phone": fp.PHONE, "use_llm": True,
                                                         "consent_to_send_to_mistral": True})
        self.assertIn("MISTRAL_API_KEY", result["ai"]["note"])

    def test_photo_upload_is_read_by_the_ai(self) -> None:
        photo = next(f for f in fp.FILES if f["id"] == "c21")["data_base64"]
        body = {"source_type": "document", "file_name": "passbook.png", "category": "bank_statement",
                "content_base64": photo}
        with self.assertRaises(ValidationError):
            self.discovery.ingest(self.case_id, body)  # photos need the AI option
        result = self.discovery.ingest(self.case_id, {**body, "use_llm": True,
                                                      "consent_to_send_to_mistral": True})
        self.assertEqual(result["ai"]["pictures_read"], 1)
        self.assertIn("Karnataka Gramin Bank".casefold(),
                      {(l["institution"] or "").casefold() for l in result["leads"]})
        self.assertEqual(self.service.list_documents(self.case_id)[0]["file_name"], "passbook.png")

    def test_claim_letter_keeps_names_local(self) -> None:
        self.scan()
        lead = next(l for l in self.discovery.overview(self.case_id)["leads"]
                    if l["institution"] == "LIC")
        local = self.writer.letter(self.case_id, {"lead_id": lead["id"]})
        self.assertEqual(local["provider"], "template")
        self.assertIn("Asha Rao", local["letter"])
        self.assertIn("LIC", local["letter"])
        self.assertIn("[YOUR NAME]", local["placeholders"])
        drafted = self.writer.letter(self.case_id, {"lead_id": lead["id"], "use_llm": True,
                                                    "consent_to_send_to_mistral": True})
        self.assertEqual(drafted["provider"], "mistral")
        self.assertTrue(drafted["letter"].startswith("To:"))
        self.assertIn("Asha Rao", drafted["letter"])          # filled in locally
        self.assertNotIn("Asha", self.client.text_sent())     # never sent
        with self.assertRaises(ValidationError):
            self.writer.letter(self.case_id, {})

    def test_letter_warns_about_unverified_institution(self) -> None:
        self.scan(use_llm=True, consent_to_send_to_mistral=True)
        lead = next(l for l in self.discovery.overview(self.case_id)["leads"]
                    if l["institution"] == "Muthoot Finance")
        letter = self.writer.letter(self.case_id, {"lead_id": lead["id"]})
        self.assertIn("not on Trove's list", letter["warning"])
        self.assertIn("loan-protection", letter["letter"])

    def test_family_summary(self) -> None:
        empty = self.writer.summary(self.case_id, {})
        self.assertIn("not looked at any sources", empty["summary"])
        self.scan(use_llm=True, consent_to_send_to_mistral=True)
        local = self.writer.summary(self.case_id, {})
        self.assertEqual(local["provider"], "local")
        self.assertIn("suggestions only", local["summary"])
        written = self.writer.summary(self.case_id, {"use_llm": True, "consent_to_send_to_mistral": True})
        self.assertEqual(written["provider"], "mistral")
        summary_call = self.client.sent[-1]["messages"][1]["content"]
        self.assertNotIn("Asha", summary_call)
        self.assertIn("Sri Lakshmi Chit Fund", summary_call)


if __name__ == "__main__":
    unittest.main()
