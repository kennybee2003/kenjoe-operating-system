export interface BloomUniforms {
  uBloomStrength: number;
  uBloomThreshold: number;
  uBloomKnee: number;
  uBlurScale: number;
  uPresetFlash: number;
}

export class BloomTransitionController {
  private peakEnvelope = 0;
  private transitionActive = false;
  private transitionElapsed = 0;
  private transitionDuration = 0.45; // seconds

  // Base values driven by active .wkr preset
  public baseStrength = 0.35;
  public threshold = 0.72;
  public knee = 0.25;
  public baseBlurScale = 1.25;
  public peakSensitivity = 0.85;
  public transitionBoost = 0.9;

  public triggerPresetTransition(durationSec = 0.45): void {
    this.transitionDuration = Math.max(0.05, durationSec);
    this.transitionElapsed = 0;
    this.transitionActive = true;
  }

  public update(dt: number, rawAudioPeak: number): BloomUniforms {
    const clampedDt = Math.min(dt, 0.05);
    const clampedPeak = Math.max(0, Math.min(1, rawAudioPeak));

    // Fast attack, smooth release for audio peak envelope
    const attackRate = 28.0;
    const releaseRate = 6.5;
    const rate = clampedPeak > this.peakEnvelope ? attackRate : releaseRate;
    const alpha = 1.0 - Math.exp(-rate * clampedDt);
    this.peakEnvelope += (clampedPeak - this.peakEnvelope) * alpha;

    // Smooth bell curve [0 -> 1 -> 0] during preset switch
    let presetCurve = 0.0;
    if (this.transitionActive) {
      this.transitionElapsed += clampedDt;
      const progress = Math.min(1.0, this.transitionElapsed / this.transitionDuration);
      presetCurve = Math.sin(Math.PI * progress);

      if (progress >= 1.0) {
        this.transitionActive = false;
        this.transitionElapsed = 0;
        presetCurve = 0.0;
      }
    }

    const peakContribution = this.peakEnvelope * this.peakSensitivity;
    const transitionContribution = presetCurve * this.transitionBoost;

    return {
      uBloomStrength: this.baseStrength + peakContribution + transitionContribution,
      uBloomThreshold: this.threshold,
      uBloomKnee: this.knee,
      uBlurScale: this.baseBlurScale + peakContribution * 1.1 + presetCurve * 1.8,
      uPresetFlash: presetCurve,
    };
  }
}