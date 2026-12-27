"""PART-04 dedup: the three passes of DESIGN-JOBS §4, unit-tested pure.

No DB needed for pass behaviour: the service-side absorption is covered
over HTTP in test_job_search_feed; here it's canonicalisation, ranking,
and the semantic gate."""

from app.jobs.dedup import (
    SEMANTIC_THRESHOLD,
    DedupIndex,
    better_route,
    canonical_apply_url,
    content_hash,
    cosine_similarity,
    merge_fields,
    route_rank,
)


def test_canonical_url_strips_tracking_and_fragment():
    a = canonical_apply_url("https://boards.greenhouse.io/acme/jobs/12?utm_source=li#apply")
    b = canonical_apply_url("https://boards.greenhouse.io/acme/jobs/12?gclid=zzz/")
    c = canonical_apply_url("https://BOARDS.greenhouse.io/acme/jobs/12")
    assert a == b == c
    assert "utm_source" not in a
    # Query params ARE the identity on Greenhouse's old embed form — gh_jid
    # must SURVIVE; gh_src (their own tracking marker) must not.
    full = canonical_apply_url(
        "https://boards.greenhouse.io/embed/job_app?for=acme&token=12&gh_jid=12&utm_medium=x&gh_src=reddit"
    )
    assert "gh_jid=12" in full and "utm_medium" not in full and "gh_src" not in full


def test_content_hash_is_normalised_and_stable():
    h1 = content_hash("Senior  Engineer", "InMobi!!", " Bengaluru ")
    h2 = content_hash("senior engineer", "inmobi", "bengaluru")
    h3 = content_hash("senior engineer", "inmobi", "mumbai")
    assert h1 == h2 and h1 != h3


def test_route_precedence_is_the_pull_off_tierc():
    assert (
        route_rank("ats_form")
        > route_rank("portal")
        > route_rank("easy_apply")
        > route_rank("external")
    )
    assert better_route("external", "ats_form") == "ats_form"
    assert better_route("portal", "easy_apply") == "portal"
    assert route_rank("tandem_bicycle") == -1  # unknowns sort below everything


def test_merge_keeps_better_route_and_longer_description():
    winner = {
        "seen_on": ["remotive"],
        "apply_kind": "external",
        "apply_url": "https://remotive.com/j/1",
        "ats_vendor": "",
        "description_text": "short",
        "description_html": "<p>short</p>",
        "salary_min": None,
        "salary_max": None,
        "salary_currency": "",
        "salary_is_predicted": True,
        "posted_at": None,
    }
    loser = {
        "seen_on": ["greenhouse"],
        "apply_kind": "ats_form",
        "apply_url": "https://boards.greenhouse.io/inmobi/jobs/9",
        "ats_vendor": "greenhouse",
        "description_text": "much longer and richer " * 12,
        "description_html": "<article>x</article>",
        "salary_min": 1500000,
        "salary_max": 2500000,
        "salary_currency": "INR",
        "salary_is_predicted": False,
        "posted_at": None,
    }
    merged = merge_fields(winner, loser)
    assert merged["apply_kind"] == "ats_form"  # board beats aggregator (§4)
    assert merged["ats_vendor"] == "greenhouse"
    assert merged["seen_on"] == ["remotive", "greenhouse"]  # provenance kept
    assert merged["description_text"].startswith("much longer")
    assert merged["salary_min"] == 1500000 and merged["salary_is_predicted"] is False


def test_dedup_index_finds_by_url_then_hash_then_semantic():
    idx = DedupIndex()
    existing = {
        "apply_url": "https://boards.greenhouse.io/inmobi/jobs/9?utm_source=x",
        "content_hash": content_hash("Backend Engineer", "InMobi", "Bengaluru"),
        "apply_kind": "ats_form",
        "company_name_raw": "InMobi",
    }
    idx.add(0, existing)

    # Pass 1: tracking-param-different URL — same page.
    row = {
        "apply_url": "https://boards.greenhouse.io/inmobi/jobs/9?gh_src=jooble/",
        "content_hash": "deadbeef" * 8,
        "apply_kind": "external",
        "company_name_raw": "InMobi",
    }
    hit, via = idx.find_dup(row)
    assert hit == 0 and via == "apply_url"

    # Pass 2: different URL entirely, same title+company+location.
    row2 = {
        "apply_url": "https://jooble.org/jdp/55",
        "content_hash": content_hash("Backend Engineer", "inmobi", "Bengaluru"),
        "apply_kind": "external",
        "company_name_raw": "InMobi",
    }
    hit, via = idx.find_dup(row2)
    assert hit == 0 and via == "content_hash"

    # Pass 3: embeddings + same company + SAME ROLE (title gate).
    vec_a = [0.1, 0.9, 0.3]
    vec_b = [0.100001, 0.9000004, 0.299999]
    idx3 = DedupIndex()
    idx3.add(
        0,
        {
            "apply_url": "u1",
            "content_hash": "h",
            "apply_kind": "portal",
            "company_name_raw": "FamPay",
            "title": "Backend Engineer",
            "_emb_key": "a",
        },
    )
    found, via = idx3.find_dup(
        {
            "apply_url": "u2",
            "content_hash": "h2",
            "apply_kind": "external",
            "company_name_raw": "fampay",
            "title": "Engineer, Backend",
            "_emb_key": "b",
        },
        embeddings={"a": vec_a, "b": vec_b},
    )
    assert found == 0 and via == "semantic"

    # Same company requirement is a GATE, not a hint.
    miss, _ = idx3.find_dup(
        {
            "apply_url": "u3",
            "content_hash": "h3",
            "apply_kind": "external",
            "company_name_raw": "Zeta",
            "title": "Backend Engineer",
            "_emb_key": "b",
        },
        embeddings={"a": vec_a, "b": vec_b},
    )
    assert miss is None

    # Template guard (measured live 2026-11-08): same-company rows with
    # boilerplate-correlated embeddings must NOT merge distinct roles.
    miss, _ = idx3.find_dup(
        {
            "apply_url": "u4",
            "content_hash": "h4",
            "apply_kind": "external",
            "company_name_raw": "fampay",
            "title": "Analyst II - SIEM SecOps",
            "_emb_key": "b",
        },
        embeddings={"a": vec_a, "b": vec_b},
    )
    assert miss is None, "cosine says yes; §4's reworded-title clause says no"


def test_title_overlap_scale():
    from app.jobs.dedup import title_overlap

    assert title_overlap("Backend Engineer", "Engineer, Backend") == 1.0
    assert title_overlap("Senior Solutions Architect", "Advisory Solutions Architect") == 0.5
    assert title_overlap("Analyst II - SIEM SecOps", "Backend Engineer") == 0.0
    assert title_overlap("", "Anything") == 0.0


def test_cosine_sanity_and_threshold_value():
    assert cosine_similarity([1, 0], [1, 0]) > 0.999
    assert cosine_similarity([1, 0], [0, 1]) == 0.0
    assert cosine_similarity([], [1]) == -1.0  # defensive: no crash on bad input
    assert SEMANTIC_THRESHOLD == 0.93  # §4's pinned number, not drift-prone
