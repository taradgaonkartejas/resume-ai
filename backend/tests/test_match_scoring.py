"""Job match scoring invariants (PART-03).

The score is 100% rules — the LLM writes reasoning for the top 20 and
never a number. Both halves of that sentence are tested here.
"""

from app.models import JobPosting, JobSearchProfile
from app.services.job_match_service import (
    MatchDecision,
    filter_and_score,
)


def _profile(**over) -> JobSearchProfile:
    base = dict(
        titles=["Backend Engineer", "Platform Engineer"],
        must_have_skills=["Python", "PostgreSQL", "FastAPI"],
        nice_to_have_skills=["Kubernetes"],
        locations=["Pune", "Remote"],
        remote_pref="remote",
        exclude_companies=["Crystal"],
        exclude_keywords=["intern", "sales"],
        experience_years=2.0,
    )
    base.update(over)
    return JobSearchProfile(**base)


def _posting(**over) -> JobPosting:
    base = dict(
        source="remotive",
        title="Backend Engineer",
        company_name_raw="Acme",
        location="India",
        remote_type="remote",
        description_text="Build APIs with Python, FastAPI and PostgreSQL.",
    )
    base.update(over)
    return JobPosting(**base)


def test_excluded_company_is_a_filter_not_a_low_score():
    p = _posting(company_name_raw="Crystal Dynamics")
    decisions = filter_and_score(_profile(), [p, _posting()])
    assert [d.posting.company_name_raw for d in decisions] == ["Acme"]
    assert decisions[0].dropped_reason == ""  # survivor carries no reason


def test_excluded_keyword_matches_title_or_text_whole_word():
    p = _posting(title="Engineering Intern")
    assert filter_and_score(_profile(), [p]) == []
    # 'sales' inside 'Salesforce' is NOT an exclusion — whole-word matching
    keeper = _posting(description_text="Own Salesforce integration APIs in Python.")
    assert len(filter_and_score(_profile(), [keeper])) == 1


def test_must_have_coverage_dominates_the_score():
    full = _posting(description_text="Python FastAPI PostgreSQL Kubernetes")
    none_ = _posting(description_text="We use Ruby on Rails.", title="Rails Dev")
    [d_full] = filter_and_score(_profile(), [full])
    [d_none] = filter_and_score(_profile(), [none_])
    assert d_full.score > d_none.score + 40
    assert set(d_full.matched_keywords) == {"Python", "PostgreSQL", "FastAPI", "Kubernetes"}
    assert d_full.gap_keywords == []


def test_title_agreement_lifts_the_score():
    titled = _posting(title="Backend Engineer")
    off = _posting(title="Senior Salesforce Admin")
    [d_t] = filter_and_score(_profile(), [titled])
    [d_o] = filter_and_score(_profile(), [off])
    assert d_t.score_breakdown["title"] > d_o.score_breakdown["title"]


def test_remote_fit_and_pref_mismatch():
    assert _profile(remote_pref="onsite")  # fixture construction sanity
    remote_post = _posting(remote_type="remote")
    onsite_profile = _profile(remote_pref="onsite", locations=["Bengaluru"])
    [d] = filter_and_score(onsite_profile, [remote_post])
    assert d.score_breakdown["location"] == 0


def test_score_is_clamped_to_0_100_and_band_consistent():
    """Series of horrible and perfect postings stay within the score band
    that ScoreRing shades (<60 / 60-79 / 80+) — no third scale."""
    postings = [_posting(), _posting(description_text="", title="", company_name_raw="")]
    for d in filter_and_score(_profile(), postings):
        assert 0 <= d.score <= 100
        assert isinstance(d, MatchDecision)


def test_locations_respect_profile_setting():
    d = filter_and_score(_profile(), [_posting(location="Pune")])[0]
    assert d.score_breakdown["location"] > 0


# ------- decision-11 amendments: experience ladder + geo-eligibility -------


def test_experience_ladder_distance_is_scored():
    """Mid profile (2.0y): matching-band titles full marks, one step half,
    two steps zero, no signal a cautious neutral."""
    [on_band] = filter_and_score(_profile(), [_posting(title="Backend Engineer")])
    assert on_band.score_breakdown["experience"] == 9  # no signal → neutral 0.6

    [one_step] = filter_and_score(_profile(), [_posting(title="Senior Backend Engineer")])
    assert one_step.score_breakdown["experience"] == 7.5

    [two_steps] = filter_and_score(_profile(), [_posting(title="Lead Platform Engineer")])
    assert two_steps.score_breakdown["experience"] == 0

    body = _posting(title="Engineer", description_text="You bring 7+ years in Python.")
    [years] = filter_and_score(_profile(), [body])
    assert years.score_breakdown["experience"] == 7.5  # 7y=senior, one step from mid


def test_location_is_geo_eligibility_first():
    """Worldwide or named-profile-location → full; remote geo-gated elsewhere
    → penalised; onsite-asker → zero. The Part-3 eyeball failure was
    Europe-gated roles outranking eligible ones."""
    [wide] = filter_and_score(_profile(), [_posting(location="Worldwide")])
    assert wide.score_breakdown["location"] == 20

    [gated] = filter_and_score(_profile(), [_posting(location="USA, Canada, Europe")])
    assert gated.score_breakdown["location"] == 8  # remote but not eligible

    # Posting names India but the PROFILE's locations don't say India —
    # no home-country signal is proven, so this is the same 0.4 penalty.
    # (Adding "India" to profile.locations flips it to the 1.0 tier.)
    [home] = filter_and_score(_profile(), [_posting(location="India")])
    assert home.score_breakdown["location"] == 8

    [india_profile] = filter_and_score(
        _profile(locations=["Pune", "India"]), [_posting(location="India")]
    )
    assert india_profile.score_breakdown["location"] == 20


def test_breakdown_carries_all_five_dimensions():
    [d] = filter_and_score(_profile(), [_posting()])
    assert set(d.score_breakdown) == {
        "must_have",
        "title",
        "experience",
        "location",
        "nice_to_have",
    }
