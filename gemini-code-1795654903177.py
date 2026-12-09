import hashlib
import json
import secrets
from datetime import datetime, timezone
from typing import Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field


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


# --- FastAPI Application Setup ---
app = FastAPI(
    title="KenJoe OS Passkey & Esteemer Registry API",
    description="Local microservice for passkey registration, Esteemer avatar lookups, and SHA-256 backup exports.",
    version="1.0.0",
)

os_registry = KenJoePasskeyEsteemerRegistry()


class RegistrationRequest(BaseModel):
    identity: str = Field(..., example="Joey")
    device_label: str = Field(default="Local-Passkey-Node", example="Joey-Passkey")
    specialty: str = Field(default="Multiverse Node Participant", example="Visualizer Specialist")
    accent_palette: str = Field(
        default="Xyrillic Blue & Crystalline Carbon",
        example="Pink Friday Pink & Cyan",
    )


@app.get("/health")
def health_check():
    return {
        "status": "ONLINE",
        "designator": os_registry.designator,
        "team": os_registry.team,
        "allowed_identities": os_registry.allowed_identities,
        "registered_count": len(os_registry.registry),
    }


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
        raise HTTPException(
            status_code=404,
            detail=f"No registered passkey or Esteemer avatar found for '{identity}'.",
        )
    return {
        "identity": entry["identity"],
        "esteemer_avatar": entry["esteemer_avatar"],
        "credential_id_prefix": entry["passkey"]["credential_id"][:8],
    }


@app.get("/esteemers")
def list_all_esteemers():
    return {
        "count": len(os_registry.registry),
        "esteemers": {
            name: data["esteemer_avatar"] for name, data in os_registry.registry.items()
        },
    }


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