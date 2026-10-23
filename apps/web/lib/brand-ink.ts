// The ink rule: initials on a brand colour use whichever of --on-brand-light (white) or
// --on-brand-dark (black) contrasts more. The worst case is 4.58:1, so it always passes AA.

function luminance(hex: string): number {
  const h = hex.replace("#", "");
  const [r, g, b] = [0, 2, 4].map((i) => {
    const c = parseInt(h.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

// White wins when (1.05) / (L + 0.05) >= (L + 0.05) / 0.05.
export function inkOn(hex: string): "on-brand-light" | "on-brand-dark" {
  const l = luminance(hex) + 0.05;
  return 1.05 / l >= l / 0.05 ? "on-brand-light" : "on-brand-dark";
}
