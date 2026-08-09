"""Language detection and language-code handling for add2anki."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import langcodes
from contextual_langdetect import ContextualLangDetectError, contextual_detect_detailed

from add2anki.exceptions import LanguageDetectionError


# Type aliases
class LanguageCode(str):
    """A two- or three-letter ISO 639 language code."""

    def __new__(cls, code: str) -> "LanguageCode":
        """Create a new Language instance with validation."""
        if not (2 <= len(code) <= 3) or not code.isalpha() or not code.islower() or not langcodes.tag_is_valid(code):
            raise ValueError(f"Invalid language code: {code}. Must be a two- or three-letter ISO 639-1 code.")
        return super().__new__(cls, code)

    @staticmethod
    def from_name(language_name: str) -> "LanguageCode":
        lang = langcodes.find(language_name)
        if lang.language is None:
            raise LookupError(f"No language code found for: {language_name}")
        return LanguageCode(lang.language)

    @staticmethod
    def from_string(language_name: str) -> "LanguageCode":
        """Create a LanguageCode from a language code or name."""
        try:
            return LanguageCode(language_name)
        except ValueError:
            try:
                return LanguageCode.from_name(language_name)
            except LookupError as e:
                # Convert LookupError to ValueError for consistent error handling
                raise ValueError(f"Invalid language name or code: {language_name}") from e

    def __str__(self) -> str:
        return self

    def __repr__(self) -> str:
        return f"LanguageCode('{self}')"


BatchLanguageDetector = Callable[[Sequence[str], Sequence[LanguageCode] | None], list[LanguageCode | None]]


def _normalize_language(language: str) -> LanguageCode:
    normalized = language.lower().replace("_", "-").split("-", maxsplit=1)[0]
    return LanguageCode(normalized)


def detect_languages(
    sentences: Sequence[str],
    expected_languages: Sequence[LanguageCode] | None = None,
) -> list[LanguageCode | None]:
    """Detect one language per sentence, using document context to resolve uncertain results.

    Args:
        sentences: Texts to classify.
        expected_languages: Languages to prefer when they appear among the detector candidates.

    Returns:
        A result for every input sentence. Empty or unclassifiable sentences produce ``None``.
    """
    nonempty_sentences = [sentence for sentence in sentences if sentence.strip()]
    if not nonempty_sentences:
        return [None for _ in sentences]

    expected = list(dict.fromkeys(expected_languages or []))
    library_preferences = expected if len(expected) != 1 else None
    try:
        details = contextual_detect_detailed(nonempty_sentences, library_preferences)
    except (ContextualLangDetectError, ValueError) as error:
        raise LanguageDetectionError(f"Could not detect sentence languages: {error}") from error

    detail_iterator = iter(details)
    detected: list[LanguageCode | None] = []
    for sentence in sentences:
        if not sentence.strip():
            detected.append(None)
            continue

        detail = next(detail_iterator)
        language = _normalize_language(detail.language)
        if len(expected) == 1:
            hint = expected[0]
            hint_score = detail.raw_probabilities.get(hint, 0.0)
            if hint_score > 0 and (detail.raw_is_ambiguous or hint_score >= detail.raw_confidence * 0.8):
                language = hint
        detected.append(language)

    return detected


def detect_language(
    text: str,
    hint: LanguageCode | None = None,
) -> LanguageCode:
    """Detect a single language, optionally preferring a contextual hint."""
    results = detect_languages([text], [hint] if hint else None)
    if not results[0]:
        raise LanguageDetectionError(f"Could not detect the language of {text!r}")
    return results[0]


@dataclass
class LanguageState:
    """State for language detection in REPL mode."""

    detected_language: LanguageCode | None = None
    language_history: dict[LanguageCode, int] | None = None
    primary_languages: list[LanguageCode] | None = None
    last_source_lang: LanguageCode | None = None
    last_target_lang: LanguageCode | None = None

    def __post_init__(self) -> None:
        """Initialize language history."""
        if self.language_history is None:
            self.language_history = {}
        if self.primary_languages is None:
            self.primary_languages = []

    def record_language(self, language: LanguageCode) -> None:
        """Record a detected language to build context."""
        if self.language_history is None:
            self.language_history = {}

        if language in self.language_history:
            self.language_history[language] += 1
        else:
            self.language_history[language] = 1

        # Update the detected language to the most frequent
        if self.language_history:
            self.detected_language = max(self.language_history.items(), key=lambda x: x[1])[0]

            # Update primary languages (anything that appears >10% of the time)
            threshold = max(1, sum(self.language_history.values()) * 0.1)
            self.primary_languages = [lang for lang, count in self.language_history.items() if count >= threshold]


def get_system_language() -> LanguageCode:
    """Get the system language."""
    return LanguageCode("en")


def infer_languages(
    source_lang: LanguageCode | None,
    target_lang: LanguageCode | None,
    sentences: Sequence[str],
    detector: BatchLanguageDetector | None = None,
) -> tuple[LanguageCode, LanguageCode]:
    if source_lang and target_lang:
        if source_lang == target_lang:
            raise LanguageDetectionError("Source and target languages must be different")
        return source_lang, target_lang

    resolved_source = source_lang
    if resolved_source is None:
        detection_function = detector or (lambda texts, expected: detect_languages(texts, expected))
        detections = [language for language in detection_function(sentences, None) if language]
        if not detections:
            raise LanguageDetectionError("No language detections found")

        detection_counts: dict[LanguageCode, int] = {}
        for detection in detections:
            detection_counts[detection] = detection_counts.get(detection, 0) + 1
        resolved_source = max(detection_counts.items(), key=lambda item: item[1])[0]

    resolved_target = target_lang
    if resolved_target is None:
        resolved_target = LanguageCode("zh") if resolved_source == "en" else get_system_language()

    if resolved_source == resolved_target:
        raise LanguageDetectionError("Source and target languages must be different")

    return resolved_source, resolved_target
