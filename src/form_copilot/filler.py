import re
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vault import load_encrypted_profile

SKIP_TYPES = {"password", "hidden", "submit", "button", "reset", "image"}

OPTION_SYNONYMS = {
    "general": [
        "general",
        "gen",
        "ur",
        "unreserved",
        "oc",
        "o/c",
        "open category",
    ],
    "ews": ["ews", "gen-ews", "economically weaker"],
    "obc": [
        "obc",
        "obc-ncl",
        "bc",
        "bc-a",
        "bc-b",
        "bc-c",
        "bc-d",
        "bc-e",
        "backward class",
    ],
    "sc": ["sc", "scheduled caste"],
    "st": ["st", "scheduled tribe"],
    "yes": ["yes", "y", "true", "applicable", "1"],
    "no": ["no", "n", "false", "not applicable", "0"],
    "male": ["male", "m"],
    "female": ["female", "f"],
    "india": ["india", "republic of india", "in"],
    "indian": ["indian", "citizen of india"],
    "united states": ["united states", "usa", "us", "america"],
    "united kingdom": ["united kingdom", "uk", "britain", "great britain"],
}

# (keywords_in_label, profile_path_tuple)
FIELD_RULES = [
    # Contact (specific variants before broad email/phone)
    (["alternate email", "secondary email"], ("contact", "alt_email")),
    (["email", "e-mail"], ("contact", "email")),
    (["country code", "dial code", "isd"], ("contact", "phone_country_code")),
    (["alternate mobile", "secondary phone"], ("contact", "alt_phone")),
    (["mobile", "phone", "telephone", "whatsapp"], ("contact", "phone")),
    # Names & identity
    (["full name", "candidate name", "applicant name"], ("identity", "full_name")),
    (["first name", "given name"], ("identity", "given_name")),
    (["middle name"], ("identity", "middle_name")),
    (["last name", "surname", "family name"], ("identity", "surname")),
    (["maiden name"], ("identity", "maiden_name")),
    (["date of birth", "dob", "birth date"], ("identity", "dob")),
    (["gender", "sex"], ("identity", "gender")),
    (["nationality"], ("identity", "nationality")),
    (["marital status"], ("identity", "marital_status")),
    # Family
    (["father occupation", "father's occupation"], ("family", "father_occupation")),
    (["father name", "father's name", "paternal"], ("family", "father_name")),
    (["mother occupation", "mother's occupation"], ("family", "mother_occupation")),
    (["mother name", "mother's name", "maternal"], ("family", "mother_name")),
    (["guardian"], ("family", "guardian_name")),
    (["spouse"], ("family", "spouse_name")),
    # Education & IDs
    (
        ["10th board", "class x board", "sslc board", "matric board"],
        ("education", "school_10_board"),
    ),
    (["10th roll", "sslc roll"], ("education", "school_10_roll")),
    (
        ["12th board", "intermediate board", "hsc board"],
        ("education", "school_12_board"),
    ),
    (["stream", "branch", "trade"], ("education", "school_12_stream")),
    (["joining date", "date of joining"], ("education", "school_12_joining_date")),
    (["apaar", "abc id"], ("identifiers", "apaar_abc_id")),
    (["pan"], ("identifiers", "pan")),
    (["passport number", "passport no"], ("identifiers", "passport_number")),
    (["passport expiry"], ("identifiers", "passport_expiry")),
    (["tax id", "tin", "ssn"], ("identifiers", "tax_id_tin")),
    # Eligibility (fail-closed on ambiguous options)
    (["category", "caste", "reservation"], ("eligibility", "category")),
    (["ews"], ("eligibility", "ews_status")),
    (["minority"], ("eligibility", "minority_status")),
    (["pwd", "disability", "handicapped"], ("eligibility", "disability_pwd")),
    (["ex-serviceman", "ex serviceman"], ("eligibility", "ex_serviceman_ward")),
]

ADDRESS_SUBFIELDS = [
    (["pin", "postal code", "zip"], "pincode"),
    (["post office", "po"], "post_office"),
    (["tehsil", "taluk", "subdistrict", "mandal"], "subdistrict_tehsil"),
    (["district", "county"], "district"),
    (["city", "town", "municipality"], "city"),
    (["state", "province", "region"], "state"),
    (["country", "nation"], "country"),
    (["address line 2", "street 2", "addr 2"], "line2"),
    (["door", "house no"], "door_no"),
    (["address", "street", "addr", "residence"], "line1"),
]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _canonical_option(val: str) -> str:
    v = _norm(val)
    for canon, syns in OPTION_SYNONYMS.items():
        if v == canon or v in syns:
            return canon
    return v


def get_label(page, el) -> str:
    parts = []
    el_id = el.get_attribute("id")
    if el_id:
        lbl = page.locator(f'label[for="{el_id}"]')
        if lbl.count():
            parts.append(lbl.first.inner_text())
    for attr in ("aria-label", "placeholder", "name"):
        val = el.get_attribute(attr)
        if val:
            parts.append(val)
    if not parts:
        try:
            parent_text = el.evaluate(
                "e => { const l = e.closest('label'); return l ? l.innerText : (e.parentElement ? e.parentElement.innerText : ''); }"
            )
            if parent_text:
                parts.append(parent_text[:160])
        except Exception:
            pass
    return _norm(" ".join(parts))


def resolve_address_value(profile: dict, label: str) -> str:
  section = "current"
  if any(k in label for k in ("permanent", "perm ")):
    section = "permanent"
  elif any(
      k in label for k in ("correspondence", "mailing", "present", "current")
  ):
    section = "current"

  if section == "permanent":
    perm = profile.get("permanent_address") or {}
    has_perm_data = any(
        str(v).strip() for v in perm.values() if isinstance(v, (str, int, float))
    )
    if has_perm_data:
      addr = perm
    elif profile.get("permanent_same_as_current") is True:
      addr = profile.get("current_address") or {}
    else:
      return ""
  else:
    addr = profile.get("current_address") or {}

  for keys, field in ADDRESS_SUBFIELDS:
    if any(k in label for k in keys):
      val = str(addr.get(field, "")).strip()
      if val:
        return val
  return ""


def resolve_profile_value(profile: dict, label: str) -> tuple[str | None, str]:
    # 1. Explicit identity/contact/family/education/id/eligibility rules first
    for keys, (sec, key) in FIELD_RULES:
        if any(k in label for k in keys):
            val = str(profile.get(sec, {}).get(key, "")).strip()
            if val:
                return val, f"{sec}.{key}"

    # 2. Address / section-aware subfields
    if any(
        k in label
        for k in (
            "address",
            "pincode",
            "pin code",
            "postal",
            "zip",
            "post office",
            "district",
            "tehsil",
            "taluk",
            "city",
            "state",
            "country",
            "door",
            "house no",
        )
    ):
        val = resolve_address_value(profile, label)
        if val:
            return val, "address"

    return None, ""


def match_select_option(el, target_value: str) -> tuple[str, str] | None:
    target = _canonical_option(target_value)
    options = el.locator("option").all()
    parsed = []
    for opt in options:
        txt = (opt.inner_text() or "").strip()
        norm_txt = _norm(txt)
        val = (opt.get_attribute("value") or "").strip()
        if not norm_txt or norm_txt.startswith(("select", "--", "choose")):
            continue
        parsed.append((txt, norm_txt, val))

    hits = []
    for txt, norm_txt, val in parsed:
        if _canonical_option(norm_txt) == target or _canonical_option(val) == target:
            hits.append((txt, val))
    if len(hits) == 1:
        return hits[0]

    synonyms = OPTION_SYNONYMS.get(target, [target])
    fallback_hits = []
    for txt, norm_txt, val in parsed:
        if any(s in norm_txt for s in synonyms):
            fallback_hits.append((txt, val))
    return fallback_hits[0] if len(fallback_hits) == 1 else None


def run_prompt_fill(
    vault_path: Path = Path("profiles/vault.enc"),
    cdp_url: str = "http://127.0.0.1:9222",
) -> None:
    profile = load_encrypted_profile(vault_path)

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp_url)
        pages = [pg for ctx in browser.contexts for pg in ctx.pages]
        if not pages:
            print("No tabs found.")
            return

        page = next(
            (
                pg
                for pg in reversed(pages)
                if "exam_form" in pg.url or "mock_form" in pg.url
            ),
            next(
                (
                    pg
                    for pg in reversed(pages)
                    if not pg.url.startswith("chrome://")
                    and "/edit" not in pg.url
                ),
                pages[-1],
            ),
        )
        print(f"Attaching to: {page.url}")

        fields = page.locator(
            "input:visible, select:visible, textarea:visible"
        ).all()
        matched = []
        seen_labels = []

        for el in fields:
            tag = el.evaluate("e => e.tagName.toLowerCase()")
            kind = (el.get_attribute("type") or "").lower()
            if kind in SKIP_TYPES or kind == "file":
                continue
            label = get_label(page, el)
            seen_labels.append(label)
            value, source = resolve_profile_value(profile, label)
            if value:
                matched.append((el, tag, kind, label, value, source))

        if not matched:
            print(f"No matching fields on {page.url}. Seen labels: {seen_labels}")
            return

        print(f"Detected {len(matched)} fillable fields.")
        if input("autofill? [y/N]: ").strip().lower() != "y":
            print("Skipped.")
            return

        filled = 0
        skipped = 0
        for el, tag, kind, label, value, _ in matched:
            try:
                if tag == "select":
                    chosen = match_select_option(el, value)
                    if chosen is not None:
                        txt, val = chosen
                        if val:
                            el.select_option(value=val)
                        else:
                            el.select_option(label=txt)
                        filled += 1
                    else:
                        skipped += 1
                        print(f"[SKIP] Ambiguous dropdown: '{label}' (wanted '{value}')")
                elif kind == "radio":
                    target = _norm(value)
                    synonyms = OPTION_SYNONYMS.get(target, [target])
                    if any(s in label for s in synonyms):
                        el.check()
                        filled += 1
                elif kind == "checkbox":
                    if _norm(value) in {"yes", "y", "true", "1"} and any(
                        k in label for k in ("same", "confirm", "agree")
                    ):
                        el.check()
                        filled += 1
                else:
                    el.fill(value)
                    filled += 1
            except Exception:
                skipped += 1
                print(f"[SKIP] Could not fill: '{label}'")

        print(
            f"Filled {filled}/{len(matched)} (skipped {skipped}). Solve CAPTCHA/OTP"
            " and submit manually."
        )


if __name__ == "__main__":
    run_prompt_fill()