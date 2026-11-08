import "./PixelLogo.css";

/** A bold 7-row pixel font (2-pixel strokes, chunky like the festival booklet): just the letters the logo needs. */
const FONT: Record<string, string[]> = {
  M: ["1100011", "1110111", "1111111", "1101011", "1100011", "1100011", "1100011"],
  B: ["1111110", "1100011", "1100011", "1111110", "1100011", "1100011", "1111110"],
  Z: ["1111111", "0000011", "0000110", "0001100", "0011000", "0110000", "1111111"],
  U: ["1100011", "1100011", "1100011", "1100011", "1100011", "1100011", "0111110"],
  A: ["0111110", "1100011", "1100011", "1111111", "1100011", "1100011", "1100011"],
  I: ["111111", "001100", "001100", "001100", "001100", "001100", "111111"],
  N: ["1100011", "1110011", "1111011", "1101111", "1100111", "1100011", "1100011"],
  L: ["1100000", "1100000", "1100000", "1100000", "1100000", "1100000", "1111111"],
  Y: ["1100011", "1100011", "0110110", "0011100", "0011100", "0011100", "0011100"],
  T: ["111111", "001100", "001100", "001100", "001100", "001100", "001100"],
  C: ["0111111", "1100000", "1100000", "1100000", "1100000", "1100000", "0111111"],
  S: ["0111111", "1100000", "1100000", "0111110", "0000011", "0000011", "1111110"],
};

/** The space invader (11 x 8), two frames: arms down, arms up. Drawn in orange. */
const INVADER = [
  ["00100000100", "00010001000", "00111111100", "01101110110", "11111111111", "10111111101", "10100000101", "00011011000"],
  ["00100000100", "10010001001", "10111111101", "11101110111", "11111111111", "01111111110", "00100000100", "01000000010"],
];

const TEXT = "MBZUAI ANALYTICS";
const GAP = 1, SPACE = 4, FLOOR = 7;              // FLOOR: the first row under the letters, where knocked-off pixels land

/** The pixels the invader shoots off, in order (letter index in TEXT, column, row): it works through the S, the C,
 *  the I and the T, right to left. */
const TARGETS: [number, number, number][] = [[15, 6, 0], [15, 6, 4], [14, 6, 0], [14, 6, 6], [13, 5, 0], [13, 5, 6], [12, 5, 0], [12, 0, 0]];
const HIT_EVERY = 1.5, FIRST_HIT = 1, REPAIR = 2.5;  // seconds
const CYCLE = FIRST_HIT + TARGETS.length * HIT_EVERY + REPAIR;
const SHOT_TIME = 0.5;

/** The irregular pixel band under the logo: column heights, like the dissolving pixel edges of the festival booklet. */
const BAND = [2, 3, 1, 4, 2, 0, 3, 1, 2, 5, 1, 0, 2, 3, 4, 1, 0, 2, 1, 3, 2, 0, 1, 4, 2, 1, 3, 0, 2, 1, 5, 2, 0, 1, 3, 2, 1, 0, 4, 1, 2];

interface Cell { x: number; y: number; word: number }
const at = (seconds: number) => `${((100 * seconds) / CYCLE).toFixed(2)}%`;

/** "MBZUAI ANALYTICS" in bold square pixels with an orange space invader on the right. Every 1.5 s it fires at the
 *  word and knocks one pixel off, working right to left through S, C, I, T; the pixels tumble into small piles under
 *  the letters. After the eighth hit everything flies back into place and it starts again. An irregular pixel band
 *  sits under the word. Pure SVG + generated CSS keyframes; still for anyone who prefers reduced motion. */
export function PixelLogo() {
  const cells: Cell[] = [];
  const starts: number[] = [];
  let x = 0, word = 0;
  for (const char of TEXT) {
    starts.push(x);
    if (char === " ") { x += SPACE; word += 1; continue; }
    FONT[char].forEach((row, y) => [...row].forEach((bit, cx) => { if (bit === "1") cells.push({ x: x + cx, y, word }); }));
    x += FONT[char][0].length + GAP;
  }
  const textWidth = x - GAP;

  // each target: where it sits, when it is hit, where it lands (stacked per letter, on the floor under the word)
  const stack: Record<number, number> = {};
  const hits = TARGETS.map(([letter, cx, cy], k) => {
    const from = { x: starts[letter] + cx, y: cy };
    const height = (stack[letter] = (stack[letter] ?? 0) + 1);
    const land = { x: starts[letter] + 1 + height * 2, y: FLOOR + 0.6 };
    return { from, land, time: FIRST_HIT + k * HIT_EVERY };
  });
  const hitKey = new Set(hits.map((h) => `${h.from.x},${h.from.y}`));
  const solid = cells.filter((c) => !hitKey.has(`${c.x},${c.y}`));

  const alienX = textWidth + 8, alienY = -0.5;
  const muzzle = { x: alienX - 0.3, y: alienY + 4.4 };

  // one keyframe set per moving pixel: the shot, the hit pixel tumbling to the floor, the flash; all on one cycle
  const css = hits.map((h, k) => {
    const dx = h.land.x - h.from.x, dy = h.land.y - h.from.y, spin = k % 2 ? 360 : -360;
    const distance = muzzle.x - (h.from.x + 1);
    return `
@keyframes logo-fall-${k} {
  0%, ${at(h.time)} { transform: translate(0, 0) rotate(0deg); }
  ${at(h.time + 0.18)} { transform: translate(${(dx * 0.3).toFixed(2)}px, -1.6px) rotate(${spin / 3}deg); }
  ${at(h.time + 0.6)} { transform: translate(${dx}px, ${dy}px) rotate(${spin}deg); }
  ${at(h.time + 0.75)} { transform: translate(${dx}px, ${dy - 0.5}px) rotate(${spin}deg); }
  ${at(h.time + 0.9)}, ${at(CYCLE - REPAIR + 0.3 + k * 0.1)} { transform: translate(${dx}px, ${dy}px) rotate(${spin}deg); }
  ${at(CYCLE - 0.5)}, 100% { transform: translate(0, 0) rotate(0deg); }
}
@keyframes logo-shot-${k} {
  0%, ${at(h.time - SHOT_TIME - 0.01)} { opacity: 0; transform: translate(0, 0); }
  ${at(h.time - SHOT_TIME)} { opacity: 1; transform: translate(0, 0); }
  ${at(h.time)} { opacity: 1; transform: translate(${-distance}px, ${(h.from.y + 0.25 - muzzle.y).toFixed(2)}px); }
  ${at(h.time + 0.01)}, 100% { opacity: 0; transform: translate(${-distance}px, ${(h.from.y + 0.25 - muzzle.y).toFixed(2)}px); }
}
@keyframes logo-flash-${k} {
  0%, ${at(h.time - 0.01)} { opacity: 0; transform: scale(0.4); }
  ${at(h.time + 0.05)} { opacity: 1; transform: scale(1.5); }
  ${at(h.time + 0.3)}, 100% { opacity: 0; transform: scale(2.2); }
}`;
  }).join("\n");

  // the band: blocky columns two pixels wide, side by side, stepping up and down like the booklet's pixel edges;
  // the top block of each column is a shade darker, and the tallest throw one block off above them
  const columns = Math.ceil((alienX + 14) / 2);
  const band = Array.from({ length: columns }, (_, i) => BAND[i % BAND.length]).flatMap((h, i) => {
    const blocks = Array.from({ length: h }, (_, j) => ({ x: i * 2 - 3, y: 15 - j, shade: j === h - 1 ? 1 : 0 }));
    return h >= 4 ? [...blocks, { x: i * 2 - 3, y: 15 - h - 1.3, shade: 2 }] : blocks;
  });

  return (
    <svg className="pixel-logo" viewBox={`-3 -4 ${alienX + 15} 21`} role="img" aria-label="MBZUAI Analytics">
      <style>{css}</style>
      <defs>
        <linearGradient id="logo-invader" gradientUnits="userSpaceOnUse" x1="0" y1={alienY} x2="0" y2={alienY + 8}>
          <stop offset="0" stopColor="var(--orange-deep)" />
          <stop offset="0.6" stopColor="var(--orange)" />
        </linearGradient>
      </defs>

      {band.map((b, i) => <rect key={`band${i}`} className={`px band b${b.shade}`} x={b.x} y={b.y} width={2.02} height={1.02} />)}
      {solid.map((c) => <rect key={`${c.x},${c.y}`} className={`px w${c.word}`} x={c.x} y={c.y} width={1.02} height={1.02} />)}

      {hits.map((h, k) => (
        <g key={`hit${k}`}>
          <rect className="px w1 falling" x={h.from.x} y={h.from.y} width={1.02} height={1.02} style={{ animation: `logo-fall-${k} ${CYCLE}s linear infinite` }} />
          <rect className="px shot" x={muzzle.x - 1.4} y={muzzle.y - 0.25} width={1.4} height={0.5} style={{ animation: `logo-shot-${k} ${CYCLE}s linear infinite` }} />
          <g className="flash" style={{ animation: `logo-flash-${k} ${CYCLE}s ease-out infinite`, transformOrigin: `${h.from.x + 1.1}px ${h.from.y + 0.5}px` }}>
            <rect className="px spark" x={h.from.x + 1.3} y={h.from.y + 0.2} width={0.6} height={0.6} />
            <rect className="px spark" x={h.from.x + 0.9} y={h.from.y - 0.6} width={0.5} height={0.5} />
            <rect className="px spark" x={h.from.x + 0.9} y={h.from.y + 1.1} width={0.5} height={0.5} />
          </g>
        </g>
      ))}

      <g className="invader">
        {INVADER.map((frame, f) => (
          <g key={f} className={`frame f${f}`}>
            {frame.flatMap((row, y) => [...row].map((bit, cx) => bit === "1" && (
              <rect key={`${cx},${y}`} className="px" fill="url(#logo-invader)" x={alienX + cx} y={alienY + y} width={1.02} height={1.02} />
            )))}
          </g>
        ))}
      </g>
    </svg>
  );
}
