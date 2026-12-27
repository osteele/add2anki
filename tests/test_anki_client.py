"""Tests for the anki_client module."""

import subprocess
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


@pytest.mark.parametrize(
    ("system", "expected"),
    [
        ("Darwin", True),
        ("Linux", True),
        ("Windows", True),
        ("FreeBSD", False),
    ],
)
def test_is_background_launch_supported(system: str, expected: bool) -> None:
    """Test platform support check for background launch."""
    client = AnkiClient()
    with patch("platform.system", return_value=system):
        assert client.is_background_launch_supported() is expected


def test_launch_anki_already_running() -> None:
    """Test launch_anki returns immediately when AnkiConnect is already running."""
    with (
        patch("subprocess.Popen") as mock_popen,
        patch.object(AnkiClient, "version", return_value=6),
    ):
        client = AnkiClient()
        result = client.launch_anki(timeout=5)

        assert result == (True, "Connected to AnkiConnect (version 6)")
        mock_popen.assert_not_called()


def test_launch_anki_darwin_success() -> None:
    """Test launch_anki on macOS uses open --background."""
    with (
        patch("platform.system", return_value="Darwin"),
        patch("subprocess.Popen") as mock_popen,
        patch("time.time", side_effect=[0, 1, 2, 3]),
        patch("time.sleep"),
        patch.object(
            AnkiClient,
            "version",
            side_effect=[
                AnkiConnectError("Not running"),
                AnkiConnectError("Not ready"),
                AnkiConnectError("Not ready"),
                6,
            ],
        ),
    ):
        client = AnkiClient()
        result = client.launch_anki(timeout=5)

        assert result == (True, "Connected to AnkiConnect (version 6)")
        mock_popen.assert_called_once_with(["open", "--background", "-a", "Anki"])


def test_launch_anki_linux_success() -> None:
    """Test launch_anki on Linux launches detached with DEVNULL streams."""
    with (
        patch("platform.system", return_value="Linux"),
        patch("shutil.which", return_value="/usr/bin/anki"),
        patch("subprocess.Popen") as mock_popen,
        patch("time.time", side_effect=[0, 1, 2]),
        patch("time.sleep"),
        patch.object(
            AnkiClient,
            "version",
            side_effect=[
                AnkiConnectError("Not running"),
                AnkiConnectError("Not ready"),
                6,
            ],
        ),
    ):
        client = AnkiClient()
        result = client.launch_anki(timeout=5)

        assert result == (True, "Connected to AnkiConnect (version 6)")
        mock_popen.assert_called_once_with(
            ["/usr/bin/anki"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


def test_launch_anki_windows_uses_install_dir_fallback() -> None:
    """Test launch_anki on Windows finds Anki under LOCALAPPDATA when not on PATH."""
    expected_path = "/fake/localappdata/Programs/Anki/anki.exe"
    with (
        patch("platform.system", return_value="Windows"),
        patch("shutil.which", return_value=None),
        patch.dict("os.environ", {"LOCALAPPDATA": "/fake/localappdata"}, clear=True),
        patch("os.path.isfile", side_effect=lambda p: p.replace("\\", "/") == expected_path),
        patch("subprocess.Popen") as mock_popen,
        patch("time.time", side_effect=[0, 1]),
        patch("time.sleep"),
        patch.object(
            AnkiClient,
            "version",
            side_effect=[AnkiConnectError("Not running"), 6],
        ),
    ):
        client = AnkiClient()
        result = client.launch_anki(timeout=5)

        assert result == (True, "Connected to AnkiConnect (version 6)")
        mock_popen.assert_called_once()
        args, kwargs = mock_popen.call_args
        assert args[0][0].replace("\\", "/") == expected_path
        assert kwargs["stdout"] is subprocess.DEVNULL
        assert kwargs["stderr"] is subprocess.DEVNULL
        assert "creationflags" in kwargs


def test_launch_anki_timeout() -> None:
    """Test launch_anki when it times out."""
    with (
        patch("platform.system", return_value="Darwin"),
        patch("subprocess.Popen") as mock_popen,
        patch("time.time", side_effect=[0, 1, 2, 3, 4, 5]),
        patch("time.sleep"),
        patch.object(AnkiClient, "version", side_effect=AnkiConnectError("Not ready")),
    ):
        client = AnkiClient()
        result = client.launch_anki(timeout=5)

        assert result[0] is False
        assert "Timeout waiting for AnkiConnect" in result[1]
        mock_popen.assert_called_once()


def test_launch_anki_not_found() -> None:
    """Test launch_anki returns a clear error when Anki executable is missing."""
    with (
        patch("platform.system", return_value="Linux"),
        patch("shutil.which", return_value=None),
        patch("subprocess.Popen", side_effect=FileNotFoundError("anki")),
        patch.object(AnkiClient, "version", side_effect=AnkiConnectError("Not running")),
    ):
        client = AnkiClient()
        result = client.launch_anki()

        assert result == (False, "Anki executable not found. Please install Anki and ensure it is available.")


def test_launch_anki_error() -> None:
    """Test launch_anki when there's an error launching Anki."""
    with (
        patch("platform.system", return_value="Darwin"),
        patch("subprocess.Popen", side_effect=Exception("Launch error")),
        patch.object(AnkiClient, "version", side_effect=AnkiConnectError("Not running")),
    ):
        client = AnkiClient()
        result = client.launch_anki()

        assert result[0] is False
        assert "Error launching Anki" in result[1]


def test_launch_anki_unsupported_platform() -> None:
    """Test launch_anki on unsupported platforms."""
    with (
        patch("platform.system", return_value="FreeBSD"),
        patch("subprocess.Popen") as mock_popen,
        patch.object(AnkiClient, "version", side_effect=AnkiConnectError("Not running")),
    ):
        client = AnkiClient()
        result = client.launch_anki()

        assert result == (False, "Background launch is not supported on FreeBSD.")
        mock_popen.assert_not_called()
