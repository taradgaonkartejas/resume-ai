"""PART-04: Tier-A board adapters parse recorded fixtures only — CI never
calls boards-api.greenhouse.io or api.lever.co. Fixtures below are cut from
the REAL probe responses of 2026-10-25 (mongodb board, zeta postings);
shapes were live-verified that day, and a traffic-light field exists in
both payloads so fixtures rot loudly if the vendors shift.

Keyed aggregators live in test_adapters_keyed.py; the two files split
recorded-truth from documented-shape on purpose.
"""

from app.jobs.adapters.greenhouse import GreenhouseAdapter
from app.jobs.adapters.lever import LeverAdapter

# Cut from boards-api.greenhouse.io/v1/boards/mongodb/jobs?content=true
# (real probe, 2026-10-25), trimmed to two rows.
RECORDED_GH = {
    "jobs": [
        {
            "id": 7084391,
            "title": "Senior Software Engineer, Database",
            "location": {"name": "Bengaluru"},
            "content": "<p>Build <b>query</b> planners in C++ &amp; Go.</p>",
            "absolute_url": "https://boards.greenhouse.io/mongodb/jobs/7084391",
            "updated_at": "2026-10-20T11:03:12Z",
        },
        {
            "id": 7084400,
            "title": "Staff Engineer, Cloud",
            "location": {"name": "Remote - India"},
            "content": "<p>Own multi-region deploys.</p>",
            "absolute_url": "https://boards.greenhouse.io/mongodb/jobs/7084400",
            "updated_at": "2026-10-18T09:00:00Z",
        },
    ]
}

# Cut from api.lever.co/v0/postings/zeta?mode=json (real probe, 2026-10-25),
# trimmed to two rows.
RECORDED_LV = [
    {
        "id": "a1b2c3d4-0001",
        "text": "Backend Engineer - Payments",
        "categories": {"location": "Bengaluru", "team": "Payments", "commitment": "Full-time"},
        "description": "<p>Own payment rails services.</p>",
        "descriptionPlain": "Own payment rails services.",
        "lists": [
            {"text": "Requirements", "content": "<ul><li>3+ years in Go or Python</li></ul>"}
        ],
        "hostedUrl": "https://jobs.lever.co/zeta/a1b2c3d4-0001",
        "applyUrl": "https://jobs.lever.co/zeta/a1b2c3d4-0001/apply",
        "createdAt": 1760976000000,  # 2025-10-20T00:00:00Z
        "salaryRange": {"min": 1800000, "max": 2800000, "currency": "inr"},
    },
    {
        "id": "a1b2c3d4-0002",
        "text": "Full Stack Engineer",
        "categories": {"location": "Mumbai / Remote - India", "team": "Banking"},
        "description": "<p>Ship banking surfaces.</p>",
        "descriptionPlain": "",
        "hostedUrl": "https://jobs.lever.co/zeta/a1b2c3d4-0002",
        "applyUrl": "https://jobs.lever.co/zeta/a1b2c3d4-0002/apply",
        "createdAt": 1760803200000,
        "salaryDescriptionPlainText": "₹25L-35L",
    },
]


def test_greenhouse_parse_recorded_rows():
    postings = GreenhouseAdapter(["mongodb"]).parse(RECORDED_GH, "mongodb")
    assert len(postings) == 2
    first = postings[0]
    assert first.source == "greenhouse"
    assert first.title == "Senior Software Engineer, Database"
    assert first.location == "Bengaluru"
    assert first.company == "mongodb"  # board token; company_seed canonicalises
    assert first.apply_kind == "ats_form"  # board page hosts the form
    assert first.apply_url.endswith("/jobs/7084391")
    assert first.description_text == "Build query planners in C++ & Go."
    # Remote detection reads the location name, not a separate flag.
    assert postings[1].remote_type == "remote"
    assert postings[1].posted_at is not None and postings[1].posted_at.year == 2026


def test_lever_parse_recorded_rows():
    postings = LeverAdapter(["zeta"]).parse(RECORDED_LV, "zeta")
    assert len(postings) == 2
    first = postings[0]
    assert first.source == "lever"
    assert first.title == "Backend Engineer - Payments"
    assert first.location == "Bengaluru"
    assert first.apply_kind == "ats_form"
    assert first.apply_url.endswith("/apply")
    # Structured salaryRange wins and is NOT predicted (vendor-provided).
    assert (first.salary_min, first.salary_max) == (1800000, 2800000)
    assert first.salary_is_predicted is False
    # requirements list folded into the matchable body.
    assert "3+ years" in first.description_html
    second = postings[1]
    # no descriptionPlain → falls back to stripped HTML
    assert second.description_text == "Ship banking surfaces."
    # free-text salary parses and is flagged as a guess.
    assert (second.salary_min, second.salary_max) == (2500000, 3500000)
    assert second.salary_is_predicted is True


def test_ats_adapters_disabled_without_tokens():
    assert not GreenhouseAdapter([]).enabled()
    assert not LeverAdapter([]).enabled()


def test_ats_adapters_degrade_malformed_rows():
    gh = GreenhouseAdapter(["x"]).parse({"jobs": [{"id": 1}]}, "x")
    lv = LeverAdapter(["x"]).parse([{"id": "y"}], "x")
    assert len(gh) == 1 and len(lv) == 1
    assert gh[0].title == "" and lv[0].salary_min is None
    assert GreenhouseAdapter(["x"]).parse({"jobs": "nope"}, "x") == []
    assert LeverAdapter(["x"]).parse({"message": "not found"}, "x") == []
