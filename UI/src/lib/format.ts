/** Number formatting used on every screen: 1,234 / +1,234 / 78%. */
export const n0 = (value: number) => Math.round(value).toLocaleString("en-GB");
export const signed = (value: number) => (value > 0 ? "+" : value < 0 ? "−" : "") + n0(Math.abs(value));
export const pct = (fraction: number) => `${Math.round(fraction * 100)}%`;
