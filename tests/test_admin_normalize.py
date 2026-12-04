"""Unit tests for the read-time profile normalisers (pure functions, no database)."""

from __future__ import annotations

import pytest

import sts_lab.db.normalize as n


@pytest.mark.parametrize("raw,value,status", [
    ("singer", "singer", "valid"),
    ("दोनों", "both", "normalised"),
    ("mhm. दोनों", "both", "normalised"),
    ("Dono", "both", "normalised"),
    ("main gaata hoon", "singer", "normalised"),
    ("main sirf sunta hoon", "listener", "normalised"),
    ("gaata bhi hoon aur sunta bhi", "both", "normalised"),
    ("main gaata nahi hoon, sunta hoon", "listener", "normalised"),
    ("free time mein main kuch karta hoon, aap bhi mere saath kuch kijiye", None, "garbage"),
    ("asdfghjkl", None, "garbage"),
    ("nahi batana", None, "refused"),
    ("aap kya karte ho?", None, "off_topic"),
    ("******", None, "garbage"),
    ("", None, "empty"),
])
def test_role(raw, value, status):
    r = n.normalize_role(raw)
    assert (r.value, r.status) == (value, status), r


@pytest.mark.parametrize("raw,value,status", [
    ("bathroom singer", "bathroom", "normalised"),
    ("bathroom_singer", "bathroom", "normalised"),
    ("bathroom singer and sometimes with friends", "bathroom", "normalised"),
    ("friends ke saath", "with_friends", "normalised"),
    ("stage pe gaata hoon", "stage", "normalised"),
])
def test_comfort(raw, value, status):
    r = n.normalize_comfort(raw)
    assert (r.value, r.status) == (value, status), r


@pytest.mark.parametrize("raw,value", [
    ("friend", "friend"), ("dost ne bataya", "friend"), ("instagram", "instagram"), ("reels", "instagram"),
    ("instagram ad", "instagram"), ("facebook ad", "facebook_meta"), ("youtube pe dekha", "youtube"),
    ("play store", "play_store"), ("newspaper", "other"),
])
def test_referral(raw, value):
    assert n.normalize_referral(raw).value == value


@pytest.mark.parametrize("raw,value,status", [
    ("Delhi", "Delhi", "valid"),
    ("New Delhi", "Delhi", "normalised"),
    ("bombay", "Mumbai", "normalised"),
    ("Bangalore", "Bengaluru", "normalised"),
    ("main Pune se", "Pune", "normalised"),
    ("Pune", "Pune", "valid"),
    ("मैं नेपाल से", None, "garbage"),
    ("Bihar", None, "garbage"),
    ("Pakistan", None, "garbage"),
    ("Hallo", None, "garbage"),
    ("Hsgasmd", None, "garbage"),
    ("Aap Kis Ho", None, "off_topic"),
    ("Sitamarhi", "Sitamarhi", "unverified"),
    ("kuch bhi", None, "refused"),
])
def test_city(raw, value, status):
    r = n.normalize_city(raw)
    assert (r.value, r.status) == (value, status), r


def test_taste_genres_and_failures():
    assert [x.value for x in n.normalize_taste(["bollywood", "purane gaane", "Punjabi"])] == [
        "bollywood", "retro", "punjabi"]
    assert n.normalize_taste(["******"])[0].status == "garbage"
    assert n.normalize_taste([])[0].status == "empty"


def test_occupation_and_expectation_groups():
    assert n.normalize_occupation("software engineer").value == "working"
    assert n.normalize_occupation("college student").value == "student"
    assert n.normalize_occupation("apna business hai").value == "business"
    assert n.normalize_expectation("duet record karna hai").value == "record"
    assert n.normalize_expectation("bas explore karne aaya").value == "explore"
    assert n.normalize_expectation("kya aap bhi gaate ho?").status == "off_topic"


def test_user_verdicts_and_valid_completeness():
    user = {"name": "Asha", "location": "Pune", "occupation": "student", "hobbies": ["cricket"],
            "referral_source": "reels", "musical_role": "free time mein main kuch karta hoon, aap bhi",
            "music_taste": ["bollywood"], "expectations": "******"}
    v = n.normalize_user(user)
    assert v["musical_role"]["status"] == "garbage" and v["expectations"]["status"] == "garbage"
    assert v["location"]["status"] == "valid" and v["referral_source"]["value"] == "instagram"
    fields = ("name", "location", "occupation", "hobbies", "referral_source", "musical_role", "music_taste",
              "expectations")
    # 6 of 8 are usable; a plain "is filled" check would say 8 of 8.
    assert n.valid_completeness(user, fields) == 75
