/**
 * Light/dark theme plumbing.
 *
 * The preference is stored locally. "system" follows the OS setting and is the
 * default, so the app starts in whichever mode the desktop is already using.
 */
export type ThemeMode = "system" | "light" | "dark";
export type ResolvedTheme = "light" | "dark";

const STORAGE_KEY = "cyphenquial-theme";
const DARK_QUERY = "(prefers-color-scheme: dark)";

export function getStoredTheme(): ThemeMode {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (stored === "light" || stored === "dark" || stored === "system") {
      return stored;
    }
  } catch {
    // Private mode or blocked storage — fall back to the OS preference.
  }
  return "system";
}

export function systemPrefersDark(): boolean {
  return window.matchMedia(DARK_QUERY).matches;
}

export function resolveTheme(mode: ThemeMode): ResolvedTheme {
  if (mode === "system") return systemPrefersDark() ? "dark" : "light";
  return mode;
}

/** Apply the resolved theme to the document before the first paint. */
export function applyTheme(mode: ThemeMode): ResolvedTheme {
  const resolved = resolveTheme(mode);
  const root = document.documentElement;
  root.classList.toggle("dark", resolved === "dark");
  root.style.colorScheme = resolved;
  return resolved;
}

export function saveTheme(mode: ThemeMode): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, mode);
  } catch {
    // Preference simply won't persist; the UI still works.
  }
}

/** Called once from main.tsx so the shell renders in the right theme. */
export function initTheme(): void {
  applyTheme(getStoredTheme());
}
