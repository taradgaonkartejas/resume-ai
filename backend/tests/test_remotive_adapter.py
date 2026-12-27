"""PART-03: the Remotive adapter parses a RECORDED fixture only — CI never
calls remotive.com. The sandbox had live access when the fixture was
recorded (2026-10-25); treat fixture refreshes as deliberate acts.

ToS encoded in the adapter's docstring (max ~4 calls/day, link-back): the
rate guard lives in job_search_service, not here — the adapter is a pure
parser + one GET.
"""

from app.jobs.adapters.remotive import RemotiveAdapter
from app.jobs.normalise import html_to_text, parse_k_salary

# Shape verified live on 2026-10-25; two rows is enough to catch field drift.
RECORDED = {
    "job-count": 2,
    "jobs": [
        {
            "id": 2091161,
            "url": "https://remotive.com/remote-jobs/software-dev/backend-engineer-2091161",
            "title": "Backend Engineer",
            "company_name": "Acme Labs",
            "candidate_required_location": "India",
            "salary": "70K-80K",
            "publication_date": "2026-10-22T18:40:19",
            "description": "<p>Build <b>APIs</b> in FastAPI &amp; PostgreSQL.</p>",
            "tags": ["python", "fastapi"],
            "job_type": "full_time",
            "category": "Software Development",
        },
        {
            "id": 2091162,
            "url": "https://remotive.com/remote-jobs/software-dev/platform-eng-2091162",
            "title": "Platform Engineer",
            "company_name": "Globex",
            "candidate_required_location": "Worldwide",
            "salary": "",
            "publication_date": "2026-10-21T09:00:00",
            "description": "<ul><li>Kubernetes</li></ul>",
            "tags": [],
            "job_type": "full_time",
            "category": "Software Development",
        },
    ],
}


def test_parses_recorded_rows_into_raw_postings():
    adapter = RemotiveAdapter()
    postings = adapter.parse(RECORDED)
    assert len(postings) == 2
    first = postings[0]
    assert first.source == "remotive"
    assert first.source_job_id == "2091161"
    assert first.title == "Backend Engineer"
    assert first.company == "Acme Labs"
    assert first.location == "India"
    assert first.remote_type == "remote"  # Remotive is remote-only
    assert first.salary_min == 70000 and first.salary_max == 80000
    assert first.salary_is_predicted is True  # free-text salary is a guess
    assert first.posted_at is not None and first.posted_at.year == 2026
    assert first.tags == ["python", "fastapi"]
    assert first.url.startswith("https://remotive.com/")
    # Remotive's listing page IS the apply surface for Tier B: it redirects.
    assert first.apply_kind == "external"


def test_html_is_stripped_to_text_but_html_kept():
    postings = RemotiveAdapter().parse(RECORDED)
    assert postings[0].description_text == "Build APIs in FastAPI & PostgreSQL."
    assert "<p>" in postings[0].description_html
    assert postings[1].description_text == "Kubernetes"


def test_missing_and_malformed_fields_degrade_not_raise():
    """Vendor rows routinely lack salary/description — an adapter that raises
    on the first odd row kills the whole run; PART-03 says degrade."""
    row = {"id": 1, "title": "X", "company_name": "Y", "url": "https://x"}
    postings = RemotiveAdapter().parse({"jobs": [row]})
    assert len(postings) == 1
    assert postings[0].description_text == ""
    assert postings[0].salary_min is None


def test_parse_k_salary_units():
    assert parse_k_salary("70K-80K") == (70000, 80000, "")
    assert parse_k_salary("$90k – $110k") == (90000, 110000, "USD")
    assert parse_k_salary("") == (None, None, "")
    assert parse_k_salary("₹12L-₹15L") == (1200000, 1500000, "INR")


def test_html_to_text_unescapes_entities():
    assert html_to_text("<p>A &amp; B</p>") == "A & B"
    assert html_to_text("") == ""
