"""Tests for error handling in the add2anki package."""

from unittest.mock import MagicMock, patch

import pytest
import requests

from add2anki.anki_client import AnkiClient
from add2anki.exceptions import (
    AnkiConnectError,
    DeckError,
    FieldMappingError,
    ModelError,
)


def test_anki_client_specific_errors() -> None:
    """Test that AnkiClient raises more specific errors."""
    # Create a mock response for various error cases
    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None

    # Test deck not found error
    with patch("requests.post") as mock_post:
        # Set up the mock to return a "deck not found" error
        mock_response.json.return_value = {"error": "deck was not found", "result": None}
        mock_post.return_value = mock_response

        client = AnkiClient()
        with pytest.raises(DeckError) as excinfo:
            client._request("addNote", note={"deckName": "NonExistentDeck"})  # type: ignore

        assert "Deck not found" in str(excinfo.value)
        assert hasattr(excinfo.value, "deck_name")

    # Test model not found error
    with patch("requests.post") as mock_post:
        # Set up the mock to return a "model not found" error
        mock_response.json.return_value = {"error": "model was not found", "result": None}
        mock_post.return_value = mock_response

        client = AnkiClient()
        with pytest.raises(ModelError) as excinfo:
            client._request("modelFieldNames", modelName="NonExistentModel")  # type: ignore

        assert "Model not found" in str(excinfo.value)
        assert hasattr(excinfo.value, "model_name")

    # Test missing required field error
    with patch("requests.post") as mock_post:
        # Set up the mock to return a "missing required field" error
        mock_response.json.return_value = {"error": "missing required field Front", "result": None}
        mock_post.return_value = mock_response

        client = AnkiClient()
        with pytest.raises(FieldMappingError) as excinfo:
            client._request("addNote", note={"modelName": "Basic"})  # type: ignore

        assert "Missing required field" in str(excinfo.value)
        assert hasattr(excinfo.value, "model_name")

    # Test generic AnkiConnect error
    with patch("requests.post") as mock_post:
        # Set up the mock to return a generic error
        mock_response.json.return_value = {"error": "some other error", "result": None}
        mock_post.return_value = mock_response

        client = AnkiClient()
        with pytest.raises(AnkiConnectError) as excinfo:
            client._request("someAction")  # type: ignore

        assert "AnkiConnect error" in str(excinfo.value)


def test_connection_error_handling() -> None:
    """Test handling of connection errors."""
    with patch("requests.post", side_effect=requests.exceptions.ConnectionError("Connection refused")):
        client = AnkiClient()
        with pytest.raises(AnkiConnectError) as excinfo:
            client._request("version")  # type: ignore

        assert "Could not connect to Anki" in str(excinfo.value)
        # The original exception should be in the traceback
        assert "Connection refused" in str(excinfo.value.__cause__)
