class KenJoeTelemetryClient {
    constructor(endpoint = 'ws://localhost:9001') {
        this.endpoint = endpoint;
        this.socket = null;
        this.connect();
    }

    connect() {
        this.socket = new WebSocket(this.endpoint);

        this.socket.onopen = () => {
            console.log('[KenJoe OS] Connected to C++ Telemetry Stream');
        };

        this.socket.onmessage = (event) => {
            const data = JSON.parse(event.data);
            this.dispatchTelemetry(data);
        };

        this.socket.onclose = () => {
            console.warn('[KenJoe OS] Telemetry link dropped. Reconnecting in 2s...');
            setTimeout(() => this.connect(), 2000);
        };
    }

    dispatchTelemetry(data) {
        // Update HUD readouts live from C++ engine backend
        const speedElem = document.querySelectorAll('.signal-box .label')[1];
        const rpmElem = document.querySelector('.signal-box .label');

        if (speedElem) speedElem.textContent = `SPD: ${Math.floor(data.speed)} KM/H`;
        if (rpmElem) rpmElem.textContent = `RPM: ${Math.floor(data.rpm)}`;

        // Feed velocity directly into our WebGL Aerodynamic Particle Flow & Car Physics
        if (window.aeroSimulation) {
            window.aeroSimulation.update(0.016, data.speed / 100.0);
        }
    }
}

// Initialize connection on dashboard load
window.kenJoeTelemetry = new KenJoeTelemetryClient();