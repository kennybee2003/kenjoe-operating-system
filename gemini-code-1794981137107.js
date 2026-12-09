class AeroFlowSimulation {
    constructor(scene, particleCount = 1500) {
        this.scene = scene;
        this.particleCount = particleCount;
        
        this.positions = new Float32Array(particleCount * 3);
        this.velocities = new Float32Array(particleCount * 3);
        this.lifetimes = new Float32Array(particleCount);
        this.maxLifetimes = new Float32Array(particleCount);
        
        this.initParticles();
        this.createMesh();
    }

    initParticles() {
        for (let i = 0; i < this.particleCount; i++) {
            this.resetParticle(i, true);
        }
    }

    resetParticle(i, randomAge = false) {
        const i3 = i * 3;
        // Spawn line source in front of the car nose / splitter
        this.positions[i3]     = (Math.random() - 0.5) * 3.5; // Width spread
        this.positions[i3 + 1] = 0.2 + Math.random() * 1.2;     // Height spread
        this.positions[i3 + 2] = -5.0 - Math.random() * 2.0;    // Spawn distance ahead

        // Initial forward velocity vector (Z-axis sweep)
        this.velocities[i3]     = 0.0;
        this.velocities[i3 + 1] = 0.0;
        this.velocities[i3 + 2] = 8.0 + Math.random() * 3.0;    // Speed

        this.maxLifetimes[i] = 1.5 + Math.random() * 1.0;
        this.lifetimes[i] = randomAge ? Math.random() * this.maxLifetimes[i] : 0.0;
    }

    createMesh() {
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.BufferAttribute(this.positions, 3));
        
        // Custom shader material for glowing aerodynamic streamlines
        this.material = new THREE.PointsMaterial({
            color: 0x00d2ff,
            size: 0.06,
            transparent: true,
            opacity: 0.75,
            blending: THREE.AdditiveBlending,
            depthWrite: false
        });

        this.particleSystem = new THREE.Points(geometry, this.material);
        this.scene.add(this.particleSystem);
    }

    update(delta, vehicleSpeed = 1.0) {
        const posAttr = this.particleSystem.geometry.attributes.position;
        const speedMultiplier = Math.max(0.5, vehicleSpeed);

        for (let i = 0; i < this.particleCount; i++) {
            const i3 = i * 3;
            
            this.lifetimes[i] += delta;
            if (this.lifetimes[i] >= this.maxLifetimes[i]) {
                this.resetParticle(i);
            }

            // Move particle along velocity vector
            this.positions[i3]     += this.velocities[i3] * delta * speedMultiplier;
            this.positions[i3 + 1] += this.velocities[i3 + 1] * delta * speedMultiplier;
            this.positions[i3 + 2] += this.velocities[i3 + 2] * delta * speedMultiplier;

            // Simple aerodynamic deflection heuristic around car body center (0, 0, 0)
            const dx = this.positions[i3];
            const dy = this.positions[i3 + 1];
            const dz = this.positions[i3 + 2];

            // If particle approaches windshield / cabin zone, deflect upward and outward
            if (dz > -2.0 && dz < 1.5 && Math.abs(dx) < 1.2 && dy < 1.8) {
                this.velocities[i3 + 1] += 3.5 * delta; // Upward lift vector
                this.velocities[i3]     += (dx > 0 ? 2.0 : -2.0) * delta; // Part sideways
            }
        }

        posAttr.needsUpdate = true;
    }
}