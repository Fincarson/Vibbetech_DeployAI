export type Theme = "dark" | "light";
export const THEME_KEY = "formosa-theme";

export function initialTheme(): Theme {
  try {
    return localStorage.getItem(THEME_KEY) === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme;
  document.documentElement.style.colorScheme = theme;
  document
    .querySelector('meta[name="theme-color"]')
    ?.setAttribute("content", theme === "dark" ? "#0F0F0F" : "#F9F9F9");
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch {
    /* Theme still works when storage is unavailable. */
  }
}
