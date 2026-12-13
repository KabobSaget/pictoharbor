/** Simple line icons (24×24, drawn with the current text color). Decorative: always paired with a text label. */
const PATHS = {
  photos: "M4 5h16v14H4z M4 15l4-4 4 4 3-3 5 5 M15.5 9.5a1.5 1.5 0 1 0 0-.01",
  shared: "M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M3 19c0-3 3-5 6-5s6 2 6 5 M16 11a2.5 2.5 0 1 0 0-5 M18 14c2 .5 3 2 3 5",
  album: "M4 7h16v12H4z M6 4h12 M8 11h8",
  tag: "M3 12V4h8l10 10-8 8L3 12z M7.5 8.5v.01",
  trash: "M4 7h16 M9 7V4h6v3 M6 7l1 13h10l1-13 M10 11v6 M14 11v6",
  mail: "M3 6h18v12H3z M3 7l9 6 9-6",
  signout: "M10 4H5v16h5 M15 8l4 4-4 4 M19 12H9",
  search: "M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13z M15.5 15.5L20 20",
  upload: "M12 16V4 M7 9l5-5 5 5 M4 16v4h16v-4",
  camera: "M3 8h4l2-3h6l2 3h4v11H3z M12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  close: "M6 6l12 12 M18 6L6 18",
  back: "M15 5l-7 7 7 7",
  next: "M9 5l7 7-7 7",
  info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 11v6 M12 7.5v.01",
  sun: "M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M12 2v2 M12 20v2 M4.9 4.9l1.4 1.4 M17.7 17.7l1.4 1.4 M2 12h2 M20 12h2 M4.9 19.1l1.4-1.4 M17.7 6.3l1.4-1.4",
  moon: "M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z",
  contrast: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 3v18",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name }: { name: IconName }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">
      <path d={PATHS[name]} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
