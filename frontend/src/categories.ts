/** How each photo category looks on its tile. Names match the API's DEFAULT_CATEGORIES. */
export interface CategoryLook {
  emoji: string;
  color: string;
  hint: string;
}

const LOOKS: Record<string, CategoryLook> = {
  People: { emoji: "👨‍👩‍👧", color: "var(--coral)", hint: "Family, friends and portraits" },
  Cats: { emoji: "🐱", color: "var(--gold)", hint: "Whiskers and naps" },
  Dogs: { emoji: "🐶", color: "var(--gold)", hint: "Good boys and good girls" },
  "Other animals": { emoji: "🐾", color: "var(--teal)", hint: "Birds, fish, horses and more" },
  "Cars & vehicles": { emoji: "🚗", color: "var(--blue)", hint: "Cars, bikes, boats and planes" },
  Nature: { emoji: "🌳", color: "var(--teal)", hint: "Trees, flowers, sky and sea" },
  "Places & travel": { emoji: "🗺️", color: "var(--blue)", hint: "Trips, buildings and views" },
  "Parties & holidays": { emoji: "🎉", color: "var(--coral)", hint: "Birthdays, holidays, get-togethers" },
  "Sports & games": { emoji: "⚽", color: "var(--teal)", hint: "Games, races and practice" },
  Food: { emoji: "🍰", color: "var(--gold)", hint: "Meals, treats and recipes" },
  "Home & things": { emoji: "🏠", color: "var(--lav)", hint: "Around the house" },
  "Art & crafts": { emoji: "🎨", color: "var(--lav)", hint: "Drawings, paintings and projects" },
  "Documents & screenshots": { emoji: "📄", color: "var(--lav)", hint: "Papers, notes and screens" },
  "Everything else": { emoji: "✨", color: "var(--coral)", hint: "Photos that don't fit elsewhere" },
};

const FALLBACK: CategoryLook = { emoji: "🖼️", color: "var(--lav)", hint: "" };

export function categoryLook(name: string | null | undefined): CategoryLook {
  return (name && LOOKS[name]) || FALLBACK;
}
