"""Decide which messages in a mixed inbox are worth scanning for assets.

A real mailbox or phone is mostly noise: one-time codes, marketing, scams,
deliveries and personal chat. Many of those *look* financial ("term insurance
from Rs 490/month", "OTP for your HDFC card XX7712"), so a keyword match is
not enough. A message is relevant only when it shows the person actually
holds something: an account, policy, folio, loan, wallet or property.

Rules, in order:

1. one-time codes are never processed (security, and they prove nothing)
2. suspected phishing / prize scams are dropped
3. a masked account / policy / folio / UAN / PRAN / property number -> relevant,
   even if the message also carries a marketing footer
4. marketing with no such number -> dropped
5. an ownership phrase ("your demat account", "contract note", "in the name
   of") from a known institution or with an asset cue -> relevant
6. finance words alone (newsletters, job ads, generic tips) -> dropped
7. everything else is personal or unrelated -> dropped
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from trove_agent.discovery.bootstrap import (ACCOUNT_PATTERN, CUE_PATTERNS, FILE_NAME_CUES,
                                             INSTITUTION_PATTERNS, WILL_NAMES, _norm)

# reasons a message is skipped (counts are reported, content never is)
ONE_TIME_CODE = "one_time_code"
PHISHING = "suspected_phishing"
MARKETING = "marketing"
NO_OWNERSHIP = "finance_mention_only"
UNRELATED = "personal_or_unrelated"
NOT_OPENED = "not_opened"  # email whose header showed nothing financial
MEDIA = "media_file"  # photos and other files with no text to read
UNREADABLE = "unreadable"  # a document Trove could not open

_CODE_WORDS = r"(?:otp|one[- ]time (?:password|code)|verification code|security code|login code)"
ONE_TIME_CODE_PATTERN = re.compile(
    rf"{_CODE_WORDS}\D{{0,40}}\b\d{{4,8}}\b|\b\d{{4,8}}\b\D{{0,20}}\bis (?:your|the)\b[^.]{{0,20}}{_CODE_WORDS}",
    re.IGNORECASE)

_LINK = r"(?:https?://|www\.|bit\.ly|\b[a-z0-9-]+\.[a-z]{2,}/)"
_THREAT = r"(?:blocked|suspended|will be closed|deactivated|expired|expire[sd]? today)"
PHISHING_PATTERNS = (
    # urgency + KYC/verification + a link
    re.compile(rf"(?=.*{_THREAT})(?=.*(?:kyc|verify|update))(?=.*{_LINK})", re.IGNORECASE | re.DOTALL),
    # prize / lottery
    re.compile(r"\b(?:you(?:r number)? (?:have )?won|lucky draw|lottery|claim your (?:prize|reward))\b",
               re.IGNORECASE),
    # asks for secrets
    re.compile(r"\b(?:send|share|reply with)\b[^.]{0,30}\b(?:account number|pin|password|cvv|otp|card number)\b",
               re.IGNORECASE),
)

MARKETING_PATTERN = re.compile(
    r"\b(?:offer|sale|cashback|coupon|discount|pre-?approved|limited (?:time|period)|hurry|"
    r"(?:apply|buy|shop|upgrade|recharge|call|subscribe) now|exclusive|newsletter|read more|"
    r"to watch|starts? at|save \d+%)\b|\d+% off",
    re.IGNORECASE)

# identifiers that only appear when the person holds the thing
STRONG_ID_PATTERN = re.compile(
    r"\b(?:plot|survey|khata|property id)\s*no\.?\s*[\d/]+|\bclient id\s*[Xx*]{2,}\d+",
    re.IGNORECASE)

OWNERSHIP_PATTERN = re.compile(
    r"\byour\b[^.]{0,30}\b(?:a/c|account|policy|wallet|demat|portfolio|deposit|loan|card|folio|passbook)\b|"
    r"\b(?:contract note|consolidated account statement|in the name of|e-?statement|policyholder|"
    r"passbook|maturity|premium (?:of|due|received|paid)|credited to|debited from)\b",
    re.IGNORECASE)

# whole words for short terms, so "reminder" does not match "emi"
FINANCIAL_HEADER = re.compile(
    r"\b(?:emi|nav|sip|tax|epf)\b|"
    r"\b(?:statement|premium|polic|folio|account|a/c|deposit|dividend|contract note|pension|"
    r"provident|insurance|invest|demat|loan|credit card|portfolio|wallet|passbook|crypto)",
    re.IGNORECASE)


# any sign of money at all; used to decide whether an "unrelated" item is worth an AI look
MONEY_WORDS = re.compile(
    r"(?:\brs\.?\s?\d|\binr\b|₹|\brupees?\b|\blakhs?\b|\bcrores?\b|\bbank\b|\bfunds?\b|\bchits?\b|"
    r"\bgold\b|\bloans?\b|\bdeposits?\b|\bpolic(?:y|ies)\b|\bshares?\b|\baccounts?\b|"
    r"\bpassbook\b|\bpledged?\b|\binvest|\bsavings\b|\bpension\b|\blocker\b|\bkhata\b)",
    re.IGNORECASE)


@dataclass(frozen=True)
class Verdict:
    relevant: bool
    reason: str


def _institution_or_cue(text: str) -> bool:
    haystack = _norm(text)
    return (any(p.search(haystack) for _, _, p in INSTITUTION_PATTERNS)
            or any(p.search(haystack) for p in CUE_PATTERNS.values()))


WILL_SUBJECT_PATTERN = re.compile(r"\b(?:last will|your will|testament|codicil|probate)\b", re.IGNORECASE)


def _telling_file_name(name: str) -> bool:
    lowered = name.casefold()
    return bool(WILL_FILE_PATTERN.search(name)
                or any(cue in lowered for cues in FILE_NAME_CUES.values() for cue in cues)
                or FINANCIAL_HEADER.search(name.replace("_", " ")))


def screen_header(sender: str, subject: str, attachment_names: tuple[str, ...] | list[str] = ()) -> Verdict:
    """Decide from sender, subject and attachment names whether an email is worth opening."""
    header = f"{sender} {subject}"
    if ONE_TIME_CODE_PATTERN.search(header) or re.search(_CODE_WORDS, subject, re.IGNORECASE):
        return Verdict(False, ONE_TIME_CODE)
    if any(p.search(header) for p in PHISHING_PATTERNS[1:]):
        return Verdict(False, PHISHING)
    if MARKETING_PATTERN.search(subject):
        return Verdict(False, MARKETING)
    if (FINANCIAL_HEADER.search(header) or _institution_or_cue(header)
            or WILL_SUBJECT_PATTERN.search(subject)
            or any(_telling_file_name(n) for n in attachment_names)):
        return Verdict(True, "open")
    return Verdict(False, NOT_OPENED)


def classify(sender: str, subject: str, body: str) -> Verdict:
    """Full decision for a message whose body is available (email body or SMS)."""
    text = f"{subject}\n{body}"
    if ONE_TIME_CODE_PATTERN.search(text):
        return Verdict(False, ONE_TIME_CODE)
    if any(p.search(text) for p in PHISHING_PATTERNS):
        return Verdict(False, PHISHING)
    if ACCOUNT_PATTERN.search(text) or STRONG_ID_PATTERN.search(text):
        return Verdict(True, "holding_identifier")
    if MARKETING_PATTERN.search(text):
        return Verdict(False, MARKETING)
    known = _institution_or_cue(f"{sender} {text}")
    if OWNERSHIP_PATTERN.search(text) and known:
        return Verdict(True, "ownership_language")
    if known:
        return Verdict(False, NO_OWNERSHIP)
    return Verdict(False, UNRELATED)



WILL_FILE_PATTERN = re.compile(rf"(?:^|[^a-z])(?:{'|'.join(WILL_NAMES)})(?:[^a-z]|$)", re.IGNORECASE)


def classify_message(sender: str, subject: str, text: str,
                     attachment_names: tuple[str, ...] | list[str] = ()) -> Verdict:
    """An opened email: body plus the text of its attachments. A will attachment is always kept."""
    first = classify(sender, subject, text)
    if not first.relevant and first.reason in (ONE_TIME_CODE, PHISHING):
        return first
    if any(WILL_FILE_PATTERN.search(n) for n in attachment_names):
        return Verdict(True, "will_or_testament")
    return first


def classify_file(folder: str, name: str, content: str) -> Verdict:
    """Decide for a cloud-drive file: a will is always kept; otherwise judge its text."""
    if WILL_FILE_PATTERN.search(name):
        return Verdict(True, "will_or_testament")
    return classify(folder, name.replace("_", " "), content)
