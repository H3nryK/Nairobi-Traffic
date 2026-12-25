import { useSyncExternalStore } from "react";

type Colour = [red: number, green: number, blue: number];

// The dot colours stay apart for colour-blind people too, on the light map and the dark one.
// styles.css has the same colours for the key under the maps.
export const THEMES = {
  light: {
    map: "https://tiles.openfreemap.org/styles/positron",
    ink: "#191919",
    paper: "#ffffff",
    dots: [[37, 125, 224], [242, 166, 0], [220, 60, 61], [25, 25, 25]] as Colour[],
    rim: [255, 255, 255] as Colour,
  },
  dark: {
    map: "https://tiles.openfreemap.org/styles/dark",
    ink: "#efefef",
    paper: "#191919",
    dots: [[51, 140, 237], [210, 142, 5], [220, 60, 61], [239, 239, 239]] as Colour[],
    rim: [25, 25, 25] as Colour,
  },
};
export type Theme = (typeof THEMES)[keyof typeof THEMES];

const dark = matchMedia("(prefers-color-scheme: dark)");
const watch = (changed: () => void) => {
  dark.addEventListener("change", changed);
  return () => dark.removeEventListener("change", changed);
};

/** Follows the light or dark setting of the computer. */
export const useTheme = (): Theme => THEMES[useSyncExternalStore(watch, () => dark.matches) ? "dark" : "light"];
