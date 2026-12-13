import type { Asset } from "./types";

/** Width ÷ height, kept within a range so very tall or very wide photos don't break a row. */
export function aspectRatio(asset: Pick<Asset, "width" | "height">): number {
  if (!asset.width || !asset.height) return 1;
  return Math.min(2.5, Math.max(0.5, asset.width / asset.height));
}

const MONTH = new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric", timeZone: "UTC" });

/** The month a photo belongs to: when it was taken, or else when it was added. */
export function monthLabel(asset: Pick<Asset, "captured_at" | "created_at">): string {
  const when = asset.captured_at ?? asset.created_at;
  const date = new Date(when.length === 19 ? `${when}Z` : when); // EXIF times have no zone
  return Number.isNaN(date.getTime()) ? "Unknown date" : MONTH.format(date);
}

export interface MonthGroup {
  label: string;
  items: { asset: Asset; index: number }[];
}

/** Groups photos by month, keeping each photo's place in the full list (for the viewer). */
export function groupByMonth(assets: Asset[]): MonthGroup[] {
  const groups: MonthGroup[] = [];
  assets.forEach((asset, index) => {
    const label = monthLabel(asset);
    const last = groups[groups.length - 1];
    if (last && last.label === label) last.items.push({ asset, index });
    else groups.push({ label, items: [{ asset, index }] });
  });
  return groups;
}
