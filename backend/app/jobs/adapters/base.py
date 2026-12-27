"""SearchAdapter protocol and the RawPosting shape every source returns.

Keeping the two separate is the whole point of DESIGN-JOBS §3: an adapter
that searches is never nudged toward applying, and the apply side (Part 5)
never knows which adapter a posting came from — it reads apply_kind and a
playbook, nothing else.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:  # avoid the import cycle the module docstring warns about
    from app.models import JobSearchProfile

# How often the watcher (scheduler.py) re-polls a source per active profile,
# when the adapter doesn't declare its own `poll_every`. Daily is the safe
# default for a new adapter whose rate limits nobody has read yet.
DEFAULT_POLL_EVERY = timedelta(hours=22)


def poll_interval(adapter: object) -> timedelta:
    """The adapter's declared cadence, or the conservative daily default.
    Adding a source = one adapter file with a `poll_every`; the scheduler
    picks it up with no other change."""
    every = getattr(adapter, "poll_every", None)
    return every if isinstance(every, timedelta) and every > timedelta(0) else DEFAULT_POLL_EVERY


@dataclass
class RawPosting:
    """Normalised vendor row BEFORE persistence.

    Field-for-field the JobPosting columns minus provenance (seen_on,
    content_hash, last_seen_at are owned by the service so an adapter bug
    can never rewrite merge history).
    """

    source: str  # "remotive" | "adzuna" | ...
    source_job_id: str
    url: str  # where it was found (link-back for ToS)
    apply_url: str  # where applying actually starts
    apply_kind: str  # ats_form | portal | easy_apply | external
    title: str
    company: str
    location: str
    remote_type: str  # remote | hybrid | onsite | ""
    description_text: str  # plain text — feeds scoring + tailor graph
    description_html: str  # kept verbatim for the detail panel
    salary_min: int | None
    salary_max: int | None
    salary_currency: str
    salary_is_predicted: bool
    posted_at: datetime | None
    tags: list[str] = field(default_factory=list)
    # Which ATS the apply form belongs to when the adapter can vouch for it
    # (boards tag themselves; aggregators leave "" and resolve_route one-hops).
    ats_vendor: str = ""


class SearchAdapter(Protocol):
    """Every source implements exactly this; nothing may reach outside it.

    `search` gets a profile and returns raw rows. `enabled` lets the service
    drop an adapter whose key is a placeholder (same contract as
    llm.resolve_chain) WITHOUT turning a missing key into a run failure.
    Optional `poll_every: timedelta` sets the watcher cadence (see
    `poll_interval`); omit it and the source is polled daily.
    """

    source: str

    def enabled(self) -> bool: ...

    def search(self, profile: JobSearchProfile, cursor: dict | None = None) -> list[RawPosting]: ...
