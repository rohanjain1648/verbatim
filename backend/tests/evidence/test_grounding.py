from helpers import pt

from verbatim.config import Settings
from verbatim.domain import Level
from verbatim.evidence.grounding import ground_quote, normalize
from verbatim.evidence.ladder import weight

TURNS = [
    pt(0, "interviewer", "How much bread do you throw away?"),
    pt(1, "interviewee", "Honestly… about 40 baguettes a day, it’s painful."),
]


def test_exact_match_maps_span_to_original():
    r = ground_quote("about 40 baguettes a day", TURNS, [1])
    assert (
        r.ok
        and r.method == "exact"
        and TURNS[1].text[r.char_start : r.char_end] == "about 40 baguettes a day"
    )


def test_grounding_normalises_typography():
    assert ground_quote("Honestly... about 40 baguettes a day, it's painful", TURNS, [1]).ok


def test_fabricated_quote_rejected():
    r = ground_quote("we would pay 30 euros a month", TURNS, [1])
    assert not r.ok and r.reason == "unmatched"


def test_interviewer_words_never_evidence():
    r = ground_quote("how much bread do you throw away", TURNS, [0, 1])
    assert not r.ok and r.reason == "interviewer_turn"


def test_weights():
    t = Settings().t
    assert [weight(Level(i), t) for i in range(6)] == [0.0, 0.5, 1.0, 3.0, 4.0, 5.0]


def test_unknown_turn_ids():
    r = ground_quote("about 40 baguettes a day", TURNS, [99])
    assert not r.ok and r.reason == "unknown_turn" and r.method == "none"
    # Unknown ids are ignored when at least one cited id exists.
    assert ground_quote("about 40 baguettes a day", TURNS, [99, 1]).ok
    assert ground_quote("about 40 baguettes a day", TURNS, []).reason == "unknown_turn"


def test_too_short_quote():
    for quote in ["", "   ", "\n\t", "!!!", "a b", "40", "…"]:
        r = ground_quote(quote, TURNS, [1])
        assert not r.ok and r.reason == "too_short", quote
    assert ground_quote("a day", TURNS, [1]).ok


def test_fuzzy_match_maps_span_to_original():
    turns = [pt(0, "interviewee", "Honestly… about 40 baguettes a day, it’s painful.")]
    # "baguette" (singular) is a small deviation from the transcript.
    r = ground_quote("about 40 baguette a day, its painful", turns, [0])
    assert r.ok and r.method == "fuzzy"
    assert turns[0].text[r.char_start : r.char_end] == "about 40 baguettes a day, it’s painful"


def test_fuzzy_tiny_fragment_rejected():
    turns = [pt(0, "interviewee", "about 40 baguettes")]
    quote = "about 40 baguettes a day and it is painful every single morning at the shop"
    r = ground_quote(quote, turns, [0])
    assert not r.ok and r.reason == "unmatched" and r.method == "none"


def test_fuzzy_picks_highest_scoring_turn():
    turns = [
        pt(0, "interviewee", "we throw away about 40 baguette a day"),
        pt(1, "interviewee", "we throw away about 40 baguettes a day"),
    ]
    r = ground_quote("we throw away about 40 baguettes a day!", turns, [0, 1])
    assert r.ok and r.turn_idx == 1 and r.method == "exact"
    r = ground_quote("we throw away about 40 baguettes a dai", turns, [0, 1])
    assert r.ok and r.turn_idx == 1 and r.method == "fuzzy"


def test_unknown_speaker_turn_is_searchable():
    turns = [pt(0, "unknown", "I tried three apps and quit them all.")]
    r = ground_quote("tried three apps and quit", turns, [0])
    assert r.ok and r.turn_idx == 0 and r.method == "exact"


def test_interviewee_match_wins_over_interviewer_match():
    turns = [
        pt(0, "interviewer", "So you throw away forty loaves?"),
        pt(1, "interviewee", "Yes, I throw away forty loaves."),
    ]
    r = ground_quote("throw away forty loaves", turns, [0, 1])
    assert r.ok and r.turn_idx == 1


def test_interviewer_only_citation_rejected_even_when_fuzzy():
    r = ground_quote("how much bred do you throw away", TURNS, [0])
    assert not r.ok and r.reason == "interviewer_turn"


def test_accented_text_span_maps_back():
    turns = [pt(0, "interviewee", "Franchement… j’en jette 40 par jour, c’est énorme.")]
    r = ground_quote("j'en jette 40 par jour", turns, [0])
    assert r.ok and turns[0].text[r.char_start : r.char_end] == "j’en jette 40 par jour"
    r = ground_quote("C'EST ÉNORME", turns, [0])
    assert r.ok and turns[0].text[r.char_start : r.char_end] == "c’est énorme"


def test_normalize_map_consistent():
    samples = [
        "Honestly… about 40 baguettes a day, it’s painful.",
        "“Quoted”  with   multiple\t spaces\nand ‘single’ quotes",
        "Franchement… c’est énorme, très énorme !",
        "  leading and trailing  ",
        "école",  # decomposed accent
        "a…b",
        "I’d pay 4.50 euros, or 1,5 kg… 40,000 and 3.5.",
        "end. of sentence, 4,",
        "",
    ]
    for s in samples:
        norm, idx_map = normalize(s)
        assert len(idx_map) == len(norm), s
        assert all(0 <= i < len(s) for i in idx_map), s
        assert idx_map == sorted(idx_map), s


def test_normalize_rules():
    assert normalize("“Hi”, it’s  ‘ok’…")[0] == "hi its ok"
    assert normalize("Franchement… c’est énorme")[0] == "franchement cest énorme"
    assert normalize("école")[0] == "école"  # combining accent kept
    # Separators between two digits are kept; other dots and commas are dropped.
    assert normalize("4.50 and 1,5 kg, 40,000.")[0] == "4.50 and 1,5 kg 40,000"
    assert normalize("ends 5. then 6, ok")[0] == "ends 5 then 6 ok"
    assert normalize("a.5 and 5.b")[0] == "a5 and 5b"
    norm, idx_map = normalize("Hi…  there")
    assert norm == "hi there"
    # Collapsed whitespace maps to the first original whitespace character.
    assert idx_map[norm.index(" ")] == "Hi…  there".index(" ")
    # Characters map to their original index.
    assert idx_map[norm.index("t")] == "Hi…  there".index("t")


def test_fuzzy_changed_digit_rejected():
    turns = [pt(0, "interviewee", "We throw away about 40 baguettes a day.")]
    r = ground_quote("about 50 baguettes a day", turns, [0])
    assert not r.ok and r.method == "none" and r.reason == "number_mismatch"
    assert r.matched_text is None
    # Numbers must also keep their order and not match a prefix of a longer number.
    turns = [pt(0, "interviewee", "we sell bread at the market, 12 on monday and 40 on friday")]
    swapped = "we sell bread at the market, 40 on monday and 12 on friday"
    assert ground_quote(swapped, turns, [0]).reason == "number_mismatch"
    turns = [pt(0, "interviewee", "I sell 40 loaves and 12 rolls every morning.")]
    assert ground_quote("sell 4 loaves and 12 rolls", turns, [0]).reason == "number_mismatch"


def test_fuzzy_with_same_digits_still_accepted():
    turns = [pt(0, "interviewee", "We throw away about 40 baguettes a day, it’s painful.")]
    r = ground_quote("about 40 baguette a day, its painful", turns, [0])
    assert r.ok and r.method == "fuzzy"
    assert r.matched_text == "about 40 baguettes a day, it’s painful"


def test_number_mismatch_in_one_turn_does_not_block_a_valid_turn():
    turns = [
        pt(0, "interviewee", "about 50 baguettes a day"),
        pt(1, "interviewee", "about 40 baguette a day"),
    ]
    r = ground_quote("about 40 baguettes a day", turns, [0, 1])
    assert r.ok and r.turn_idx == 1 and r.method == "fuzzy"


def test_number_mismatch_never_masks_interviewer_turn():
    turns = [
        pt(0, "interviewer", "Do you throw away about 40 baguettes a day?"),
        pt(1, "interviewee", "about 50 baguettes a day"),
    ]
    r = ground_quote("do you throw away about 40 baguettes a day", turns, [0, 1])
    assert not r.ok and r.reason == "interviewer_turn"


def test_matched_text_is_original_transcript_wording():
    r = ground_quote("about 40 baguettes a day", TURNS, [1])
    assert r.method == "exact"
    assert r.matched_text == TURNS[1].text[r.char_start : r.char_end]
    r = ground_quote("about 40 baguette a day, its painful", TURNS, [1])
    assert r.ok and r.method == "fuzzy"
    assert r.matched_text == TURNS[1].text[r.char_start : r.char_end]
    assert r.matched_text == "about 40 baguettes a day, it’s painful"
    # Typography comes from the transcript, not from the model's wording.
    r = ground_quote("honestly... about 40", TURNS, [1])
    assert r.matched_text == "Honestly… about 40"
    assert ground_quote("we would pay 30 euros a month", TURNS, [1]).matched_text is None


# --- negation guard -------------------------------------------------------------------

NEGATION_PAIRS = [
    # (version without negation, version with negation)
    ("I would pay for this product every month", "I would not pay for this product every month"),
    (
        "I do think this product would help us a lot",
        "I do not think this product would help us a lot",
    ),
    ("I can see how this would help us every day", "I can’t see how this would help us every day"),
    (
        "to be honest we really used it at the bakery every single week of the year",
        "to be honest we never really used it at the bakery every single week of the year",
    ),
    (
        "je paierais pour ce produit chaque mois sans hésiter",
        "je ne paierais pas pour ce produit chaque mois sans hésiter",
    ),
]


def _only(text: str):
    return [pt(0, "interviewee", text)]


def test_fuzzy_dropped_negation_rejected():
    for plain, negated in NEGATION_PAIRS:
        # The quote lost the negation the speaker used.
        r = ground_quote(plain, _only(negated), [0])
        assert not r.ok and r.method == "none" and r.reason == "negation_mismatch", plain
        assert r.matched_text is None


def test_fuzzy_added_negation_rejected():
    for plain, negated in NEGATION_PAIRS:
        # The quote invented a negation the speaker did not use.
        r = ground_quote(negated, _only(plain), [0])
        assert not r.ok and r.method == "none" and r.reason == "negation_mismatch", negated


def test_fuzzy_contraction_negation_rejected():
    turns = _only("I can’t see how this would help us every day")
    r = ground_quote("I can see how this would help us every day", turns, [0])
    assert not r.ok and r.reason == "negation_mismatch"
    r = ground_quote("I cant see how this would help us every day", turns, [0])
    assert r.ok  # same negation once typography is normalised


def test_fuzzy_french_negation_rejected():
    turns = _only("je ne paierais pas pour ce produit chaque mois sans hésiter")
    r = ground_quote("je paierais pour ce produit chaque mois sans hésiter", turns, [0])
    assert not r.ok and r.reason == "negation_mismatch"


def test_fuzzy_same_negations_still_accepted():
    turns = _only("I would not pay for this product every month, never.")
    r = ground_quote("I would not pay for this products every month never", turns, [0])
    assert r.ok and r.method == "fuzzy"
    assert r.matched_text == "I would not pay for this product every month, never"


def test_negation_mismatch_does_not_block_valid_turn_or_mask_interviewer():
    plain, negated = NEGATION_PAIRS[0]
    turns = [
        pt(0, "interviewee", negated),
        pt(1, "interviewee", plain + "!"),
    ]
    r = ground_quote(plain, turns, [0, 1])
    assert r.ok and r.turn_idx == 1 and r.method == "exact"
    turns = [pt(0, "interviewer", plain), pt(1, "interviewee", negated)]
    r = ground_quote(plain, turns, [0, 1])
    assert not r.ok and r.reason == "interviewer_turn"


# --- decimal / thousand separators -----------------------------------------------------


def test_decimal_mismatch_rejected_exact_and_fuzzy():
    # Without the separator both quotes would be exact matches of each other.
    r = ground_quote("I’d pay 4.50 euros a month", _only("I’d pay 450 euros a month"), [0])
    assert not r.ok and r.reason == "number_mismatch"
    r = ground_quote("I’d pay 450 euros a month", _only("I’d pay 4.50 euros a month"), [0])
    assert not r.ok and r.reason == "number_mismatch"
    # Same, with an extra small typo so only the fuzzy path is in play.
    r = ground_quote(
        "honestly I’d pay 4.50 euro a month", _only("Honestly I’d pay 450 euros a month"), [0]
    )
    assert not r.ok and r.reason == "number_mismatch"
    r = ground_quote(
        "honestly I’d pay 450 euro a month", _only("Honestly I’d pay 4.50 euros a month"), [0]
    )
    assert not r.ok and r.reason == "number_mismatch"


def test_comma_decimal_mismatch_rejected():
    r = ground_quote(
        "I need 1,5 kg of flour every day", _only("I need 15 kg of flour every day"), [0]
    )
    assert not r.ok and r.reason == "number_mismatch"
    r = ground_quote(
        "I need 15 kg of flour every day", _only("I need 1,5 kg of flour every day"), [0]
    )
    assert not r.ok and r.reason == "number_mismatch"


def test_same_decimal_accepted():
    turns = _only("I’d pay 4.50 euros a month, maybe 1,5 kg of flour.")
    r = ground_quote("I'd pay 4.50 euros a month", turns, [0])
    assert r.ok and r.method == "exact" and r.matched_text == "I’d pay 4.50 euros a month"
    r = ground_quote("I'd pay 4.50 euro a month, maybe 1,5 kg", turns, [0])
    assert r.ok and r.method == "fuzzy"
    assert r.matched_text == "I’d pay 4.50 euros a month, maybe 1,5 kg"


# --- exact matches are word-bounded ---------------------------------------------------


def test_exact_inside_longer_word_not_accepted_as_exact():
    turns = _only("I disagree with that completely")
    r = ground_quote("agree with that completely", turns, [0])
    assert not (r.ok and r.method == "exact")
    # "disagree" flips the meaning: either reject, or show the whole word.
    assert not r.ok or "disagree" in r.matched_text


def test_prepay_not_matched_as_pay():
    turns = _only("Honestly I prepay for this every month")
    r = ground_quote("pay for this every month", turns, [0])
    assert not (r.ok and r.method == "exact")
    assert not r.ok or r.matched_text == "prepay for this every month"


def test_mid_word_quote_start_snapped_to_word_boundary():
    turns = _only("I would pay for this product")
    r = ground_quote("ould pay for this product", turns, [0])
    assert not (r.ok and r.method == "exact")
    assert not r.ok or r.matched_text == "would pay for this product"


def test_exact_word_bounded_match_still_exact_next_to_punctuation():
    turns = _only("(Honestly) pay for this, yes!")
    r = ground_quote("pay for this", turns, [0])
    assert r.ok and r.method == "exact" and r.matched_text == "pay for this"
