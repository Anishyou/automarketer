export const PHONE_HINT = "Enter a number with its country code, like +33 6 12 34 56 78.";

// A number with its country code, however it is written; the API has the last word.
export const isPhone = (s: string) => /^(\+|00)[\d\s().\-/]{7,}$/.test(s.trim());
