"""Custom exceptions for the add2anki package."""


class Add2ankiError(Exception):
    """Base exception for all add2anki errors."""

    pass


class AnkiConnectError(Add2ankiError):
    """Exception raised when there is an error communicating with AnkiConnect."""

    pass


class AnkiConnectionError(Add2ankiError):
    """Exception raised when there is an error connecting to Anki."""

    pass


class TranslationError(Add2ankiError):
    """Exception raised when there is an error with the translation service."""

    def __init__(self, message: str, source_text: str = "", source_lang: str = "", target_lang: str = ""):
        self.source_text = source_text
        self.source_lang = source_lang
        self.target_lang = target_lang
        super().__init__(message)


class AudioGenerationError(Add2ankiError):
    """Exception raised when there is an error generating audio."""

    def __init__(self, message: str, text: str = "", provider: str = ""):
        self.text = text
        self.provider = provider
        super().__init__(message)


class ConfigurationError(Add2ankiError):
    """Exception raised when there is a configuration error (e.g., missing API keys)."""

    def __init__(self, message: str, config_key: str | None = None, config_file: str | None = None):
        self.config_key = config_key
        self.config_file = config_file
        super().__init__(message)


class LanguageDetectionError(Add2ankiError):
    """Exception raised when language detection fails or is ambiguous."""

    def __init__(self, message: str, text: str = "", detected_langs: list[str] | None = None):
        self.text = text
        self.detected_langs = detected_langs or []
        super().__init__(message)


class CSVColumnMappingError(Add2ankiError):
    """Exception raised when required columns are missing from a CSV file."""

    def __init__(self, message: str, csv_file: str = "", missing_columns: list[str] | None = None):
        self.csv_file = csv_file
        self.missing_columns = missing_columns or []
        super().__init__(message)


class FieldMappingError(Add2ankiError):
    """Exception raised for errors during field mapping."""

    def __init__(self, message: str, model_name: str = "", missing_fields: list[str] | None = None):
        self.model_name = model_name
        self.missing_fields = missing_fields or []
        super().__init__(message)


class SentenceError(Add2ankiError):
    """Exception raised for errors related to sentence processing."""

    def __init__(self, message: str, sentence_text: str = "", sentence_id: str | None = None):
        self.sentence_text = sentence_text
        self.sentence_id = sentence_id
        super().__init__(message)


class DeckError(Add2ankiError):
    """Exception raised for errors related to Anki decks."""

    def __init__(self, message: str, deck_name: str = ""):
        self.deck_name = deck_name
        super().__init__(message)


class ModelError(Add2ankiError):
    """Exception raised for errors related to Anki models."""

    def __init__(self, message: str, model_name: str = ""):
        self.model_name = model_name
        super().__init__(message)


class InvalidArgumentError(Add2ankiError):
    """Exception raised for invalid arguments to functions."""

    def __init__(self, message: str, argument_name: str | None = None, argument_value: str | None = None):
        self.argument_name = argument_name
        self.argument_value = argument_value
        super().__init__(message)


class SRTParsingError(Add2ankiError):
    """Exception raised for errors related to SRT file parsing."""

    def __init__(self, message: str, file_path: str = "", line_number: int | None = None):
        self.file_path = file_path
        self.line_number = line_number
        super().__init__(message)
