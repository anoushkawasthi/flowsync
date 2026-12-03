/** Two soft notes, going up. */
const NOTES = [587.33, 880];

let context: AudioContext | null = null;

/** Play the short sound. It only says no if the browser has no sound, or wants a press on the page first. */
export async function chime(): Promise<boolean> {
  try {
    context ??= new AudioContext();
    await context.resume();
  } catch {
    return false;
  }
  const start = context.currentTime + 0.02;
  NOTES.forEach((note, i) => {
    if (!context) return;
    const at = start + i * 0.13;
    const tone = new OscillatorNode(context, { type: "sine", frequency: note });
    const loud = new GainNode(context, { gain: 0 });
    loud.gain.setValueAtTime(0, at);
    loud.gain.linearRampToValueAtTime(0.22, at + 0.015);
    loud.gain.exponentialRampToValueAtTime(0.001, at + 0.5);
    tone.connect(loud).connect(context.destination);
    tone.start(at);
    tone.stop(at + 0.55);
  });
  return context.state === "running";
}
