"""Pseudonymization: models must never see real names, contacts or payment data.

Known terms (interviewee name, company, the founder's redaction list) become
``[NAME_n]``. Presidio then redacts PERSON, EMAIL_ADDRESS, PHONE_NUMBER, IBAN_CODE,
CREDIT_CARD and street addresses. Organisations and product names are never
redacted unless they are in ``known_terms``. Placeholders are stable per original
value (case-insensitive) across every turn of one call.

NER is probabilistic, so after detection every PERSON string and every known term is
swept over ALL turns (case-insensitive, whole word) together with its name tokens
("Dubois" from "Marie Dubois"). A token maps to the same placeholder as the full name
it came from, so one person gets one placeholder and a name the model missed on a later
mention is still redacted. Deliberately fail-closed.
"""

import itertools
import re
import threading
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Literal

from presidio_analyzer import (
    AnalyzerEngine,
    Pattern,
    PatternRecognizer,
    RecognizerRegistry,
    RecognizerResult,
)
from presidio_analyzer.nlp_engine import NlpEngineProvider

from verbatim.domain import ParsedTurn

Language = Literal["en", "fr"]

_LANGUAGES: tuple[Language, ...] = ("en", "fr")
_SPACY_MODELS = {"en": "en_core_web_md", "fr": "fr_core_news_md"}
_SCORE_THRESHOLD = 0.4
_BOUNDARY_CHARS = 200  # context taken from each side of a turn boundary for split names

# Presidio entity type -> placeholder prefix.
_PLACEHOLDER_PREFIX = {
    "PERSON": "PERSON",
    "EMAIL_ADDRESS": "EMAIL",
    "PHONE_NUMBER": "PHONE",
    "IBAN_CODE": "IBAN",
    "CREDIT_CARD": "CARD",
    "ADDRESS": "ADDRESS",
}
_ENTITIES = list(_PLACEHOLDER_PREFIX)

# Matches any placeholder this module writes, e.g. [PERSON_1] or [NAME_12].
_PLACEHOLDER_RE = re.compile(r"\[(?:NAME|" + "|".join(_PLACEHOLDER_PREFIX.values()) + r")_\d+\]")

# French phone numbers: 06 12 34 56 78, 06.12.34.56.78, +33 6 12 34 56 78, 0612345678.
_FR_PHONE_REGEX = r"(?<![\w+])(?:\+33\s?|0033\s?|0)[1-9](?:[\s.\-]?\d{2}){4}(?!\d)"

_CAP_WORD = r"[A-ZÀ-ÝÇ][\w'’\-]*"
_PARTICLE = r"(?:de\s+la|de\s+l['’]|de|du|des|d['’]|la|le|les)\s*"
_STREET_WORD_FR = r"(?i:rue|avenue|av\.?|boulevard|bd|impasse|allée|chemin|place|quai)"
_STREET_WORD_EN = r"(?i:street|st\.?|road|rd\.?|avenue|ave\.?|boulevard|blvd\.?|lane|drive)"
# "12 rue de la Paix" / "5, avenue Victor Hugo"
_ADDRESS_FR_REGEX = (
    rf"\b\d{{1,4}}(?:\s?(?i:bis|ter))?,?\s+{_STREET_WORD_FR}\s+(?:{_PARTICLE})*"
    rf"{_CAP_WORD}(?:\s+{_CAP_WORD}){{0,2}}"
)
# "221 Baker Street"
_ADDRESS_EN_REGEX = rf"\b\d{{1,4}}\s+{_CAP_WORD}(?:\s+{_CAP_WORD}){{0,2}}\s+{_STREET_WORD_EN}(?!\w)"

_engine: AnalyzerEngine | None = None
_engine_lock = threading.Lock()


def _build_engine() -> AnalyzerEngine:
    provider = NlpEngineProvider(
        nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [
                {"lang_code": code, "model_name": _SPACY_MODELS[code]} for code in _LANGUAGES
            ],
        }
    )
    nlp_engine = provider.create_engine()
    registry = RecognizerRegistry(supported_languages=list(_LANGUAGES))
    registry.load_predefined_recognizers(nlp_engine=nlp_engine, languages=list(_LANGUAGES))
    flags = re.DOTALL | re.MULTILINE  # case-sensitivity is controlled inside each regex
    for lang in _LANGUAGES:
        registry.add_recognizer(
            PatternRecognizer(
                supported_entity="PHONE_NUMBER",
                name=f"FrPhoneRecognizer_{lang}",
                patterns=[Pattern("fr_phone", _FR_PHONE_REGEX, 0.85)],
                supported_language=lang,
                global_regex_flags=flags,
            )
        )
        registry.add_recognizer(
            PatternRecognizer(
                supported_entity="ADDRESS",
                name=f"StreetAddressRecognizer_{lang}",
                patterns=[
                    Pattern("address_fr", _ADDRESS_FR_REGEX, 0.8),
                    Pattern("address_en", _ADDRESS_EN_REGEX, 0.8),
                ],
                supported_language=lang,
                global_regex_flags=flags,
            )
        )
    return AnalyzerEngine(
        nlp_engine=nlp_engine, registry=registry, supported_languages=list(_LANGUAGES)
    )


def _get_engine() -> AnalyzerEngine:
    """Return the process-wide analyzer, building it on first use."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = _build_engine()
    return _engine


def _mask_placeholders(text: str) -> str:
    """Blank out existing placeholders (same length) so they are never re-detected."""
    return _PLACEHOLDER_RE.sub(lambda m: " " * len(m.group()), text)


def _detect(
    text: str, language: Language, entities: list[str] | None = None
) -> list[RecognizerResult]:
    """Return non-overlapping entities in ``text``, longest (then best-scored) first-win."""
    results = _get_engine().analyze(
        text=_mask_placeholders(text),
        language=language,
        entities=entities or _ENTITIES,
        score_threshold=_SCORE_THRESHOLD,
    )
    results = _trim_around_placeholders(text, results)
    ranked = sorted(results, key=lambda r: (-(r.end - r.start), -r.score, r.start))
    kept: list[RecognizerResult] = []
    for r in ranked:
        if all(r.end <= k.start or r.start >= k.end for k in kept):
            kept.append(r)
    return sorted(kept, key=lambda r: r.start)


def _trim_around_placeholders(
    text: str, results: list[RecognizerResult]
) -> list[RecognizerResult]:
    """Cut hits that run into an existing placeholder ("Ms [NAME_1]") back to their own words.

    Pieces that are only honorifics or particles ("Ms") are dropped.
    """
    spans = [m.span() for m in _PLACEHOLDER_RE.finditer(text)]
    if not spans:
        return results
    trimmed: list[RecognizerResult] = []
    for r in results:
        bounds = [r.start]
        for start, end in spans:
            if start < r.end and end > r.start:
                bounds += [max(start, r.start), min(end, r.end)]
        bounds.append(r.end)
        for lo, hi in zip(bounds[0::2], bounds[1::2], strict=True):
            piece = text[lo:hi]
            stripped = piece.strip()
            if not stripped or not any(c.isalnum() for c in stripped):
                continue
            if r.entity_type == "PERSON" and all(
                w.casefold().strip(".") in _STOPWORDS for w in stripped.split()
            ):
                continue
            lo += len(piece) - len(piece.lstrip())
            hi -= len(piece) - len(piece.rstrip())
            trimmed.append(RecognizerResult(r.entity_type, lo, hi, r.score))
    return trimmed


def _key(text: str) -> str:
    """Normalise a surface form for case/whitespace-insensitive comparison."""
    return " ".join(text.split()).casefold()


class _Placeholders:
    """Allocates ``[PREFIX_n]`` placeholders, stable per (prefix, original value)."""

    def __init__(self) -> None:
        self.mapping: dict[str, str] = {}
        self._by_value: dict[tuple[str, str], str] = {}
        self._counts: dict[str, int] = {}

    def get(self, prefix: str, original: str) -> str:
        key = (prefix, _key(original))
        if key not in self._by_value:
            self._counts[prefix] = self._counts.get(prefix, 0) + 1
            placeholder = f"[{prefix}_{self._counts[prefix]}]"
            self._by_value[key] = placeholder
            self.mapping[placeholder] = original
        return self._by_value[key]


# Name particles and honorifics that must never be swept on their own.
_STOPWORDS = frozenset(
    {
        *("the", "and", "et", "de", "du", "des", "la", "le", "les", "van", "von", "der", "den"),
        *("ms", "mr", "mrs", "miss", "mme", "mlle", "madame", "monsieur", "mister", "sir"),
        *("dr", "prof"),
    }
)
_TOKEN_SPLIT_RE = re.compile(r"[\s\-'’.,;:!?()\"]+")


def _name_tokens(term: str, *, require_capital: bool) -> list[str]:
    """Return the casefolded name tokens of ``term`` worth sweeping on their own.

    Tokens shorter than 3 characters and stopwords/honorifics are ignored. With
    ``require_capital`` only tokens capitalised in ``term`` count, so lowercase common
    words of a known term ("coin" in "la boulangerie du coin") are not propagated.
    """
    tokens: list[str] = []
    for part in _TOKEN_SPLIT_RE.split(term):
        if len(part) < 3 or part.casefold() in _STOPWORDS:
            continue
        if require_capital and not part[0].isupper():
            continue
        if part.casefold() not in tokens:
            tokens.append(part.casefold())
    return tokens


def _word_regex(keys: Iterable[str]) -> re.Pattern[str] | None:
    """Compile a case-insensitive whole-word alternation, longest keys first."""
    ordered = sorted(set(keys), key=len, reverse=True)
    if not ordered:
        return None
    alternation = "|".join(r"\s+".join(re.escape(w) for w in k.split()) for k in ordered)
    return re.compile(rf"(?<!\w)(?:{alternation})(?!\w)", re.IGNORECASE)


@dataclass
class _Sweeper:
    """Replaces every occurrence of a set of names; each key is tied to one identity."""

    prefix: str
    canonical_by_key: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._regex = _word_regex(self.canonical_by_key)

    def canonical(self, original: str) -> str:
        """Return the identity's full string for a surface form (or the form itself)."""
        return self.canonical_by_key.get(_key(original), original)

    def sub(self, text: str, placeholders: _Placeholders) -> str:
        """Replace matches outside existing placeholders."""
        if self._regex is None:
            return text
        regex = self._regex

        def repl(m: re.Match[str]) -> str:
            return placeholders.get(self.prefix, self.canonical(m.group()))

        pieces: list[str] = []
        cursor = 0
        for ph in _PLACEHOLDER_RE.finditer(text):
            pieces.append(regex.sub(repl, text[cursor : ph.start()]))
            pieces.append(ph.group())
            cursor = ph.end()
        pieces.append(regex.sub(repl, text[cursor:]))
        return "".join(pieces)


def _known_sweepers(known_terms: list[str]) -> tuple[_Sweeper, _Sweeper]:
    """Return (full-term sweeper, name-token sweeper) for the known terms.

    Both map to the term's single ``[NAME_n]``. Tokens are only the capitalised words of a
    term ("Dubois" from "Boulangerie Dubois"). They run after person detection so a
    detected "Marie Dubois" is still one PERSON rather than "Marie [NAME_1]".
    """
    terms = [" ".join(t.split()) for t in known_terms if t.strip()]
    full = {_key(term): term for term in reversed(terms)}
    tokens: dict[str, str] = {}
    for term in terms:
        for token in _name_tokens(term, require_capital=True):
            tokens.setdefault(token, term)
    return _Sweeper("NAME", full), _Sweeper("NAME", tokens)


@dataclass
class _Person:
    canonical: str
    tokens: set[str]
    keys: set[str]

    def add(self, text: str, tokens: set[str]) -> None:
        self.keys.add(_key(text))
        self.tokens |= tokens
        if len(self.canonical.split()) < 2 <= len(text.split()):
            self.canonical = " ".join(text.split())


def _group_people(strings: list[str]) -> _Sweeper:
    """Merge detected PERSON strings into identities and return their sweeper.

    "Marie Dubois", "Marie" and "Dubois" become one person. A lone token joins the first
    multi-word person that contains it, so "Marie Dubois" and "Paul Dubois" stay apart.
    The identity's canonical string (the map value) is its first-seen multi-word form.
    """
    unique: dict[str, str] = {}
    for s in strings:
        unique.setdefault(_key(s), " ".join(s.split()))
    people: list[_Person] = []
    singles: list[tuple[str, set[str]]] = []
    for text in unique.values():
        tokens = set(_name_tokens(text, require_capital=False))
        if len(tokens) < 2:
            singles.append((text, tokens))
            continue
        for person in people:
            if tokens <= person.tokens or person.tokens <= tokens:
                person.add(text, tokens)
                break
        else:
            people.append(_Person(text, set(tokens), {_key(text)}))
    for text, tokens in singles:
        for person in people:
            if (tokens and tokens <= person.tokens) or _key(text) in person.keys:
                person.add(text, set())
                break
        else:
            people.append(_Person(text, set(tokens), {_key(text)}))
    canonical: dict[str, str] = {}
    for person in people:
        for key in person.keys:
            if len(key) >= 3 or " " in key:
                canonical.setdefault(key, person.canonical)
    for person in people:
        for token in person.tokens:
            canonical.setdefault(token, person.canonical)
    return _Sweeper("PERSON", canonical)


def _boundary_person_strings(texts: list[str], language: Language) -> list[str]:
    """Find names split across two consecutive turns ("Marie" / "Dubois, nice to meet you")."""
    found: list[str] = []
    for before, after in itertools.pairwise(texts):
        tail, head = before[-_BOUNDARY_CHARS:], after[:_BOUNDARY_CHARS]
        if not tail.strip() or not head.strip():
            continue
        joined = f"{tail}\n{head}"
        for r in _detect(joined, language, entities=["PERSON"]):
            if r.start < len(tail) < r.end:
                found.append(" ".join(joined[r.start : r.end].split()))
    return found


def _apply_spans(
    text: str,
    results: list[RecognizerResult],
    people: _Sweeper,
    placeholders: _Placeholders,
) -> str:
    pieces: list[str] = []
    cursor = 0
    for r in results:
        original = text[r.start : r.end]
        pieces.append(text[cursor : r.start])
        if r.entity_type == "PERSON":
            pieces.append(placeholders.get("PERSON", people.canonical(original)))
        else:
            pieces.append(placeholders.get(_PLACEHOLDER_PREFIX[r.entity_type], original))
        cursor = r.end
    pieces.append(text[cursor:])
    return "".join(pieces)


def pseudonymize(
    turns: list[ParsedTurn], language: Language, known_terms: list[str]
) -> tuple[list[ParsedTurn], dict[str, str]]:
    """Replace PII in every turn; return the new turns and a placeholder -> original map."""
    placeholders = _Placeholders()
    known_full, known_tokens = _known_sweepers(known_terms)
    texts = [known_full.sub(turn.text, placeholders) for turn in turns]

    detections = [_detect(text, language) for text in texts]
    person_strings = [
        texts[i][r.start : r.end]
        for i, results in enumerate(detections)
        for r in results
        if r.entity_type == "PERSON"
    ]
    person_strings += _boundary_person_strings(texts, language)
    people = _group_people(person_strings)

    texts = [
        _apply_spans(text, results, people, placeholders)
        for text, results in zip(texts, detections, strict=True)
    ]
    texts = [known_tokens.sub(people.sub(text, placeholders), placeholders) for text in texts]
    out = [replace(turn, text=text) for turn, text in zip(turns, texts, strict=True)]
    return out, placeholders.mapping


def reidentify(text: str, mapping: dict[str, str]) -> str:
    """Put the original values back in place of the placeholders."""
    return _PLACEHOLDER_RE.sub(lambda m: mapping.get(m.group(), m.group()), text)


def find_pii(text: str, language: Language, extra_terms: Iterable[str] = ()) -> list[str]:
    """Return the sorted distinct entity types found in ``text`` (placeholders ignored).

    ``extra_terms`` (e.g. the originals of a PII map) are also scanned for, whole-word and
    case-insensitively, as full strings and as name tokens; a hit adds ``KNOWN_TERM``. This
    catches names that NER misses, so it is a real check and not a repeat of ``pseudonymize``.
    """
    found = {r.entity_type for r in _detect(text, language)}
    keys: list[str] = []
    for term in extra_terms:
        if term.strip():
            keys.append(_key(term))
            keys.extend(_name_tokens(term, require_capital=False))
    regex = _word_regex(keys)
    if regex is not None and regex.search(_mask_placeholders(text)):
        found.add("KNOWN_TERM")
    return sorted(found)
