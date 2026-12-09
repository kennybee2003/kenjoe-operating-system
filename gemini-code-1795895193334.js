class CameraTelemetryRouter {
  constructor({ sampleWidth = 64, sampleHeight = 36, intervalMs = 100, alpha = 0.25 } = {}) {
    this.intervalMs = intervalMs;
    this.alpha = alpha;

    this.canvas = document.createElement("canvas");
    this.canvas.width = sampleWidth;
    this.canvas.height = sampleHeight;
    this.ctx = this.canvas.getContext("2d", { willReadFrequently: true });

    // viewports: Map<viewportId, { cameraId, videoEl, active }>
    this.viewports = new Map();
    // telemetryByCam: Map<cameraId, { luminance, band, updatedAt }>
    this.telemetryByCam = new Map();
    // vaultGates: Array<{ id, cameraId, minLuma, maxLuma, requiredDwellMs, dwellMs, latched }>
    this.vaultGates = [];
    this.vaultState = {};
    this.listeners = new Set();
    this.timerId = null;
  }

  setViewport(viewportId, { cameraId, videoEl, active = true }) {
    this.viewports.set(viewportId, { cameraId, videoEl, active });
    if (cameraId && !this.telemetryByCam.has(cameraId)) {
      this.telemetryByCam.set(cameraId, { luminance: null, band: "offline", updatedAt: 0 });
    }
    this.emit();
  }

  removeViewport(viewportId) {
    this.viewports.delete(viewportId);
    this.emit();
  }

  registerVaultGates(gates) {
    this.vaultGates = gates.map((g) => ({
      ...g,
      dwellMs: 0,
      latched: Boolean(g.latched),
    }));
    this.syncVaultSnapshot();
    this.emit();
  }

  resetVaultGate(gateId) {
    const gate = this.vaultGates.find((g) => g.id === gateId);
    if (gate) {
      gate.dwellMs = 0;
      gate.latched = false;
      this.syncVaultSnapshot();
      this.emit();
    }
  }

  subscribe(listener) {
    this.listeners.add(listener);
    listener(this.getSnapshot());
    return () => this.listeners.delete(listener);
  }

  start() {
    if (this.timerId) return;
    this.timerId = setInterval(() => this.tick(), this.intervalMs);
  }

  stop() {
    if (this.timerId) {
      clearInterval(this.timerId);
      this.timerId = null;
    }
  }

  classifyBand(luma) {
    if (luma === null) return "offline";
    if (luma < 0.25) return "low";
    if (luma <= 0.7) return "mid";
    return "high";
  }

  sampleVideo(video) {
    if (!video || video.readyState < 2 || !video.videoWidth || !video.videoHeight) {
      return null;
    }
    this.ctx.drawImage(video, 0, 0, this.canvas.width, this.canvas.height);
    const { data } = this.ctx.getImageData(0, 0, this.canvas.width, this.canvas.height);

    let sum = 0;
    const pixels = data.length / 4;
    for (let i = 0; i < data.length; i += 4) {
      sum += 0.2126 * data[i] + 0.7152 * data[i + 1] + 0.0722 * data[i + 2];
    }
    return sum / pixels / 255;
  }

  tick() {
    const now = performance.now();

    for (const vp of this.viewports.values()) {
      if (!vp.active || !vp.cameraId) continue;
      const raw = this.sampleVideo(vp.videoEl);
      if (raw === null) continue;

      const prev = this.telemetryByCam.get(vp.cameraId)?.luminance ?? null;
      const smoothed = prev === null ? raw : this.alpha * raw + (1 - this.alpha) * prev;

      this.telemetryByCam.set(vp.cameraId, {
        luminance: Number(smoothed.toFixed(4)),
        band: this.classifyBand(smoothed),
        updatedAt: now,
      });
    }

    for (const gate of this.vaultGates) {
      const cam = this.telemetryByCam.get(gate.cameraId);
      const luma = cam?.luminance ?? null;
      const inRange = luma !== null && luma >= gate.minLuma && luma <= gate.maxLuma;

      gate.dwellMs = inRange ? gate.dwellMs + this.intervalMs : 0;
      if (gate.dwellMs >= gate.requiredDwellMs) {
        gate.latched = true;
      }
    }

    this.syncVaultSnapshot();
    this.emit();
  }

  syncVaultSnapshot() {
    const next = {};
    for (const gate of this.vaultGates) {
      next[gate.id] = {
        unlocked: gate.latched,
        progress: Math.min(1, gate.dwellMs / gate.requiredDwellMs),
        cameraId: gate.cameraId,
      };
    }
    this.vaultState = next;
  }

  getSnapshot() {
    return {
      viewports: Object.fromEntries(
        Array.from(this.viewports.entries()).map(([id, vp]) => [
          id,
          { cameraId: vp.cameraId, active: vp.active },
        ])
      ),
      telemetryByCam: Object.fromEntries(this.telemetryByCam.entries()),
      vaults: { ...this.vaultState },
    };
  }

  emit() {
    const snap = this.getSnapshot();
    for (const fn of this.listeners) fn(snap);
  }
}