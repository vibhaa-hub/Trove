"""Discovery bootstrap: build an asset picture from whatever the family has.

Families often start with almost nothing: a phone, an email address, one bank
statement. This module turns any one or two of those into a growing set of
corroborated leads:

  seeds (name / DOB / email / phone / ID)      -> a starting plan
  email export (.eml / .mbox)                   -> sender + subject + body signals
  phone SMS backup (.xml / .csv / .txt)         -> bank / insurer / broker alerts
  cloud export (.zip) or file listing (.txt)    -> file names + text files
  one or two documents                          -> recurring debits, references

Every item is parsed in memory. Only structured signals (institution, asset
type, masked reference, sender/date descriptor) are stored, never raw text.
Each lead is cross-checked across sources; leads seen in several independent
sources get higher confidence. A coverage map shows which asset classes are
still missing and where to look next.
"""

from __future__ import annotations

import base64
import bisect
import difflib
import csv
import email
import email.policy
import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Any, Iterable

from trove_agent.agents.rules import mask_reference
from trove_agent.core.db import IntegrityError as DBIntegrityError
from trove_agent.core.store import (ConflictError, IntegrationError, NotFoundError, TroveService,
                                    ValidationError, new_id, now)

MAX_UPLOAD = 5 * 1024 * 1024
MAX_ITEMS = 5000
ZIP_MAX_ENTRIES = 1000
ZIP_MAX_TOTAL = 50 * 1024 * 1024
ZIP_MAX_FILE = 3 * 1024 * 1024
ZIP_MAX_RATIO = 100

CATEGORIES = {
    "bank_account": "Bank accounts & deposits",
    "insurance": "Insurance & annuities",
    "investment": "Investments (shares, funds, brokerage)",
    "pension": "Pension, provident & employer benefits",
    "property": "Property & land",
    "crypto": "Crypto & digital wallets",
    "business": "Business holdings",
    "trust": "Trusts",
    "digital_account": "Online accounts (email, cloud, subscriptions)",
    "liability": "Loans, credit cards & liabilities",
}

# name, default category, aliases (names, SMS sender IDs, email domains)
INSTITUTIONS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("State Bank of India", "bank_account", ("state bank of india", "sbiinb", "sbipsg", "sbi.co.in", "onlinesbi",
                                               "sbi home loan", "sbi home loans")),
    ("HDFC Bank", "bank_account", ("hdfc bank", "hdfcbk", "hdfcbank", "hdfc card", "hdfc credit card")),
    ("ICICI Bank", "bank_account", ("icici bank", "icicib", "icicibank.com")),
    ("Axis Bank", "bank_account", ("axis bank", "axisbk", "axisbank.com")),
    ("Kotak Mahindra Bank", "bank_account", ("kotak mahindra bank", "kotakb", "kotak.com")),
    ("Punjab National Bank", "bank_account", ("punjab national bank", "pnbsms", "pnbindia.in")),
    ("Bank of Baroda", "bank_account", ("bank of baroda", "bobtxn", "bankofbaroda")),
    ("Canara Bank", "bank_account", ("canara bank", "canbnk", "canarabank")),
    ("IDFC First Bank", "bank_account", ("idfc first", "idfcfb", "idfcfirstbank")),
    ("India Post", "bank_account", ("india post", "post office savings", "ippb")),
    ("Barclays", "bank_account", ("barclays",)),
    ("HSBC", "bank_account", ("hsbc",)),
    ("Lloyds Bank", "bank_account", ("lloyds bank", "lloydsbank")),
    ("NatWest", "bank_account", ("natwest",)),
    ("Santander", "bank_account", ("santander",)),
    ("Nationwide", "bank_account", ("nationwide building society",)),
    ("Chase", "bank_account", ("chase.com", "jpmorgan chase", "chase bank")),
    ("Bank of America", "bank_account", ("bank of america", "bankofamerica")),
    ("Wells Fargo", "bank_account", ("wells fargo", "wellsfargo")),
    ("Citibank", "bank_account", ("citibank", "citi.com")),
    ("LIC", "insurance", ("life insurance corporation", "licind", "licindia", " lic ")),
    ("HDFC Life", "insurance", ("hdfc life", "hdfclife")),
    ("ICICI Prudential Life", "insurance", ("icici prudential life", "iciciprulife", "ipru")),
    ("SBI Life", "insurance", ("sbi life", "sbilife")),
    ("Max Life", "insurance", ("max life", "maxlifeinsurance")),
    ("Tata AIA", "insurance", ("tata aia", "tataaia")),
    ("Bajaj Allianz", "insurance", ("bajaj allianz", "bajajallianz")),
    ("Star Health", "insurance", ("star health", "starhealth")),
    ("Aviva", "insurance", ("aviva",)),
    ("Legal & General", "insurance", ("legal & general", "legalandgeneral")),
    ("Prudential", "insurance", ("prudential",)),
    ("MetLife", "insurance", ("metlife",)),
    ("Zerodha", "investment", ("zerodha", "zerodh")),
    ("Groww", "investment", ("groww",)),
    ("Upstox", "investment", ("upstox",)),
    ("Angel One", "investment", ("angel one", "angelbroking", "angelone")),
    ("ICICI Prudential Mutual Fund", "investment", ("icici prudential mf", "icici prudential mutual fund",
                                                    "icici prudential bluechip", "icici prudential equity",
                                                    "icici prudential balanced", "icici prudential value",
                                                    "icici pru", "icicipru mf", "icicipru", "iciciprumf")),
    ("CAMS (mutual fund registrar)", "investment", ("camsonline", "cams mf", "camsmf", "computer age management")),
    ("KFintech (mutual fund registrar)", "investment", ("kfintech", "karvy")),
    ("NSDL (depository)", "investment", ("nsdl",)),
    ("CDSL (depository)", "investment", ("cdsl",)),
    ("Fidelity", "investment", ("fidelity",)),
    ("Vanguard", "investment", ("vanguard",)),
    ("Charles Schwab", "investment", ("schwab",)),
    ("Hargreaves Lansdown", "investment", ("hargreaves lansdown", "hl.co.uk")),
    ("EPFO (provident fund)", "pension", ("epfo", "epfindia", "employees provident fund", "uan ")),
    ("NPS (National Pension System)", "pension", ("national pension system", " nps ", "npscra", "pran")),
    ("Coinbase", "crypto", ("coinbase",)),
    ("Binance", "crypto", ("binance",)),
    ("WazirX", "crypto", ("wazirx",)),
    ("CoinDCX", "crypto", ("coindcx",)),
    ("Kraken", "crypto", ("kraken.com",)),
    ("Google account", "digital_account", ("accounts.google.com", "google account")),
    ("Apple ID / iCloud", "digital_account", ("apple id", "icloud")),
    ("Microsoft account", "digital_account", ("microsoft account", "onedrive")),
    ("Dropbox", "digital_account", ("dropbox",)),
)

CUES: dict[str, tuple[str, ...]] = {
    "bank_account": ("a/c", "account no", "savings account", "fixed deposit", " fd ", "credited to",
                     "debited from", "available balance", "avl bal", "passbook", "term deposit",
                     "recurring deposit", "sort code", "ifsc"),
    "insurance": ("premium", "policy no", "policy number", "sum assured", "life insurance",
                  "insurance policy", "annuity", "maturity value", "nominee"),
    "investment": ("mutual fund", "folio", " sip ", "sip installment", "demat", "brokerage",
                   "contract note", "portfolio", "dividend", "nav ", "units allotted", "shares",
                   "consolidated account statement"),
    "pension": ("pension", "provident fund", " pf ", " uan", "superannuation", "gratuity",
                "retirement", "401(k)", " ppf", "salary credited", "salary credit"),
    "property": ("property tax", "title deed", "sale deed", "land registry", "khata", "mutation",
                 "plot no", "survey no", "municipal", "society maintenance", "registry office"),
    "crypto": ("bitcoin", "ethereum", "wallet address", "seed phrase", "usdt", "crypto",
               "private key", "keystore"),
    "business": ("shareholder", "director", "partnership deed", "gst return", "company registry",
                 "llp", "annual return"),
    "trust": ("trust deed", "trustee", "settlor", "beneficiary of the trust"),
    "liability": ("emi", "loan account", "outstanding", "credit card", "card ending", "overdue",
                  "home loan", "personal loan", "minimum amount due"),
}

FILE_NAME_CUES: dict[str, tuple[str, ...]] = {
    "trust": ("trust",),
    "property": ("deed", "property", "khata", "registry", "lease", "mortgage"),
    "insurance": ("policy", "insurance", "premium", "lic_"),
    "investment": ("demat", "cas_", "portfolio", "folio", "contract_note", "mutual"),
    "pension": ("pension", "epf", "uan", "pf_", "gratuity", "ppf"),
    "bank_account": ("statement", "passbook", "fd_", "deposit"),
    "crypto": ("wallet", "keystore", "seed", ".dat"),
    "business": ("gst", "partnership", "moa", "aoa", "shareholding"),
}
WILL_NAMES = ("will", "testament", "codicil")
PICTURE_SUFFIXES = (".png", ".jpg", ".jpeg")

ACCOUNT_PATTERN = re.compile(
    r"\b(?:a/c|acct|account|card|policy|folio|loan|pran|uan)\s*(?:no\.?|number|ending|#)?\s*"
    r"[:#-]?\s*((?:[Xx*]{2,}|\d)[\dXx*/-]{2,}(?<!/))", re.IGNORECASE)
EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_PATTERN = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-]?)?\d{10}(?!\d)")


def _norm(text: str) -> str:
    return " " + re.sub(r"\s+", " ", text.casefold()) + " "


def _word_pattern(terms: Iterable[str]) -> re.Pattern[str]:
    # whole-word match so "emi" does not fire inside "premium"
    alternatives = "|".join(re.escape(t.strip()) for t in terms)
    return re.compile(rf"(?<![a-z])(?:{alternatives})(?![a-z])")


INSTITUTION_PATTERNS = [(name, category, _word_pattern(aliases))
                        for name, category, aliases in INSTITUTIONS]
CUE_PATTERNS = {category: _word_pattern(cues) for category, cues in CUES.items()}


# words in front of a reference that say what kind of holding it is
_REF_KIND_BY_WORD = {"card": "liability", "loan": "liability", "policy": "insurance",
                     "folio": "investment", "pran": "pension", "uan": "pension"}
_REF_CONTEXT = (
    ("liability", re.compile(r"loan|\bemi\b|mortgage|credit card")),
    ("investment", re.compile(r"demat|trading|broking|\bclient\b|zerodha|groww|upstox")),
    ("pension", re.compile(r"provident|\bepf\b|\bpf\b|\bnps\b|pension")),
)
# a line that moves money out of an account (NACH, standing instruction, EMI, SIP, UPI...)
DEBIT_LINE = re.compile(
    r"\b(?:nach|ach|ecs|si|emi|sip|autopay|auto-?debit|debited|dr|upi|trf|neft|imps|rtgs|"
    r"premium|contribution|standing instructions?|mandates?)\b", re.IGNORECASE)
_LOAN_WORDS = re.compile(r"\b(?:loan|emi|card|mortgage)\b", re.IGNORECASE)
_HINT_POSITION = -1  # an institution named only by the sender (SMS sender ID, email address)


def _ref_kind(text: str, match: re.Match[str]) -> str:
    """bank_account, liability, insurance, investment or pension, from the words before a number."""
    word = re.match(r"[a-z/]+", match.group(0).casefold())
    kind = _REF_KIND_BY_WORD.get(word.group(0) if word else "")
    if kind:
        return kind
    before = text[max(0, match.start() - 30):match.start()].casefold()
    for kind, pattern in _REF_CONTEXT:
        if pattern.search(before):
            return kind
    return "bank_account"


class _Analysis:
    """Which institution holds which reference, line by line, for one item of text."""

    def __init__(self, text: str, extra_hint: str, limit: int = 8) -> None:
        haystack = _norm(f"{extra_hint} {text}")
        hint = _norm(extra_hint)
        found = [(name, category, pattern) for name, category, pattern in INSTITUTION_PATTERNS
                 if pattern.search(haystack)]
        # "Prudential" inside "ICICI Prudential ..." is not the UK insurer: the longer name wins
        found = [f for f in found if not any(f[0] != o[0] and f[0] in o[0] for o in found)]
        lowered = text.casefold()
        self.text = text
        self.positions: dict[str, list[int]] = {}
        for name, _, pattern in found:
            places = [m.start() for m in pattern.finditer(lowered)]
            if pattern.search(hint):
                places.insert(0, _HINT_POSITION)
            self.positions[name] = places or [len(text)]
        found.sort(key=lambda f: self.positions[f[0]][0])  # in order of first mention
        self.institutions = [(name, category) for name, category, _ in found][:limit]
        self.cue_types = [category for category, pattern in CUE_PATTERNS.items() if pattern.search(haystack)]
        if re.search(r"(?<![a-z])salary(?![a-z])", haystack) and "pension" not in self.cue_types:
            self.cue_types.append("pension")
        self.single_line = "\n" not in text.strip()
        self.line_starts = [0] + [m.end() for m in re.finditer(r"\n", text)]
        # holdings: (institution, type) -> references, in order of discovery
        self.holdings: dict[tuple[str | None, str], list[str]] = {}
        for name, category in self.institutions:
            self.holdings[(name, category)] = []
            if category == "bank_account" and "liability" in self.cue_types \
                    and self._near(name, _LOAN_WORDS):
                self.holdings[(name, "liability")] = []  # a loan or card at the bank itself
        self.ref_owner: dict[str, tuple[str | None, str]] = {}
        self.ref_line: dict[str, int] = {}
        self.unattributed: dict[str, list[str]] = {}
        for match in ACCOUNT_PATTERN.finditer(text):
            ref = mask_reference(match.group(1))
            if not ref or ref in self.ref_owner or ref in sum(self.unattributed.values(), []):
                continue  # the first mention of a number decides who holds it
            self._attribute(ref, _ref_kind(text, match), match.start(), match.group(1))
        # a bank named only next to its loan or card is the lender, not a savings account
        for name, category in self.institutions:
            if (category == "bank_account" and not self.holdings.get((name, "bank_account"))
                    and (name, "liability") in self.holdings and self._only_near(name, _LOAN_WORDS)):
                del self.holdings[(name, "bank_account")]

    def _near(self, name: str, pattern: re.Pattern[str]) -> bool:
        """True if the words appear on a line that names the institution (or anywhere, for an SMS)."""
        if self.single_line:
            return bool(pattern.search(self.text))
        return any(pattern.search(self.line_text(self.line_of(p))) for p in self.positions[name] if p >= 0)

    def _only_near(self, name: str, pattern: re.Pattern[str]) -> bool:
        if self.single_line:
            return bool(pattern.search(self.text))
        lines = [self.line_text(self.line_of(p)) for p in self.positions[name] if p >= 0]
        return bool(lines) and all(pattern.search(line) for line in lines)

    def line_of(self, position: int) -> int:
        return max(0, bisect.bisect_right(self.line_starts, position) - 1)

    def line_text(self, line: int) -> str:
        end = self.line_starts[line + 1] if line + 1 < len(self.line_starts) else len(self.text)
        return self.text[self.line_starts[line]:end]

    def on_line(self, name: str, line: int) -> bool:
        return any((p == _HINT_POSITION and self.single_line) or (p >= 0 and self.line_of(p) == line)
                   for p in self.positions[name])

    def _distance(self, name: str, position: int) -> int:
        return min(abs(p - position) if p >= 0 else 10_000 for p in self.positions[name])

    def _attribute(self, ref: str, kind: str, position: int, raw: str = "") -> None:
        line = self.line_of(position)
        names_here = [n for n, _ in self.institutions if self.on_line(n, line)]
        candidates = [h for h in self.holdings if h[1] == kind and h[0] in names_here]
        if not candidates and raw:
            # the same number on another line, next to its institution (a table row)
            for other in re.finditer(re.escape(raw), self.text):
                there = self.line_of(other.start())
                candidates = [h for h in self.holdings if h[1] == kind and h[0] and self.on_line(h[0], there)]
                if candidates:
                    break
        if not candidates and kind == "liability":
            banks = [n for n, c in self.institutions if c == "bank_account" and n in names_here]
            if not banks and not DEBIT_LINE.search(self.line_text(line)) and self.institutions \
                    and self.institutions[0][1] == "bank_account":
                banks = [self.institutions[0][0]]  # the lender's own letter: "Loan account XX3307"
            if banks:  # "HDFC CARD XX7712": a card at the bank on that line
                candidates = [(banks[0], "liability")]
                self.holdings.setdefault(candidates[0], [])
        if not candidates and kind != "liability":
            # the item's own institution of that type (the statement or SMS issuer); a fund
            # house before its registrar or depository
            own = [h for h in self.holdings if h[1] == kind]
            own.sort(key=lambda h: bool(h[0] and re.search(r"registrar|depository", h[0])))
            candidates = own[:1]
        if not candidates and kind == "bank_account" and len(self.institutions) == 1:
            candidates = [next(iter(self.holdings))]  # "your Zerodha account XX81234"
        if not candidates:
            self.unattributed.setdefault(kind, []).append(ref)
            return
        owner = min(candidates, key=lambda h: self._distance(h[0], position)) if candidates[0][0] else candidates[0]
        self.holdings[owner].append(ref)
        self.ref_owner[ref] = owner
        self.ref_line[ref] = line

    def owner_account(self) -> tuple[str | None, str, str] | None:
        """The bank account this item is about: the statement or SMS issuer's account."""
        for (name, kind), refs in self.holdings.items():
            if kind == "bank_account" and refs:
                return (name, kind, refs[0])
        return None


class SignalExtractor:
    def extract(self, text: str, descriptor: str, subject_name: str | None = None,
                extra_hint: str = "") -> list[dict[str, Any]]:
        return self.extract_all(text, descriptor, subject_name, extra_hint)[0]

    def extract_all(self, text: str, descriptor: str, subject_name: str | None = None,
                    extra_hint: str = "") -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Signals (one per holding and account number) and "paid from" links for one item."""
        analysis = _Analysis(text, extra_hint)
        signals = []
        covered: set[str] = set()
        for (name, kind), refs in analysis.holdings.items():
            covered.add(kind)
            for ref_group in ([[r] for r in refs] or [[]]):  # each account number is its own lead
                signals.append(self._signal(kind, name, ref_group, descriptor))
        # Cues with no matching institution (e.g. a premium debit to an unnamed
        # payee) still become leads that another source can corroborate.
        for asset_type in analysis.cue_types:
            if asset_type in covered:
                continue
            refs = analysis.unattributed.get(asset_type, [])
            if not analysis.institutions:  # nobody else could own these numbers
                refs = refs or sum(analysis.unattributed.values(), [])
            if asset_type == "bank_account" and (analysis.institutions or not refs):
                continue  # too noisy without an account reference
            for ref_group in ([[r] for r in refs[:5]] or [[]]):
                signals.append(self._signal(asset_type, None, ref_group, descriptor))
        name_hit = bool(subject_name and subject_name.casefold() in _norm(f"{extra_hint} {text}"))
        for signal in signals:
            signal["subject_name_found"] = name_hit
        return signals, self._links(analysis, descriptor)

    @staticmethod
    def _links(analysis: _Analysis, descriptor: str) -> list[dict[str, Any]]:
        """"Paid from" links: a debit line ties the account that pays to what it pays for."""
        links: dict[tuple[Any, ...], dict[str, Any]] = {}
        owner = analysis.owner_account()
        for line in range(len(analysis.line_starts)):
            words = analysis.line_text(line)
            if not DEBIT_LINE.search(words):
                continue
            payer = next(((n, k, r) for r, (n, k) in analysis.ref_owner.items()
                          if k == "bank_account" and analysis.ref_line[r] == line), owner)
            if payer is None:
                continue
            payees: list[tuple[str | None, str, str | None]] = [
                (n, k, r) for r, (n, k) in analysis.ref_owner.items()
                if analysis.ref_line[r] == line and (n, k, r) != payer]
            if analysis.single_line:  # "debited ... towards LIC premium": a payee named by the SMS
                payees += [(n, c, None) for n, c in analysis.institutions if n != payer[0]]
            for name, category in analysis.institutions:
                if name == payer[0] or not analysis.on_line(name, line):
                    continue
                if category == "bank_account" and _LOAN_WORDS.search(words):
                    category = "liability"  # "SI SBI HOME LOAN EMI"
                payees.append((name, category, None))
            for to in payees:
                if to[0] is None or (to[0], to[1]) == (payer[0], payer[1]):
                    continue
                if any((k[3], k[4]) == (to[0], to[1]) for k in links):
                    continue  # once per payee and item
                key = (*payer, *to)
                links[key] = {"from": {"asset_type": payer[1], "institution": payer[0], "ref": payer[2]},
                              "to": {"asset_type": to[1], "institution": to[0], "ref": to[2]},
                              "evidence": f"{descriptor[:110]}: {payer[0]} {payer[2]} pays {to[0]}"[:200]}
        return list(links.values())

    @staticmethod
    def _signal(asset_type: str, institution: str | None, refs: list[str],
                descriptor: str) -> dict[str, Any]:
        return {"asset_type": asset_type, "institution": institution,
                "masked_refs": refs, "evidence": descriptor[:140]}

    def from_file_name(self, path: str) -> list[dict[str, Any]]:
        name = PurePosixPath(path).name.casefold()
        signals = []
        if any(re.search(rf"(^|[^a-z]){w}([^a-z]|$)", name) for w in WILL_NAMES):
            signals.append(self._signal("trust", None, [], f"Possible will/testament file: {name[:80]}"))
        for asset_type, cues in FILE_NAME_CUES.items():
            if any(cue in name for cue in cues):
                signals.append(self._signal(asset_type, None, [], f"Cloud file name: {name[:80]}"))
        hint = self.extract("", f"Cloud file name: {name[:80]}", extra_hint=name.replace("_", " "))
        return signals + [s for s in hint if s["institution"]]


# ----------------------------------------------------------------- parsers
def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return ""


def _message_text(message: email.message.Message) -> tuple[str, list[str]]:
    parts, attachments = [], []
    for part in message.walk() if message.is_multipart() else [message]:
        filename = part.get_filename()
        if filename:
            attachments.append(filename)
            continue
        ctype = part.get_content_type()
        if ctype in ("text/plain", "text/html"):
            try:
                payload = part.get_payload(decode=True) or b""
            except Exception:
                payload = b""
            text = _decode(payload)
            if ctype == "text/html":
                text = re.sub(r"<[^>]+>", " ", text)
            parts.append(text[:50_000])
    return "\n".join(parts), attachments


def parse_email_export(file_name: str, data: bytes) -> Iterable[tuple[str, str, str]]:
    """Yield (descriptor, text, hint) per message for .eml or .mbox exports."""
    if file_name.lower().endswith(".eml"):
        chunks = [data]
    else:
        chunks = [c for c in re.split(rb"(?m)^From .*\r?\n", data) if c.strip()]
    for chunk in chunks[:MAX_ITEMS]:
        message = email.message_from_bytes(chunk, policy=email.policy.compat32)
        sender = str(message.get("From", ""))[:120]
        subject = str(message.get("Subject", ""))[:120]
        date = str(message.get("Date", ""))[:40]
        body, attachments = _message_text(message)
        domain_match = re.search(r"@([A-Za-z0-9.-]+)", sender)
        hint = f"{sender} {subject} {' '.join(attachments)} {domain_match.group(1) if domain_match else ''}"
        sender_label = domain_match.group(1) if domain_match else sender[:40]
        yield (f"Email from {sender_label} · {date[:16]} · “{subject[:70]}”", body, hint)


def parse_sms_export(file_name: str, data: bytes) -> Iterable[tuple[str, str, str]]:
    """Yield SMS items from SMS Backup & Restore XML, CSV, or plain text."""
    lower = file_name.lower()
    if lower.endswith(".xml"):
        try:
            from defusedxml import ElementTree as SafeET
        except ImportError as exc:
            raise ValidationError("XML parsing requires defusedxml (pip install -r requirements.txt)") from exc
        try:
            root = SafeET.fromstring(data)
        except Exception as exc:
            raise ValidationError("Could not parse SMS XML export") from exc
        for index, node in enumerate(root.iter("sms")):
            if index >= MAX_ITEMS:
                break
            sender = node.get("address", "")[:40]
            body = node.get("body", "")[:5000]
            date = node.get("readable_date") or node.get("date", "")
            if date.isdigit():
                date = datetime.fromtimestamp(int(date) / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
            yield (f"SMS from {sender} · {date[:16]}", body, sender)
        return
    text = _decode(data)
    if lower.endswith(".csv"):
        reader = csv.DictReader(io.StringIO(text))
        for index, row in enumerate(reader):
            if index >= MAX_ITEMS:
                break
            low = {k.casefold().strip(): (v or "") for k, v in row.items() if k}
            sender = (low.get("address") or low.get("sender") or low.get("from") or "")[:40]
            body = (low.get("body") or low.get("message") or low.get("text") or "")[:5000]
            date = (low.get("date") or low.get("time") or "")[:20]
            yield (f"SMS from {sender} · {date}", body, sender)
        return
    for index, line in enumerate(l for l in text.splitlines() if l.strip()):
        if index >= MAX_ITEMS:
            break
        sender = line.split(":", 1)[0][:40] if ":" in line[:50] else "unknown"
        yield (f"SMS/text line from {sender}", line[:5000], sender)


def parse_cloud_export(file_name: str, data: bytes,
                       read_text) -> Iterable[tuple[str, str, str, str | None]]:
    """Yield (descriptor, text, hint, path) for a ZIP export or a .txt file listing."""
    if file_name.lower().endswith(".zip"):
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise ValidationError("Not a valid ZIP file") from exc
        entries = [e for e in archive.infolist() if not e.is_dir()]
        if len(entries) > ZIP_MAX_ENTRIES:
            raise ValidationError(f"ZIP has more than {ZIP_MAX_ENTRIES} files")
        total = 0
        for entry in entries:
            path = entry.filename.replace("\\", "/")
            if path.startswith("/") or ".." in PurePosixPath(path).parts:
                continue  # never trust archive paths
            text = ""
            suffix = PurePosixPath(path).suffix.lower()
            if suffix in (".txt", ".csv", ".eml", ".json", ".pdf") and entry.file_size <= ZIP_MAX_FILE:
                if entry.compress_size and entry.file_size / max(entry.compress_size, 1) > ZIP_MAX_RATIO:
                    continue  # zip-bomb guard
                total += entry.file_size
                if total > ZIP_MAX_TOTAL:
                    raise ValidationError("ZIP expands beyond the 50 MB scanning limit")
                with archive.open(entry) as handle:
                    raw = handle.read(ZIP_MAX_FILE + 1)[:ZIP_MAX_FILE]
                try:
                    text = read_text(PurePosixPath(path).name, raw)
                except ValidationError:
                    text = ""
            yield (f"Cloud file {path[-90:]}", text, path, path)
        return
    for line in _decode(data).splitlines()[:MAX_ITEMS]:
        if line.strip():
            yield (f"Cloud listing {line.strip()[-90:]}", "", line.strip(), line.strip())


# ------------------------------------------------------------- playbooks
def _region(case: Any) -> str:
    """Country code for a case (set at creation; detected for older free-text cases)."""
    from trove_agent.core.jurisdictions import detect_country

    keys = case.keys() if hasattr(case, "keys") else []
    return (case["country"] if "country" in keys and case["country"] else
            detect_country(case["jurisdiction"]))


GENERIC_LOOK = {
    "bank_account": "Look for 'A/c XX1234 credited/debited' SMS, passbooks, cheque books, and interest lines in tax returns.",
    "insurance": "Scan bank statements for recurring premium debits (NACH/ECS/auto-debit) and tax-deduction proofs.",
    "investment": "Search email for 'contract note', 'folio', 'SIP', 'dividend'; check bank statements for SIP debits and dividend credits.",
    "pension": "Ask former employers (salary-credit SMS show who they were) about provident fund, gratuity, pension and group life cover.",
    "property": "Look for property-tax receipts, society maintenance bills, home-loan statements and sale deeds.",
    "crypto": "Look for exchange emails, authenticator apps, hardware wallets, and paper notes with 12/24-word phrases. Never share a seed phrase with anyone, including Trove.",
    "business": "Check for GST/company filings, director notices and partnership deeds in email and documents.",
    "trust": "Search cloud storage and email for 'trust deed', 'will', 'testament'; ask the family lawyer or accountant.",
    "digital_account": "List email, cloud, and subscription accounts; recurring card charges reveal subscriptions to cancel.",
    "liability": "Loan EMIs and credit-card statements must be reported; lenders may also hold loan-protection insurance.",
}

def _tracing(region: str, category: str) -> list[str]:
    from trove_agent.core.jurisdictions import profile

    return list(profile(region).official_tracing.get(category, ()))


ACCESS_RECOVERY = [
    {"title": "Phone", "steps": [
        "Keep the SIM active (pay the bill) — bank and insurer OTPs and alerts still arrive there.",
        "Do not factory-reset the handset. If it is unlocked, export SMS with a backup app (XML/CSV) and upload it here.",
        "Ask the mobile operator about transferring the number to the legal heir with the death certificate."]},
    {"title": "Google / Gmail", "steps": [
        "If the person set up Inactive Account Manager, nominated contacts receive data automatically.",
        "Otherwise use Google's 'request regarding a deceased user's account' form (death certificate + your ID).",
        "If you can sign in lawfully, use Google Takeout to export Mail as .mbox and upload it here."]},
    {"title": "Apple / iCloud", "steps": [
        "A Legacy Contact with the access key can request data with the death certificate.",
        "Without one, Apple typically requires a court order."]},
    {"title": "Microsoft / Outlook / OneDrive", "steps": [
        "Use Microsoft's next-of-kin process for Outlook.com / OneDrive accounts.",
        "Export mail (.eml/.mbox) or download OneDrive folders as ZIP and upload them here."]},
    {"title": "Ground rules", "steps": [
        "Never guess passwords or bypass device locks — it can breach computer-misuse law and provider terms.",
        "Provider processes change; check each provider's current help page before applying."]},
]


MONEY_LINE = re.compile(
    r"(rs\.?|inr|\u20b9|\$|\u00a3|\u20ac|usd|gbp)\s?\d|\d+\.\d{2}\b|"
    r"(?<![a-z])(dr|cr|debit|credit|debited|credited|paid|payment|nach|ecs|emi|sip)(?![a-z])",
    re.IGNORECASE)


def encoder_signals(lines: list[tuple[str, str]], limit: int = 400) -> list[dict[str, Any]]:
    """System-1 fallback: classify money lines no rule matched, with a local encoder.

    Only transaction-looking lines are embedded; results are low-confidence,
    institution-less leads that need corroboration from another source.
    """
    candidates = [(d, t.strip()) for d, t in lines if t.strip() and MONEY_LINE.search(t)][:limit]
    if not candidates:
        return []
    try:
        from trove_agent.agents.encoders import classify

        labels = classify([t for _, t in candidates])
    except Exception:  # encoder problems must never break a scan
        return []
    out = []
    for (descriptor, _), label in zip(candidates, labels):
        if label:
            out.append({"asset_type": label[0], "institution": None, "masked_refs": [],
                        "evidence": f"{descriptor} (encoder match {label[1]:.2f})"[:140]})
    return out


_GENERIC_WORDS = re.compile(
    r"\b(?:the|of|and|ltd|limited|pvt|private|co|company|corp|corporation|inc|plc|llp|"
    r"fund|funds|chit|chits|finance|financial|financiers|services|bank|branch|india|"
    r"cooperative|co-operative|society|sahakari)\b")


def _core_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _GENERIC_WORDS.sub(" ", name.casefold())).strip()


def same_institution(a: str, b: str, shared: bool = False) -> bool:
    """Two spellings of one institution that Trove does not know ("Sri Lakshmi Chits" and
    "Sri Lakshmi Chit Fund"). Names on Trove's list are never merged with each other."""
    if a.casefold() == b.casefold():
        return True
    if a in KNOWN_INSTITUTIONS and b in KNOWN_INSTITUTIONS:
        return False
    if a.startswith("Employer:") or b.startswith("Employer:"):
        return False
    core_a, core_b = _core_name(a), _core_name(b)
    if len(core_a) >= 4 and core_a == core_b:
        return True
    # close spellings count only with a second sign: the same number or the same source
    return shared and difflib.SequenceMatcher(None, core_a, core_b).ratio() >= 0.8


def _split_refs(signal: dict[str, Any]) -> list[dict[str, Any]]:
    """A signal with several numbers becomes one signal per number (one lead per account)."""
    refs = signal.get("masked_refs") or []
    if len(refs) <= 1:
        return [signal]
    return [{**signal, "masked_refs": [ref]} for ref in refs]


AI_EVIDENCE = "AI: "
KNOWN_INSTITUTIONS = frozenset(name for name, _, _ in INSTITUTIONS)


def _institution_known(institution: str | None) -> bool:
    """True for no institution, an employer seed, or a name on Trove's list."""
    return (not institution or institution in KNOWN_INSTITUTIONS
            or institution.startswith("Employer:"))


def _ai_only(row: Any) -> bool:
    evidence = json.loads(row["evidence_json"])
    return bool(evidence) and all(e.startswith(AI_EVIDENCE) for e in evidence)


class DiscoveryBootstrap:
    def __init__(self, service: TroveService, llm_factory: Any = None) -> None:
        from trove_agent.agents.llm_tasks import LlmTasks

        self.service = service
        self.extractor = SignalExtractor()
        self.llm_factory = llm_factory or LlmTasks.from_env
        with service._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS discovery_seeds (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL,
                    masked TEXT NOT NULL,
                    value_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(case_id, kind, value_hash)
                );
                CREATE TABLE IF NOT EXISTS discovery_sources (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    source_type TEXT NOT NULL,
                    label TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    items_scanned INTEGER NOT NULL,
                    signals_found INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(case_id, sha256)
                );
                CREATE TABLE IF NOT EXISTS discovery_leads (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    lead_key TEXT NOT NULL,
                    asset_type TEXT NOT NULL,
                    institution TEXT,
                    masked_refs_json TEXT NOT NULL,
                    source_ids_json TEXT NOT NULL,
                    source_types_json TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    mentions INTEGER NOT NULL,
                    subject_name_found INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'new',
                    asset_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(case_id, lead_key)
                );
                CREATE TABLE IF NOT EXISTS discovery_links (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
                    link_key TEXT NOT NULL,
                    relation TEXT NOT NULL,
                    from_type TEXT NOT NULL,
                    from_institution TEXT,
                    from_ref TEXT,
                    to_type TEXT NOT NULL,
                    to_institution TEXT,
                    to_ref TEXT,
                    evidence_json TEXT NOT NULL,
                    mentions INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(case_id, link_key)
                );
                CREATE TABLE IF NOT EXISTS discovery_profile (
                    case_id TEXT PRIMARY KEY REFERENCES cases(id) ON DELETE CASCADE,
                    have_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

    # ------------------------------------------------------------ seeds
    def add_seeds(self, case_id: str, data: dict[str, Any]) -> dict[str, Any]:
        have = data.get("have", [])
        valid_have = {"death_certificate", "name_dob", "national_id", "email_address",
                      "email_access", "phone_number", "phone_access", "cloud_access", "documents"}
        if not isinstance(have, list) or not set(have) <= valid_have:
            raise ValidationError(f"have must be a list drawn from {sorted(valid_have)}")
        seeds: list[tuple[str, str, str]] = []
        for kind, key, masker in (
            ("email", "emails", lambda v: f"{v[:1]}***@{v.split('@')[-1]}"),
            ("phone", "phones", lambda v: f"***{v[-3:]}"),
            ("employer", "employers", lambda v: v[:60]),
            ("national_id", "national_id_last4", lambda v: f"***{v[-4:]}"),
        ):
            values = data.get(key, [])
            if isinstance(values, str):
                values = [values]
            if not isinstance(values, list):
                raise ValidationError(f"{key} must be a list of strings")
            for value in values[:10]:
                if not isinstance(value, str) or not value.strip() or len(value) > 200:
                    continue
                clean = value.strip().casefold() if kind == "email" else value.strip()
                if kind == "email" and not EMAIL_PATTERN.fullmatch(clean):
                    raise ValidationError(f"Invalid email: {masker(clean)}")
                if kind == "phone":
                    clean = re.sub(r"[^\d+]", "", clean)
                purpose = {"email": "nominee_email", "phone": "nominee_phone"}.get(kind, f"seed_{kind}")
                # keyed blind index: links family seeds to nominee contacts in the graph
                seeds.append((kind, masker(clean), self.service.blind_index(purpose, clean)))
        with self.service._connect() as db:
            self.service._case_row(db, case_id)
            if have:
                db.execute(
                    """INSERT INTO discovery_profile (case_id, have_json, updated_at) VALUES (?, ?, ?)
                       ON CONFLICT(case_id) DO UPDATE SET have_json = excluded.have_json,
                       updated_at = excluded.updated_at""",
                    (case_id, json.dumps(sorted(set(have))), now()),
                )
            for kind, masked, value_hash in seeds:
                db.execute(
                    """INSERT OR IGNORE INTO discovery_seeds
                       (id, case_id, kind, masked, value_hash, created_at) VALUES (?, ?, ?, ?, ?, ?)""",
                    (new_id(), case_id, kind, masked, value_hash, now()),
                )
                if kind == "employer":
                    self._merge_lead(db, case_id, "seed", "seed", {
                        "asset_type": "pension", "institution": f"Employer: {masked}",
                        "masked_refs": [], "subject_name_found": True,
                        "evidence": "Family-reported employer (PF, gratuity, pension, group life cover)"})
            self.service._audit(db, case_id, "discovery.seeds_added",
                                {"have": sorted(set(have)), "seed_count": len(seeds)})
        return self.overview(case_id)

    # ----------------------------------------------------------- ingest
    def ingest(self, case_id: str, data: dict[str, Any]) -> dict[str, Any]:
        from trove_agent.agents.llm_tasks import consent_given

        source_type = data.get("source_type")
        file_name = data.get("file_name")
        encoded = data.get("content_base64")
        use_llm = consent_given(data)
        allowed = {
            "email_export": (".eml", ".mbox", ".txt"),
            "sms_export": (".xml", ".csv", ".txt"),
            "cloud_export": (".zip", ".txt"),
            "document": (".txt", ".eml", ".csv", ".json", ".pdf"),
        }
        if source_type not in allowed:
            raise ValidationError(f"source_type must be one of {sorted(allowed)}")
        picture = source_type == "document" and isinstance(file_name, str) \
            and file_name.lower().endswith(PICTURE_SUFFIXES)
        if picture and not use_llm:
            raise ValidationError("Photos and scans need the AI option: tick 'Use Mistral AI' and the "
                                  "consent box, or upload a text PDF instead")
        if not isinstance(file_name, str) or not (file_name.lower().endswith(allowed[source_type])
                                                  or picture):
            raise ValidationError(f"{source_type} accepts {', '.join(allowed[source_type])}")
        if not isinstance(encoded, str):
            raise ValidationError("content_base64 is required")
        try:
            content = base64.b64decode(encoded, validate=True)
        except ValueError as exc:
            raise ValidationError("content_base64 must be valid base64") from exc
        if not content or len(content) > MAX_UPLOAD:
            raise ValidationError("File must be between 1 byte and 5 MB")
        digest = hashlib.sha256(content).hexdigest()
        with self.service._connect() as db:
            case = self.service._case_row(db, case_id)
            if db.execute("SELECT 1 FROM discovery_sources WHERE case_id = ? AND sha256 = ?",
                          (case_id, digest)).fetchone():
                raise ConflictError("This exact file was already scanned for this case")
        subject = case["subject_name"]
        signals: list[dict[str, Any]] = []
        unmatched: list[tuple[str, str]] = []
        items = 0
        reviewer: Any = None
        ai_stats: dict[str, Any] = {}
        links: list[dict[str, Any]] = []
        read_text = lambda name, raw: self.service._document_text(name, "", raw)  # noqa: E731
        if source_type == "email_export":
            for descriptor, text, hint in parse_email_export(file_name, content):
                items += 1
                found, item_links = self.extractor.extract_all(text, descriptor, subject, hint)
                signals += found
                links += item_links
        elif source_type == "sms_export":
            for descriptor, text, hint in parse_sms_export(file_name, content):
                items += 1
                found, item_links = self.extractor.extract_all(text, descriptor, subject, hint)
                signals += found
                links += item_links
                if not found:
                    unmatched.append((descriptor, text))
        elif source_type == "cloud_export":
            for descriptor, text, hint, path in parse_cloud_export(file_name, content, read_text):
                items += 1
                if path:
                    signals += self.extractor.from_file_name(path)
                if text:
                    found, item_links = self.extractor.extract_all(text, descriptor, subject)
                    signals += found
                    links += item_links
        else:
            from trove_agent.discovery.ai_review import AiReviewer

            category = data.get("category", "other")
            if use_llm:
                tasks = self.llm_factory()
                if tasks is not None:
                    reviewer = AiReviewer(tasks, (subject,))
                elif picture:
                    raise ValidationError("Reading photos needs MISTRAL_API_KEY on the server")
            picture_text = None
            if picture:
                mime = "image/png" if file_name.lower().endswith(".png") else "image/jpeg"
                picture_text = reviewer.read_picture(file_name, mime, content, ai_stats)
                if not picture_text:
                    raise IntegrationError("The AI could not read this picture; try a clearer photo")
            document = self.service.upload_document(
                case_id, {"file_name": file_name, "category": category, "content_base64": encoded},
                extracted_text=picture_text)
            items = 1
            text = picture_text if picture else read_text(file_name, content)
            if reviewer:
                signals += reviewer.name_institutions(text, f"Document {file_name}", file_name, ai_stats)
            name_found = subject.casefold() in text.casefold()
            # links need the whole document: the account at the top pays the lines below
            links += self.extractor.extract_all(text, file_name)[1]
            for line_no, line in enumerate(text.splitlines()[:MAX_ITEMS], 1):
                # line-level scan finds every recurring debit in a statement
                if line.strip():
                    found = self.extractor.extract(line, f"{file_name} line {line_no}")
                    for signal in found:
                        signal["subject_name_found"] = name_found
                        signals.append(signal)
                    if not found:
                        unmatched.append((f"{file_name} line {line_no}", line))
            digest = document["sha256"]
        signals += encoder_signals(unmatched)
        result = self.record_scan(case_id, source_type, file_name, digest, items, signals, links)
        if use_llm:
            result["ai"] = ({"used": True, **ai_stats, "calls": reviewer.calls} if reviewer else
                            {"used": False, "note": "The AI is used for documents only, and needs "
                                                    "MISTRAL_API_KEY on the server."})
        return result

    def scan_items(self, case_id: str, source_type: str, label: str,
                   items: Iterable[tuple[Any, ...]], digest: str) -> dict[str, Any]:
        """Entry point for connectors: (descriptor, text, hint) tuples, optionally with a
        fourth element: extra signals that an AI reviewer found and checked."""
        with self.service._connect() as db:
            case = self.service._case_row(db, case_id)
        signals: list[dict[str, Any]] = []
        links: list[dict[str, Any]] = []
        unmatched: list[tuple[str, str]] = []
        count = 0
        for item in items:
            descriptor, text, hint = item[:3]
            signals += item[3] if len(item) > 3 else []
            count += 1
            if source_type == "cloud_export" or hint.startswith("file:"):
                signals += self.extractor.from_file_name(hint.removeprefix("file:"))
            found, item_links = (self.extractor.extract_all(text, descriptor, case["subject_name"], hint)
                                 if text else ([], []))
            signals += found
            links += item_links
            if text and not found:
                unmatched.append((descriptor, text[:500]))
        signals += encoder_signals(unmatched)
        return self.record_scan(case_id, source_type, label, digest, count, signals, links)

    def record_scan(self, case_id: str, source_type: str, file_name: str, digest: str,
                    items: int, signals: list[dict[str, Any]],
                    links: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        source_id = new_id()
        with self.service._connect() as db:
            db.execute(
                """INSERT OR IGNORE INTO discovery_sources
                   (id, case_id, source_type, label, sha256, items_scanned, signals_found, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (source_id, case_id, source_type, file_name[:120], digest, items, len(signals), now()),
            )
            for signal in signals:
                for single in _split_refs(signal):
                    self._merge_lead(db, case_id, source_id, source_type, single)
            for link in links or []:
                self._merge_link(db, case_id, link)
            self.service._audit(db, case_id, "discovery.source_scanned",
                                {"source_type": source_type, "items": items,
                                 "signals": len(signals), "links": len(links or []), "sha256": digest,
                                 "raw_text_stored": False})
        result = self.overview(case_id)
        result["scan"] = {"source_type": source_type, "items_scanned": items,
                          "signals_found": len(signals)}
        return result

    def _merge_lead(self, db: Any, case_id: str, source_id: str,
                    source_type: str, signal: dict[str, Any]) -> None:
        """One lead per holding: same type, same institution and, when known, the same account number.

        Two numbers at one institution are two leads (a savings account and an FD).
        A signal without a number joins the first lead of that institution. A name
        that Trove does not know joins a lead with a very similar name.
        """
        institution = signal["institution"]
        ref = signal["masked_refs"][0] if signal["masked_refs"] else None
        base = f"{signal['asset_type']}|{(institution or '').casefold()}"
        rows = db.execute("SELECT * FROM discovery_leads WHERE case_id = ? AND asset_type = ? "
                          "ORDER BY created_at, lead_key", (case_id, signal["asset_type"])).fetchall()
        same = [r for r in rows if (r["institution"] or "").casefold() == (institution or "").casefold()]
        if not same and institution:
            same = [r for r in rows if r["institution"] and same_institution(
                institution, r["institution"],
                shared=bool(ref and ref in json.loads(r["masked_refs_json"]))
                or source_id in json.loads(r["source_ids_json"]))]
            if same and same[0]["institution"] != institution:
                signal = {**signal, "evidence": f"{signal['evidence']} (named “{institution}”)"[:220]}
        row = None
        with_ref = [r for r in rows if ref and ref in json.loads(r["masked_refs_json"])]
        if ref and institution is None and not any(r["institution"] is None for r in with_ref) and with_ref:
            row = with_ref[0]  # an unnamed mention of a number that a named lead already holds
        elif ref and institution and not any(r in same for r in with_ref):
            unnamed = next((r for r in with_ref if r["institution"] is None), None)
            if unnamed is not None:  # name the lead that had only the number so far
                key = base if base not in {r["lead_key"] for r in rows} else f"{base}|{ref}"
                db.execute("UPDATE discovery_leads SET institution = ?, lead_key = ? WHERE id = ?",
                           (institution, key, unnamed["id"]))
                row = db.execute("SELECT * FROM discovery_leads WHERE id = ?", (unnamed["id"],)).fetchone()
        if row is None and ref:
            row = next((r for r in same if ref in json.loads(r["masked_refs_json"])), None) \
                or next((r for r in same if not json.loads(r["masked_refs_json"])), None)
        elif same:
            row = next((r for r in same if r["lead_key"] == base), same[0])
        if row is None:
            taken = {r["lead_key"] for r in rows}
            key = base if base not in taken else f"{base}|{ref or new_id()[:8]}"
            db.execute(
                """INSERT INTO discovery_leads
                   (id, case_id, lead_key, asset_type, institution, masked_refs_json,
                    source_ids_json, source_types_json, evidence_json, mentions,
                    subject_name_found, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)""",
                (new_id(), case_id, key, signal["asset_type"], institution,
                 json.dumps([ref] if ref else []), json.dumps([source_id]),
                 json.dumps([source_type]), json.dumps([signal["evidence"]]),
                 int(signal.get("subject_name_found", False)), now(), now()),
            )
            return
        refs = list(dict.fromkeys(json.loads(row["masked_refs_json"]) + ([ref] if ref else [])))[:10]
        sources = list(dict.fromkeys(json.loads(row["source_ids_json"]) + [source_id]))
        types = list(dict.fromkeys(json.loads(row["source_types_json"]) + [source_type]))
        evidence = list(dict.fromkeys(json.loads(row["evidence_json"]) + [signal["evidence"]]))[-8:]
        db.execute(
            """UPDATE discovery_leads SET masked_refs_json = ?, source_ids_json = ?,
               source_types_json = ?, evidence_json = ?, mentions = mentions + 1,
               subject_name_found = CASE WHEN ? > subject_name_found THEN 1 ELSE subject_name_found END,
               updated_at = ? WHERE id = ?""",
            (json.dumps(refs), json.dumps(sources), json.dumps(types), json.dumps(evidence),
             int(signal.get("subject_name_found", False)), now(), row["id"]),
        )

    def _merge_link(self, db: Any, case_id: str, link: dict[str, Any]) -> None:
        source, target = link["from"], link["to"]
        key = "|".join(str(part or "").casefold() for part in (
            source["asset_type"], source["institution"], source["ref"],
            target["asset_type"], target["institution"], target["ref"]))
        row = db.execute("SELECT id, evidence_json FROM discovery_links WHERE case_id = ? AND link_key = ?",
                         (case_id, key)).fetchone()
        if row is None:
            db.execute(
                """INSERT INTO discovery_links
                   (id, case_id, link_key, relation, from_type, from_institution, from_ref,
                    to_type, to_institution, to_ref, evidence_json, mentions, created_at, updated_at)
                   VALUES (?, ?, ?, 'pays', ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
                (new_id(), case_id, key, source["asset_type"], source["institution"], source["ref"],
                 target["asset_type"], target["institution"], target["ref"],
                 json.dumps([link["evidence"]]), now(), now()))
            return
        evidence = list(dict.fromkeys(json.loads(row["evidence_json"]) + [link["evidence"]]))[-5:]
        db.execute("UPDATE discovery_links SET evidence_json = ?, mentions = mentions + 1, updated_at = ? "
                   "WHERE id = ?", (json.dumps(evidence), now(), row["id"]))

    # ----------------------------------------------------------- review
    def update_lead(self, case_id: str, lead_id: str, data: dict[str, Any]) -> dict[str, Any]:
        decision = data.get("decision")
        if decision not in ("promote", "dismiss", "reopen"):
            raise ValidationError("decision must be promote, dismiss, or reopen")
        with self.service._connect() as db:
            self.service._case_row(db, case_id)
            row = db.execute("SELECT * FROM discovery_leads WHERE id = ? AND case_id = ?",
                             (lead_id, case_id)).fetchone()
            if row is None:
                raise NotFoundError("Lead not found")
            asset_id = row["asset_id"]
            if decision == "promote" and not asset_id:
                asset_id = new_id()
                refs = json.loads(row["masked_refs_json"])
                db.execute(
                    """INSERT INTO assets (id, case_id, evidence_id, asset_type, institution,
                       masked_reference, description, confidence, status, created_at)
                       VALUES (?, ?, NULL, ?, ?, ?, ?, ?, 'needs_review', ?)""",
                    (asset_id, case_id, row["asset_type"], row["institution"],
                     refs[0] if refs else None,
                     f"Discovery lead from {len(json.loads(row['source_ids_json']))} source(s)",
                     self._confidence(row), now()),
                )
            status = {"promote": "promoted", "dismiss": "dismissed", "reopen": "new"}[decision]
            db.execute("UPDATE discovery_leads SET status = ?, asset_id = ?, updated_at = ? WHERE id = ?",
                       (status, asset_id, now(), lead_id))
            self.service._audit(db, case_id, "discovery.lead_reviewed",
                                {"lead_id": lead_id, "decision": decision})
        return self.overview(case_id)

    @staticmethod
    def _confidence(row: Any) -> float:
        types = len(json.loads(row["source_types_json"]))
        sources = len(json.loads(row["source_ids_json"]))
        score = (0.30 + 0.12 * min(sources, 4) + 0.10 * (types - 1)
                 + (0.10 if json.loads(row["masked_refs_json"]) else 0)
                 + (0.08 if row["institution"] else 0)
                 + (0.05 if row["subject_name_found"] else 0)
                 + min(row["mentions"], 10) * 0.01)
        if _ai_only(row):
            score = min(score, 0.5)  # an AI suggestion alone stays low until a person checks it
        return round(min(score, 0.97), 2)

    # --------------------------------------------------------- overview
    def overview(self, case_id: str) -> dict[str, Any]:
        with self.service._connect() as db:
            case = self.service._case_row(db, case_id)
            profile = db.execute("SELECT have_json FROM discovery_profile WHERE case_id = ?",
                                 (case_id,)).fetchone()
            have = json.loads(profile["have_json"]) if profile else []
            seeds = [dict(r) for r in db.execute(
                "SELECT kind, masked, created_at FROM discovery_seeds WHERE case_id = ?", (case_id,))]
            sources = [dict(r) for r in db.execute(
                """SELECT source_type, label, items_scanned, signals_found, created_at
                   FROM discovery_sources WHERE case_id = ? ORDER BY created_at""", (case_id,))]
            rows = db.execute("SELECT * FROM discovery_leads WHERE case_id = ?", (case_id,)).fetchall()
            link_rows = db.execute("SELECT * FROM discovery_links WHERE case_id = ? ORDER BY created_at",
                                   (case_id,)).fetchall()
            documents = {r["category"] for r in db.execute(
                "SELECT category FROM documents WHERE case_id = ?", (case_id,))}
        leads = []
        for row in rows:
            leads.append({
                "id": row["id"],
                "asset_type": row["asset_type"],
                "category_label": CATEGORIES.get(row["asset_type"], row["asset_type"]),
                "institution": row["institution"],
                "masked_refs": json.loads(row["masked_refs_json"]),
                "source_count": len(json.loads(row["source_ids_json"])),
                "source_types": json.loads(row["source_types_json"]),
                "evidence": json.loads(row["evidence_json"]),
                "mentions": row["mentions"],
                "confidence": self._confidence(row),
                "status": row["status"],
                "asset_id": row["asset_id"],
                "next_step": self._lead_next_step(row),
                "ai_suggested": any(e.startswith(AI_EVIDENCE) for e in json.loads(row["evidence_json"])),
                "institution_verified": _institution_known(row["institution"]),
                "pays": [],
                "paid_from": [],
            })
        links = self._resolve_links(leads, link_rows)
        leads.sort(key=lambda l: (l["status"] == "dismissed", -l["confidence"]))
        region = _region(case)
        coverage = []
        for key, label in CATEGORIES.items():
            active = [l for l in leads if l["asset_type"] == key and l["status"] != "dismissed"]
            coverage.append({
                "category": key, "label": label, "leads": len(active),
                "status": "found" if active else "gap",
                "where_to_look": GENERIC_LOOK[key],
                "official_tracing": _tracing(region, key),
            })
        source_types = {s["source_type"] for s in sources}
        return {
            "case_id": case_id,
            "region": region,
            "have": have,
            "seeds": seeds,
            "sources": sources,
            "leads": leads,
            "links": links,
            "coverage": coverage,
            "plan": self._plan(set(have), source_types, documents, leads),
            "access_recovery": ACCESS_RECOVERY,
            "privacy": "Exports are parsed in memory; only institution, asset type, masked "
                       "references and short sender/date descriptors are stored.",
        }

    @staticmethod
    def _resolve_links(leads: list[dict[str, Any]], link_rows: list[Any]) -> list[dict[str, Any]]:
        """Turn stored "A pays B" links into links between leads, and note them on each lead."""
        def find(asset_type: str, institution: str | None, ref: str | None) -> dict[str, Any] | None:
            if not institution:
                return None
            matches = [l for l in leads if l["asset_type"] == asset_type and l["institution"]
                       and same_institution(l["institution"], institution)]
            if ref:
                exact = next((l for l in matches if ref in l["masked_refs"]), None)
                if exact:
                    return exact
            return next((l for l in matches if not l["masked_refs"]), matches[0] if matches else None)

        def brief(lead: dict[str, Any]) -> dict[str, Any]:
            return {"lead_id": lead["id"], "institution": lead["institution"],
                    "asset_type": lead["asset_type"], "category_label": lead["category_label"],
                    "ref": lead["masked_refs"][0] if lead["masked_refs"] else None}

        out: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for row in link_rows:
            payer = find(row["from_type"], row["from_institution"], row["from_ref"])
            payee = find(row["to_type"], row["to_institution"], row["to_ref"])
            if not payer or not payee or payer is payee or (payer["id"], payee["id"]) in seen:
                continue
            seen.add((payer["id"], payee["id"]))
            payer["pays"].append(brief(payee))
            payee["paid_from"].append(brief(payer))
            out.append({"relation": "pays", "from": brief(payer), "to": brief(payee),
                        "from_asset_id": payer["asset_id"], "to_asset_id": payee["asset_id"],
                        "evidence": json.loads(row["evidence_json"]), "mentions": row["mentions"]})
        return out

    @staticmethod
    def _lead_next_step(row: Any) -> str:
        institution = row["institution"]
        refs = json.loads(row["masked_refs_json"])
        ref = f" quoting reference {refs[0]}" if refs else ""
        if institution and not _institution_known(institution):
            return (f"Check that {institution} is real and find its official contact (website, branch "
                    f"or regulator list). Then ask its claims team about accounts held{ref}.")
        if row["asset_type"] == "liability":
            return f"Notify {institution or 'the lender'}{ref}; ask whether loan-protection insurance applies."
        if institution and institution.startswith("Employer:"):
            return "Write to the employer's HR with the death certificate asking about PF/pension, gratuity, group life cover and final dues."
        if institution:
            return (f"Contact {institution}'s bereavement / deceased-claims team{ref} with the death "
                    "certificate; ask for all accounts held and the nominee on record.")
        return "Corroborate with another source (statement, email, SMS) to identify the institution."

    @staticmethod
    def _plan(have: set[str], sources: set[str], documents: set[str],
              leads: list[dict[str, Any]]) -> list[dict[str, str]]:
        steps: list[dict[str, str]] = []

        def add(priority: str, title: str, why: str, action: str) -> None:
            steps.append({"priority": priority, "title": title, "why": why, "action": action})

        if "death_certificate" not in have and "death_certificate" not in documents:
            add("now", "Obtain several certified death-certificate copies",
                "Every institution needs one before discussing the deceased's accounts.",
                "Request 5-10 certified copies from the registrar.")
        if "phone_access" in have and "sms_export" not in sources:
            add("now", "Export SMS from the phone (highest yield)",
                "Bank, card, insurer and broker alerts arrive by SMS and name the institution and last digits.",
                "Use an SMS backup app to export XML/CSV, then upload as 'Phone SMS export'.")
        elif "phone_number" in have and "phone_access" not in have:
            add("now", "Keep the phone number alive",
                "OTPs and alerts keep arriving; losing the number loses the trail.",
                "Pay the bill; ask the operator about transferring ownership to the legal heir.")
        if "email_access" in have and "email_export" not in sources:
            add("now", "Export the mailbox",
                "Statements, premium reminders and contract notes are usually emailed.",
                "Google Takeout → Mail (.mbox) or save key messages as .eml, then upload as 'Email export'.")
        elif "email_address" in have and "email_access" not in have:
            add("soon", "Start the provider's deceased-user process",
                "Lawful access unlocks the richest source of statements.",
                "See the access-recovery guide below for Google, Apple and Microsoft.")
        if "cloud_access" in have and "cloud_export" not in sources:
            add("soon", "Scan cloud storage",
                "Wills, policies and deeds are often saved as PDFs with telling file names.",
                "Download Drive/OneDrive/Dropbox folders as ZIP (or paste a file listing) and upload as 'Cloud export'.")
        if "document" not in sources and not (documents - {"death_certificate", "identity_document"}):
            add("now", "Upload one bank statement (even a single page)",
                "One statement reveals recurring debits: insurance premiums, SIPs, loan EMIs, cards — each a new lead.",
                "Upload it as 'Document'; every line is scanned for payees.")
        if {"name_dob", "national_id"} & have:
            add("soon", "Run official unclaimed-asset searches",
                "Name + DOB + ID are enough for government and industry tracing services.",
                "Use the 'official tracing' links in the coverage map for your jurisdiction.")
        strong = [l for l in leads if l["status"] == "new" and l["confidence"] >= 0.6]
        if strong:
            add("now", f"Review {len(strong)} high-confidence lead(s)",
                "Corroborated across sources or carries an account reference.",
                "Promote real ones to the asset register, then open a claim tracker.")
        institutions = sorted({l["institution"] for l in leads if l["institution"]
                               and l["status"] != "dismissed"})[:6]
        if institutions:
            add("soon", "Search other sources for the institutions already found",
                "Each institution found in one source can be confirmed—and expanded—in another.",
                "Search email/SMS/cloud for: " + ", ".join(institutions))
        if not steps:
            add("soon", "Fill the gaps", "Every category marked 'gap' still needs a source.",
                "Follow the 'where to look' advice in the coverage map.")
        order = {"now": 0, "soon": 1}
        return sorted(steps, key=lambda s: order[s["priority"]])
