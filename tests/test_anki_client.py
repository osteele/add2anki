"""Tests for the anki_client module."""

import platform
from unittest.mock import MagicMock, patch

import pytest
import requests

from add2anki.anki_client import AnkiClient
from add2anki.exceptions import AnkiConnectError


def test_anki_client_init() -> None:
    """Test AnkiClient initialization."""
    client = AnkiClient()
    assert client.url == "http://localhost:8765"

    client = AnkiClient(host="example.com", port=1234)
    assert client.url == "http://example.com:1234"

    client = AnkiClient(request_timeout=2.5)
    assert client.request_timeout == 2.5


def test_request_success() -> None:
    """Test successful request to AnkiConnect."""
    with patch("requests.post") as mock_post:
        mock_response = MagicMock()
        mock_response.json.return_value = {"result": "test_result", "error": None}
        mock_post.return_value = mock_response

        client = AnkiClient()
        # Using a private method in tests is acceptable in this case
        # to test the internal functionality
        result = client._request("test_action", param1="value1")  # type: ignore  # pylint: disable=protected-access

        assert result == "test_result"
        mock_post.assert_called_once_with(
            "http://localhost:8765",
            json={"action": "test_action", "version": 6, "params": {"param1": "value1"}},
            timeout=10.0,
        )


def test_request_error_response() -> None:
    """Test request with error in response."""
    with patch("requests.post") as mock_post:
        mock_response = MagicMock()
        mock_response.json.return_value = {"result": None, "error": "test_error"}
        mock_post.return_value = mock_response

        client = AnkiClient()
        with pytest.raises(AnkiConnectError, match="AnkiConnect error: test_error"):
            client._request("test_action")  # type: ignore  # pylint: disable=protected-access


def test_request_connection_error() -> None:
    """Test request with connection error."""
    with patch("requests.post") as mock_post:
        mock_post.side_effect = requests.exceptions.ConnectionError("Connection error")

        client = AnkiClient()
        with pytest.raises(AnkiConnectError):
            client._request("test_action")  # type: ignore  # pylint: disable=protected-access


def test_request_timeout() -> None:
    """Test that request timeouts become actionable AnkiConnect errors."""
    with patch("requests.post", side_effect=requests.exceptions.Timeout("slow response")):
        client = AnkiClient(request_timeout=2.5)
        with pytest.raises(AnkiConnectError, match=r"timed out after 2\.5 seconds"):
            client._request("test_action")  # type: ignore  # pylint: disable=protected-access


def test_version() -> None:
    """Test version method."""
    with patch.object(AnkiClient, "_request") as mock_request:
        mock_request.return_value = 6

        client = AnkiClient()
        version = client.version()

        assert version == 6
        mock_request.assert_called_once_with("version")


def test_check_connection_success() -> None:
    """Test check_connection when successful."""
    with patch.object(AnkiClient, "version") as mock_version:
        mock_version.return_value = 6

        client = AnkiClient()
        result = client.check_connection()

        assert result == (True, "Connected to AnkiConnect (version 6)")
        mock_version.assert_called_once()


def test_check_connection_failure() -> None:
    """Test check_connection when it fails."""
    with patch.object(AnkiClient, "version") as mock_version:
        mock_version.side_effect = AnkiConnectError("Connection error")

        client = AnkiClient()
        result = client.check_connection()

        assert result == (False, "Connection error")
        mock_version.assert_called_once()


def test_launch_anki_success() -> None:
    """Test launch_anki when successful."""
    # Skip test on unsupported platforms
    if platform.system() != "Darwin":
        pytest.skip("Background Anki launch is only supported on macOS")

    with (
        patch("subprocess.Popen") as mock_popen,
        patch("time.time") as mock_time,
        patch.object(AnkiClient, "version") as mock_version,
    ):
        # Mock time.time to simulate waiting
        mock_time.side_effect = [0, 1, 2, 3]
        # Mock version to succeed after a few attempts
        mock_version.side_effect = [AnkiConnectError("Not ready"), AnkiConnectError("Not ready"), 6]

        client = AnkiClient()
        result = client.launch_anki(timeout=5)

        assert result[0] is True  # Check status
        assert "Connected to AnkiConnect" in result[1]  # Check message contains expected text
        mock_popen.assert_called_once()


def test_launch_anki_timeout() -> None:
    """Test launch_anki when it times out."""
    # Skip test on unsupported platforms
    if platform.system() != "Darwin":
        pytest.skip("Background Anki launch is only supported on macOS")

    with (
        patch("subprocess.Popen") as mock_popen,
        patch("time.time") as mock_time,
        patch.object(AnkiClient, "version") as mock_version,
    ):
        # Mock time.time to simulate waiting
        mock_time.side_effect = [0, 1, 2, 3, 4, 5]
        # Mock version to always fail
        mock_version.side_effect = AnkiConnectError("Not ready")

        client = AnkiClient()
        result = client.launch_anki(timeout=5)

        assert result[0] is False  # Check status
        assert "Timeout waiting for AnkiConnect" in result[1]  # Check message contains expected text
        mock_popen.assert_called_once()


def test_launch_anki_error() -> None:
    """Test launch_anki when there's an error launching Anki."""
    # Skip test on unsupported platforms
    if platform.system() != "Darwin":
        pytest.skip("Background Anki launch is only supported on macOS")

    with patch("subprocess.Popen", side_effect=Exception("Launch error")):
        client = AnkiClient()
        result = client.launch_anki()

        assert result[0] is False  # Check status
        assert "Error launching Anki" in result[1]  # Check message contains expected text


def test_launch_anki_unsupported_platform() -> None:
    """Test launch_anki on unsupported platforms."""
    # Only run this test on non-macOS platforms
    if platform.system() == "Darwin":
        pytest.skip("This test is for unsupported platforms only")

    client = AnkiClient()
    result = client.launch_anki()

    assert result[0] is False  # Check status
    assert "Background launch is not supported" in result[1] or "Background launch is not yet implemented" in result[1]
