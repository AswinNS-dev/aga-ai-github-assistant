"""Secure credential management using OS keyring with environment-variable fallback."""

import logging
import os
from typing import Optional

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

logger = logging.getLogger(__name__)

SERVICE_NAME = "aga-ai-github-assistant"
GITHUB_TOKEN_KEY = "github_token"
GROQ_API_KEY_KEY = "groq_api_key"


class CredentialError(RuntimeError):
    """Raised when OS keyring operations fail."""


def _get_secret(env_var: str, keyring_key: str) -> Optional[str]:
    """Retrieve a secret, preferring the environment variable over OS keyring."""
    env_val = os.getenv(env_var)
    if env_val and env_val.strip():
        return env_val.strip()

    try:
        stored = keyring.get_password(SERVICE_NAME, keyring_key)
        if stored and stored.strip():
            return stored.strip()
    except KeyringError as exc:
        logger.warning(
            "Unable to read credential '%s' from OS keyring (%s). "
            "Set %s in your environment or .env file as a fallback.",
            keyring_key,
            exc,
            env_var,
        )
    except Exception as exc:
        logger.warning(
            "Unexpected error reading credential '%s' from OS keyring (%s).",
            keyring_key,
            exc,
        )
    return None


def _save_secret(keyring_key: str, env_var: str, value: str) -> None:
    """Save a secret to the OS keyring."""
    if not value or not str(value).strip():
        raise ValueError(f"Credential value for {env_var} cannot be empty.")

    try:
        keyring.set_password(SERVICE_NAME, keyring_key, str(value).strip())
    except KeyringError as exc:
        raise CredentialError(
            f"Could not save credential to OS keyring ({exc}). "
            f"You can set {env_var} in your environment or .env file instead."
        ) from exc
    except Exception as exc:
        raise CredentialError(
            f"Unexpected error saving credential to OS keyring ({exc}). "
            f"You can set {env_var} in your environment or .env file instead."
        ) from exc


def _delete_secret(keyring_key: str) -> bool:
    """Delete a secret from the OS keyring. Returns True if deleted, False if absent."""
    try:
        keyring.delete_password(SERVICE_NAME, keyring_key)
        return True
    except PasswordDeleteError:
        return False
    except KeyringError as exc:
        raise CredentialError(
            f"Could not delete credential from OS keyring ({exc})."
        ) from exc
    except Exception as exc:
        raise CredentialError(
            f"Unexpected error deleting credential from OS keyring ({exc})."
        ) from exc


def get_github_token() -> Optional[str]:
    """Return the GitHub token from GITHUB_TOKEN env var or OS keyring."""
    return _get_secret("GITHUB_TOKEN", GITHUB_TOKEN_KEY)


def save_github_token(token: str) -> None:
    """Store the GitHub token securely in the OS keyring."""
    _save_secret(GITHUB_TOKEN_KEY, "GITHUB_TOKEN", token)


def delete_github_token() -> bool:
    """Remove the stored GitHub token from the OS keyring."""
    return _delete_secret(GITHUB_TOKEN_KEY)


def get_groq_api_key() -> Optional[str]:
    """Return the Groq API key from GROQ_API_KEY env var or OS keyring."""
    return _get_secret("GROQ_API_KEY", GROQ_API_KEY_KEY)


def save_groq_api_key(api_key: str) -> None:
    """Store the Groq API key securely in the OS keyring."""
    _save_secret(GROQ_API_KEY_KEY, "GROQ_API_KEY", api_key)


def delete_groq_api_key() -> bool:
    """Remove the stored Groq API key from the OS keyring."""
    return _delete_secret(GROQ_API_KEY_KEY)


def get_credential_source(env_var: str, keyring_key: str) -> str:
    """Return 'environment', 'keyring', or 'none' without exposing the secret."""
    env_val = os.getenv(env_var)
    if env_val and env_val.strip():
        return "environment"
    try:
        stored = keyring.get_password(SERVICE_NAME, keyring_key)
        if stored and stored.strip():
            return "keyring"
    except Exception:
        pass
    return "none"
