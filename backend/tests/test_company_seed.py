"""PART-04 company seeding: resume employers, recurring Tier-B names, and
the checked-in India list — idempotent, no invented vendor tokens."""

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Company
from app.services.company_seed_service import INDIA_TIER_A_SEED, CompanySeedService


@pytest.fixture()
def db():
    db = SessionLocal()
    yield db
    db.rollback()
    db.close()


def test_checked_in_list_seeds_verified_vendor_tokens(db):
    svc = CompanySeedService(db)
    seeded = svc.seed_checked_in_list()
    assert len(seeded) == len(INDIA_TIER_A_SEED)
    inmobi = db.scalar(select(Company).where(Company.normalized_name == "inmobi"))
    assert inmobi is not None
    assert inmobi.ats_vendor == "greenhouse" and inmobi.ats_token == "inmobi"
    # live-verified row counts ride the adaptation list
    assert {c.ats_vendor for c in seeded} == {"greenhouse", "lever"}


def test_seed_is_idempotent_and_never_clobbers_vendor(db):
    svc = CompanySeedService(db)
    svc.seed_checked_in_list()
    svc.seed_from_resume_employers(["InMobi"])  # same name, no vendor
    rows = list(db.scalars(select(Company).where(Company.normalized_name == "inmobi")))
    assert len(rows) == 1, "normalised dedup — the whole point of the table"
    assert rows[0].ats_vendor == "greenhouse"  # seed kept its verified token


def test_resume_employers_land_without_vendor_guesses(db):
    svc = CompanySeedService(db)
    svc.seed_from_resume_employers(["CoreForge Labs", "coreforge labs", "  "])
    rows = list(db.scalars(select(Company).where(Company.normalized_name == "coreforge labs")))
    assert len(rows) == 1
    assert rows[0].ats_vendor == "" and rows[0].ats_token == "", (
        "an unverified employer gets NO guessed ATS token — Part 10 sniffs pages"
    )


def test_recurring_tier_b_threshold(db):
    svc = CompanySeedService(db)
    svc.seed_from_recurring_tier_b({"OrbitLytics": 5, "OneSightOnly": 1})
    assert db.scalar(select(Company).where(Company.normalized_name == "orbitlytics")) is not None
    assert db.scalar(select(Company).where(Company.normalized_name == "onesightonly")) is None


def test_404_vendor_guesses_are_not_in_the_seed_list():
    # Probe blocks in docs/jobs/steps/PART-04.md: these 404'd on 2026-10-25
    # and must never be re-probed as if they were real vendors.
    rejected = {"razorpay", "postman", "meesho", "zepto", "swiggy", "phonepe", "chargebee"}
    assert rejected.isdisjoint({e["token"] for e in INDIA_TIER_A_SEED})
