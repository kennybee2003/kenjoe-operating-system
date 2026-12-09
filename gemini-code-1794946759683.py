#!/usr/bin/env python3
"""
Whacker 0.1 - Advanced GLSL Fragment Shader & 32-Band Audio Uniform Generator
Author / Architecture: Systems Engineering & Audio-Visual Integration
"""

import json
from pathlib import Path
from typing import Dict, List, Any

class GLSLShaderGenerator:
    def __init__(self, preset_name: str, num_bands: int = 32):
        self.preset_name = preset_name
        self.num_bands = num_bands

    def generate_uniform_declarations(self) -> str:
        """Generates GLSL uniform declarations for 32 spectral bands and global controls."""
        lines = [
            "// --- Whacker 0.1 Auto-Generated Audio Uniforms ---",
            "precision highp float;",
            "uniform vec2 u_resolution;",
            "uniform float u_time;",
            "uniform float u_global_gain;",
        ]
        # Generate individual uniform slots for all 32 frequency bands
        for i in range(self.num_bands):
            lines.append(f"uniform float u_band_{i:02d};")
        return "\n".join(lines)

    def generate_fragment_body(self) -> str:
        """Generates an advanced audio-reactive raymarching / chromatic aberration shader body."""
        return """
void main() {
    vec2 uv = (gl_FragCoord.xy * 2.0 - u_resolution.xy) / min(u_resolution.x, u_resolution.y);
    
    // Aggregate sub-bass (bands 0-3), mids (bands 10-15), and highs (bands 28-31)
    float sub_bass = (u_band_00 + u_band_01 + u_band_02 + u_band_03) * 0.25;
    float mid_range = (u_band_10 + u_band_11 + u_band_12 + u_band_13) * 0.25;
    float high_air = (u_band_28 + u_band_29 + u_band_30 + u_band_31) * 0.25;

    // Dynamic radial distortion driven by sub-bass punch
    float r = length(uv);
    float angle = atan(uv.y, uv.x);
    float distortion = sin(angle * 8.0 + u_time * 2.0) * (sub_bass * 0.35);
    r += distortion;

    // Chromatic aberration split driven by midrange energy
    float aberration = mid_range * 0.04;
    
    // Raymarching / Color Field Simulation
    vec3 col = vec3(0.0);
    col.r += smoothstep(0.5, 0.0, r - aberration);
    col.g += smoothstep(0.45, 0.0, r);
    col.b += smoothstep(0.4, 0.0, r + aberration);

    // High-frequency scintillation / sparkle pass
    float sparkle = step(0.92, fract(sin(dot(uv, vec2(12.9898, 78.233))) * 43758.5453)) * high_air;
    col += vec3(sparkle * 1.5, sparkle * 1.8, sparkle * 2.0);

    // Final color modulation with global gain
    col *= (0.5 + sub_bass * u_global_gain);

    gl_FragColor = vec4(col, 1.0);
}
"""

    def compile_shader_source(self) -> str:
        return f"{self.generate_uniform_declarations()}\n{self.generate_fragment_body()}"

    def generate_python_binder(self) -> str:
        """Generates Python binding code to push live spectral buffer data into WebGL uniforms."""
        return f"""
# --- Whacker 0.1 Runtime Uniform Binder ---
def update_shader_uniforms(gl_context, shader_program, spectral_buffer_32: list, global_gain: float, time_sec: float):
    \"\"\"Pushes 32-band spectral array directly to WebGL uniform locations.\"\"\"
    gl_context.useProgram(shader_program)
    
    # Update global uniforms
    time_loc = gl_context.getUniformLocation(shader_program, "u_time")
    gain_loc = gl_context.getUniformLocation(shader_program, "u_global_gain")
    gl_context.uniform1f(time_loc, time_sec)
    gl_context.uniform1f(gain_loc, global_gain)
    
    # Update 32 band uniforms dynamically
    for i, amp in enumerate(spectral_buffer_32[:{self.num_bands}]):
        loc = gl_context.getUniformLocation(shader_program, f"u_band_{{i:02d}}")
        gl_context.uniform1f(loc, float(amp))
"""

if __name__ == "__main__":
    generator = GLSLShaderGenerator("quantum_lattice_10", num_bands=32)
    
    # Export full shader code
    shader_code = generator.compile_shader_source()
    shader_path = Path("whacker_audio_reactive.frag")
    shader_path.write_text(shader_code, encoding="utf-8")
    
    print(f"[+] Generated advanced 32-band audio fragment shader -> {shader_path}")
    
    # Export runtime binder snippet
    binder_code = generator.generate_python_binder()
    binder_path = Path("whacker_uniform_binder.py")
    binder_path.write_text(binder_code, encoding="utf-8")
    
    print(f"[+] Generated Python WebGL uniform binding pipeline -> {binder_path}")