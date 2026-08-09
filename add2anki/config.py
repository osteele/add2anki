"""Configuration management for add2anki."""

import json
import os
import tempfile
import warnings
from contextlib import suppress
from pathlib import Path
from typing import TypedDict

from pydantic import BaseModel, ValidationError

from add2anki.anki_client import AnkiClient, Model

# Define field name synonyms
FIELD_SYNONYMS = {
    "hanzi": ["chinese", "characters", "character", "hanzi"],
    "pinyin": ["pronunciation", "reading", "pinyin"],
    "english": ["translation", "meaning", "english"],
}


class Add2ankiConfig(BaseModel):
    """Configuration for add2anki."""

    note_type: str | None = None
    deck_name: str | None = None


class FieldMappingBase(TypedDict):
    """Base type for field mappings with required fields."""

    hanzi_field: str
    pinyin_field: str
    english_field: str


class FieldMapping(FieldMappingBase, total=False):
    """Extended type for field mappings with optional fields."""

    sound_field: str | None


def get_config_dir() -> Path:
    """Get the configuration directory for add2anki.

    Returns:
        Path to the configuration directory
    """
    if os.name == "nt":  # Windows
        config_dir = Path(os.environ.get("APPDATA", "")) / "add2anki"
    else:  # macOS, Linux, etc.
        config_dir = Path.home() / ".config" / "add2anki"

    config_dir.mkdir(parents=True, exist_ok=True)
    return config_dir


def get_config_path() -> Path:
    """Get the path to the configuration file.

    Returns:
        Path to the configuration file
    """
    return get_config_dir() / "config.json"


def load_config() -> Add2ankiConfig:
    """Load configuration from file.

    Returns:
        add2ankiConfig object
    """
    config_path = get_config_path()
    if config_path.exists():
        try:
            with open(config_path, encoding="utf-8") as f:
                config_data = json.load(f)
            return Add2ankiConfig(**config_data)
        except (json.JSONDecodeError, ValidationError) as error:
            warnings.warn(f"Ignoring invalid configuration at {config_path}: {error}", stacklevel=2)
            return Add2ankiConfig()
    return Add2ankiConfig()


def save_config(config: Add2ankiConfig) -> None:
    """Save configuration to file.

    Args:
        config: add2ankiConfig object to save
    """
    config_path = get_config_path()
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=config_path.parent,
            prefix=f".{config_path.name}.",
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            json.dump(config.model_dump(), file, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_path, config_path)
    finally:
        if temporary_path is not None and temporary_path.exists() and not temporary_path.is_symlink():
            with suppress(FileNotFoundError):
                temporary_path.unlink()


def find_matching_field(field_name: str, field_type: str) -> bool:
    """Check if a field name matches a field type using synonyms.

    Args:
        field_name: The field name to check
        field_type: The field type to match against (hanzi, pinyin, or english)

    Returns:
        True if the field name matches the field type, False otherwise
    """
    if field_type not in FIELD_SYNONYMS:
        return False

    field_name_lower = field_name.lower()
    return any(synonym in field_name_lower for synonym in FIELD_SYNONYMS[field_type])


def find_suitable_note_types(anki_client: AnkiClient) -> list[tuple[Model, FieldMapping]]:
    """Find note types that have fields for Hanzi, Pinyin, and English.

    Args:
        anki_client: AnkiClient instance

    Returns:
        List of tuples containing (Model, field_mapping)
    """
    suitable_note_types: list[tuple[Model, FieldMapping]] = []

    # Get all note types
    models = anki_client.get_models()

    for model in models:
        # Get fields for this note type
        field_names = model.fields  # Use the fields directly from the model

        # Check if this note type has suitable fields
        hanzi_field: str | None = None
        pinyin_field: str | None = None
        english_field: str | None = None
        sound_field: str | None = None

        for field in field_names:
            field_str = str(field)  # Ensure string type
            if find_matching_field(field_str, "hanzi") and not hanzi_field:
                hanzi_field = field_str
            elif find_matching_field(field_str, "pinyin") and not pinyin_field:
                pinyin_field = field_str
            elif find_matching_field(field_str, "english") and not english_field:
                english_field = field_str
            elif "sound" in field_str.lower() and not sound_field:
                sound_field = field_str

        # If we found all required fields, add this note type to the list
        if hanzi_field and pinyin_field and english_field:
            field_mapping: FieldMapping = {
                "hanzi_field": hanzi_field,
                "pinyin_field": pinyin_field,
                "english_field": english_field,
            }
            if sound_field:
                field_mapping["sound_field"] = sound_field

            suitable_note_types.append((model, field_mapping))

    return suitable_note_types
