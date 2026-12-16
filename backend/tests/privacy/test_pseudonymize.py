import pytest
from helpers import pt

from verbatim.privacy.pseudonymize import find_pii, pseudonymize, reidentify


def test_names_replaced_stably_products_kept():
    turns = [
        pt(0, "interviewee", "I'm Marie Dubois, we track waste in Excel."),
        pt(1, "interviewee", "Marie Dubois again, call 06 12 34 56 78"),
    ]
    out, m = pseudonymize(turns, "en", known_terms=["Boulangerie Dubois"])
    assert "Marie Dubois" not in out[0].text and "Excel" in out[0].text
    ph = next(k for k, v in m.items() if v == "Marie Dubois")
    assert ph in out[0].text and ph in out[1].text
    assert "06 12 34 56 78" not in out[1].text


def test_reidentify_roundtrip():
    out, m = pseudonymize([pt(0, "interviewee", "Ask Paul.")], "en", [])
    assert reidentify(out[0].text, m) == "Ask Paul."


def test_turn_fields_other_than_text_are_preserved():
    turn = pt(3, "interviewee", "Ask Paul.")
    out, _ = pseudonymize([turn], "en", [])
    assert (out[0].idx, out[0].speaker, out[0].start_s) == (3, turn.speaker, None)


@pytest.mark.parametrize(
    "phone",
    ["06 12 34 56 78", "06.12.34.56.78", "+33 6 12 34 56 78", "0612345678"],
)
def test_french_phone_formats_redacted(phone):
    out, m = pseudonymize([pt(0, "interviewee", f"Call me on {phone} later.")], "fr", [])
    assert phone not in out[0].text
    assert phone in m.values()
    assert "[PHONE_1]" in out[0].text


def test_email_iban_card_redacted_with_typed_placeholders():
    text = (
        "Write to anna.martin@example.com, IBAN FR14 2004 1010 0505 0001 3M02 606, "
        "card 4111 1111 1111 1111."
    )
    out, m = pseudonymize([pt(0, "interviewee", text)], "en", [])
    assert "[EMAIL_1]" in out[0].text
    assert "[IBAN_1]" in out[0].text
    assert "[CARD_1]" in out[0].text
    assert "anna.martin@example.com" not in out[0].text
    assert m["[EMAIL_1]"] == "anna.martin@example.com"


def test_street_address_redacted():
    out, _ = pseudonymize(
        [pt(0, "interviewee", "The shop is at 12 rue de la Paix, near the station.")], "en", []
    )
    assert "12 rue de la Paix" not in out[0].text
    assert "[ADDRESS_1]" in out[0].text
    assert "station" in out[0].text


def test_known_terms_become_name_placeholders_case_insensitive_whole_word():
    turns = [
        pt(0, "interviewee", "Boulangerie Dubois opened in 2010."),
        pt(1, "interviewee", "At boulangerie dubois we bake daily."),
    ]
    out, m = pseudonymize(turns, "en", known_terms=["Boulangerie Dubois"])
    assert out[0].text.startswith("[NAME_1]") and "[NAME_1]" in out[1].text
    assert m["[NAME_1]"] == "Boulangerie Dubois"


def test_known_term_is_whole_word_only():
    out, m = pseudonymize([pt(0, "interviewee", "Unpaulish things.")], "en", ["Paul"])
    assert out[0].text == "Unpaulish things."
    assert m == {}


def test_products_and_orgs_survive_unless_known():
    text = "We use Excel and Notion, then ship with La Poste."
    out, _ = pseudonymize([pt(0, "interviewee", text)], "en", [])
    assert out[0].text == text
    out2, m2 = pseudonymize([pt(0, "interviewee", text)], "en", ["La Poste"])
    assert "La Poste" not in out2[0].text and "Excel" in out2[0].text
    assert "La Poste" in m2.values()


def test_french_person_redacted():
    out, m = pseudonymize([pt(0, "interviewee", "Je m'appelle Jean Dupont.")], "fr", [])
    assert "Jean Dupont" not in out[0].text
    assert "Jean Dupont" in m.values()


def test_find_pii_lists_sorted_distinct_types():
    found = find_pii("Mail marie.dubois@example.com, ask Marie Dubois", "en")
    assert found == ["EMAIL_ADDRESS", "PERSON"]


def test_find_pii_ignores_placeholders_and_clean_text():
    assert find_pii("Ask [PERSON_1] or [EMAIL_1] or [NAME_2] about Excel.", "en") == []
    out, _ = pseudonymize([pt(0, "interviewee", "Ask Paul on 0612345678.")], "en", [])
    assert find_pii(out[0].text, "en") == []


def test_surname_alone_in_later_turn_is_redacted():
    turns = [
        pt(0, "interviewee", "I'm Marie Dubois."),
        pt(1, "interviewee", "Dubois handles billing."),
        pt(2, "interviewee", "Dubois's idea was good."),
    ]
    out, m = pseudonymize(turns, "en", [])
    ph = next(k for k, v in m.items() if v == "Marie Dubois")
    assert all("Dubois" not in t.text for t in out)
    assert out[1].text == f"{ph} handles billing."
    assert out[2].text == f"{ph}'s idea was good."


@pytest.mark.parametrize(
    ("language", "first", "second"),
    [
        ("en", "I'm Marie Dubois.", "i talked to marie dubois yesterday"),
        ("fr", "Je m'appelle Marie Dubois.", "j'ai parlé à marie dubois hier"),
    ],
)
def test_lowercase_repeat_of_detected_name_is_redacted(language, first, second):
    out, m = pseudonymize([pt(0, "interviewee", first), pt(1, "interviewee", second)], language, [])
    assert "dubois" not in out[1].text.lower() and "marie" not in out[1].text.lower()
    assert "Marie Dubois" in m.values()


def test_name_split_across_turns_is_redacted():
    turns = [pt(0, "interviewee", "My name is Marie"), pt(1, "interviewee", "Dubois, nice to meet you.")]
    out, _ = pseudonymize(turns, "en", [])
    assert "Marie" not in out[0].text
    assert "Dubois" not in out[1].text


@pytest.mark.parametrize("term", ["Marie Dubois", "Boulangerie Dubois"])
def test_known_term_fragment_is_redacted(term):
    turns = [
        pt(0, "interviewee", f"{term} is my name."),
        pt(1, "interviewee", "Dubois too. Ms Dubois, really. DUBOIS!"),
    ]
    out, m = pseudonymize(turns, "en", [term])
    assert "dubois" not in out[1].text.lower()
    assert m == {"[NAME_1]": term}
    assert out[1].text.count("[NAME_1]") == 3


def test_known_term_lowercase_words_are_not_propagated():
    out, m = pseudonymize([pt(0, "interviewee", "The bakery near the coin.")], "en", ["la boulangerie du coin"])
    assert out[0].text == "The bakery near the coin."
    assert m == {}


def test_one_person_one_placeholder():
    turns = [
        pt(0, "interviewee", "Marie said hello."),
        pt(1, "interviewee", "I'm Marie Dubois."),
        pt(2, "interviewee", "Dubois agreed."),
    ]
    out, m = pseudonymize(turns, "en", [])
    persons = {k: v for k, v in m.items() if k.startswith("[PERSON_")}
    assert persons == {"[PERSON_1]": "Marie Dubois"}
    assert all("Marie" not in t.text and "Dubois" not in t.text for t in out)


def test_find_pii_catches_mapping_originals_ner_misses():
    assert "KNOWN_TERM" in find_pii("Dubois handles billing.", "en", extra_terms=["Marie Dubois"])
    assert "KNOWN_TERM" in find_pii("Ask marie.", "en", extra_terms=["Marie Dubois"])
    assert find_pii("Excel is fine.", "en", extra_terms=["Marie Dubois"]) == []
    assert find_pii("Ask [PERSON_1] about it.", "en", extra_terms=["Marie Dubois"]) == []
