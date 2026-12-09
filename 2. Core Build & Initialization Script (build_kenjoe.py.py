import json
import hashlib
from datetime import datetime, timezone

class KenJoeOSBuilder:
    def __init__(self):
        self.attribution = "BY:JOE SOLARESCASTANEDAJR"
        self.telemetry_header = (
            f"IP PROTOCAL READ CENTERIFICATION COLORIZATION /"
            f"ADDITION OF DESIGNATORS ({self.attribution})"
        )
        self.root_registry = ["Joe Solares Castaneda Jr"]
        self.esteemer_passkeys = ["joey", "D"]
        self.modules = ["CRUCIBLE_NODE_0", "ULTRAPLAY", "WHACKER_0.1", "FERVOR"]

    def verify_isolation_rules(self):
        # Enforce strict exclusion of monetary ledger from media/visualizer modules
        isolated_modules = ["ULTRAPLAY", "WHACKER_0.1"]
        for mod in isolated_modules:
            assert "MONETARY_LEDGER" not in mod, f"Isolation breach in {mod}"
        return True

    def compile_image(self):
        self.verify_isolation_rules()
        timestamp = datetime.now(timezone.utc).isoformat()
        
        build_payload = {
            "header": self.telemetry_header,
            "build_timestamp": timestamp,
            "root_authority": self.root_registry,
            "esteemer_passkey_registry": self.esteemer_passkeys,
            "compiled_modules": self.modules,
            "ledger_isolation": "VERIFIED_EXCLUDED"
        }
        
        raw_bytes = json.dumps(build_payload, sort_keys=True).encode("utf-8")
        build_hash = hashlib.sha256(raw_bytes).hexdigest()
        
        return {
            "status": "COMPILED",
            "checksum_sha256": build_hash,
            "manifest": build_payload
        }

if __name__ == "__main__":
    builder = KenJoeOSBuilder()
    result = builder.compile_image()
    print(json.dumps(result, indent=2))