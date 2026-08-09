"""Tests for field_mapping.py"""

from add2anki.anki_client import Model
from add2anki.field_mapping import InputFieldName, find_field_mapping, get_semantic_type
from add2anki.language_detection import LanguageCode


def test_get_semantic_type() -> None:
    """Test the get_semantic_type function."""
    # Chinese/Hanzi related fields
    assert get_semantic_type(InputFieldName("Chinese")) == "Chinese"
    assert get_semantic_type(InputFieldName("Hanzi")) == "Chinese"
    assert get_semantic_type(InputFieldName("characters")) == "Chinese"

    # English related fields
    assert get_semantic_type(InputFieldName("English")) == "English"
    assert get_semantic_type(InputFieldName("en")) == "English"

    # Pronunciation related fields
    assert get_semantic_type(InputFieldName("Pinyin")) == "Pronunciation"
    assert get_semantic_type(InputFieldName("pronunciation")) == "Pronunciation"
    assert get_semantic_type(InputFieldName("reading")) == "Pronunciation"

    # Fields that don't match any semantic type
    assert get_semantic_type(InputFieldName("Notes")) is None
    assert get_semantic_type(InputFieldName("ID")) is None
    assert get_semantic_type(InputFieldName("Term")) is None


def test_find_field_mapping_allows_unmapped_columns() -> None:
    model = Model(
        id=1,
        name="Chinese",
        fields=["English", "Hanzi", "Pinyin"],
        templates=["Card 1"],
        sort_field_idx=0,
    )

    mapping = find_field_mapping(
        model,
        [
            InputFieldName("English"),
            InputFieldName("Chinese"),
            InputFieldName("Pinyin"),
            InputFieldName("Notes"),
        ],
        allow_unmapped=True,
    )

    assert mapping == {"English": "English", "Chinese": "Hanzi", "Pinyin": "Pinyin"}


def test_language_code_synonyms_do_not_match_inside_words() -> None:
    model = Model(
        id=1,
        name="Sentences",
        fields=["Sentence", "English", "Chinese"],
        templates=["Card 1"],
        sort_field_idx=0,
    )

    mapping = find_field_mapping(
        model,
        [InputFieldName("Source"), InputFieldName("Target")],
        source_lang=LanguageCode("en"),
        target_lang=LanguageCode("zh"),
    )

    assert mapping == {"Source": "English", "Target": "Chinese"}
