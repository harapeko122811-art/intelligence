"""Polyglyph: a mixed-script representation of standard authenticated encryption.

Security comes from X25519 / HKDF-SHA256 / ChaCha20-Poly1305 or AES-256-GCM /
Argon2id / Ed25519 (``cryptography`` library). The mixed-script text form
(armor.py) is a public, reversible encoding and provides no security.
"""

__version__ = "1.0.0"
