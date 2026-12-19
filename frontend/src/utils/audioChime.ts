/**
 * Pure Web Audio API chime synthesizer for turn-approaching (position <= 2)
 * and counter-called alerts without external sound asset dependencies.
 */

let sharedCtx: AudioContext | null = null;

function getAudioContext(): AudioContext | null {
  if (typeof window === "undefined") return null;
  const AudioCtx =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!AudioCtx) return null;
  if (!sharedCtx) {
    sharedCtx = new AudioCtx();
  }
  if (sharedCtx.state === "suspended") {
    void sharedCtx.resume();
  }
  return sharedCtx;
}

export function playTurnChime(kind: "approaching" | "called" | "points"): void {
  const ctx = getAudioContext();
  if (!ctx) return;

  const notes =
    kind === "called"
      ? [587.33, 783.99, 1046.5] // D5 -> G5 -> C6 bright counter chime
      : kind === "approaching"
        ? [523.25, 659.25] // C5 -> E5 gentle nudge
        : [659.25, 880.0]; // E5 -> A5 reward ding

  const start = ctx.currentTime;
  notes.forEach((freq, idx) => {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(freq, start + idx * 0.14);

    gain.gain.setValueAtTime(0.001, start + idx * 0.14);
    gain.gain.exponentialRampToValueAtTime(0.22, start + idx * 0.14 + 0.03);
    gain.gain.exponentialRampToValueAtTime(0.001, start + idx * 0.14 + 0.36);

    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(start + idx * 0.14);
    osc.stop(start + idx * 0.14 + 0.38);
  });
}
