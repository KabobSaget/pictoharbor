/**
 * Every punny name in PictoHarbor, in one place.
 *
 * The jokes are friendly jabs at Apple Photos and Google Photos. Each pun keeps a plain
 * word nearby (an icon, a hint or the page title) so nobody has to decode a joke to find
 * their photos.
 */
export const WORDS = {
  appTagline: "Like Apple Photos, minus the Apple. Like Google Photos, minus the Googling.",

  // Libraries (Apple has a "Camera Roll"; we have a Snow Roll)
  librariesHeading: "Libraries",
  myLibrary: "My Snow Roll",
  myLibraryHint: "Your own photos. Only you can see them.",

  // Albums (Google Photos calls them "Collections")
  albumsHeading: "Recollections",
  albumsHint: "Your albums",

  // Tag folders
  tagsHeading: "Tag, You're It",
  tagsHint: "Any tag used on two or more photos gets its own folder here.",
  tagsTab: "Tags",

  // Trash (Apple calls it "Recently Deleted")
  trash: "Recently Regretted",
  trashTab: "Regretted",
  trashBanner: "Regretted photos still use storage. Nothing is deleted unless you choose Delete forever.",
  emptyTrash: "Empty it for real",

  // Upload
  upload: "Say Cheese",
  uploadClose: "Done",

  // Search
  searchPlaceholder: "Search like it's Google (it isn't)",
  everything: "Everything",

  // One photo
  captionThis: "Caption This",
  saveCaption: "Save caption",
  saved: "Caption saved.",
  aiSuggests: "The AI suggests (tap to add)",
  locationPlaceholder: "Where was this? e.g. Maui, Hawaii",
  tagPlaceholder: "Type a tag, then press Enter",
  info: "Info",

  // Themes
  themeAuto: "Auto exposure",
  themeLight: "Daylight",
  themeDark: "Darkroom",

  // Processing
  developing: "Developing",
  stillDeveloping: "some still developing",

  // Empty states
  emptyLibrary: "No photos yet, and no “Memories” slideshow set to sad piano music. Choose Say Cheese to add some.",
  emptyTrash_: "Nothing regretted recently.",
  emptySearch: "No matches. (Google would show you an ad here.)",
  emptyTags: "No tag folders yet. Tag two photos with the same word and a folder appears.",
  emptyFolder: "No photos here yet.",

  footer: "No iCloud upsell. No Google One nag. Just the Snow family.",
} as const;
