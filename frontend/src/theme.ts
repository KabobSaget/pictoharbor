import { useEffect, useState } from "react";

import { WORDS } from "./words";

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
/** Shown on the theme button: "Theme:" keeps the meaning plain, the pun names the choice. */
export const THEME_LABEL: Record<ThemeChoice, string> = {
  auto: `Theme: ${WORDS.themeAuto}`,
  light: `Theme: ${WORDS.themeLight}`,
  dark: `Theme: ${WORDS.themeDark}`,
};

/** A plain explanation of each choice, for tooltips. */
export const THEME_HINT: Record<ThemeChoice, string> = {
  auto: "Matches your device's light or dark setting",
  light: "Light theme",
  dark: "Dark theme",
};
