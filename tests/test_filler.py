import sys
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "form_copilot"))

from filler import match_select_option, resolve_address_value, resolve_profile_value

SAMPLE_PROFILE = {
    "identity": {
        "full_name": "Test Applicant",
        "dob": "2010-05-01",
        "gender": "Male",
        "nationality": "Indian",
    },
    "contact": {
        "email": "primary@example.com",
        "alt_email": "secondary@example.com",
        "phone": "9000000000",
    },
    "family": {
        "father_name": "Test Father",
        "father_occupation": "Engineer",
        "mother_name": "Test Mother",
    },
    "current_address": {
        "line1": "123 Current Lane",
        "city": "Guntur",
        "state": "Andhra Pradesh",
        "pincode": "522004",
        "country": "India",
    },
    "permanent_same_as_current": False,
    "permanent_address": {
        "line1": "",
        "city": "",
        "state": "",
        "pincode": "",
        "country": "",
    },
    "eligibility": {
        "category": "O/C",
        "minority_status": "No",
    },
}


def _mock_select(labels_and_values: list[tuple[str, str]]):
    options = []
    for txt, val in labels_and_values:
        opt = MagicMock()
        opt.inner_text.return_value = txt
        opt.get_attribute.return_value = val
        options.append(opt)
    el = MagicMock()
    el.locator.return_value.all.return_value = options
    return el


def test_email_does_not_collide_with_address():
    val, src = resolve_profile_value(SAMPLE_PROFILE, "email address")
    assert val == "primary@example.com"
    assert src == "contact.email"


def test_secondary_email_matches_before_primary():
    val, src = resolve_profile_value(SAMPLE_PROFILE, "secondary email")
    assert val == "secondary@example.com"
    assert src == "contact.alt_email"


def test_permanent_address_stays_blank_when_flag_false():
    assert resolve_address_value(SAMPLE_PROFILE, "permanent address line 1") == ""
    assert resolve_address_value(SAMPLE_PROFILE, "permanent city") == ""


def test_permanent_address_copies_current_when_flag_true():
    prof = {**SAMPLE_PROFILE, "permanent_same_as_current": True}
    assert resolve_address_value(prof, "permanent city") == "Guntur"
    assert resolve_address_value(prof, "permanent pin code") == "522004"


def test_explicit_permanent_address_overrides_flag():
    prof = {
        **SAMPLE_PROFILE,
        "permanent_same_as_current": True,
        "permanent_address": {"city": "Hyderabad", "pincode": "500001"},
    }
    assert resolve_address_value(prof, "permanent city") == "Hyderabad"


def test_select_synonym_match_oc_to_unreserved():
    sel = _mock_select([
        ("Select", ""),
        ("UR / Unreserved", ""),
        ("OBC-NCL", ""),
        ("SC", ""),
    ])
    assert match_select_option(sel, "O/C") == ("UR / Unreserved", "")


def test_select_fail_closed_on_ambiguous_or_missing_option():
    sel = _mock_select([
        ("Select", ""),
        ("Sports Quota", "sports"),
        ("NCC Quota", "ncc"),
    ])
    assert match_select_option(sel, "O/C") is None