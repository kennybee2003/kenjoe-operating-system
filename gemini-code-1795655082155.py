import hashlib
import hmac
import ipaddress
import json
import secrets
from datetime import datetime, timezone
from typing import Dict, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field


LOOPBACK_NODE_PROFILES = {
    "127.0.0.1": {
        "node_name": "ROOT-COMMAND-NODE",
        "owner": "Joe Solares Castaneda Jr.",
        "view_mode": "Multiverse Core & Truth Ledger",
        "accent_hex": "#00d4ff",
        "secondary_hex": "#ffd700",
        "shader_label": "Xyrillic Blue & Black-Gold HUD",
        "default_specialty": "Root Architect & Pilot",
    },
    "127.0.0.2": {
        "node_name": "COINVENTOR-ENGINEERING-NODE",
        "owner": "Ken Bradford",
        "view_mode": "Systems Blueprint & FERVOR Gate",
        "accent_hex": "#10b981",
        "secondary_hex": "#d97706",
        "shader_label": "Emerald Green & Steampunk Brass",
        "default_specialty": "Co-Inventor & Systems Engineer",
    },
    "127.0.0.3": {
        "node_name": "ULTRAPLAY-VISUALIZER-NODE",
        "owner": "Joey",
        "view_mode": "32-Band Audio Shader & Whacker Studio",
        "accent_hex": "#ff4da6",
        "secondary_hex": "#22d3ee",
        "shader_label": "Pink Friday Pink & Cyan",
        "default_specialty": "Creative Node & Visualizer Specialist",
    },
    "127.0.0.4": {
        "node_name": "TACTICAL-SIMULATION-NODE",
        "owner": "D",
        "view_mode": "QFLIP Diagnostics & Arena Telemetry",
        "accent_hex": "#ef4444",
        "secondary_hex": "#84cc16",
        "shader_label": "Crimson Red & Lime Green",
        "default_specialty": "Simulation & Tactical Node",
    },
}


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
        self.registry: Dict[str, dict] = {}

    def register_passkey_with_esteemer(
        self,
        identity: str,
        device_label: str = "Local-Passkey-Node",
        specialty: str = "Multiverse Node Participant",
        accent_palette: str = "Xyrillic Blue & Crystalline Carbon",
    ) -> dict:
        cleaned = identity.strip()
        if cleaned not in self.allowed_identities:
            raise ValueError(f"'{identity}' is not in the allowed registration list.")

        credential_id = secrets.token_hex(16)
        key_seed = f"{cleaned}:{device_label}:{credential_id}".encode("utf-8")
        public_key_sha256 = hashlib.sha256(key_seed).hexdigest()

        esteemer_seed = f"ESTEEMER:{cleaned}:{public_key_sha256}:{self.designator}".encode("utf-8")
        esteemer_id = f"EST-{hashlib.sha256(esteemer_seed).hexdigest()[:16].upper()}"

        record = {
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
        self.registry[cleaned] = record
        return record

    def get_entry(self, identity: str) -> Optional[dict]:
        return self.registry.get(identity.strip())

    def resolve_loopback_profile(self, ip_str: str, port: int = 8080) -> dict:
        try:
            ip_obj = ipaddress.IPv4Address(ip_str.strip())
        except ipaddress.AddressValueError as exc:
            raise ValueError(f"Invalid IPv4 address '{ip_str}'.") from exc

        if not ip_obj.is_loopback:
            raise ValueError(f"'{ip_str}' is outside the 127.0.0.0/8 loopback range.")

        normalized_ip = str(ip_obj)
        octets = [int(x) for x in normalized_ip.split(".")]
        last_octet = octets[3]

        preset = LOOPBACK_NODE_PROFILES.get(normalized_ip)
        if preset:
            owner = preset["owner"]
            profile = dict(preset)
        else:
            owner = self.allowed_identities[(last_octet - 1) % len(self.allowed_identities)]
            hue = (last_octet * 47) % 360
            profile = {
                "node_name": f"AUX-LOOPBACK-NODE-{last_octet:03d}",
                "owner": owner,
                "view_mode": f"Sub-Node Telemetry Channel #{last_octet}",
                "accent_hex": f"hsl({hue}, 90%, 58%)",
                "secondary_hex": "#38bdf8",
                "shader_label": f"Dynamic Crystalline Spectrum ({hue} deg)",
                "default_specialty": "Auxiliary Loopback Observer",
            }

        registered_record = self.get_entry(owner)
        return {
            "endpoint": f"http://{normalized_ip}:{port}",
            "ip_address": normalized_ip,
            "port": port,
            "subnet": "127.0.0.0/8",
            "octet_index": last_octet,
            "profile": profile,
            "passkey_bound": registered_record is not None,
            "registry_record": registered_record,
        }

    def build_snapshot_dict(self) -> dict:
        payload = {
            "system": "KenJoe OS Prototype Registry",
            "designator": self.designator,
            "co_inventor": self.co_inventor,
            "team": self.team,
            "exported_utc": datetime.now(timezone.utc).isoformat(),
            "allowed_identities": self.allowed_identities,
            "entries": self.registry,
        }
        serialized = json.dumps(payload, indent=2)
        payload["snapshot_sha256"] = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        return payload

    def verify_and_restore_snapshot(self, raw_bytes: bytes) -> dict:
        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid backup JSON file: {exc}") from exc

        if not isinstance(data, dict):
            raise ValueError("Backup JSON root must be a JSON object.")

        provided_hash = data.get("snapshot_sha256")
        if not isinstance(provided_hash, str) or not provided_hash:
            raise ValueError("Missing 'snapshot_sha256' in backup payload.")

        unsigned_payload = {k: v for k, v in data.items() if k != "snapshot_sha256"}
        recomputed_hash = hashlib.sha256(
            json.dumps(unsigned_payload, indent=2).encode("utf-8")
        ).hexdigest()

        if not hmac.compare_digest(provided_hash, recomputed_hash):
            raise ValueError("SHA-256 hash mismatch: backup file may be corrupted or tampered with.")

        entries = unsigned_payload.get("entries")
        if not isinstance(entries, dict):
            raise ValueError("Backup payload is missing a valid 'entries' object.")

        restored_registry: Dict[str, dict] = {}
        for identity, record in entries.items():
            cleaned = identity.strip()
            if cleaned not in self.allowed_identities:
                raise ValueError(f"Backup contains disallowed identity '{cleaned}'.")
            if not isinstance(record, dict) or "passkey" not in record or "esteemer_avatar" not in record:
                raise ValueError(f"Malformed record structure for identity '{cleaned}'.")
            restored_registry[cleaned] = record

        self.registry = restored_registry
        return {
            "restored_count": len(self.registry),
            "restored_identities": list(self.registry.keys()),
            "verified_sha256": recomputed_hash,
        }


app = FastAPI(
    title="KenJoe OS Loopback IP & Esteemer Registry API",
    version="1.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

os_registry = KenJoePasskeyEsteemerRegistry()


class RegistrationRequest(BaseModel):
    identity: str = Field(..., example="Joey")
    device_label: str = Field(default="Local-Passkey-Node", example="Joey-Passkey")
    specialty: str = Field(default="Multiverse Node Participant", example="Visualizer Specialist")
    accent_palette: str = Field(default="Pink Friday Pink & Cyan")


@app.get("/health")
def health_check():
    return {
        "status": "ONLINE",
        "designator": os_registry.designator,
        "team": os_registry.team,
        "allowed_identities": os_registry.allowed_identities,
        "registered_count": len(os_registry.registry),
    }


@app.get("/ip-profile/{ip_address}")
def inspect_loopback_ip(ip_address: str, port: int = 8080):
    try:
        return os_registry.resolve_loopback_profile(ip_address, port=port)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/register", status_code=201)
def register_passkey(req: RegistrationRequest):
    try:
        record = os_registry.register_passkey_with_esteemer(
            identity=req.identity,
            device_label=req.device_label,
            specialty=req.specialty,
            accent_palette=req.accent_palette,
        )
        return {
            "message": f"Passkey and Esteemer avatar registered for '{record['identity']}'.",
            "record": record,
        }
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@app.get("/esteemer/{identity}")
def get_esteemer_avatar(identity: str):
    entry = os_registry.get_entry(identity)
    if not entry:
        raise HTTPException(status_code=404, detail=f"No record found for '{identity}'.")
    return entry


@app.get("/backup/snapshot")
def get_backup_snapshot():
    return JSONResponse(content=os_registry.build_snapshot_dict())


@app.get("/backup/download")
def download_backup_file():
    snapshot_json = json.dumps(os_registry.build_snapshot_dict(), indent=2)
    filename = f"kenjoe_registry_backup_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    return Response(
        content=snapshot_json,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/backup/restore")
async def restore_backup_file(file: UploadFile = File(...)):
    raw_bytes = await file.read()
    try:
        summary = os_registry.verify_and_restore_snapshot(raw_bytes)
        return {"message": "Backup verified and restored.", "filename": file.filename, **summary}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))