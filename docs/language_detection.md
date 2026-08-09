# Language Detection

add2anki uses a project-owned adapter around [fast-langdetect](https://github.com/LlmKira/fast-langdetect). The adapter keeps detection local, supports document-level hints, and gives tests a deterministic injection point. Command-line flags take precedence, and automatic inference handles text, tabular, and batch data.

## Command-line Overrides

If `--source-lang` and/or `--target-lang` are specified, these languages are enforced for all detection and translation directions. Any conflict between explicit flags and inferred languages (e.g., mismatched table columns) causes an error and exits with a message.

## Automatic Language Inference

When no explicit languages are provided, add2anki infers based on input type:

### Tabular Data Inference

For CSV, TSV, or other table-like data:
1. Detect one or two languages from column names (e.g., “Chinese”, “ZH”, “Hanzi” → Chinese).
2. If two language-specific columns are present, map them to source and target languages.
3. If only one language column is present, treat it as source; infer target via system language.
4. Use `--source-lang`/`--target-lang` to override column mapping and resolve ambiguities.
5. If column-based inference conflicts with explicit flags, exit with error.

### Batch Sentence Inference

For SRT files, plain text lists of sentences, or positional sentence arguments:
- Detect all sentences together so confident results can guide ambiguous ones.
- If flags specify languages, they boost rank in detection probabilities.
- If `--target-lang` is absent, system language disambiguates among top detected languages.

## Context-Aware Detection

The adapter analyzes documents together to improve accuracy for short or ambiguous sentences. It uses:
- Document-level models
- History of prior detections in REPL mode
- Expected-language hints when provided

## System Architecture

```mermaid
graph TD
    A[Input Document] --> B[Sentence Splitter]
    B --> C[Document-Aware Detection]
    C --> D[Language Assignment]
    D --> E[Translation Processing]
```

## Language Detection Process

### Single Sentence Mode

1. **With flags**: If `--source-lang`/`--target-lang` are set, only detect whether each sentence matches source or target.
2. **Without flags**:
   - Use document-aware detection to determine sentence language.
   - Assign as source or target accordingly.
   - In REPL mode, use history for disambiguation.
   - Prompt user if detection remains ambiguous.

### Batch Mode

1. **Tabular inputs**: See Tabular Data Inference above.
2. **Sentence batches**:
   - Feed all sentences to the shared detection adapter.
   - Skip sentences already in target language.
   - Translate remaining sentences to target.
   - If detection fails, record the sentence as failed and continue the batch.

## Integration with add2anki

```python
from add2anki.language_detection import LanguageCode, detect_language, detect_languages

# Batch sentences
sentences = ["Hello", "你好", "Good day", "今天天气很好"]
detected = detect_languages(sentences, [LanguageCode("zh"), LanguageCode("en")])
# >>> ["en", "zh", "en", "zh"]

# Single sentence with hints
lang = detect_language("你好", LanguageCode("zh"))
# >>> "zh"
```

## Examples

```bash
# Automatic language detection on a text file
add2anki tests/data/test-zh.txt

# Handle mixed-language file
add2anki --file tests/data/test-mixed.txt

# Force source and target
add2anki --source-lang zh --target-lang en tests/data/test-zh.txt
```

## Handling Ambiguity

- **Context-based**: REPL history and document context resolve edge cases.
- **User prompts**: Interactive clarification when needed.
- **Expected hints**: Flags or table columns guide detection.

## Error Handling

- Explicit vs. inferred conflict → exit error with descriptive message.
- Detection failure → report the sentence, finish the batch, and exit with a failure status.

## Benefits

- Improved accuracy for short/ambiguous text and mixed languages.
- Reduced need for manual flags.
- Consistent, context-driven results.
- Graceful fallback to system language when needed.

## Limitations

- Probabilistic: may err on very short phrases.
- Closely related languages can still be confused.

## Future Improvements

- Enhanced handling of very short sentences.
- Better UI feedback for uncertain detections.
- User-preference-driven expected-language hints.
