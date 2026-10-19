export type ThemeChoice = "light" | "dark" | "system";

export const THEME_KEY = "theme";
export const DARK_QUERY = "(prefers-color-scheme: dark)";

// Runs in <head> before first paint, so a reload never flashes the wrong theme.
// Missing, unknown or unreadable choice = system.
export const themeScript = `(function(){var t;try{t=window.localStorage.getItem("${THEME_KEY}")}catch(e){}var d=t==="dark"||(t!=="light"&&window.matchMedia("${DARK_QUERY}").matches);document.documentElement.classList.toggle("dark",d)})()`;

export function readThemeChoice(): ThemeChoice {
  try {
    const stored = window.localStorage.getItem(THEME_KEY);
    if (stored === "light" || stored === "dark") return stored;
  } catch {
    // storage blocked (private mode): fall back to system
  }
  return "system";
}

export function storeThemeChoice(choice: ThemeChoice) {
  try {
    window.localStorage.setItem(THEME_KEY, choice);
  } catch {
    // storage blocked: the choice still applies until reload
  }
}
