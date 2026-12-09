// HUD activation state and animation loop
let hudActive = false;
const hudElement = document.getElementById('kenjoe-hud-overlay');

function toggleHUDDisplay() {
    hudActive = !hudActive;
    if (hudActive) {
        hudElement.classList.add('hud-loop-reveal');
        // Trigger Three.js material uniform expansion
        supercarMaterial.uniforms.uHudGlow.value = 1.0;
    } else {
        hudElement.classList.remove('hud-loop-reveal');
        supercarMaterial.uniforms.uHudGlow.value = 0.0;
    }
}