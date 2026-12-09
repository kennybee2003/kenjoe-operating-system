#!/usr/bin/env python3
"""KenJoe OS boot handshake, Esteemer passkey registry management, and Ed25519 signing."""

from __future__ import annotations

import argparse
import base64
import json
import os
import struct
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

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


def load_private_key(priv_path: Path) -> Ed25519PrivateKey:
    """Load a PEM-encoded Ed25519 private key."""
    key = serialization.load_pem_private_key(priv_path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise TypeError("Expected an Ed25519 private key.")
    return key


def load_public_key(pub_path: Path) -> Ed25519PublicKey:
    """Load a PEM-encoded Ed25519 public key."""
    key = serialization.load_pem_public_key(pub_path.read_bytes())
    if not isinstance(key, Ed25519PublicKey):
        raise TypeError("Expected an Ed25519 public key.")
    return key


def pubkey_to_b64_der(pub_key: Ed25519PublicKey) -> str:
    """Encode an Ed25519 public key as base64 SubjectPublicKeyInfo DER."""
    der = pub_key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return base64.b64encode(der).decode("ascii")


def b64_der_to_pubkey(pub_b64: str) -> Ed25519PublicKey:
    """Decode a base64 SubjectPublicKeyInfo DER string into an Ed25519 public key."""
    key = serialization.load_der_public_key(base64.b64decode(pub_b64))
    if not isinstance(key, Ed25519PublicKey):
        raise HandshakeError("Credential public key is not Ed25519.")
    return key


def default_registry_payload(author: str = "Joe Solares Castaneda Jr.") -> dict:
    """Create a fresh unsigned Esteemer registry payload."""
    return {
        "registry_version": "1",
        "updated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author": author,
        "esteemer_rules": {
            "allow_passkey_registration": True,
            "require_signed_registry": True,
            "fallback_mode": "RESTRICTED_RECOVERY",
        },
        "esteemer_credentials": [],
    }


def sign_registry_payload(registry_payload: dict, master_priv: Ed25519PrivateKey) -> dict:
    """Attach an Ed25519 master signature over the canonical Esteemer registry payload."""
    sig = master_priv.sign(canonical_json_bytes(registry_payload))
    return {
        "registry": registry_payload,
        "master_signature_b64": base64.b64encode(sig).decode("ascii"),
    }


def load_or_init_registry(
    registry_path: Path,
    master_pub: Optional[Ed25519PublicKey] = None,
    author: str = "Joe Solares Castaneda Jr.",
) -> dict:
    """Load an existing registry file; verify signature if master_pub is provided."""
    if not registry_path.exists():
        return default_registry_payload(author=author)

    bundle = json.loads(registry_path.read_text(encoding="utf-8"))
    if "registry" in bundle and "master_signature_b64" in bundle:
        if master_pub is not None:
            return validate_esteemer_registry(bundle, master_pub)
        return bundle["registry"]
    return bundle


def save_signed_registry(
    registry_path: Path,
    registry_payload: dict,
    master_priv: Ed25519PrivateKey,
) -> dict:
    """Bump registry_version, update UTC timestamp, sign payload, and write JSON."""
    current_ver = str(registry_payload.get("registry_version", "0"))
    try:
        next_ver = str(int(current_ver) + 1)
    except ValueError:
        next_ver = f"{current_ver}-1"

    registry_payload["registry_version"] = next_ver
    registry_payload["updated_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rules = registry_payload.setdefault("esteemer_rules", {})
    rules.setdefault("allow_passkey_registration", True)
    rules.setdefault("require_signed_registry", True)
    rules.setdefault("fallback_mode", "RESTRICTED_RECOVERY")

    signed_bundle = sign_registry_payload(registry_payload, master_priv)
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(json.dumps(signed_bundle, indent=2) + "\n", encoding="utf-8")
    return signed_bundle


def register_esteemer_passkey(
    registry_payload: dict,
    esteemer_id: str,
    display_name: str,
    credential_id: str,
    public_key_b64: str,
    role: str = "ESTEEMER",
) -> dict:
    """Add or update an Esteemer passkey entry in the registry payload."""
    # Validate public key format before storing
    _ = b64_der_to_pubkey(public_key_b64)

    creds = registry_payload.setdefault("esteemer_credentials", [])
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    for entry in creds:
        if entry.get("credential_id") == credential_id:
            entry["esteemer_id"] = esteemer_id
            entry["display_name"] = display_name
            entry["role"] = role
            entry["status"] = "active"
            entry["public_key_b64"] = public_key_b64
            entry["updated_at_utc"] = now_iso
            entry.pop("revoked_at_utc", None)
            entry.pop("revocation_reason", None)
            return entry

    new_entry = {
        "esteemer_id": esteemer_id,
        "display_name": display_name,
        "credential_id": credential_id,
        "role": role,
        "status": "active",
        "public_key_b64": public_key_b64,
        "registered_at_utc": now_iso,
    }
    creds.append(new_entry)
    return new_entry


def revoke_esteemer_passkey(
    registry_payload: dict,
    credential_id: str,
    reason: str = "revoked_by_admin",
) -> dict:
    """Mark a passkey credential as revoked without deleting audit history."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for entry in registry_payload.get("esteemer_credentials", []):
        if entry.get("credential_id") == credential_id:
            entry["status"] = "revoked"
            entry["revoked_at_utc"] = now_iso
            entry["revocation_reason"] = reason
            return entry
    raise HandshakeError(f"Credential ID not found in registry: {credential_id}")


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
    """Sign the active boot challenge transcript with an Esteemer private key."""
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
        esteemer_pub = b64_der_to_pubkey(record["public_key_b64"])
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


def _resolve_pubkey_b64(pub_file: Optional[Path], pub_b64: Optional[str]) -> str:
    """Resolve base64 DER public key from a PEM/DER file or direct base64 string."""
    if pub_file is not None:
        raw = pub_file.read_bytes()
        try:
            key = serialization.load_pem_public_key(raw)
        except ValueError:
            key = serialization.load_der_public_key(raw)
        if not isinstance(key, Ed25519PublicKey):
            raise HandshakeError("Provided key file is not an Ed25519 public key.")
        return pubkey_to_b64_der(key)
    if pub_b64:
        _ = b64_der_to_pubkey(pub_b64)
        return pub_b64.strip()
    raise HandshakeError("Provide either --pub-file or --pub-b64.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="KenJoe OS Esteemer registry & boot handshake CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    reg = sub.add_parser("register", help="Register or update an Esteemer passkey and sign registry")
    reg.add_argument("--registry", type=Path, required=True)
    reg.add_argument("--master-priv", type=Path, required=True)
    reg.add_argument("--master-pub", type=Path, default=None, help="Verify existing registry first")
    reg.add_argument("--esteemer-id", required=True)
    reg.add_argument("--display-name", required=True)
    reg.add_argument("--credential-id", required=True)
    reg.add_argument("--role", default="ESTEEMER", choices=["CREATOR_ADMIN", "ESTEEMER"])
    reg.add_argument("--pub-file", type=Path, default=None)
    reg.add_argument("--pub-b64", default=None)

    rev = sub.add_parser("revoke", help="Revoke an existing Esteemer passkey and re-sign registry")
    rev.add_argument("--registry", type=Path, required=True)
    rev.add_argument("--master-priv", type=Path, required=True)
    rev.add_argument("--master-pub", type=Path, default=None, help="Verify existing registry first")
    rev.add_argument("--credential-id", required=True)
    rev.add_argument("--reason", default="revoked_by_admin")

    resign = sub.add_parser("re-sign", help="Bump version, refresh timestamp, and re-sign registry")
    resign.add_argument("--registry", type=Path, required=True)
    resign.add_argument("--master-priv", type=Path, required=True)
    resign.add_argument("--master-pub", type=Path, default=None, help="Verify existing registry first")

    ver = sub.add_parser("verify-registry", help="Verify registry signature against master public key")
    ver.add_argument("--registry", type=Path, required=True)
    ver.add_argument("--master-pub", type=Path, required=True)

    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.command == "register":
            master_priv = load_private_key(args.master_priv)
            master_pub = load_public_key(args.master_pub) if args.master_pub else None
            payload = load_or_init_registry(args.registry, master_pub=master_pub)
            pub_b64 = _resolve_pubkey_b64(args.pub_file, args.pub_b64)
            entry = register_esteemer_passkey(
                registry_payload=payload,
                esteemer_id=args.esteemer_id,
                display_name=args.display_name,
                credential_id=args.credential_id,
                public_key_b64=pub_b64,
                role=args.role,
            )
            signed = save_signed_registry(args.registry, payload, master_priv)
            print(
                f"Registered {entry['esteemer_id']} ({entry['credential_id']}) -> "
                f"registry_version {signed['registry']['registry_version']}"
            )
            return 0

        if args.command == "revoke":
            master_priv = load_private_key(args.master_priv)
            master_pub = load_public_key(args.master_pub) if args.master_pub else None
            payload = load_or_init_registry(args.registry, master_pub=master_pub)
            entry = revoke_esteemer_passkey(
                registry_payload=payload,
                credential_id=args.credential_id,
                reason=args.reason,
            )
            signed = save_signed_registry(args.registry, payload, master_priv)
            print(
                f"Revoked {entry['credential_id']} ({entry['esteemer_id']}) -> "
                f"registry_version {signed['registry']['registry_version']}"
            )
            return 0

        if args.command == "re-sign":
            master_priv = load_private_key(args.master_priv)
            master_pub = load_public_key(args.master_pub) if args.master_pub else None
            payload = load_or_init_registry(args.registry, master_pub=master_pub)
            signed = save_signed_registry(args.registry, payload, master_priv)
            print(f"Re-signed {args.registry} -> registry_version {signed['registry']['registry_version']}")
            return 0

        if args.command == "verify-registry":
            master_pub = load_public_key(args.master_pub)
            bundle = json.loads(args.registry.read_text(encoding="utf-8"))
            validated = validate_esteemer_registry(bundle, master_pub)
            print("Registry signature VALID:")
            print(json.dumps(validated, indent=2))
            return 0

    except (HandshakeError, ValueError, KeyError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 1


if __name__ == "__main__":
    sys.exit(main())