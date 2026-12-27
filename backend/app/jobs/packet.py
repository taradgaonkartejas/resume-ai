"""ApplicationPacket (PART-05).

DESIGN-JOBS §6: the engine is handed a packet with NAMED values; the
playbook says where each semantic name goes. The same packet fills
Greenhouse and Lever unchanged — its contract is semantic
(`first_name`/`full_name` both map out of `given_name`/`family_name`),
never positional.

The packet is built from the three places personal facts already live:
the resume's parsed contact block, the search profile (location), and the
answer bank (schema from PART-01). Nothing here is invented by a model —
"never fabricate an answer" is a standing jobs guardrail — so a missing
value lands in FillReport.unresolved, not in the form.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class ApplicationPacket:
    """Named application facts. Every value is either present or absent;
    absence is honest (nothing filled, report says missing)."""

    given_name: str = ""
    family_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    linkedin_url: str = ""
    github_url: str = ""
    portfolio_url: str = ""
    website: str = ""
    resume_path: str = ""
    cover_letter_text: str = ""
    # Screening-question answers the user has ALREADY supplied once (the
    # answer bank): question text → value. The engine only fills from this
    # dict; a question not in the bank is reported, never guessed.
    answers: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # A packet whose resume file does not exist at PACK time should
        # surface here, not mid-fill with a Playwright locator error.
        if self.resume_path and not Path(self.resume_path).exists():
            raise ValueError(f"resume_path does not exist: {self.resume_path}")

    @property
    def full_name(self) -> str:
        return " ".join(x for x in (self.given_name, self.family_name) if x).strip()

    # ---- mapping out: playbook semantic names -> packet values ----------

    def _field_value(self, name: str) -> str | None:
        """One semantic field → the packet's value, or None if absent.
        This vocabulary covers what the YAMLs reference today; an unknown
        name means the YAML ran ahead of the code — it surfaces in
        unresolved, loudly."""
        mapping = {
            "first_name": self.given_name,
            "last_name": self.family_name,
            "full_name": self.full_name,
            "email": self.email,
            "phone": self.phone,
            "location": self.location,
            "linkedin_url": self.linkedin_url,
            "website": self.website or self.portfolio_url,
            "portfolio": self.portfolio_url,
            "github": self.github_url,
            "twitter": "",
            "other_url": self.website,
            "resume": self.resume_path,
            "cover_letter": self.cover_letter_text,
        }
        if name not in mapping:
            return None
        v = mapping[name]
        return v if v else None

    def answer_for(self, question_text: str) -> str | None:
        """Screening-answer lookup keyed case/space-insensitively, so the
        bank's "Are you authorized…" line matches a site's phrasing variant.
        Only exact / full-prefix matches return — nearest-neighbour answers
        are a hazard, not a help."""
        # rstrip terminal punctuation: "… in India?" must match bank key
        # "Are you authorized to work in India" (prefix uses word boundary
        # — 'india?' vs 'india' fails a startswith(key+" ") check otherwise).
        norm = lambda t: re.sub(r"\s+", " ", t.strip().lower()).rstrip("?!.")  # noqa: E731
        needle = norm(question_text)
        for k, v in self.answers.items():
            key = norm(k)
            if needle == key or (needle and key and needle.startswith(key + " ")):
                return v
        return None


def _classify_links(links) -> dict[str, str]:
    """contact.links is a LIST of tokens ('github.com/me', 'linkedin.in…');
    classify by host substring. A dict form is also accepted for callers
    that already know their slots."""
    if isinstance(links, dict):
        return {k: str(v) for k, v in links.items() if v}
    out: dict[str, str] = {}
    for raw in links or []:
        url = str(raw).strip()
        low = url.lower()
        if not url:
            continue
        if not low.startswith(("http://", "https://", "mailto:", "tel:")):
            url = "https://" + url.lstrip("@/")
        if "linkedin.com" in low:
            out.setdefault("linkedin", url)
        elif "github.com" in low:
            out.setdefault("github", url)
        elif any(t in low for t in ("t.co/", "twitter.com", "x.com")):
            out.setdefault("twitter", url)
        else:
            out.setdefault("website", url)
    return out


def build_packet(
    contact: dict,
    *,
    resume_path: str,
    profile_location: str = "",
    answers: dict[str, str] | None = None,
) -> ApplicationPacket:
    """From the resume's parsed contact dict ({name,email,phone,links…}) —
    the frontend contract carries it as the resume `contact` object — build
    one packet. Splitting the name on the FIRST/LAST token keeps two-token
    names right and stays safe on long ones."""
    name = str(contact.get("name") or "").strip()
    parts = name.split()
    given = parts[0] if parts else ""
    family = parts[-1] if len(parts) > 1 else ""
    links = _classify_links(contact.get("links"))
    return ApplicationPacket(
        given_name=given,
        family_name=family,
        email=str(contact.get("email") or ""),
        phone=str(contact.get("phone") or ""),
        location=profile_location or str(contact.get("location") or ""),
        linkedin_url=links.get("linkedin", ""),
        github_url=links.get("github", ""),
        portfolio_url=links.get("portfolio", ""),
        website=links.get("website", ""),
        resume_path=resume_path,
        answers=dict(answers or {}),
    )
