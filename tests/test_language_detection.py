"""Tests for the language detection module."""

from collections.abc import Sequence

import pytest

from add2anki.exceptions import LanguageDetectionError
from add2anki.language_detection import (
    DetectionCandidate,
    LanguageCode,
    LanguageState,
    detect_language,
    detect_languages,
    infer_languages,
)


def candidate_detector(results: dict[str, Sequence[DetectionCandidate]]):
    """Build a deterministic low-level detector for tests."""

    def detect(text: str) -> Sequence[DetectionCandidate]:
        return results[text]

    return detect


def test_language_validation() -> None:
    assert LanguageCode("en") == "en"
    assert LanguageCode("zh") == "zh"
    assert LanguageCode("ja") == "ja"
    assert LanguageCode("spa") == "spa"

    for invalid_code in ("INVALID", "e", "12345"):
        with pytest.raises(ValueError):
            LanguageCode(invalid_code)


def test_language_state_record_language() -> None:
    state = LanguageState()

    for language in ("en", "zh", "zh", "en", "zh"):
        state.record_language(LanguageCode(language))

    assert state.language_history == {LanguageCode("en"): 2, LanguageCode("zh"): 3}
    assert state.detected_language == LanguageCode("zh")
    assert state.primary_languages is not None
    assert set(state.primary_languages) == {LanguageCode("en"), LanguageCode("zh")}


def test_detect_languages_uses_injected_detector() -> None:
    detector = candidate_detector(
        {
            "Hello": [{"lang": "en", "score": 0.98}],
            "你好": [{"lang": "zh-CN", "score": 0.99}],
            "": [],
        }
    )

    assert detect_languages(["Hello", "你好", ""], candidate_detector=detector) == [
        LanguageCode("en"),
        LanguageCode("zh"),
        None,
    ]


def test_detect_language_prefers_hint_among_candidates() -> None:
    detector = candidate_detector({"短": [{"lang": "ja", "score": 0.45}, {"lang": "zh", "score": 0.4}]})

    assert detect_language("短", LanguageCode("zh"), detector) == LanguageCode("zh")


def test_detect_language_does_not_override_confident_result_with_hint() -> None:
    detector = candidate_detector({"你好世界": [{"lang": "zh", "score": 0.98}, {"lang": "en", "score": 0.01}]})

    assert detect_language("你好世界", LanguageCode("en"), detector) == LanguageCode("zh")


def test_detect_languages_uses_context_for_ambiguous_han_text() -> None:
    detector = candidate_detector(
        {
            "你好世界": [{"lang": "zh", "score": 0.99}],
            "短": [{"lang": "ja", "score": 0.45}, {"lang": "zh", "score": 0.4}],
        }
    )

    assert detect_languages(["你好世界", "短"], candidate_detector=detector) == [
        LanguageCode("zh"),
        LanguageCode("zh"),
    ]


def test_detect_language_rejects_empty_text() -> None:
    with pytest.raises(LanguageDetectionError):
        detect_language("", candidate_detector=lambda _: [])


def test_default_detector_smoke() -> None:
    """Exercise the installed fast-langdetect API and bundled model."""
    assert detect_language("This is an English sentence used for language detection.") == LanguageCode("en")
    assert detect_language("这是一个用于语言识别的中文句子。") == LanguageCode("zh")


def test_language_code_from_string() -> None:
    assert LanguageCode.from_string("en") == "en"
    assert LanguageCode.from_string("zh") == "zh"
    assert LanguageCode.from_string("ja") == "ja"
    assert LanguageCode.from_string("english") == "en"
    assert LanguageCode.from_string("Chinese") == "zh"
    assert LanguageCode.from_string("japanese") == "ja"

    with pytest.raises(ValueError):
        LanguageCode.from_string("nonexistent_language")


def test_infer_languages_from_one_sentence() -> None:
    def detector(_sentences: Sequence[str], _expected: Sequence[LanguageCode] | None) -> list[LanguageCode | None]:
        return [LanguageCode("zh")]

    assert infer_languages(None, None, ["你好世界"], detector) == (LanguageCode("zh"), LanguageCode("en"))


def test_infer_languages_preserves_source_override() -> None:
    assert infer_languages(LanguageCode("en"), None, ["Hello world"]) == (
        LanguageCode("en"),
        LanguageCode("zh"),
    )
