/** Linear-interpolation resample of Float32 audio, then PCM16 encode (little-endian). */
export function downsampleToPcm16(input: Float32Array, inRate: number, outRate = 16000): Int16Array {
  const ratio = inRate / outRate;
  const n = Math.floor(input.length / ratio);
  const out = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    const x = i * ratio;
    const i0 = Math.floor(x);
    const i1 = Math.min(i0 + 1, input.length - 1);
    const v = input[i0] + (input[i1] - input[i0]) * (x - i0);
    out[i] = Math.max(-32768, Math.min(32767, Math.round(v * 32767)));
  }
  return out;
}

export function pcm16ToFloat32(buf: ArrayBuffer): Float32Array {
  const i16 = new Int16Array(buf);
  const f = new Float32Array(i16.length);
  for (let i = 0; i < i16.length; i++) f[i] = i16[i] / 32768;
  return f;
}

export function rms(x: Float32Array): number {
  let s = 0;
  for (let i = 0; i < x.length; i++) s += x[i] * x[i];
  return x.length ? Math.sqrt(s / x.length) : 0;
}

/** Client-side barge-in detector: N consecutive loud frames while the agent is speaking. */
export class BargeIn {
  private loud = 0;
  private readonly threshold: number;
  private readonly frames: number;
  constructor(threshold = 0.04, frames = 3) {
    this.threshold = threshold;
    this.frames = frames;
  }
  feed(level: number, agentSpeaking: boolean): boolean {
    this.loud = agentSpeaking && level >= this.threshold ? this.loud + 1 : 0;
    if (this.loud >= this.frames) {
      this.loud = 0;
      return true;
    }
    return false;
  }
}
