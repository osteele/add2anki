"""Map input field names to Anki field names."""

from collections.abc import Mapping
from typing import NewType

from add2anki.anki_client import Model
from add2anki.language_detection import LanguageCode

# Type Aliases
InputFieldName = NewType("InputFieldName", str)
AnkiFieldName = NewType("AnkiFieldName", str)

# Define field name synonyms - Start with config.py version and adapt
# TODO: Refine this based on language parameters and potentially move central definition
FIELD_SYNONYMS: Mapping[str, list[str]] = {
    # Semantic Name: [Synonym Patterns]
    "Source": ["source", "text"],  # Placeholder, needs lang adjustment
    "Target": ["target", "translation"],  # Placeholder, needs lang adjustment
    "Pronunciation": ["pronunciation", "reading", "pinyin", "hiragana", "kana"],
    "Audio": ["sound", "audio"],
    # Specific languages often used as input names
    "English": ["english", "en"],
    "Chinese": ["chinese", "hanzi", "characters", "character", "zh"],
    "Pinyin": ["pinyin"],
    "Japanese": ["japanese", "kanji", "ja"],
    "Meaning": ["meaning", "translation", "english"],
}

LANGUAGE_FIELD_SYNONYMS: Mapping[LanguageCode, list[str]] = {
    LanguageCode("en"): ["english", "en"],
    LanguageCode("zh"): ["chinese", "hanzi", "characters", "character", "zh"],
    LanguageCode("ja"): ["japanese", "kanji", "ja"],
}


def _get_synonyms(
    input_name: InputFieldName, source_lang: LanguageCode | None, target_lang: LanguageCode | None
) -> list[str]:
    """Get potential synonym patterns for an input field name, considering languages."""
    input_lower = input_name.lower()
    synonyms: list[str] = []

    # 1. Direct or semantic match in FIELD_SYNONYMS
    semantic_type = get_semantic_type(input_name)
    if semantic_type:
        synonyms.extend(FIELD_SYNONYMS[semantic_type])

    # 2. Language-specific adjustments (context-sensitive for pronunciation fields)
    if "zh" in (source_lang, target_lang):
        # Chinese: Pronunciation and Pinyin are equivalent (not hiragana)
        if input_lower in ("pronunciation", "pinyin"):
            synonyms.extend(["pronunciation", "pinyin"])
    elif "ja" in (source_lang, target_lang) and input_lower in ("pronunciation", "kana", "hiragana"):
        # Japanese: Pronunciation, Kana, and Hiragana are equivalent
        synonyms.extend(["pronunciation", "kana", "hiragana"])

    # Source/target language field logic (unchanged)
    if input_lower == "source" and source_lang:
        synonyms.extend(LANGUAGE_FIELD_SYNONYMS.get(source_lang, [source_lang]))
    elif (input_lower == "target" or input_lower == "translation" or input_lower == "meaning") and target_lang:
        synonyms.extend(LANGUAGE_FIELD_SYNONYMS.get(target_lang, [target_lang]))

    # 3. Add the input name itself as a potential synonym (case-insensitive)
    synonyms.append(input_lower)

    # Return lowercased, unique synonyms
    return sorted({s.lower() for s in synonyms})


def get_semantic_type(input_name: InputFieldName) -> str | None:
    input_lower = input_name.lower()
    for semantic_type, synonyms in FIELD_SYNONYMS.items():
        if input_lower == semantic_type.lower() or any(
            input_lower == synonym or (len(synonym) >= 4 and synonym in input_lower) for synonym in synonyms
        ):
            return semantic_type
    return None


def find_field_mapping(
    model: Model,
    input_field_names: list[InputFieldName],
    source_lang: LanguageCode | None = None,
    target_lang: LanguageCode | None = None,
    *,
    allow_unmapped: bool = False,
) -> dict[InputFieldName, AnkiFieldName] | None:
    """Find a unique mapping from input field names to distinct Anki model fields.

    Attempts to map each input field name to a unique field in the Anki model
    based on case-insensitive synonym matching.

    Args:
        model: The Anki Model containing the target field names.
        input_field_names: A list of semantic input field names to map.
        source_lang: Optional source language hint.
        target_lang: Optional target language hint.

    Returns:
        A dictionary mapping input field names to Anki field names if a unique,
        complete mapping is found for all input fields. Returns None otherwise
        (e.g., if an input field cannot be mapped, or if multiple Anki fields
        match the same input field, or if multiple input fields map to the
        same Anki field implicitly).
    """
    anki_fields: list[AnkiFieldName] = [AnkiFieldName(f) for f in model.fields]
    mapping: dict[InputFieldName, AnkiFieldName] = {}
    used_anki_fields: set[AnkiFieldName] = set()

    for input_name in input_field_names:
        synonyms = _get_synonyms(input_name, source_lang, target_lang)
        input_lower = input_name.lower()
        preferred_synonyms: list[str] = []
        if input_lower == "source" and source_lang:
            preferred_synonyms = LANGUAGE_FIELD_SYNONYMS.get(source_lang, [source_lang])
        elif input_lower in ("target", "translation", "meaning") and target_lang:
            preferred_synonyms = LANGUAGE_FIELD_SYNONYMS.get(target_lang, [target_lang])
        matches_by_score: dict[int, list[AnkiFieldName]] = {}

        for anki_field in anki_fields:
            if anki_field in used_anki_fields:
                continue

            anki_field_lower = anki_field.lower()
            if anki_field_lower == input_lower:
                score = 4
            elif anki_field_lower in preferred_synonyms:
                score = 3
            elif anki_field_lower in synonyms:
                score = 2
            elif any(len(synonym) >= 4 and synonym in anki_field_lower for synonym in synonyms):
                score = 1
            else:
                continue
            matches_by_score.setdefault(score, []).append(anki_field)

        if not matches_by_score:
            if allow_unmapped:
                continue
            return None

        best_matches = matches_by_score[max(matches_by_score)]
        if len(best_matches) != 1:
            if allow_unmapped:
                continue
            return None
        found_match = best_matches[0]

        # Assign the unique match
        mapping[input_name] = found_match
        used_anki_fields.add(found_match)

    if not mapping or (not allow_unmapped and len(mapping) != len(input_field_names)):
        return None

    return mapping
