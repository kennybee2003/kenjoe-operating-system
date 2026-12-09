#!/usr/bin/env python3
"""Lightweight KenJoe OS canary alert collector and hash-chained JSONL audit logger."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import logging
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

logger = logging.getLogger("kjos.canary_collector")
GENESIS_HASH = "GENESIS"


class AuditChainError(Exception):
    """Raised when the hash-chained audit log fails integrity verification."""


def canonical_json(obj: dict) -> bytes:
    """Deterministic JSON encoding for hashing and signature checks."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def compute_entry_hash(entry_without_hash: dict) -> str:
    """Compute SHA-256 over canonical entry JSON with entry_hash empty."""
    working = dict(entry_without_hash)
    working["entry_hash"] = ""
    return hashlib.sha256(canonical_json(working)).hexdigest()


def load_public_key(pub_path: Optional[Path]) -> Optional[Ed25519PublicKey]:
    """Load an optional PEM Ed25519 public key for verifying signed canary reports."""
    if pub_path is None:
        return None
    key = serialization.load_pem_public_key(pub_path.read_bytes())
    if not isinstance(key, Ed25519PublicKey):
        raise TypeError("Expected an Ed25519 public key.")
    return key


class ImmutableAuditLog:
    """Thread-safe append-only JSONL log chained with SHA-256 digests."""

    def __init__(self, log_path: Path) -> None:
        self.log_path = log_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._last_seq, self._last_hash = self._read_tail_state()

    def _read_tail_state(self) -> tuple[int, str]:
        if not self.log_path.exists() or self.log_path.stat().st_size == 0:
            return 0, GENESIS_HASH

        last_line = ""
        with self.log_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                stripped = line.strip()
                if stripped:
                    last_line = stripped

        if not last_line:
            return 0, GENESIS_HASH

        record = json.loads(last_line)
        return int(record["seq"]), str(record["entry_hash"])

    def append_alert(self, alert_record: dict) -> dict:
        """Append a new chained audit entry to the JSONL log."""
        with self._lock:
            next_seq = self._last_seq + 1
            entry = {
                "log_version": 1,
                "seq": next_seq,
                "recorded_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "event_type": "canary_alert_recorded",
                "prev_entry_hash": self._last_hash,
                **alert_record,
                "entry_hash": "",
            }
            entry["entry_hash"] = compute_entry_hash(entry)

            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, separators=(",", ":")) + "\n")
                handle.flush()

            self._last_seq = next_seq
            self._last_hash = entry["entry_hash"]
            return entry

    @staticmethod
    def verify_file(log_path: Path) -> tuple[bool, int, str]:
        """Verify every record's hash and prev_entry_hash link across the log file."""
        if not log_path.exists():
            raise AuditChainError(f"Audit log does not exist: {log_path}")

        expected_seq = 1
        expected_prev = GENESIS_HASH
        last_hash = GENESIS_HASH

        with log_path.open("r", encoding="utf-8") as handle:
            for line_num, raw_line in enumerate(handle, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise AuditChainError(f"Line {line_num}: invalid JSON.") from exc

                if entry.get("seq") != expected_seq:
                    raise AuditChainError(
                        f"Line {line_num}: expected seq {expected_seq}, got {entry.get('seq')}."
                    )
                if entry.get("prev_entry_hash") != expected_prev:
                    raise AuditChainError(f"Line {line_num}: prev_entry_hash chain broken.")

                stored_hash = entry.get("entry_hash", "")
                recomputed = compute_entry_hash(entry)
                if stored_hash != recomputed:
                    raise AuditChainError(f"Line {line_num}: entry_hash mismatch (tampered record).")

                last_hash = stored_hash
                expected_prev = stored_hash
                expected_seq += 1

        return True, expected_seq - 1, last_hash


def verify_alert_signature(
    body_bytes: bytes,
    sig_b64: Optional[str],
    pub_key: Optional[Ed25519PublicKey],
) -> str:
    """Verify Ed25519 signature over raw alert body if a public key is configured."""
    if pub_key is None or not sig_b64:
        return "UNSIGNED_CANARY"
    try:
        sig = base64.b64decode(sig_b64, validate=True)
        pub_key.verify(sig, body_bytes)
        return "SIGNATURE_VALID"
    except (ValueError, InvalidSignature):
        return "SIGNATURE_INVALID"


def make_handler(audit_log: ImmutableAuditLog, pub_key: Optional[Ed25519PublicKey]):
    """Factory creating a request handler bound to the audit log and optional public key."""

    class CanaryHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "KJOS-CanaryCollector/1.0"
        sys_version = ""

        def log_message(self, format: str, *args) -> None:
            logger.info("%s - %s", self.client_address[0], format % args)

        def do_POST(self) -> None:
            if self.path not in ("/v1/canary", "/v1/canary/"):
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            try:
                content_length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                content_length = 0

            if content_length <= 0 or content_length > 65536:
                self.send_response(400)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            body = self.rfile.read(content_length)
            try:
                payload = json.loads(body.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON root must be an object.")
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                self.send_response(400)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            sig_header = self.headers.get("X-KJOS-Signature-Ed25519") or payload.get("signature_b64")
            verification_status = verify_alert_signature(body, sig_header, pub_key)

            forwarded_for = self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
            source_ip = forwarded_for or self.client_address[0]

            record = {
                "verification_status": verification_status,
                "token_id": str(payload.get("token_id", "UNKNOWN"))[:64],
                "build_id": str(payload.get("build_id", "UNKNOWN"))[:64],
                "author": str(payload.get("author", "Joe Solares Castaneda Jr."))[:128],
                "source_ip": source_ip[:64],
                "user_agent": str(self.headers.get("User-Agent", ""))[:128],
                "reported_at_utc": str(payload.get("timestamp_utc", ""))[:64],
                "payload_sha256": hashlib.sha256(body).hexdigest(),
            }
            appended = audit_log.append_alert(record)
            logger.info(
                "event=canary_alert_recorded seq=%s token_id=%s status=%s source_ip=%s",
                appended["seq"],
                appended["token_id"],
                appended["verification_status"],
                appended["source_ip"],
            )

            # Silent 204 No Content response keeps canary detection non-intrusive
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()

    return CanaryHandler


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="KenJoe OS canary alert collector & log verifier")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="Run the HTTP/HTTPS canary alert collector")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8443)
    serve.add_argument("--log-file", type=Path, default=Path("audit/canary_audit_log.jsonl"))
    serve.add_argument("--pub-key", type=Path, default=None, help="Optional Ed25519 public key PEM")

    verify = sub.add_parser("verify-log", help="Verify SHA-256 hash chain across audit log")
    verify.add_argument("--log-file", type=Path, required=True)

    return parser.parse_args()


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    args = parse_args()

    try:
        if args.command == "serve":
            pub_key = load_public_key(args.pub_key)
            audit_log = ImmutableAuditLog(args.log_file)
            handler = make_handler(audit_log, pub_key)
            server = ThreadingHTTPServer((args.host, args.port), handler)
            logger.info(
                "Listening on http://%s:%s/v1/canary writing to %s",
                args.host,
                args.port,
                args.log_file,
            )
            server.serve_forever()
            return 0

        if args.command == "verify-log":
            ok, count, tail_hash = ImmutableAuditLog.verify_file(args.log_file)
            print(f"Audit log verified: status={ok}, entries={count}, tail_hash={tail_hash}")
            return 0

    except (AuditChainError, OSError, ValueError, TypeError) as exc:
        logger.error("event=collector_error error=%s", exc)
        return 1

    return 1


if __name__ == "__main__":
    sys.exit(main())