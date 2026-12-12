"""AI second look for discovery: only where the rules are unsure.

The rules stay in charge. The AI is asked only in three cases:

1. **Unsure items.** An opened message or file that the rules rejected only
   because they saw no known institution or no ownership words
   (``finance_mention_only``, or ``personal_or_unrelated`` with a money word
   such as "Rs", "chit", "gold" or "loan"). One-time codes, phishing,
   marketing, unopened mail and chat with no money words are never sent.
2. **Unknown institutions.** A kept item where the rules found no institution
   they know (for example a co-operative bank or a chit fund).
3. **Pictures.** A photo or scan with a telling name, or attached to an email
   that was opened. Other photos (holidays, family) are never sent.

Every AI lead carries the quoted words as evidence and starts with "AI:", so
reviewers can see where it came from. A lead from the AI alone has low
confidence until another source confirms it.
"""

from __future__ import annotations

from typing import Any

from trove_agent.agents.llm_tasks import IMAGE_MIME, LlmTasks
from trove_agent.core.store import IntegrationError
from trove_agent.discovery import relevance
from trove_agent.discovery.bootstrap import INSTITUTION_PATTERNS, SignalExtractor, _norm

UNSURE = (relevance.NO_OWNERSHIP, relevance.UNRELATED)
MAX_CALLS = 80
AI_PREFIX = "AI: "


def known_institution(name: str) -> str | None:
    """Trove's own name for an institution the AI named, if it is on the list."""
    haystack = _norm(name)
    for canonical, _, pattern in INSTITUTION_PATTERNS:
        if pattern.search(haystack) or canonical.casefold() == name.casefold():
            return canonical
    return None


class AiReviewer:
    def __init__(self, tasks: LlmTasks, names: tuple[str, ...] = ()) -> None:
        self.tasks = tasks
        self.names = names
        self.extractor = SignalExtractor()
        self.calls = 0
        self.errors = 0

    def _budget(self) -> bool:
        return self.calls < MAX_CALLS

    @staticmethod
    def _bump(stats: dict[str, Any], key: str) -> None:
        stats[key] = stats.get(key, 0) + 1

    def _signals(self, text: str, context: str, descriptor: str,
                 need_institution: bool) -> list[dict[str, Any]]:
        if not self._budget():
            return []
        self.calls += 1
        try:
            leads = self.tasks.find_leads(text, context, self.names)
        except IntegrationError:
            self.errors += 1
            return []
        signals = []
        for lead in leads:
            name = lead.institution
            if name and name.isupper():
                name = name.title()  # "KARNATAKA GRAMIN BANK" from a scan
            institution = name and (known_institution(name) or name)
            if need_institution and not institution:
                continue
            signals.append({
                "asset_type": lead.asset_type, "institution": institution or None,
                "masked_refs": [],
                "evidence": f"{AI_PREFIX}{descriptor} says “{lead.quote[:110]}”"[:220],
            })
        return signals

    def second_look(self, verdict: relevance.Verdict, text: str, context: str, descriptor: str,
                    stats: dict[str, Any]) -> list[dict[str, Any]] | None:
        """For an item the rules rejected: AI signals if it is relevant after all, else None."""
        if verdict.relevant or verdict.reason not in UNSURE or not text.strip():
            return None
        if verdict.reason == relevance.UNRELATED and not relevance.MONEY_WORDS.search(text):
            return None  # family chat, recipes and the like are never sent
        self._bump(stats, "ai_reviewed")
        signals = self._signals(text, context, descriptor, need_institution=False)
        if not signals:
            return None
        self._bump(stats, "ai_kept")
        return signals

    def name_institutions(self, text: str, context: str, descriptor: str,
                          stats: dict[str, Any]) -> list[dict[str, Any]]:
        """For a kept item where the rules know no institution: ask the AI to name it."""
        if not text.strip():
            return []
        found = self.extractor.extract(text, descriptor, extra_hint=context)
        if any(s["institution"] for s in found):
            return []
        signals = self._signals(text, context, descriptor, need_institution=True)
        if signals:
            self._bump(stats, "ai_institutions")
        return signals

    def read_picture(self, name: str, mime: str, raw: bytes, stats: dict[str, Any]) -> str | None:
        if mime not in IMAGE_MIME or not self._budget():
            return None
        self.calls += 1
        try:
            text = self.tasks.read_picture(raw, mime)
        except IntegrationError:
            self.errors += 1
            return None
        self._bump(stats, "pictures_read")
        return text or None

    @staticmethod
    def picture_worth_reading(name: str) -> bool:
        """Only pictures whose name suggests a document; never holiday or family photos."""
        return bool(relevance.WILL_FILE_PATTERN.search(name)) or relevance._telling_file_name(name) \
            or any(word in name.casefold() for word in ("scan", "locker", "receipt", "certificate",
                                                        "bond", "card", "key"))

    def summary(self) -> dict[str, Any]:
        return {"used": True, "calls": self.calls, "errors": self.errors}
