"""Strict P-256/SPKI and DER ECDSA validation and canonical signing messages."""
import base64
import binascii
import hashlib
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from rest_framework.exceptions import ValidationError


def decode_base64(value, maximum, field):
    if not isinstance(value, str) or not value or len(value) > maximum:
        raise ValidationError({field: 'Supply a bounded standard base64 value.'})
    try:
        decoded = base64.b64decode(value, validate=True)
        if base64.b64encode(decoded).decode() != value:
            raise ValueError
        return decoded
    except (ValueError, binascii.Error):
        raise ValidationError({field: 'Supply canonical standard base64.'})


def public_key(value):
    raw = decode_base64(value, 256, 'public_key')
    try:
        key = serialization.load_der_public_key(raw)
        if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1):
            raise ValueError
        canonical = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        if canonical != raw:
            raise ValueError
    except (ValueError, TypeError):
        raise ValidationError({'public_key': 'Use a P-256 public key encoded as SPKI DER.'})
    return key, hashlib.sha256(raw).hexdigest()


def verify_signature(encoded_key, message, signature):
    raw = decode_base64(signature, 128, 'signature')
    try:
        r, s = utils.decode_dss_signature(raw)
        if not 8 <= len(raw) <= 72 or utils.encode_dss_signature(r, s) != raw:
            raise ValueError
        key, _ = public_key(encoded_key)
        key.verify(raw, message.encode('utf-8'), ec.ECDSA(hashes.SHA256()))
    except (InvalidSignature, ValueError, TypeError):
        raise ValidationError({'signature': 'The device signature is invalid.'})


def signing_message(challenge):
    payload = json.dumps(challenge.payload, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)
    return json.dumps({
        'protocol': 'payroll-device-v1', 'purpose': challenge.purpose,
        'challenge_id': str(challenge.pk), 'nonce': challenge.nonce,
        'organization_id': challenge.organization_id, 'employee_id': challenge.employee_id,
        'device_id': str(challenge.device_id) if challenge.device_id else None,
        'payload_sha256': hashlib.sha256(payload.encode('utf-8')).hexdigest(),
    }, sort_keys=True, separators=(',', ':'))
