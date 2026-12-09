// Instantiate the aero flow simulation
const aeroSimulation = new AeroFlowSimulation(scene, 2000);

function animate() {
    requestAnimationFrame(animate);

    const delta = clock.getDelta();
    
    // Update door physics and animations...
    // Update live HUD telemetry...
    
    // Update wind tunnel airflow particles based on current vehicle velocity
    const currentSpeedMetric = 1.2; // Driven by simulation speed
    aeroSimulation.update(delta, currentSpeedMetric);

    renderer.render(scene, camera);
}