"use client";
import { useEffect, useRef } from "react";

/** Live bar waveform from an AnalyserNode (mic = gold, agent = white). */
export default function Waveform({ analyser, color, label }: { analyser: AnalyserNode | null; color: string; label: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const g = c.getContext("2d");
    if (!g) return;
    let raf = 0;
    const data = new Uint8Array(analyser ? analyser.fftSize : 256);
    const draw = () => {
      g.clearRect(0, 0, c.width, c.height);
      const bars = 48;
      if (analyser) analyser.getByteTimeDomainData(data);
      for (let i = 0; i < bars; i++) {
        let peak = 0;
        const step = Math.floor(data.length / bars);
        for (let j = 0; j < step; j++) peak = Math.max(peak, analyser ? Math.abs(data[i * step + j] - 128) / 128 : 0);
        const h = Math.max(2, peak * c.height * 1.8);
        g.fillStyle = color;
        g.fillRect(i * (c.width / bars) + 1, (c.height - h) / 2, c.width / bars - 2, h);
      }
      raf = requestAnimationFrame(draw);
    };
    draw();
    return () => cancelAnimationFrame(raf);
  }, [analyser, color]);
  return <canvas ref={ref} width={360} height={56} aria-label={label} role="img" className="wave" />;
}
