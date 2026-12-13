"""Time-based one-time passwords (RFC 6238, the codes authenticator apps show), with the standard library."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code_at(secret, step):
    digest = hmac.new(base64.b32decode(secret), struct.pack('>Q', step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    return '%06d' % ((struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1000000)


def verify(secret, code, now=None):
    """Return the 30-second step the code belongs to (one step of clock drift allowed), or None."""
    code = (code or '').replace(' ', '').strip()
    if not secret or len(code) != 6:
        return None
    step = int((time.time() if now is None else now) // 30)
    for candidate in (step - 1, step, step + 1):
        if hmac.compare_digest(code_at(secret, candidate), code):
            return candidate
    return None


def provisioning_uri(secret, account, issuer):
    """The otpauth:// link authenticator apps import (QR code or tap on a phone)."""
    label = quote('%s:%s' % (issuer, account))
    return 'otpauth://totp/%s?secret=%s&issuer=%s' % (label, secret, quote(issuer))
