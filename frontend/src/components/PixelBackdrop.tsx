import { useEffect, useRef } from "react";

const CELL = 22; // block footprint in CSS pixels
const GAP = 3; // groove between blocks
const LIFT = 11; // tallest rise of a block, in pixels
const BASE = 3; // every block keeps a little thickness
const FPS = 24;
const STEPS = 32; // colour steps, cached as fill styles

type RGB = [number, number, number];
const hex = (h: string): RGB => [
  parseInt(h.slice(1, 3), 16),
  parseInt(h.slice(3, 5), 16),
  parseInt(h.slice(5, 7), 16),
];

/** Colour stops from the page ground to the brightest glow, per theme. */
const themes = {
  dark: {
    ground: "#0b0b0b",
    stops: ["#131313", "#141815", "#13201a", "#16301f", "#1e4a34"].map(hex),
    side: 0.55,
    rim: 1.35,
  },
  light: {
    ground: "#f0f1f0",
    stops: ["#f9f9f9", "#eef5f1", "#e2efe8", "#d4e8dd", "#c4dfd1"].map(hex),
    side: 0.85,
    rim: 1.03,
  },
} as const;

function ramp(stops: readonly RGB[], v: number): RGB {
  const x = Math.min(1, Math.max(0, v)) * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(x));
  const f = x - i;
  const a = stops[i];
  const b = stops[i + 1];
  return [
    a[0] + (b[0] - a[0]) * f,
    a[1] + (b[1] - a[1]) * f,
    a[2] + (b[2] - a[2]) * f,
  ];
}
const css = ([r, g, b]: RGB, k = 1) =>
  `rgb(${Math.min(255, Math.round(r * k))},${Math.min(255, Math.round(g * k))},${Math.min(255, Math.round(b * k))})`;

/**
 * A near-black ground with 2.5D square blocks gathered in the corners. Two
 * crossing waves raise and lower the blocks; each has a lit top, a shaded
 * front face and a bright rim, drawn back to front so nearer blocks overlap
 * farther ones. Toward the middle the blocks sink, darken and fade out, and
 * only the deepest corner blocks pick up a little forest green. Runs at 24 frames a second, pauses in hidden tabs and
 * holds still for reduced motion.
 */
export default function PixelBackdrop({ theme }: { theme: "dark" | "light" }) {
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const el = canvas.current;
    const ctx = el?.getContext("2d");
    if (!el || !ctx) return;
    const t = themes[theme];
    const tops = Array.from({ length: STEPS }, (_, i) =>
      ramp(t.stops, i / (STEPS - 1)),
    );
    const topStyle = tops.map((c) => css(c));
    const sideStyle = tops.map((c) => css(c, t.side));
    const rimStyle = tops.map((c) => css(c, t.rim));
    const still =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let w = 0;
    let h = 0;
    let cols = 0;
    let rows = 0;
    let frame = 0;
    let last = 0;
    const pitch = CELL + GAP;

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      w = window.innerWidth;
      h = window.innerHeight;
      el.width = Math.ceil(w * dpr);
      el.height = Math.ceil(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      cols = Math.ceil(w / pitch) + 1;
      rows = Math.ceil((h + LIFT) / pitch) + 1;
    };

    const draw = (ms: number) => {
      const s = ms / 1000;
      // Blocks live in the corners and dissolve toward the middle. The
      // top-right and bottom-left corners carry the most; the corners behind
      // the logo and sidebar labels stay quieter.
      const corners = [
        { x: 1, y: 0, r: 0.62 + 0.04 * Math.sin(s * 0.21), k: 1 },
        { x: 0, y: 1, r: 0.58 + 0.04 * Math.cos(s * 0.17), k: 0.9 },
        { x: 1, y: 1, r: 0.34 + 0.03 * Math.sin(s * 0.13), k: 0.55 },
        { x: 0, y: 0, r: 0.26, k: 0.35 },
      ];
      const aspect = w / h;
      ctx.fillStyle = t.ground;
      ctx.fillRect(0, 0, w, h);
      // Back to front: lower rows overlap the rows above them.
      for (let r = 0; r < rows; r++) {
        const y0 = r * pitch;
        const ny = y0 / h;
        for (let c = 0; c < cols; c++) {
          const x0 = c * pitch;
          const nx = x0 / w;
          // Two crossing waves give a rolling, uneven swell.
          const wave =
            0.6 * (0.5 + 0.5 * Math.sin(c * 0.32 + r * 0.2 - s * 1.15)) +
            0.4 * (0.5 + 0.5 * Math.sin(c * 0.11 - r * 0.29 + s * 0.72));
          let mask = 0;
          for (const g of corners) {
            const dx = (nx - g.x) * aspect;
            const dy = ny - g.y;
            const d = Math.sqrt(dx * dx + dy * dy) / g.r;
            if (d < 1) mask = Math.max(mask, g.k * (1 - d) * (1 - d));
          }
          if (mask < 0.02) continue;
          const level = Math.min(1, mask * (0.8 + 0.3 * wave));
          const idx = Math.round(level * (STEPS - 1));
          const lift = (BASE + wave * LIFT) * Math.min(1, mask * 1.6);
          ctx.globalAlpha = Math.min(1, mask * 2.4);
          const top = y0 - lift;
          ctx.fillStyle = sideStyle[idx];
          ctx.fillRect(x0, top + CELL, CELL, lift);
          ctx.fillStyle = topStyle[idx];
          ctx.fillRect(x0, top, CELL, CELL);
          ctx.fillStyle = rimStyle[idx];
          ctx.fillRect(x0, top, CELL, 1);
        }
      }
      ctx.globalAlpha = 1;
    };

    const loop = (ms: number) => {
      frame = requestAnimationFrame(loop);
      if (document.hidden || ms - last < 1000 / FPS) return;
      last = ms;
      draw(ms);
    };

    resize();
    draw(0);
    const onResize = () => {
      resize();
      draw(performance.now());
    };
    window.addEventListener("resize", onResize);
    if (!still) frame = requestAnimationFrame(loop);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", onResize);
    };
  }, [theme]);

  return <canvas ref={canvas} className="pixel-backdrop" aria-hidden="true" />;
}
