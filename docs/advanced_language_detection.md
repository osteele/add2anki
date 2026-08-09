# Advanced Language Detection

add2anki isolates language detection behind a small adapter in `add2anki.language_detection`. The adapter uses fast-langdetect's bundled lightweight model and returns one normalized `LanguageCode` for each input sentence.

## Detection Pipeline

1. Request the five strongest candidates for each non-empty sentence.
2. Normalize regional results such as `zh-CN` to the base language code `zh`.
3. Prefer expected-language hints when the hinted language appears among the candidates.
4. Build document context from detections with confidence of at least 0.7.
5. Use that context to resolve uncertain Han text, including common Chinese-versus-Japanese ambiguity.

Empty or unclassifiable sentences retain their position and produce `None`.

```python
from add2anki.language_detection import LanguageCode, detect_language, detect_languages

sentences = ["Hello", "你好", "Good day", "今天天气很好"]
detected = detect_languages(sentences)
# ["en", "zh", "en", "zh"]

language = detect_language("短", hint=LanguageCode("zh"))
# "zh"
```

## Test and Backend Injection

`detect_languages` accepts a `candidate_detector` callable. Tests pass deterministic candidate lists directly instead of patching a dependency's module namespace. `Settings.language_detector` provides the equivalent seam for CLI sentence processing.

This boundary also permits a future detector backend without changing translation, Anki, or CLI orchestration code.

## Language State

Interactive mode records previous detections in `LanguageState`. The most frequent languages become hints for later short or ambiguous input. Explicit `--source-lang` and `--target-lang` options always take precedence over automatic inference.
