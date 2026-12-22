// CEFR evidence is associated with English, with explicit requirements taking
// precedence over preferences. The model still judges the full task semantics.
const after = /(?:\bEnglish\b|английск[а-яё]*)[\s:(=–—-]*(?:(?:level|proficiency|at\s+least|minimum|required|of|is|на|уровне|уровень|уровня|не\s+ниже)[\s:(=–—-]*){0,6}([ABC][12])\b\+?/gi
const before = /\b([ABC][12])\b\+?[\s:()=–—-]*(?:(?:level|proficiency|of|in|уровень|по)[\s:(=–—-]*){0,4}(?:English\b|английск[а-яё]*)/gi
const soft = /\b(?:not\s+required|preferred|preferable|desired|optional|ideal(?:ly)?|nice[ -]to[ -]have)\b|желател|предпочт|не\s*обязател|будет\s+плюсом/gi
const hard = /\b(?:required|mandatory|must|essential)\b|обязател|необходим|требуется|нужен/gi
const ranks: Record<string, number> = { A1: 1, A2: 2, B1: 3, B2: 4, C1: 5, C2: 6 }

function qualifier(text: string, last = false): "soft" | "hard" | undefined {
  const preferences = [...text.matchAll(soft)]
  const requirements = [...text.matchAll(hard)].filter(match => !preferences.some(preference =>
    match.index >= preference.index && match.index + match[0].length <= preference.index + preference[0].length))
  const found = [
    ...preferences.map(match => ({index: match.index, kind: "soft" as const})),
    ...requirements.map(match => ({index: match.index, kind: "hard" as const})),
  ].sort((a, b) => a.index - b.index)
  return (last ? found.at(-1) : found[0])?.kind
}

export function requiredEnglishRank(texts: string[]): number {
  const required: number[] = []
  const preferred: number[] = []
  for (const text of texts) for (const clause of text.split(/[,;.!?\n]/)) {
    const matches = [...clause.matchAll(after), ...clause.matchAll(before)].sort((a, b) => a.index - b.index)
    matches.forEach((match, index) => {
      const end = match.index + match[0].length
      const following = clause.slice(end, matches[index + 1]?.index ?? clause.length)
      const previous = matches[index - 1]
      const preceding = clause.slice(previous ? previous.index + previous[0].length : 0, match.index)
      const kind = qualifier(following) ?? qualifier(preceding, true)
      const target = kind === "soft" ? preferred : required
      target.push(ranks[match[1].toUpperCase()])
    })
  }
  return Math.max(0, ...(required.length ? required : preferred))
}
