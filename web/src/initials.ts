// "Sara Sample" → "SS", "name@example.com" → "NA".
export function initials(name: string): string {
  const words = name.split("@")[0].split(/[\s._-]+/).filter(Boolean);
  // by whole characters: some are two code units, and half of one shows as a broken box
  const first = [...(words[0] ?? "?")];
  return (words.length > 1 ? first[0] + [...words[words.length - 1]][0] : first.slice(0, 2).join("")).toUpperCase();
}
