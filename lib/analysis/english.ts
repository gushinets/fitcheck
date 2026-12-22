// CEFR evidence is associated with English, with explicit requirements taking
// precedence over preferences. The model still judges the full task semantics.
const english = /\bEnglish\b|английск[а-яё]*/gi
const level = /\b[ABC][12]\b\+?/gi
const clauseBoundary = /[,;.!?\n]|\s+(?:and|but|or|и|но|или)\s+/i
const bracket = /\([^()]*\)|\[[^\[\]]*\]/
const annotation = /^\s*(?:(?:level|proficiency|уровень)\s*[:=]?\s*)?[ABC][12]\+?\s*$/i
const soft = /\b(?:not\s+required|preferred|preferable|desired|optional|ideal(?:ly)?|nice[ -]to[ -]have)\b|желател[а-яё]*|предпочт[а-яё]*|не\s*обязател[а-яё]*|будет\s+плюсом/gi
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

function scopes(text: string): string[] {
  // Bare CEFR annotations belong to the parent; other nested requirements
  // have their own language and preference scope.
  const nested: string[] = []
  let match: RegExpExecArray | null
  while ((match = bracket.exec(text))) {
    const content = match[0].slice(1, -1)
    const qualifierOnly = new RegExp(`^(?:${soft.source}|${hard.source})$`, "i").test(content.trim())
    const replacement = annotation.test(content) || qualifierOnly ? content : " "
    if (replacement === " ") nested.push(...scopes(content))
    text = text.slice(0, match.index) + replacement + text.slice(match.index + match[0].length)
  }
  return [...text.split(clauseBoundary), ...nested]
}

export function requiredEnglishRank(texts: string[]): number | null {
  const required: number[] = []
  const preferred: number[] = []
  for (const text of texts) for (const clause of scopes(text)) {
    const levels = [...clause.matchAll(level)]
    for (const language of clause.matchAll(english)) {
      if (!levels.length) continue
      const distance = (match: RegExpMatchArray) => Math.max(language.index! - match.index! - match[0].length, match.index! - language.index! - language[0].length, 0)
      const nearest = levels.reduce((best, candidate) => distance(candidate) < distance(best) ? candidate : best)
      const index = levels.indexOf(nearest)
      const start = Math.min(language.index, nearest.index)
      const end = Math.max(language.index + language[0].length, nearest.index + nearest[0].length)
      const following = clause.slice(end, levels[index + 1]?.index ?? clause.length)
      const previous = levels[index - 1]
      const preceding = clause.slice(previous ? previous.index + previous[0].length : 0, start)
      const kind = qualifier(following) ?? qualifier(clause.slice(start, end)) ?? qualifier(preceding, true)
      const target = kind === "soft" ? preferred : required
      target.push(ranks[nearest[0].slice(0, 2).toUpperCase()])
    }
  }
  if (required.length || preferred.length) return Math.max(...(required.length ? required : preferred))
  // An unbound English/CEFR reference cannot grant a strength.
  return texts.some(text => [...text.matchAll(english)].length) && texts.some(text => [...text.matchAll(level)].length) ? null : 0
}
