"""PART-04 route resolution: classify hosts, hop once, never crash a run.

Offline-only: the one-hop path gets injected fetches; `one_hop_http_get`
is the worker-side real network path and is deliberately not invoked in CI.
"""

from app.jobs.resolve_route import RouteDecision, classify_url, resolve_one_hop


def test_known_ats_hosts_classify_as_forms_and_portals():
    gh = classify_url("https://boards.greenhouse.io/inmobi/jobs/7084391")
    assert gh.apply_kind == "ats_form" and gh.ats_vendor == "greenhouse" and gh.trusted
    lv = classify_url("https://jobs.lever.co/fampay/abc-123/apply")
    assert lv.apply_kind == "ats_form" and lv.ats_vendor == "lever"
    wd = classify_url("https://walmart.wd1.myworkdayjobs.com/en-US/Careers/x")
    assert wd.apply_kind == "portal" and wd.ats_vendor == "workday"
    li = classify_url("https://www.linkedin.com/jobs/view/1234")
    assert li.apply_kind == "easy_apply"  # credentialed-native lane, not a form


def test_aggregator_linkouts_default_external_never_guess():
    r = classify_url("https://remotive.com/remote-jobs/software/backend-123")
    assert r.apply_kind == "external" and not r.trusted
    bare = classify_url("https://some-company-ivcnevereardof.in/careers/x")
    assert bare.apply_kind == "external"  # honesty beat: unknown stays unknown


def test_empty_or_malformed_url_is_unknown_not_crash():
    assert classify_url("").apply_kind == "unknown"
    assert classify_url("   ").apply_kind == "unknown"


def test_one_hop_reclassifies_external_to_ats_form():
    fetcher = lambda url: "https://boards.greenhouse.io/inmobi/jobs/9"  # noqa: E731
    d = resolve_one_hop("https://remotive.com/remote-jobs/x", fetcher=fetcher)
    assert d.apply_kind == "ats_form" and d.ats_vendor == "greenhouse"
    assert d.apply_url == "https://boards.greenhouse.io/inmobi/jobs/9"


def test_one_hop_failure_degrades_to_base_classification():
    def boom(url):
        raise TimeoutError("dns weather")

    d = resolve_one_hop("https://remotive.com/remote-jobs/x", fetcher=boom)
    assert d.apply_kind == "external"  # the run lives; the URL keeps its truth


def test_trusted_rows_skip_the_hop_entirely():
    called = []

    def pry(url):
        called.append(url)
        return url

    d = resolve_one_hop("https://boards.greenhouse.io/inmobi/jobs/9", fetcher=pry)
    assert not called, "a board-grade row must not spend the one-hop budget"
    assert d.apply_kind == "ats_form"


def test_decision_shape_has_no_surprise_keys():
    d = RouteDecision("u", "external", "", False)
    assert set(d.__dataclass_fields__) == {"apply_url", "apply_kind", "ats_vendor", "trusted"}
