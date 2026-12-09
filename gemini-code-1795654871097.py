import hashlib
import json
import secrets
from datetime import datetime, timezone


class KenJoePasskeyEsteemerRegistry:
    def __init__(self):
        self.designator = "BY:JOE SOLARESCASTANEDAJR"
        self.co_inventor = "Ken Bradford"
        self.team = "333GAteam"
        self.allowed_identities = [
            "Joe Solares Castaneda Jr.",
            "Ken Bradford",
            "Joey",
            "D",
        ]
        self.registry = {}

    def register_passkey_with_esteemer(
        self,
        identity: str,
        device_label: str = "Local-Passkey-Node",
        specialty: str = "Multiverse Node Participant",
        accent_palette: str = "Xyrillic Blue & Crystalline Carbon",
    ) -> str:
        cleaned = identity.strip()
        if cleaned not in self.allowed_identities:
            return f"[REJECTED] '{identity}' is not in the allowed registration list."

        credential_id = secrets.token_hex(16)
        key_seed = f"{cleaned}:{device_label}:{credential_id}".encode("utf-8")
        public_key_sha256 = hashlib.sha256(key_seed).hexdigest()

        esteemer_seed = f"ESTEEMER:{cleaned}:{public_key_sha256}:{self.designator}".encode("utf-8")
        esteemer_id = f"EST-{hashlib.sha256(esteemer_seed).hexdigest()[:16].upper()}"

        self.registry[cleaned] = {
            "identity": cleaned,
            "passkey": {
                "device_label": device_label,
                "credential_id": credential_id,
                "public_key_sha256": public_key_sha256,
                "registered_utc": datetime.now(timezone.utc).isoformat(),
                "status": "PASSKEY_REGISTERED",
            },
            "esteemer_avatar": {
                "esteemer_id": esteemer_id,
                "shader_profile": "Crystalline-Carbon-Glassmorphism-HUD",
                "accent_palette": accent_palette,
                "specialty": specialty,
                "directive": f"Represent, validate, and co-pilot {cleaned} ({specialty}).",
                "status": "ACTIVE_ESTEEMER",
            },
        }
        return (
            f"[REGISTERED] '{cleaned}' bound to passkey {credential_id[:8]}... "
            f"with Esteemer avatar {esteemer_id}."
        )

    def get_entry(self, identity: str) -> dict | None:
        return self.registry.get(identity.strip())

    def export_snapshot(self) -> str:
        payload = {
            "system": "KenJoe OS Prototype Registry",
            "designator": self.designator,
            "co_inventor": self.co_inventor,
            "team": self.team,
            "allowed_identities": self.allowed_identities,
            "entries": self.registry,
        }
        serialized = json.dumps(payload, indent=2)
        payload["snapshot_sha256"] = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        return json.dumps(payload, indent=2)


if __name__ == "__main__":
    os_registry = KenJoePasskeyEsteemerRegistry()

    print(
        os_registry.register_passkey_with_esteemer(
            "Joe Solares Castaneda Jr.",
            device_label="Primary-Workstation",
            specialty="Root Architect & Pilot",
            accent_palette="Xyrillic Blue & Black-Gold",
        )
    )
    print(
        os_registry.register_passkey_with_esteemer(
            "Ken Bradford",
            device_label="CoInventor-Node",
            specialty="Co-Inventor & Systems Engineer",
            accent_palette="Emerald Green & Steampunk Brass",
        )
    )
    print(
        os_registry.register_passkey_with_esteemer(
            "Joey",
            device_label="Joey-Passkey",
            specialty="Creative Node & Visualizer Specialist",
            accent_palette="Pink Friday Pink & Cyan",
        )
    )
    print(
        os_registry.register_passkey_with_esteemer(
            "D",
            device_label="D-Passkey",
            specialty="Simulation & Tactical Node",
            accent_palette="Crimson Red & Lime Green",
        )
    )

    print("\n--- SEALED REGISTRY SNAPSHOT ---")
    print(os_registry.export_snapshot())