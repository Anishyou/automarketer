// US dollars to the cent. A cost that is more than nothing never reads as $0.00.
export const usd = (n: number) => (n > 0 && n < 0.01 ? "under $0.01" : `$${n.toFixed(2)}`);
