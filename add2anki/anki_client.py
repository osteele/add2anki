"""Client for interacting with the Anki Connect API."""

import json
from dataclasses import dataclass
from typing import Any, TypedDict, cast

import requests
from rich.console import Console

from add2anki.exceptions import AnkiConnectError, DeckError, FieldMappingError, ModelError

console = Console()


class AudioConfig(TypedDict):
    """Type definition for audio configuration dictionary."""

    path: str
    filename: str
    fields: list[str]


@dataclass
class Card:
    """Card information from AnkiConnect."""

    id: int
    name: str
    template_name: str
    deck_id: int


@dataclass
class Deck:
    """Deck information from AnkiConnect."""

    id: int
    name: str


@dataclass
class Model:
    """Note type model information from AnkiConnect."""

    id: int
    name: str
    fields: list[str]
    templates: list[str]
    sort_field_idx: int


@dataclass
class Note:
    """Note information from AnkiConnect."""

    id: int
    model_name: str
    deck_name: str
    fields: dict[str, str]
    tags: list[str]
    audio: AudioConfig | None = None


class AnkiClient:
    """Client for interacting with the Anki Connect API."""

    def __init__(self, host: str = "localhost", port: int = 8765, request_timeout: float = 10.0) -> None:
        """Initialize the AnkiClient.

        Args:
            host: The host where Anki is running
            port: The port for AnkiConnect
            request_timeout: Maximum seconds to wait for an AnkiConnect HTTP request.
        """
        self.url = f"http://{host}:{port}"
        self.request_timeout = request_timeout

    def _request(self, action: str, **params: Any) -> Any:
        """Make a request to the AnkiConnect API.

        Args:
            action: The action to perform
            **params: Parameters for the action

        Returns:
            The response from AnkiConnect

        Raises:
            AnkiConnectError: If the request fails or returns an error
            DeckError: If a deck was not found
            ModelError: If a model was not found
            FieldMappingError: If a required field is missing
        """
        request_data = {"action": action, "version": 6, "params": params}
        try:
            response = requests.post(self.url, json=request_data, timeout=self.request_timeout)
            response.raise_for_status()
            result = response.json()

            if result.get("error"):
                error_message = str(result["error"])
                # Raise more specific errors based on the error message
                if "deck was not found" in error_message.lower():
                    # For deck operations, we should always have a deck parameter
                    deck_name = str(params.get("deck", ""))
                    raise DeckError(f"Deck not found: {deck_name}", deck_name=deck_name)
                elif "model was not found" in error_message.lower():
                    # For model operations, we should have a modelName parameter
                    model_name = str(params.get("modelName", ""))
                    raise ModelError(f"Model not found: {model_name}", model_name=model_name)
                elif "missing required field" in error_message.lower():
                    # For note operations with field mapping issues
                    model_name = ""
                    if "note" in params:
                        # Cast to dictionary type with safe access pattern
                        note_dict = cast(dict[str, Any], params.get("note", {}))
                        model_name = str(note_dict.get("modelName", ""))
                    raise FieldMappingError(f"Missing required field: {error_message}", model_name=model_name)
                else:
                    raise AnkiConnectError(f"AnkiConnect error: {error_message}")

            return result["result"]
        except requests.exceptions.Timeout as err:
            raise AnkiConnectError(f"AnkiConnect request timed out after {self.request_timeout:g} seconds.") from err
        except requests.exceptions.ConnectionError as err:
            raise AnkiConnectError(
                "Could not connect to Anki. Please make sure Anki is running and the AnkiConnect plugin is installed."
            ) from err
        except requests.exceptions.RequestException as e:
            raise AnkiConnectError(f"Request to AnkiConnect failed: {e}") from e
        except (json.JSONDecodeError, KeyError) as e:
            raise AnkiConnectError(f"Invalid response from AnkiConnect: {e}") from e

    def version(self) -> int:
        """Get the version of the AnkiConnect API.

        Returns:
            The version number
        """
        return self._request("version")

    def check_connection(self) -> tuple[bool, str]:
        """Check if we can connect to AnkiConnect.

        Returns:
            A tuple of (status, message)
        """
        try:
            version = self.version()
            return True, f"Connected to AnkiConnect (version {version})"
        except AnkiConnectError as e:
            return False, str(e)

    def get_decks(self) -> list[Deck]:
        """Get all decks.

        Returns:
            List of Deck objects
        """
        deck_names = self._request("deckNames")
        decks: list[Deck] = []
        for name in deck_names:
            deck_id = self._request("getDeckConfig", deck=name)["id"]
            decks.append(Deck(id=deck_id, name=name))
        return decks

    def get_deck_names(self) -> list[str]:
        """Get all deck names.

        Returns:
            List of deck names
        """
        return [deck.name for deck in self.get_decks()]

    def create_deck(self, deck_name: str) -> Deck:
        """Create a new deck.

        Args:
            deck_name: Name of the deck to create

        Returns:
            Deck object
        """
        deck_id = self._request("createDeck", deck=deck_name)
        return Deck(id=deck_id, name=deck_name)

    def add_note(
        self,
        deck_name: str | Deck,
        model_name: str | Model,
        fields: dict[str, str],
        audio: AudioConfig | None = None,
        tags: list[str] | None = None,
    ) -> Note:
        """Add a note to a deck.

        Args:
            deck_name: Name of the deck or Deck object to add the note to
            model_name: Type of note to add or Model object
            fields: Fields for the note
            audio: Audio data to attach to the note
            tags: List of tags to add to the note

        Returns:
            Note object
        """
        # Convert Deck to name if needed
        deck_name_str = deck_name.name if isinstance(deck_name, Deck) else deck_name

        # Convert Model to name if needed
        model_name_str = model_name.name if isinstance(model_name, Model) else model_name

        # Ensure the deck exists
        decks = self.get_deck_names()
        if deck_name_str not in decks:
            self.create_deck(deck_name_str)

        # Prepare the note
        note_dict: dict[str, Any] = {
            "deckName": deck_name_str,
            "modelName": model_name_str,
            "fields": fields,
            "options": {"allowDuplicate": False},
            "tags": tags if tags is not None else ["add2anki"],
        }

        # Add audio if provided
        if audio:
            note_dict["audio"] = [audio]

        note_id = self._request("addNote", note=note_dict)

        # Create and return a Note object
        return Note(
            id=note_id,
            model_name=model_name_str,
            deck_name=deck_name_str,
            fields=fields,
            tags=tags if tags is not None else ["add2anki"],
            audio=audio,
        )

    def _find_anki_executable(self, system: str) -> str | None:
        """Locate the Anki executable for the given platform."""
        import os
        import shutil

        if system == "Darwin":
            which_anki = shutil.which("anki")
            if which_anki:
                return which_anki
            anki_app = "/Applications/Anki.app"
            return anki_app if os.path.exists(anki_app) else None

        if system == "Linux":
            return shutil.which("anki")

        if system == "Windows":
            for candidate in ("anki", "anki.exe"):
                found = shutil.which(candidate)
                if found:
                    return found
            for env_var, rel_path in (
                ("LOCALAPPDATA", os.path.join("Programs", "Anki", "anki.exe")),
                ("ProgramFiles", os.path.join("Anki", "anki.exe")),
                ("ProgramFiles(x86)", os.path.join("Anki", "anki.exe")),
            ):
                base_dir = os.environ.get(env_var)
                if base_dir:
                    exe_path = os.path.join(base_dir, rel_path)
                    if os.path.isfile(exe_path):
                        return exe_path
            return None

        return None

    def check_anki_status(self) -> tuple[bool, str]:
        """Check if Anki is running and AnkiConnect is available.

        Returns:
            A tuple of (status, message)
        """
        try:
            version = self.version()
            return True, f"Connected to AnkiConnect (version {version})"
        except AnkiConnectError as e:
            if "Could not connect" in str(e):
                import platform

                system = platform.system()
                anki_installed = self._find_anki_executable(system) is not None

                if not anki_installed:
                    return False, "Anki does not appear to be installed. Please install Anki first."
                else:
                    return (
                        False,
                        "Anki is installed but not running or AnkiConnect plugin is not installed. "
                        "Please start Anki and make sure the AnkiConnect plugin is installed.",
                    )
            return False, f"Error connecting to AnkiConnect: {e}"

    def is_background_launch_supported(self) -> bool:
        """Check if background Anki launch is supported on the current platform.

        Returns:
            True if background launch is supported, False otherwise
        """
        import platform

        system = platform.system()
        return system in {"Darwin", "Windows", "Linux"}

    def launch_anki(self, timeout: int = 30) -> tuple[bool, str]:
        """Launch Anki and wait for AnkiConnect to become available.

        Args:
            timeout: Maximum time in seconds to wait for AnkiConnect to become available

        Returns:
            A tuple of (status, message)
        """
        import platform
        import subprocess
        import time

        # Return immediately if AnkiConnect is already reachable.
        try:
            version = self.version()
            return True, f"Connected to AnkiConnect (version {version})"
        except AnkiConnectError:
            pass

        system = platform.system()
        if not self.is_background_launch_supported():
            return False, f"Background launch is not supported on {system}."

        try:
            if system == "Darwin":  # macOS
                subprocess.Popen(["open", "--background", "-a", "Anki"])
            elif system == "Linux":
                anki_cmd = self._find_anki_executable("Linux") or "anki"
                subprocess.Popen(
                    [anki_cmd],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
            elif system == "Windows":
                anki_cmd = self._find_anki_executable("Windows") or "anki.exe"
                creationflags = (
                    getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    | getattr(subprocess, "DETACHED_PROCESS", 0)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                )
                startupinfo = None
                startupinfo_cls = getattr(subprocess, "STARTUPINFO", None)
                startf_useshowwindow = getattr(subprocess, "STARTF_USESHOWWINDOW", 0)
                if startupinfo_cls is not None and startf_useshowwindow:
                    startupinfo = startupinfo_cls()
                    startupinfo.dwFlags |= startf_useshowwindow
                    startupinfo.wShowWindow = 7  # SW_SHOWMINNOACTIVE
                subprocess.Popen(
                    [anki_cmd],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=creationflags,
                    startupinfo=startupinfo,
                )
            else:
                return False, f"Background launch not implemented for {system}"

            # Wait for AnkiConnect to become available
            start_time = time.time()
            while time.time() - start_time < timeout:
                try:
                    version = self.version()
                    return True, f"Connected to AnkiConnect (version {version})"
                except AnkiConnectError:
                    time.sleep(1)  # Wait 1 second before trying again

            return False, f"Timeout waiting for AnkiConnect to become available after {timeout} seconds"
        except FileNotFoundError:
            return False, "Anki executable not found. Please install Anki and ensure it is available."
        except Exception as e:
            return False, f"Error launching Anki: {e}"

    def get_models(self) -> list[Model]:
        """Get all note type models from Anki.

        Returns:
            List of Model objects
        """
        model_names = self._request("modelNames")
        models: list[Model] = []

        for name in model_names:
            model_info = self._request("findModelsByName", modelNames=[name])[0]
            fields = [field["name"] for field in model_info.get("flds", [])]
            templates = self.get_card_templates(
                Model(
                    id=model_info.get("id", 0),
                    name=name,
                    fields=fields,
                    templates=[],
                    sort_field_idx=model_info.get("sortf", 0),
                )
            )
            sort_field_idx = model_info.get("sortf", 0)

            model = Model(
                id=model_info.get("id", 0), name=name, fields=fields, templates=templates, sort_field_idx=sort_field_idx
            )
            models.append(model)

        return models

    def get_model_names(self) -> list[str]:
        """Get all model names from Anki.

        Returns:
            List of model names
        """
        return [model.name for model in self.get_models()]

    def get_model_by_name(self, model_name: str) -> Model:
        """Get a specific model by name.

        Args:
            model_name: The name of the model

        Returns:
            Model object

        Raises:
            AnkiConnectError: If the model is not found
        """
        models = self.get_models()
        for model in models:
            if model.name == model_name:
                return model
        raise AnkiConnectError(f"Model not found: {model_name}")

    def get_field_names(self, model: Model) -> list[str]:
        """Get field names for a specific model.

        Args:
            model: The Model instance

        Returns:
            List of field names for the model
        """
        return model.fields

    def get_card_templates(self, model: Model) -> list[str]:
        """Get card templates for a specific model.

        Args:
            model: The Model instance

        Returns:
            List of card template names for the model
        """
        return model.templates

    def get_model_sort_field(self, model: Model) -> str | None:
        """Get the field that is used for sorting in the browser.

        Args:
            model: The Model instance

        Returns:
            The name of the sort field, or None if not available
        """
        field_names = model.fields
        sort_field_idx = model.sort_field_idx

        # Return the sort field if it exists in the field names
        if 0 <= sort_field_idx < len(field_names):
            return field_names[sort_field_idx]
        return None

    def get_first_field(self, model: Model) -> str | None:
        """Get the first field of a model, which is usually the required field.

        Args:
            model: The Model instance

        Returns:
            The name of the first field, or None if there are no fields
        """
        field_names = model.fields
        return field_names[0] if field_names else None
