// CEFR evidence is associated with English, with explicit requirements taking
// precedence over preferences. The model still judges the full task semantics.
const english = /\bEnglish\b|английск[а-яё]*/gi
const level = /\b[ABC][12]\b\+?/gi
const clauseBoundary = /[\/|,;.!?\n]|\s+(?:and|but|or|и|но|или)\s+/i
const bracket = /\([^()[\]]*\)|\[[^()[\]]*\]/
const annotationWords = new Set(["level", "proficiency", "minimum", "required", "уровень", "уровне", "минимум"])
const otherLanguage = /\b(?:German|French|Spanish|Italian|Portuguese|Dutch|Polish|Czech|Ukrainian|Russian|Arabic|Hindi|Chinese|Mandarin|Japanese|Korean|Turkish|Hebrew|Swedish|Danish|Norwegian|Finnish|Greek|Romanian|Hungarian|Thai|Vietnamese|Indonesian|Malay|Bengali|Urdu|Persian|Farsi|Swahili)\b|(?:немецк|французск|испанск|итальянск|португальск|нидерландск|голландск|польск|чешск|украинск|русск|арабск|китайск|японск|корейск|турецк|шведск|датск|норвежск|финск|греческ|румынск|венгерск|тайск|вьетнамск|индонезийск|малайск|бенгальск|персидск)[а-яё]*|хинди|иврит|урду|фарси|суахили/i
const soft = /\b(?:not\s+required|preferred|preferable|desired|optional|ideal(?:ly)?|nice[ -]to[ -]have)\b|желател[а-яё]*|предпочт[а-яё]*|не\s*обязател[а-яё]*|будет\s+плюсом/gi
const hard = /\b(?:required|mandatory|must|essential)\b|обязател|необходим|требуется|нужен/gi
const ranks: Record<string, number> = { A1: 1, A2: 2, B1: 3, B2: 4, C1: 5, C2: 6 }

function qualifier(text: string): "soft" | "hard" | undefined {
  const preferences = [...text.matchAll(soft)]
  const requirements = [...text.matchAll(hard)].filter(match => !preferences.some(preference =>
    match.index >= preference.index && match.index + match[0].length <= preference.index + preference[0].length))
  const found = [
    ...preferences.map(match => ({index: match.index, kind: "soft" as const})),
    ...requirements.map(match => ({index: match.index, kind: "hard" as const})),
  ].sort((a, b) => a.index - b.index)
  return found[0]?.kind
}

function isAnnotation(content: string): boolean {
  // Consume each prefix token once; avoid repeated groups whose optional
  // whitespace can backtrack exponentially on nonmatching annotations.
  const cefr = content.matchAll(level).next().value
  if (!cefr) return false
  const words = content.slice(0, cefr.index).trim().toLowerCase().split(/[\s:=–—-]+/).filter(Boolean)
  let index = 0
  while (index < words.length) {
    if (annotationWords.has(words[index])) index += 1
    else if ((words[index] === "at" && words[index + 1] === "least") ||
      (words[index] === "не" && words[index + 1] === "ниже")) index += 2
    else return false
  }
  return true
}

function scopes(text: string): {clauses: string[]; ambiguous: boolean} {
  // Only positive CEFR annotations inherit the parent language. Explicit
  // language subjects stay independent; uncertain CEFR scopes cannot vanish.
  const nested: string[] = []
  let ambiguous = false
  let match: RegExpExecArray | null
  while ((match = bracket.exec(text))) {
    const content = match[0].slice(1, -1)
    const levels = [...content.matchAll(level)]
    const foreign = otherLanguage.exec(content)
    const ownsAnnotation = isAnnotation(content) && !foreign && ![...content.matchAll(english)].length
    const qualifierOnly = new RegExp(`^(?:${soft.source}|${hard.source})$`, "i").test(content.trim())
    let replacement = " "
    if (qualifierOnly || (ownsAnnotation && levels.length === 1)) {
      replacement = content.split(clauseBoundary).join(" ")
    } else {
      const child = scopes(content)
      nested.push(...child.clauses)
      const foreignOwner = foreign && levels.length === 1 && (foreign.index < levels[0].index ||
        !content.slice(levels[0].index + levels[0][0].length, foreign.index).trim())
      const independent = [...content.matchAll(english)].length > 0 || foreignOwner
      ambiguous ||= child.ambiguous || (levels.length > 0 && !independent)
    }
    text = text.slice(0, match.index) + replacement + text.slice(match.index + match[0].length)
  }
  return {clauses: [...text.split(clauseBoundary), ...nested], ambiguous}
}

export function requiredEnglishRank(texts: string[]): number | null {
  const required: number[] = []
  const preferred: number[] = []
  let ambiguous = false
  for (const text of texts) {
    const scope = scopes(text)
    ambiguous ||= scope.ambiguous
    for (const clause of scope.clauses) {
      const languages = [...clause.matchAll(english)]
      const levels = [...clause.matchAll(level)]
      if (!languages.length || !levels.length) {
        // Unowned CEFR evidence cannot vanish behind a weaker requirement.
        ambiguous ||= levels.length > 0 && !otherLanguage.test(clause)
        continue
      }
      // One subject and one CEFR per structural unit. Distance cannot assign
      // ownership, and an ambiguous unit cannot establish a strength.
      if (languages.length !== 1 || levels.length !== 1 || otherLanguage.test(clause)) {
        ambiguous = true
        continue
      }
      const target = qualifier(clause) === "soft" ? preferred : required
      target.push(ranks[levels[0][0].slice(0, 2).toUpperCase()])
    }
  }
  if (ambiguous) return null
  if (required.length || preferred.length) return Math.max(...(required.length ? required : preferred))
  return texts.some(text => [...text.matchAll(english)].length) && texts.some(text => [...text.matchAll(level)].length) ? null : 0
}
