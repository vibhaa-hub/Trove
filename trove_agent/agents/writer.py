"""Drafts that a person reviews and sends themselves: claim letters and family summaries.

Both work without an LLM (a template and a plain summary from case data).
With consent and ``MISTRAL_API_KEY``, Mistral writes a better first draft from
minimised facts only: institution, asset type, masked reference, country rules
and counts. Names and dates never leave Trove: the model writes placeholders
such as ``[DECEASED NAME]`` and Trove fills them in locally afterwards.
Trove never sends a letter.
"""

from __future__ import annotations

import re
from typing import Any, Callable

from trove_agent.agents.llm_tasks import LlmTasks, consent_given
from trove_agent.core.store import NotFoundError, TroveService, ValidationError
from trove_agent.discovery.bootstrap import CATEGORIES, DiscoveryBootstrap
from trove_agent.services.legacy import LegacyService

PLACEHOLDER = re.compile(r"\[[A-Z][A-Z ]{2,40}\]")
LETTER_DISCLAIMER = ("Draft only. Check every line, fill in the placeholders, and send it yourself. "
                     "Trove does not send letters. Not legal advice.")
SUMMARY_DISCLAIMER = "Not legal, tax, investment or financial advice."


def _category(asset_type: str) -> str:
    return CATEGORIES.get(asset_type, asset_type.replace("_", " ")).split(" (")[0].lower()


class Writer:
    def __init__(self, service: TroveService, legacy: LegacyService, discovery: DiscoveryBootstrap,
                 llm_factory: Callable[[], LlmTasks | None] | None = None) -> None:
        self.service, self.legacy, self.discovery = service, legacy, discovery
        self.llm_factory = llm_factory or LlmTasks.from_env

    def _tasks(self, data: dict[str, Any]) -> tuple[LlmTasks | None, str | None]:
        if not consent_given(data):
            return None, None
        tasks = self.llm_factory()
        if tasks is None:
            return None, "MISTRAL_API_KEY is not set, so Trove used its own template."
        return tasks, None

    def _audit(self, case_id: str, action: str, details: dict[str, Any]) -> None:
        with self.service._connect() as db:
            self.service._audit(db, case_id, action, details)

    # -------------------------------------------------------------- letters
    def _target(self, case_id: str, data: dict[str, Any]) -> dict[str, Any]:
        lead_id, asset_id = data.get("lead_id"), data.get("asset_id")
        if bool(lead_id) == bool(asset_id):
            raise ValidationError("Give either lead_id or asset_id")
        if lead_id:
            lead = next((l for l in self.discovery.overview(case_id)["leads"] if l["id"] == lead_id), None)
            if lead is None:
                raise NotFoundError("Lead not found")
            paid_from = [f"{p['institution']} account {p['ref']}" if p.get("ref") else p["institution"]
                         for p in lead.get("paid_from", []) if p.get("institution")]
            return {"asset_type": lead["asset_type"], "institution": lead["institution"],
                    "reference": (lead["masked_refs"] or [None])[0],
                    "unverified": not lead.get("institution_verified", True),
                    "paid_from": paid_from[:2]}
        asset = next((a for a in self.service.list_assets(case_id) if a["id"] == asset_id), None)
        if asset is None:
            raise NotFoundError("Asset not found")
        return {"asset_type": asset["asset_type"], "institution": asset["institution"],
                "reference": asset.get("masked_reference"), "unverified": False, "paid_from": []}

    def _facts(self, case_id: str, target: dict[str, Any]) -> dict[str, Any]:
        rules = self.legacy.compliance(case_id)["profile"]
        enclosures = ["certified copy of the death certificate", "my proof of identity and address"]
        enclosures += [f"{r['label']} (for example {r['accepted'][0]})" if r["accepted"] else r["label"]
                       for r in rules["legal_requirements"][:2]]
        return {"institution": target["institution"] or "[INSTITUTION NAME]",
                "holding": _category(target["asset_type"]),
                "is_loan_or_card": target["asset_type"] == "liability",
                "reference": target["reference"], "country": rules["name"],
                "payments_were_made_from": target["paid_from"],
                "documents_enclosed": enclosures}

    @staticmethod
    def _template(facts: dict[str, Any]) -> str:
        ref = f" (reference {facts['reference']})" if facts["reference"] else ""
        asks = [
            "Record the death on every account, policy and loan in this name.",
            "Tell me every account, policy, loan or holding in this name, the balance on the date "
            "of death, and the nominee on record.",
            "Send me your claim form and the list of documents that you need.",
        ]
        if facts["is_loan_or_card"]:
            asks.insert(1, "Tell me whether loan-protection or credit-life insurance covers this "
                           "loan or card, and stop interest and charges while the claim is open.")
        else:
            asks.insert(1, "Stop any further debits or payments from this account.")
        lines = [
            "To: Deceased claims / bereavement team",
            facts["institution"],
            "",
            f"Subject: Death of [DECEASED NAME] - {facts['holding']}{ref}",
            "",
            "Dear Sir or Madam,",
            "",
            f"I write to tell you that [DECEASED NAME] died on [DATE OF DEATH]. Our family papers "
            f"show a {facts['holding']} with you{ref}"
            + (f", paid from {' and '.join(facts['payments_were_made_from'])}"
               if facts["payments_were_made_from"] else "")
            + ". I am the [RELATIONSHIP] of the deceased.",
            "",
            "Please:",
            *[f"{i}. {ask}" for i, ask in enumerate(asks, 1)],
            "",
            "I enclose:",
            *[f"- {doc}" for doc in facts["documents_enclosed"]],
            "",
            "Thank you for your help at this difficult time.",
            "",
            "Yours faithfully,",
            "[YOUR NAME]",
            "[YOUR CONTACT DETAILS]",
        ]
        return "\n".join(lines)

    def letter(self, case_id: str, data: dict[str, Any]) -> dict[str, Any]:
        tasks, note = self._tasks(data)
        case = self.service.get_case(case_id)
        target = self._target(case_id, data)
        facts = self._facts(case_id, target)
        text = tasks.write_letter(facts) if tasks else self._template(facts)
        # names and dates are filled in here, never sent to the model
        text = text.replace("[DECEASED NAME]", case["subject_name"])
        if case.get("date_of_death"):
            text = text.replace("[DATE OF DEATH]", case["date_of_death"])
        provider = "mistral" if tasks else "template"
        self._audit(case_id, "letter.drafted", {"provider": provider, "asset_type": target["asset_type"]})
        result: dict[str, Any] = {
            "letter": text, "provider": provider, "llm_used": tasks is not None,
            "institution": target["institution"],
            "placeholders": sorted(set(PLACEHOLDER.findall(text))),
            "disclaimer": LETTER_DISCLAIMER,
        }
        if target["unverified"]:
            result["warning"] = (f"{target['institution']} is not on Trove's list of institutions. "
                                 "Check that it is real before you send anything.")
        if note:
            result["note"] = note
        return result

    # ------------------------------------------------------------- summary
    def _summary_facts(self, case_id: str) -> dict[str, Any]:
        data = self.discovery.overview(case_id)
        active = [l for l in data["leads"] if l["status"] != "dismissed"]
        return {
            "sources_scanned": len(data["sources"]),
            "leads_found": len(active),
            "institutions": sorted({l["institution"] for l in active if l["institution"]}),
            "strong_leads": [f"{_category(l['asset_type'])} at {l['institution']}" for l in active
                             if l["confidence"] >= 0.6 and l["institution"]][:8],
            "unverified_suggestions": [f"{_category(l['asset_type'])} at {l['institution']}" for l in active
                                       if l["institution"] and not l.get("institution_verified", True)],
            "promoted_to_register": sum(l["status"] == "promoted" for l in active),
            "still_missing": [c["label"] for c in data["coverage"] if c["status"] == "gap"
                              and c["category"] != "digital_account"],
            "next_steps": [s["title"] for s in data["plan"][:3]],
            "accounts_that_pay_for_others": [
                f"{l['institution']} {l['masked_refs'][0] if l['masked_refs'] else ''} pays for "
                + ", ".join(p["institution"] or "unknown" for p in l["pays"])
                for l in active if l.get("pays")][:3],
        }

    @staticmethod
    def _plain_summary(facts: dict[str, Any]) -> str:
        if not facts["sources_scanned"]:
            return ("Trove has not looked at any sources yet. Start with step 2: add the phone's SMS, "
                    "the mailbox or one bank statement.")
        parts = [f"Trove has looked at {facts['sources_scanned']} source(s) and found "
                 f"{facts['leads_found']} possible account(s) or holding(s)"
                 + (f" at {len(facts['institutions'])} institution(s)." if facts["institutions"] else ".")]
        if facts["strong_leads"]:
            parts.append("The strongest are: " + "; ".join(facts["strong_leads"][:5]) + ".")
        if facts["unverified_suggestions"]:
            parts.append("These are suggestions only, because Trove does not know the institution yet. "
                         "Check that each is real: " + "; ".join(facts["unverified_suggestions"]) + ".")
        for line in facts["accounts_that_pay_for_others"]:
            parts.append(f"The statements show that {line}. Each of these is a holding to follow up.")
        if facts["promoted_to_register"]:
            parts.append(f"{facts['promoted_to_register']} lead(s) are already in the asset register.")
        if facts["still_missing"]:
            parts.append("Nothing found yet for: " + ", ".join(facts["still_missing"][:5]).lower() + ".")
        if facts["next_steps"]:
            parts.append("Next: " + "; ".join(facts["next_steps"][:2]) + ".")
        return " ".join(parts)

    def summary(self, case_id: str, data: dict[str, Any]) -> dict[str, Any]:
        tasks, note = self._tasks(data)
        facts = self._summary_facts(case_id)
        text = tasks.write_summary(facts) if tasks and facts["sources_scanned"] else self._plain_summary(facts)
        provider = "mistral" if tasks and facts["sources_scanned"] else "local"
        self._audit(case_id, "summary.written", {"provider": provider})
        result: dict[str, Any] = {"summary": text, "provider": provider, "llm_used": provider == "mistral",
                                  "facts": facts, "disclaimer": SUMMARY_DISCLAIMER}
        if note:
            result["note"] = note
        return result
