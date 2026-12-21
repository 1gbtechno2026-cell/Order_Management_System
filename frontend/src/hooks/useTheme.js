import { useEffect, useState } from "react";

const STORAGE_KEY = "theme";

function systemPrefersDark() {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false;
}

function readStoredTheme() {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

/** Manual light/dark override for the sidebar toggle, layered on top of the OS-level
 * preference index.css already follows via @media. No stored choice -> no data-theme
 * attribute at all, so the page keeps tracking the OS setting live (including the user
 * changing it later); only an explicit toggle click pins one value, via localStorage so
 * it survives a reload. */
export function useTheme() {
  const [theme, setTheme] = useState(() => readStoredTheme() || (systemPrefersDark() ? "dark" : "light"));

  useEffect(() => {
    const stored = readStoredTheme();
    if (stored) document.documentElement.setAttribute("data-theme", stored);
  }, []);

  function toggleTheme() {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    document.documentElement.setAttribute("data-theme", next);
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // Private browsing / storage disabled - the toggle still works for this session,
      // it just won't survive a reload.
    }
  }

  return { theme, toggleTheme };
}
