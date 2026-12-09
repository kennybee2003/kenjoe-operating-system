/**
 * ULTRAPLAY // Whacker 0.1 - 32-Band EQ UI & WebSocket Sync Manager
 */
export class UltraPlayUIController {
  constructor(audioEngine, wsClientManager) {
    this.engine = audioEngine;
    this.ws = wsClientManager;
    this.container = null;
    this.sliders = [];
  }

  /**
   * Mounts the 32 ISO sliders into a target DOM container.
   */
  mount(containerElement) {
    this.container = containerElement;
    this.container.innerHTML = '';
    this.container.classList.add('ultratplay-eq-rack');

    this.engine.isoFrequencies.forEach((freq, index) => {
      const strip = document.createElement('div');
      strip.className = 'eq-strip';

      // Format frequency label cleanly (e.g., "16Hz", "1.0k", "20k")
      const labelText = freq >= 1000 ? `${freq / 1000}k` : `${freq}Hz`;

      strip.innerHTML = `
        <span class="freq-label">${labelText}</span>
        <div class="slider-track-wrapper">
          <input 
            type="range" 
            min="-12" 
            max="12" 
            step="0.1" 
            value="0" 
            data-band="${index}"
            class="eq-slider"
          />
        </div>
        <span class="gain-val">0.0dB</span>
      `;

      const input = strip.querySelector('input');
      const gainDisplay = strip.querySelector('.gain-val');

      // Local UI event listener
      input.addEventListener('input', (e) => {
        const val = parseFloat(e.target.value);
        gainDisplay.textContent = `${val > 0 ? '+' : ''}${val.toFixed(1)}dB`;
        
        // 1. Update Audio Engine immediately
        this.engine.setBandGain(index, val);

        // 2. Broadcast state change over WebSocket
        if (this.ws && this.ws.isConnected()) {
          this.ws.send({
            type: 'EQ_BAND_UPDATE',
            band: index,
            frequency: freq,
            gain: val
          });
        }
      });

      this.sliders.push({ input, gainDisplay });
      this.container.appendChild(strip);
    });

    // Listen for incoming WebSocket messages from remote controllers or sync peers
    if (this.ws) {
      this.ws.onMessage((data) => {
        if (data.type === 'EQ_BAND_UPDATE') {
          this.setSliderState(data.band, data.gain, false);
        } else if (data.type === 'FULL_PRESET_LOAD') {
          data.bands.forEach((gain, idx) => this.setSliderState(idx, gain, false));
        }
      });
    }
  }

  /**
   * Programmatically updates a slider position and audio gain without triggering feedback loops.
   */
  setSliderState(bandIndex, gainDb, broadcast = true) {
    if (!this.sliders[bandIndex]) return;
    const { input, gainDisplay } = this.sliders[bandIndex];
    
    input.value = gainDb;
    gainDisplay.textContent = `${gainDb > 0 ? '+' : ''}${gainDb.toFixed(1)}dB`;
    this.engine.setBandGain(bandIndex, gainDb);

    if (broadcast && this.ws && this.ws.isConnected()) {
      this.ws.send({
        type: 'EQ_BAND_UPDATE',
        band: bandIndex,
        frequency: this.engine.isoFrequencies[bandIndex],
        gain: gainDb
      });
    }
  }

  /**
   * Resets all 32 bands to flat (0dB).
   */
  resetFlat() {
    this.engine.isoFrequencies.forEach((_, i) => this.setSliderState(i, 0.0, true));
  }
}