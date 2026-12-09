#!/usr/bin/env python3
"""
Whacker 0.1 - .wkr AST Compiler & Pipeline Loader
Author / Architecture: Systems Engineering & Audio-Visual Integration
"""

import json
import sys
from pathlib import Path
from typing import Dict, Any, List

class WKRASTCompiler:
    def __init__(self, registry_path: str):
        self.registry_path = Path(registry_path)
        self.registry_data = self._load_registry()

    def _load_registry(self) -> Dict[str, Any]:
        if not self.registry_path.exists():
            raise FileNotFoundError(f"Registry file not found: {self.registry_path}")
        with open(self.registry_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def validate_ast(self, preset: Dict[str, Any]) -> bool:
        """Validates structural integrity of the AST root and modifier pipeline."""
        preset_id = preset.get("preset_id", "UNKNOWN")
        root = preset.get("ast_root")
        
        if not root:
            print(f"[-] Validation Error [{preset_id}]: Missing 'ast_root'.", file=sys.stderr)
            return False
            
        if "type" not in root:
            print(f"[-] Validation Error [{preset_id}]: AST root missing node 'type'.", file=sys.stderr)
            return False
            
        modifiers = root.get("modifiers", [])
        for idx, mod in enumerate(modifiers):
            if "target_uniform" not in mod:
                print(f"[-] Validation Error [{preset_id}] Modifier #{idx}: Missing target WebGL uniform.", file=sys.stderr)
                return False
                
        print(f"[+] AST Validation Passed: {preset_id} ({preset.get('topology', 'Custom Topology')})")
        return True

    def compile_pipeline(self) -> List[Dict[str, Any]]:
        compiled_pipelines = []
        presets = self.registry_data.get("presets", [])
        
        print(f"[*] Compiling {len(presets)} .wkr AST presets for Whacker 0.1 Engine...")
        print("=" * 60)
        
        for preset in presets:
            if self.validate_ast(preset):
                pipeline_node = {
                    "id": preset["preset_id"],
                    "node_type": preset["ast_root"]["type"],
                    "shader_passes": [
                        mod["shader"] for mod in preset["ast_root"].get("modifiers", [])
                        if mod.get("type") == "FRAGMENT_SHADER_PASS"
                    ],
                    "audio_bindings": [
                        mod.get("source_bands") for mod in preset["ast_root"].get("modifiers", [])
                        if "source_bands" in mod
                    ]
                }
                compiled_pipelines.append(pipeline_node)
                
        print("=" * 60)
        print(f"[*] Successfully compiled {len(compiled_pipelines)}/{len(presets)} pipelines.")
        return compiled_pipelines

if __name__ == "__main__":
    registry_file = sys.argv[1] if len(sys.argv) > 1 else "whacker_registry.wkr.json"
    try:
        compiler = WKRASTCompiler(registry_file)
        pipelines = compiler.compile_pipeline()
        
        # Output compiled execution manifest
        output_manifest = "whacker_compiled_manifest.json"
        with open(output_manifest, "w", encoding="utf-8") as out:
            json.dump(pipelines, out, indent=2)
        print(f"[*] Compiled execution manifest written to {output_manifest}")
    except Exception as e:
        print(f"[!] Critical Compiler Failure: {e}", file=sys.stderr)
        sys.exit(1)