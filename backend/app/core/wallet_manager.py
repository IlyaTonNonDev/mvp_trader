"""
Wallet manager — key generation, encryption, export.

SECURITY RULES:
- Private keys are stored ONLY encrypted (Fernet AES-128-CBC).
- Private keys are NEVER logged (stdout, files, error traces).
- Runtime values use SecretStr (hidden in repr/str).
- APP_SECRET_KEY from .env is the master encryption key.
"""

import eth_account
from cryptography.fernet import Fernet
from pydantic import SecretStr

from app.config import settings


def _get_fernet() -> Fernet:
    """Get Fernet cipher instance from APP_SECRET_KEY."""
    if not settings.APP_SECRET_KEY:
        raise RuntimeError(
            "APP_SECRET_KEY is not set. "
            "Generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
        )
    return Fernet(settings.APP_SECRET_KEY.encode())


def generate_wallet() -> tuple[str, str]:
    """
    Generate a new Ethereum wallet.

    Returns:
        (address, encrypted_private_key) — address is plain text,
        private key is Fernet-encrypted.
    """
    account = eth_account.Account.create()
    private_key_hex = account.key.hex()

    fernet = _get_fernet()
    encrypted_key = fernet.encrypt(private_key_hex.encode()).decode()

    return account.address, encrypted_key


def encrypt_key(plain_key: str) -> str:
    """
    Encrypt a plain private key or API secret with Fernet.

    Args:
        plain_key: The unencrypted key string.

    Returns:
        Fernet-encrypted string.
    """
    fernet = _get_fernet()
    return fernet.encrypt(plain_key.encode()).decode()


def decrypt_private_key(encrypted_key: str) -> SecretStr:
    """
    Decrypt a Fernet-encrypted private key.

    Returns:
        SecretStr — hidden in logs and repr.
    """
    fernet = _get_fernet()
    decrypted = fernet.decrypt(encrypted_key.encode()).decode()
    return SecretStr(decrypted)


def get_address_from_encrypted_key(encrypted_key: str) -> str:
    """
    Derive the Ethereum address from an encrypted private key.

    Returns:
        Ethereum address string (0x...).
    """
    pk = decrypt_private_key(encrypted_key)
    account = eth_account.Account.from_key(pk.get_secret_value())
    return account.address


def format_address_short(address: str) -> str:
    """
    Format address for user display: 0xA3f1...82C1

    Args:
        address: Full Ethereum address.

    Returns:
        Truncated address string.
    """
    if len(address) < 10:
        return address
    return f"{address[:6]}...{address[-4:]}"
