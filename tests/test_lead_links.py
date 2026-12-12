"""Linking what the connectors find: account numbers, "paid from" links and name variants."""

from __future__ import annotations

import os
import tempfile
import threading
import unittest
from pathlib import Path

os.environ.setdefault("TROVE_ENCODER", "hashing")

from trove_agent.agents.writer import Writer  # noqa: E402
from trove_agent.core.store import TroveService  # noqa: E402
from trove_agent.discovery import fake_provider as fp  # noqa: E402
from trove_agent.discovery.bootstrap import DiscoveryBootstrap, SignalExtractor, same_institution  # noqa: E402
from trove_agent.discovery.connectors import ConnectorHub  # noqa: E402
from trove_agent.services.graph import KnowledgeGraph  # noqa: E402
from trove_agent.services.legacy import LegacyService  # noqa: E402

STATEMENT = """HDFC Bank Statement of Account
Account No XX4821
05/11/26 NACH DR ICICIPRU MF SIP FOLIO 1029XXXX/45 5,000.00
07/11/26 SI SBI HOME LOAN EMI LOAN A/C XX3307 32,140.00
15/11/26 NACH DR LIC OF INDIA POLICY 7XXXX512 18,450.00
22/11/26 HDFC CARD XX7712 AUTOPAY 26,630.00
24/11/26 UPI SWIGGY ORDER 8812 642.00
"""


def holdings(signals: list[dict]) -> set[tuple]:
    return {(s["institution"], s["asset_type"], tuple(s["masked_refs"])) for s in signals}


class AttributionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.x = SignalExtractor()

    def test_each_number_goes_to_its_own_holding(self) -> None:
        signals, links = self.x.extract_all(STATEMENT, "statement")
        self.assertEqual(holdings(signals), {
            ("HDFC Bank", "bank_account", ("***4821",)),
            ("HDFC Bank", "liability", ("***7712",)),
            ("ICICI Prudential Mutual Fund", "investment", ("***XX45",)),
            ("State Bank of India", "liability", ("***3307",)),
            ("LIC", "insurance", ("***X512",)),
        })
        payees = {(l["to"]["institution"], l["to"]["asset_type"]) for l in links}
        self.assertEqual(payees, {("ICICI Prudential Mutual Fund", "investment"), ("LIC", "insurance"),
                                  ("State Bank of India", "liability"), ("HDFC Bank", "liability")})
        self.assertTrue(all(l["from"] == {"asset_type": "bank_account", "institution": "HDFC Bank",
                                          "ref": "***4821"} for l in links))

    def test_sms_debit_links_payer_and_payee(self) -> None:
        signals, links = self.x.extract_all(
            "Rs 5000 debited from A/c XX4321 towards LIC premium. Avl Bal 1000", "sms", None, "VM-HDFCBK")
        self.assertIn(("HDFC Bank", "bank_account", ("***4321",)), holdings(signals))
        self.assertIn(("LIC", "insurance", ()), holdings(signals))  # the bank's number is not LIC's
        self.assertEqual([(l["from"]["ref"], l["to"]["institution"]) for l in links], [("***4321", "LIC")])

    def test_card_and_loan_messages_are_liabilities(self) -> None:
        card, _ = self.x.extract_all("Rs 4,120.00 spent on HDFC Bank Card XX7712 at AMAZON", "s", None, "AX-HDFCBK")
        self.assertEqual(holdings(card), {("HDFC Bank", "liability", ("***7712",))})
        loan, _ = self.x.extract_all("EMI of Rs 32,140 for your home loan a/c XX3307 debited. -SBI", "s", None,
                                     "AD-SBIINB")
        self.assertEqual(holdings(loan), {("State Bank of India", "liability", ("***3307",))})

    def test_name_variants(self) -> None:
        self.assertTrue(same_institution("Sri Lakshmi Chits", "Sri Lakshmi Chit Fund"))
        self.assertTrue(same_institution("Muthoot Finance", "Muthoot Finance Ltd"))
        self.assertFalse(same_institution("HDFC Bank", "HDFC Life"))            # both on Trove's list
        self.assertFalse(same_institution("Karnataka Gramin Bank", "Karnataka Bank"))
        self.assertFalse(same_institution("Sri Lakshmi Chit", "Sri Laxmi Chit Fund"))  # close, no proof
        self.assertTrue(same_institution("Sri Lakshmi Chit", "Sri Laxmi Chit Fund", shared=True))


class LeadLinkTests(unittest.TestCase):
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
        self.service = TroveService(str(Path(self.tmp.name) / "l.db"), llm_agent=object(),
                                    assistant_agent=object())
        self.discovery = DiscoveryBootstrap(self.service, llm_factory=lambda: None)
        self.hub = ConnectorHub(self.service, self.discovery, llm_factory=lambda: None)
        self.case_id = self.service.create_case({"mode": "discovery", "subject_name": "Asha Rao",
                                                 "jurisdiction": "India"})["id"]

    def tearDown(self) -> None:
        fp.STORE.reset()
        for name in ("TROVE_VAULT_DIR", "TROVE_FAKE_PROVIDER_URL"):
            os.environ.pop(name, None)
        self.tmp.cleanup()

    def scan(self) -> dict:
        return self.hub.run(self.case_id, "fake_provider",
                            {"mailbox": fp.MAILBOX, "phone": fp.PHONE, "cloud": fp.MAILBOX})

    def lead(self, result: dict, institution: str, asset_type: str) -> dict:
        return next(l for l in result["leads"] if l["institution"] == institution
                    and l["asset_type"] == asset_type)

    def test_story_numbers_belong_to_the_right_leads(self) -> None:
        result = self.scan()
        expected = {("HDFC Bank", "bank_account"): ["***4821"], ("HDFC Bank", "liability"): ["***7712"],
                    ("LIC", "insurance"): ["***X512"], ("State Bank of India", "liability"): ["***3307"],
                    ("ICICI Prudential Mutual Fund", "investment"): ["***XX45"],
                    ("ICICI Bank", "bank_account"): ["***9012"], ("Star Health", "insurance"): ["***7781"],
                    ("NPS (National Pension System)", "pension"): ["***7788"]}
        for (institution, kind), refs in expected.items():
            self.assertEqual(self.lead(result, institution, kind)["masked_refs"], refs, institution)
        unnamed_refs = [r for l in result["leads"] if not l["institution"] for r in l["masked_refs"]]
        self.assertNotIn("***3307", unnamed_refs)  # merged into the SBI loan

    def test_paid_from_links(self) -> None:
        result = self.scan()
        payer = self.lead(result, "HDFC Bank", "bank_account")
        paid = {(p["institution"], p["asset_type"]) for p in payer["pays"]}
        self.assertTrue({("LIC", "insurance"), ("ICICI Prudential Mutual Fund", "investment"),
                         ("State Bank of India", "liability"), ("NPS (National Pension System)", "pension"),
                         ("HDFC Bank", "liability"), ("Zerodha", "investment")} <= paid, paid)
        lic = self.lead(result, "LIC", "insurance")
        self.assertEqual([(p["institution"], p["ref"]) for p in lic["paid_from"]], [("HDFC Bank", "***4821")])
        self.assertTrue(all(link["from"]["lead_id"] == payer["id"] for link in result["links"]))
        graph = KnowledgeGraph(self.service).build(self.case_id)
        self.assertGreaterEqual(sum(e["rel"] == "PAYS" for e in graph["edges"]), 6)

    def test_two_accounts_at_one_bank_are_two_leads(self) -> None:
        fp.STORE.add("sms", {"sender": "AX-HDFCBK",
                             "body": "Your Fixed Deposit account no. XX5555 with HDFC Bank is renewed."})
        result = self.scan()
        hdfc = [l["masked_refs"] for l in result["leads"]
                if l["institution"] == "HDFC Bank" and l["asset_type"] == "bank_account"]
        self.assertEqual(sorted(hdfc), [["***4821"], ["***5555"]])

    def test_name_variants_become_one_lead(self) -> None:
        for name in ("Sri Lakshmi Chit Fund", "Sri Lakshmi Chits"):
            self.discovery.record_scan(self.case_id, "sms_export", f"scan {name}", name, 1, [
                {"asset_type": "investment", "institution": name, "masked_refs": [],
                 "evidence": f"SMS from {name}"}])
        leads = [l for l in self.discovery.overview(self.case_id)["leads"] if l["asset_type"] == "investment"]
        self.assertEqual(len(leads), 1)
        self.assertEqual(leads[0]["source_count"], 2)
        self.assertTrue(any("named “Sri Lakshmi Chits”" in e for e in leads[0]["evidence"]))

    def test_letter_and_summary_use_the_links(self) -> None:
        result = self.scan()
        writer = Writer(self.service, LegacyService(self.service), self.discovery, llm_factory=lambda: None)
        letter = writer.letter(self.case_id, {"lead_id": self.lead(result, "LIC", "insurance")["id"]})["letter"]
        self.assertIn("***X512", letter)
        self.assertNotIn("***4821)", letter.split("paid from")[0])  # LIC's own number, not the bank's
        self.assertIn("paid from HDFC Bank account ***4821", letter)
        summary = writer.summary(self.case_id, {})["summary"]
        self.assertIn("HDFC Bank ***4821 pays for", summary)


if __name__ == "__main__":
    unittest.main()
