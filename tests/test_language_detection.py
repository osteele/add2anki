"""Tests for the language detection module."""

from collections.abc import Sequence

import pytest
from contextual_langdetect import ContextualDetectionResult

from add2anki.exceptions import LanguageDetectionError
from add2anki.language_detection import (
    LanguageCode,
    LanguageState,
    detect_language,
    detect_languages,
    infer_languages,
)


def detection_result(
    text: str,
    raw_language: str,
    raw_confidence: float,
    *,
    language: str | None = None,
    probabilities: dict[str, float] | None = None,
) -> ContextualDetectionResult:
    """Build a deterministic contextual-langdetect result."""
    final_language = language or raw_language
    language_probabilities = probabilities or {raw_language: raw_confidence}
    confidence = language_probabilities.get(final_language, raw_confidence)
    return ContextualDetectionResult(
        text=text,
        raw_language=raw_language,
        language=final_language,
        raw_confidence=raw_confidence,
        confidence=confidence,
        raw_is_ambiguous=raw_confidence < 0.7,
        is_ambiguous=confidence < 0.7,
        raw_probabilities=language_probabilities,
        probabilities=language_probabilities,
    )


def install_detector(
    monkeypatch: pytest.MonkeyPatch,
    results: dict[str, ContextualDetectionResult],
) -> None:
    """Install deterministic detailed detection results."""

    def detect(
        sentences: Sequence[str],
        _languages: Sequence[str] | None = None,
    ) -> list[ContextualDetectionResult]:
        return [results[sentence] for sentence in sentences]

    monkeypatch.setattr("add2anki.language_detection.contextual_detect_detailed", detect)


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


def test_detect_languages_uses_contextual_detector(monkeypatch: pytest.MonkeyPatch) -> None:
    install_detector(
        monkeypatch,
        {
            "Hello": detection_result("Hello", "en", 0.98),
            "你好": detection_result("你好", "zh-CN", 0.99),
        },
    )

    assert detect_languages(["Hello", "你好", ""]) == [
        LanguageCode("en"),
        LanguageCode("zh"),
        None,
    ]


def test_detect_language_prefers_hint_among_candidates(monkeypatch: pytest.MonkeyPatch) -> None:
    install_detector(
        monkeypatch,
        {"短": detection_result("短", "ja", 0.45, probabilities={"ja": 0.45, "zh": 0.4})},
    )

    assert detect_language("短", LanguageCode("zh")) == LanguageCode("zh")


def test_detect_language_does_not_override_confident_result_with_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    install_detector(
        monkeypatch,
        {"你好世界": detection_result("你好世界", "zh", 0.98, probabilities={"zh": 0.98, "en": 0.01})},
    )

    assert detect_language("你好世界", LanguageCode("en")) == LanguageCode("zh")


def test_detect_languages_uses_context_for_ambiguous_han_text(monkeypatch: pytest.MonkeyPatch) -> None:
    install_detector(
        monkeypatch,
        {
            "你好世界": detection_result("你好世界", "zh", 0.99),
            "短": detection_result("短", "ja", 0.45, language="zh", probabilities={"ja": 0.45, "zh": 0.4}),
        },
    )

    assert detect_languages(["你好世界", "短"]) == [
        LanguageCode("zh"),
        LanguageCode("zh"),
    ]


def test_detect_language_rejects_empty_text() -> None:
    with pytest.raises(LanguageDetectionError):
        detect_language("")


def test_default_detector_smoke() -> None:
    """Exercise the installed contextual-langdetect API and bundled model."""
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
