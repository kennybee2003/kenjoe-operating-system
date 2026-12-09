#!/usr/bin/env python3
"""KenJoe OS boot challenge generator, Esteemer registry validator, and Ed25519 handshake verifier."""

from __future__ import annotations

import base64
import json
import os
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


class HandshakeError(Exception):
    """Raised when registry validation or passkey handshake verification fails."""


@dataclass(frozen=True)
class BootChallenge:
    handshake_version: int
    build_id: str
    boot_seq: int
    nonce: bytes

    def canonical_transcript(self) -> bytes:
        """Build deterministic binary transcript signed by the Esteemer passkey."""
        build_bytes = self.build_id.encode("utf-8")
        header = struct.pack(">BHI", self.handshake_version, len(build_bytes), self.boot_seq)
        return b"KJOS-BOOT-V1\x00" + header + build_bytes + self.nonce

    def to_dict(self) -> dict:
        return {
            "handshake_version": self.handshake_version,
            "build_id": self.build_id,
            "boot_seq": self.boot_seq,
            "challenge_b64": base64.b64encode(self.nonce).decode("ascii"),
        }


def canonical_json_bytes(obj: dict) -> bytes:
    """Serialize dictionary deterministically for signature generation/verification."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign_registry(registry_payload: dict, master_priv: Ed25519PrivateKey) -> dict:
    """Attach an Ed25519 master signature over the canonical Esteemer registry payload."""
    sig = master_priv.sign(canonical_json_bytes(registry_payload))
    return {
        "registry": registry_payload,
        "master_signature_b64": base64.b64encode(sig).decode("ascii"),
    }


def validate_esteemer_registry(signed_bundle: dict, master_pub: Ed25519PublicKey) -> dict:
    """Verify the outer master signature on the Esteemer registry and return inner registry."""
    if "registry" not in signed_bundle or "master_signature_b64" not in signed_bundle:
        raise HandshakeError("Malformed signed registry bundle.")

    registry = signed_bundle["registry"]
    try:
        signature = base64.b64decode(signed_bundle["master_signature_b64"])
        master_pub.verify(signature, canonical_json_bytes(registry))
    except (ValueError, InvalidSignature) as exc:
        raise HandshakeError("Esteemer registry failed KP_PUB_MASTER verification.") from exc

    rules = registry.get("esteemer_rules", {})
    if not rules.get("require_signed_registry", True):
        raise HandshakeError("Registry policy violation: require_signed_registry must be true.")

    return registry


def generate_boot_challenge(build_id: str, counter_file: Path) -> BootChallenge:
    """Increment monotonic boot sequence counter and generate a 32-byte random nonce."""
    last_seq = 0
    if counter_file.exists():
        last_seq = int(counter_file.read_text(encoding="utf-8").strip() or "0")

    next_seq = last_seq + 1
    counter_file.parent.mkdir(parents=True, exist_ok=True)
    counter_file.write_text(str(next_seq), encoding="utf-8")

    return BootChallenge(
        handshake_version=1,
        build_id=build_id,
        boot_seq=next_seq,
        nonce=os.urandom(32),
    )


def sign_boot_challenge(
    challenge: BootChallenge,
    credential_id: str,
    esteemer_priv: Ed25519PrivateKey,
) -> dict:
    """Simulate an Esteemer passkey signing the active boot challenge transcript."""
    signature = esteemer_priv.sign(challenge.canonical_transcript())
    return {
        "handshake_version": challenge.handshake_version,
        "build_id": challenge.build_id,
        "boot_seq": challenge.boot_seq,
        "challenge_b64": base64.b64encode(challenge.nonce).decode("ascii"),
        "credential_id": credential_id,
        "signature_b64": base64.b64encode(signature).decode("ascii"),
    }


def verify_boot_handshake(
    challenge: BootChallenge,
    assertion: dict,
    validated_registry: dict,
    last_verified_seq: int,
) -> dict:
    """Verify assertion replay bounds, Esteemer status, and Ed25519 signature."""
    if assertion.get("handshake_version") != challenge.handshake_version:
        raise HandshakeError("Handshake version mismatch.")
    if assertion.get("build_id") != challenge.build_id:
        raise HandshakeError("Build ID mismatch.")
    if assertion.get("boot_seq") != challenge.boot_seq or challenge.boot_seq <= last_verified_seq:
        raise HandshakeError("Replay or out-of-order boot_seq detected.")
    if assertion.get("challenge_b64") != base64.b64encode(challenge.nonce).decode("ascii"):
        raise HandshakeError("Challenge nonce mismatch.")

    cred_id = assertion.get("credential_id", "")
    credentials = {
        item["credential_id"]: item
        for item in validated_registry.get("esteemer_credentials", [])
    }
    record = credentials.get(cred_id)
    if not record:
        raise HandshakeError(f"Unregistered passkey credential_id: {cred_id}")
    if record.get("status") != "active":
        raise HandshakeError(f"Revoked or inactive passkey for Esteemer: {record.get('esteemer_id')}")

    try:
        pub_der = base64.b64decode(record["public_key_b64"])
        esteemer_pub = serialization.load_der_public_key(pub_der)
        if not isinstance(esteemer_pub, Ed25519PublicKey):
            raise HandshakeError("Credential public key is not Ed25519.")
        sig = base64.b64decode(assertion["signature_b64"])
        esteemer_pub.verify(sig, challenge.canonical_transcript())
    except (ValueError, KeyError, InvalidSignature) as exc:
        raise HandshakeError("Passkey Ed25519 assertion signature invalid.") from exc

    return {
        "outcome": "BOOT_VERIFIED",
        "esteemer_id": record["esteemer_id"],
        "display_name": record["display_name"],
        "role": record["role"],
        "boot_seq": challenge.boot_seq,
    }


def _b64_der_pub(priv: Ed25519PrivateKey) -> str:
    der = priv.public_key().public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return base64.b64encode(der).decode("ascii")


def demo() -> None:
    """End-to-end self-test demonstrating valid Esteemer boot and unauthorized fallback."""
    master_priv = Ed25519PrivateKey.generate()
    master_pub = master_priv.public_key()

    joe_priv = Ed25519PrivateKey.generate()
    joey_priv = Ed25519PrivateKey.generate()
    d_priv = Ed25519PrivateKey.generate()
    unknown_priv = Ed25519PrivateKey.generate()

    raw_registry = {
        "registry_version": "2026.11.29-1",
        "author": "Joe Solares Castaneda Jr.",
        "esteemer_rules": {
            "allow_passkey_registration": True,
            "require_signed_registry": True,
            "fallback_mode": "RESTRICTED_RECOVERY",
        },
        "esteemer_credentials": [
            {
                "esteemer_id": "joe-solares-castaneda-jr",
                "display_name": "Joe Solares Castaneda Jr.",
                "credential_id": "est-joe-pk-01",
                "role": "CREATOR_ADMIN",
                "status": "active",
                "public_key_b64": _b64_der_pub(joe_priv),
            },
            {
                "esteemer_id": "joey",
                "display_name": "joey",
                "credential_id": "est-joey-pk-01",
                "role": "ESTEEMER",
                "status": "active",
                "public_key_b64": _b64_der_pub(joey_priv),
            },
            {
                "esteemer_id": "D",
                "display_name": "D",
                "credential_id": "est-d-pk-01",
                "role": "ESTEEMER",
                "status": "active",
                "public_key_b64": _b64_der_pub(d_priv),
            },
        ],
    }

    signed_bundle = sign_registry(raw_registry, master_pub=master_priv)
    validated_registry = validate_esteemer_registry(signed_bundle, master_pub)

    seq_path = Path("/tmp/kjos_boot_seq.txt")
    seq_path.unlink(missing_ok=True)

    # 1. Valid boot by registered Esteemer "joey"
    ch1 = generate_boot_challenge("KJOS-2026.11-REL", seq_path)
    assertion_joey = sign_boot_challenge(ch1, "est-joey-pk-01", joey_priv)
    result = verify_boot_handshake(ch1, assertion_joey, validated_registry, last_verified_seq=0)
    print("Test 1 (Valid Esteemer):", result)

    # 2. Unauthorized key triggers RESTRICTED_RECOVERY
    ch2 = generate_boot_challenge("KJOS-2026.11-REL", seq_path)
    assertion_rogue = sign_boot_challenge(ch2, "est-rogue-99", unknown_priv)
    try:
        verify_boot_handshake(ch2, assertion_rogue, validated_registry, last_verified_seq=1)
    except HandshakeError as err:
        fallback = validated_registry["esteemer_rules"]["fallback_mode"]
        print(f"Test 2 (Unauthorized): {err} -> Entering {fallback}")


if __name__ == "__main__":
    demo()