"""Exception hierarchy.

Error messages never include key material, passphrases or plaintext.
"""


class PolyglyphError(Exception):
    """Base class for all errors raised by this package."""


class EncodingError(PolyglyphError):
    """The Polyglyph text is malformed or was damaged in transit
    (unknown characters, wrong length, checksum mismatch).

    This is a transport/representation error, *not* an authentication result.
    """


class FormatError(PolyglyphError):
    """A binary structure (envelope, key file, vault file) is malformed."""


class DecryptionError(PolyglyphError):
    """Authentication failed: wrong key/passphrase, wrong sender/recipient,
    or the ciphertext was modified. Deliberately does not say which."""

    def __init__(self, message: str = "復号に失敗しました（鍵・パスフレーズが違うか、暗号文が改ざんされています）"):
        super().__init__(message)


class KeyStoreError(PolyglyphError):
    """The identity key store could not be opened or written."""


class TrustError(PolyglyphError):
    """A public key could not be verified (bad self-signature, fingerprint
    mismatch, tampered contact list, unknown sender)."""


class VaultError(PolyglyphError):
    """Generic vault failure."""


class VaultIntegrityError(VaultError):
    """The vault contents do not match the authenticated index
    (missing, replaced, rolled-back or tampered record files)."""
