"""Tests for wallet_manager — generation, encryption, export."""

import pytest
from unittest.mock import patch
from cryptography.fernet import Fernet

# Generate a test key for all wallet tests
TEST_FERNET_KEY = Fernet.generate_key().decode()


@pytest.fixture(autouse=True)
def set_app_secret_key():
    """Ensure APP_SECRET_KEY is set for all wallet tests."""
    with patch("app.core.wallet_manager.settings") as mock_settings:
        mock_settings.APP_SECRET_KEY = TEST_FERNET_KEY
        yield mock_settings


def test_generate_wallet_returns_address_and_encrypted_key():
    """generate_wallet should return a valid address and an encrypted key."""
    from app.core.wallet_manager import generate_wallet
    address, encrypted_key = generate_wallet()

    # Address should be 42 chars starting with 0x
    assert address.startswith("0x")
    assert len(address) == 42

    # Encrypted key should NOT look like a raw private key
    assert not encrypted_key.startswith("0x")
    assert len(encrypted_key) > 64  # Fernet output is longer than raw key


def test_encrypt_decrypt_roundtrip():
    """Encrypting then decrypting should return the original value."""
    from app.core.wallet_manager import encrypt_key, decrypt_private_key
    original = "0xdeadbeef1234567890abcdef1234567890abcdef1234567890abcdef12345678"
    encrypted = encrypt_key(original)

    # Encrypted should be different from original
    assert encrypted != original

    # Decrypt should return original
    decrypted = decrypt_private_key(encrypted)
    assert decrypted.get_secret_value() == original


def test_decrypt_returns_secret_str():
    """Decrypted key should be wrapped in SecretStr to prevent logging."""
    from app.core.wallet_manager import generate_wallet, decrypt_private_key
    _, encrypted_key = generate_wallet()
    secret = decrypt_private_key(encrypted_key)

    # SecretStr should hide value in repr
    assert "SecretStr" in repr(secret) or "**" in repr(secret)
    # But get_secret_value() should return the actual key
    value = secret.get_secret_value()
    assert isinstance(value, str)
    assert len(value) > 0


def test_get_address_from_encrypted_key():
    """Should derive the correct address from an encrypted private key."""
    from app.core.wallet_manager import generate_wallet, get_address_from_encrypted_key
    address, encrypted_key = generate_wallet()
    derived_address = get_address_from_encrypted_key(encrypted_key)

    assert derived_address == address


def test_generate_wallet_unique():
    """Each call should generate a different wallet."""
    from app.core.wallet_manager import generate_wallet
    addr1, key1 = generate_wallet()
    addr2, key2 = generate_wallet()

    assert addr1 != addr2
    assert key1 != key2


def test_format_address_short():
    """Should truncate address correctly."""
    from app.core.wallet_manager import format_address_short
    full = "0xA3f1234567890abcdef1234567890abcdef82C1"
    short = format_address_short(full)

    assert short == "0xA3f1...82C1"
    assert len(short) < len(full)


def test_format_address_short_too_short():
    """Short addresses should be returned as-is."""
    from app.core.wallet_manager import format_address_short
    assert format_address_short("0x123") == "0x123"


def test_no_secret_key_raises():
    """Should raise RuntimeError if APP_SECRET_KEY is empty."""
    from app.core.wallet_manager import generate_wallet as gw
    with patch("app.core.wallet_manager.settings") as mock_settings:
        mock_settings.APP_SECRET_KEY = ""
        with pytest.raises(RuntimeError, match="APP_SECRET_KEY is not set"):
            gw()
