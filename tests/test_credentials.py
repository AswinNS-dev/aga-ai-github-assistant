import os
from unittest.mock import patch
import pytest
from keyring.errors import KeyringError, PasswordDeleteError

from aga.utils.credentials import (
    CredentialError,
    GITHUB_TOKEN_KEY,
    GROQ_API_KEY_KEY,
    SERVICE_NAME,
    delete_github_token,
    delete_groq_api_key,
    get_credential_source,
    get_github_token,
    get_groq_api_key,
    save_github_token,
    save_groq_api_key,
)


class TestCredentials:
    @patch("aga.utils.credentials.keyring.get_password")
    def test_env_var_takes_precedence_over_keyring(self, mock_get_pw):
        mock_get_pw.return_value = "ghp_from_keyring"
        with patch.dict(os.environ, {"GITHUB_TOKEN": "ghp_from_env"}, clear=True):
            token = get_github_token()
            assert token == "ghp_from_env"
            mock_get_pw.assert_not_called()

    @patch("aga.utils.credentials.keyring.get_password")
    def test_keyring_retrieval_fallback(self, mock_get_pw):
        mock_get_pw.return_value = "ghp_from_keyring"
        with patch.dict(os.environ, {}, clear=True):
            token = get_github_token()
            assert token == "ghp_from_keyring"
            mock_get_pw.assert_called_once_with(SERVICE_NAME, GITHUB_TOKEN_KEY)

    @patch("aga.utils.credentials.keyring.get_password")
    def test_missing_credentials_returns_none(self, mock_get_pw):
        mock_get_pw.return_value = None
        with patch.dict(os.environ, {}, clear=True):
            assert get_github_token() is None
            assert get_groq_api_key() is None
            assert get_credential_source("GITHUB_TOKEN", GITHUB_TOKEN_KEY) == "none"

    @patch("aga.utils.credentials.keyring.get_password", side_effect=KeyringError("backend locked"))
    def test_keyring_read_error_handled_safely(self, mock_get_pw):
        with patch.dict(os.environ, {}, clear=True):
            assert get_github_token() is None

    @patch("aga.utils.credentials.keyring.set_password")
    def test_save_credentials(self, mock_set_pw):
        save_github_token("ghp_saved")
        mock_set_pw.assert_called_once_with(SERVICE_NAME, GITHUB_TOKEN_KEY, "ghp_saved")

        save_groq_api_key("gsk_saved")
        mock_set_pw.assert_any_call(SERVICE_NAME, GROQ_API_KEY_KEY, "gsk_saved")

    def test_save_empty_credential_raises_value_error(self):
        with pytest.raises(ValueError):
            save_github_token("   ")

    @patch("aga.utils.credentials.keyring.set_password", side_effect=KeyringError("no backend"))
    def test_save_keyring_error_raises_credential_error(self, mock_set_pw):
        with pytest.raises(CredentialError, match="Could not save credential"):
            save_github_token("ghp_secret_value")

    @patch("aga.utils.credentials.keyring.delete_password")
    def test_delete_credentials_success_and_absent(self, mock_del_pw):
        assert delete_github_token() is True
        mock_del_pw.assert_called_once_with(SERVICE_NAME, GITHUB_TOKEN_KEY)

        mock_del_pw.side_effect = PasswordDeleteError("not found")
        assert delete_groq_api_key() is False

    @patch("aga.utils.credentials.keyring.delete_password", side_effect=KeyringError("denied"))
    def test_delete_keyring_error_raises_credential_error(self, mock_del_pw):
        with pytest.raises(CredentialError, match="Could not delete credential"):
            delete_github_token()

    @patch("aga.utils.credentials.keyring.get_password", return_value="ghp_stored")
    def test_get_credential_source(self, mock_get_pw):
        with patch.dict(os.environ, {}, clear=True):
            assert get_credential_source("GITHUB_TOKEN", GITHUB_TOKEN_KEY) == "keyring"
        with patch.dict(os.environ, {"GITHUB_TOKEN": "ghp_env"}, clear=True):
            assert get_credential_source("GITHUB_TOKEN", GITHUB_TOKEN_KEY) == "environment"
