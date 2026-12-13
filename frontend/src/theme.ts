import { useEffect, useState } from "react";

export type ThemeChoice = "auto" | "light" | "dark";
const KEY = "pictoharbor-theme";

function stored(): ThemeChoice {
  try {
    const value = window.localStorage.getItem(KEY);
    return value === "light" || value === "dark" ? value : "auto";
  } catch {
    return "auto";
  }
}

/** Light, dark, or follow the device ("auto"). Remembered on this device only. */
export function useTheme(): [ThemeChoice, (choice: ThemeChoice) => void] {
  const [choice, setChoice] = useState<ThemeChoice>(stored);
  useEffect(() => {
    const root = document.documentElement;
    if (choice === "auto") root.removeAttribute("data-theme");
    else root.setAttribute("data-theme", choice);
    try {
      window.localStorage.setItem(KEY, choice);
    } catch {
      // Storage can be unavailable (private browsing); the choice still applies until reload.
    }
  }, [choice]);
  return [choice, setChoice];
}

export const NEXT_THEME: Record<ThemeChoice, ThemeChoice> = { auto: "light", light: "dark", dark: "auto" };
export const THEME_LABEL: Record<ThemeChoice, string> = {
  auto: "Theme: match device",
  light: "Theme: light",
  dark: "Theme: dark",
};
