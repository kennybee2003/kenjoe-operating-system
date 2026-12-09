import hashlib
import json
import secrets
from datetime import datetime, timezone


class KenJoePasskeyRegistry:
    def __init__(self):
        self.designator = "BY:JOE SOLARESCASTANEDAJR"
        self.co_inventor = "Ken Bradford"
        self.team = "333GAteam"
        # Joey and D re-enabled for passkey registration
        self.allowed_identities = [
            "Joe Solares Castaneda Jr.",
            "Ken Bradford",
            "Joey",
            "D",
        ]
        self.passkeys = {}

    def register_passkey(self, identity: str, device_label: str = "Local-Passkey-Node"):
        cleaned = identity.strip()
        if cleaned not in self.allowed_identities:
            return f"[REJECTED] '{identity}' is not on the allowed list."

        credential_id = secrets.token_hex(16)
        raw_key_material = f"{cleaned}:{device_label}:{credential_id}".encode("utf-8")
        public_key_sha256 = hashlib.sha256(raw_key_material).hexdigest()

        self.passkeys[cleaned] = {
            "identity": cleaned,
            "device_label": device_label,
            "credential_id": credential_id,
            "public_key_sha256": public_key_sha256,
            "registered_utc": datetime.now(timezone.utc).isoformat(),
            "status": "PASSKEY_REGISTERED",
        }
        return f"[REGISTERED] Passkey bound for '{cleaned}' ({credential_id[:8]}...)."

    def export_snapshot(self) -> str:
        payload = {
            "system": "KenJoe OS Prototype Registry",
            "designator": self.designator,
            "co_inventor": self.co_inventor,
            "team": self.team,
            "allowed_identities": self.allowed_identities,
            "passkeys": self.passkeys,
        }
        serialized = json.dumps(payload, indent=2)
        payload["snapshot_sha256"] = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        return json.dumps(payload, indent=2)


if __name__ == "__main__":
    registry = KenJoePasskeyRegistry()
    registry.register_passkey("Joe Solares Castaneda Jr.", "Primary-Workstation")
    registry.register_passkey("Ken Bradford", "CoInventor-Node")
    registry.register_passkey("Joey", "Joey-Passkey")
    registry.register_passkey("D", "D-Passkey")
    print(registry.export_snapshot())