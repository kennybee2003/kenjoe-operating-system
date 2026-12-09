// Target quaternion states for closed and open positions
const closedQuaternion = new THREE.Quaternion().setFromEuler(new THREE.Euler(0, 0, 0));
const openQuaternion = new THREE.Quaternion().setFromEuler(new THREE.Euler(0.4, 0.2, 1.1)); // Compound rotation angles

let doorOpenProgress = 0.0; // 0.0 (closed) to 1.0 (open)
let targetProgress = 0.0;

function updateDoorKinematics(delta) {
    // Smooth damp towards target state for physical weight simulation
    doorOpenProgress += (targetProgress - doorOpenProgress) * (delta * 6.0);
    
    // Interpolate rotation using slerp
    doorMesh.quaternion.slerpQuaternions(closedQuaternion, openQuaternion, doorOpenProgress);
}