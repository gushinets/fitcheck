// Legacy/offline compatibility filter. Real OpenAI transports use structured
// English extraction and deterministic admission from english-audit.ts.
const english = /\bEnglish\b|английск[а-яё]*/gi
const level = /\b[ABC][12]\b\+?/gi
const clauseBoundary = /[\/|,;.!?\n]|\s+(?:and|but|or|и|но|или)\s+/i
const bracket = /\([^()[\]]*\)|\[[^()[\]]*\]/
const annotationWords = new Set(["level", "proficiency", "minimum", "required", "уровень", "уровне", "минимум"])
const otherLanguage = /\b(?:German|French|Spanish|Italian|Portuguese|Dutch|Polish|Czech|Ukrainian|Russian|Arabic|Hindi|Chinese|Mandarin|Japanese|Korean|Turkish|Hebrew|Swedish|Danish|Norwegian|Finnish|Greek|Romanian|Hungarian|Thai|Vietnamese|Indonesian|Malay|Bengali|Urdu|Persian|Farsi|Swahili)\b|(?:немецк|французск|испанск|итальянск|португальск|нидерландск|голландск|польск|чешск|украинск|русск|арабск|китайск|японск|корейск|турецк|шведск|датск|норвежск|финск|греческ|румынск|венгерск|тайск|вьетнамск|индонезийск|малайск|бенгальск|персидск)[а-яё]*|хинди|иврит|урду|фарси|суахили/i
const soft = /\b(?:not\s+required|preferred|preferable|desired|optional|ideal(?:ly)?|nice[ -]to[ -]have)\b|желател[а-яё]*|предпочт[а-яё]*|не\s*обязател[а-яё]*|будет\s+плюсом/gi
const hard = /\b(?:required|mandatory|must|essential)\b|обязател|необходим|требуется|нужен/gi
const ranks: Record<string, number> = { A1: 1, A2: 2, B1: 3, B2: 4, C1: 5, C2: 6 }

// Shared lexical subjects for evidence validation, independent of grade parsing.
export { otherLanguage }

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

function statements(text: string): string[] {
  const parts: string[] = []
  const stack: string[] = []
  let start = 0
  for (let index = 0; index < text.length; index++) {
    const char = text[index]
    if (char === "(" || char === "[") stack.push(char)
    else if ((char === ")" && stack.at(-1) === "(") || (char === "]" && stack.at(-1) === "[")) stack.pop()
    if (!stack.length && ".;!?\n".includes(char)) {
      parts.push(text.slice(start, index))
      start = index + 1
    }
  }
  return [...parts, text.slice(start)]
}

function foreignOwnsLevel(text: string, cefr: RegExpExecArray): boolean {
  // Mere mention of German customers does not establish German proficiency.
  let before: RegExpExecArray | undefined
  let after: RegExpExecArray | undefined
  for (const language of text.matchAll(new RegExp(otherLanguage.source, "gi"))) {
    if (language.index + language[0].length <= cefr.index) before = language
    else if (language.index >= cefr.index + cefr[0].length) {
      after = language
      break
    }
  }
  return [before, after].some(language => {
    if (!language) return false
    const bridge = language.index + language[0].length <= cefr.index
      ? text.slice(language.index + language[0].length, cefr.index)
      : text.slice(cefr.index + cefr[0].length, language.index)
    const suffix = text.slice(language.index + language[0].length).trim()
    const namedLanguage = ["for", "для", "по", "in"].includes(bridge.trim().toLowerCase()) && (!suffix || new RegExp(`^(?:${soft.source}|${hard.source})$`, "i").test(suffix))
    return isAnnotation(bridge + cefr[0]) || namedLanguage
  })
}

function englishQualifier(text: string, language: RegExpExecArray, cefr: RegExpExecArray) {
  const start = Math.min(language.index, cefr.index)
  const end = Math.max(language.index + language[0].length, cefr.index + cefr[0].length)
  const before = text.slice(0, start).split(/[–—]| - /).at(-1) ?? ""
  const after = text.slice(end).split(/[–—]| - /)[0]
  return qualifier(after) ?? qualifier(text.slice(start, end)) ?? qualifier(before, true)
}

function orphanLanguageRequirement(text: string, cefr: RegExpExecArray): boolean {
  const prefix = text.slice(0, cefr.index).trim()
  const prefixQualifier = new RegExp(`^(?:${soft.source}|${hard.source})`, "i").exec(prefix)
  const annotation = isAnnotation(text) || (prefixQualifier &&
    isAnnotation(prefix.slice(prefixQualifier[0].length) + cefr[0]))
  if (!annotation) return false
  const suffix = text.slice(cefr.index + cefr[0].length).trim()
  const purpose = ["for", "для", "speaking", "reading", "writing", "listening", "oral", "written", "устно", "письменно"].includes(suffix.split(/\s+/)[0].toLowerCase())
  return !!prefix.replace(/[:=–—-]/g, "").trim() || !suffix || purpose ||
    new RegExp(`^(?:${soft.source}|${hard.source})`, "i").test(suffix)
}

type Clause = {text: string; coordinated: boolean}

function coordinatedClauses(text: string): Clause[] {
  const clauses: Clause[] = []
  let start = 0
  let coordinated = false
  for (const boundary of text.matchAll(new RegExp(clauseBoundary.source, "gi"))) {
    clauses.push({text: text.slice(start, boundary.index), coordinated})
    coordinated = ["and", "but", "и", "но"].includes(boundary[0].trim().toLowerCase())
    start = boundary.index + boundary[0].length
  }
  return [...clauses, {text: text.slice(start), coordinated}]
}

function scopes(text: string): {clauses: Clause[]; ambiguous: boolean} {
  // Only positive CEFR annotations inherit the parent language. Explicit
  // language subjects stay independent; uncertain CEFR scopes cannot vanish.
  const nested: Clause[] = []
  let ambiguous = false
  let match: RegExpExecArray | null
  while ((match = bracket.exec(text))) {
    const content = match[0].slice(1, -1)
    const levels = [...content.matchAll(level)]
    const foreignOwner = levels.length === 1 && foreignOwnsLevel(content, levels[0])
    const ownsAnnotation = isAnnotation(content) && !foreignOwner && ![...content.matchAll(english)].length
    const qualifierOnly = new RegExp(`^(?:${soft.source}|${hard.source})$`, "i").test(content.trim())
    let replacement = " "
    if (qualifierOnly || (ownsAnnotation && levels.length === 1)) {
      replacement = " " + content.split(clauseBoundary).join(" ") + " "
    } else {
      const child = scopes(content)
      nested.push(...child.clauses)
      const independent = [...content.matchAll(english)].length > 0 || foreignOwner
      ambiguous ||= child.ambiguous || (levels.length > 0 && !independent)
    }
    text = text.slice(0, match.index) + replacement + text.slice(match.index + match[0].length)
  }
  return {clauses: [...coordinatedClauses(text), ...nested], ambiguous}
}

export function requiredEnglishRank(texts: string[]): number | null {
  const required: number[] = []
  const preferred: number[] = []
  const uncertainLevels: number[] = []
  let ambiguous = false
  for (const statement of texts.flatMap(statements)) {
    const scope = scopes(statement)
    ambiguous ||= scope.ambiguous && [...statement.matchAll(english)].length > 0
    let englishContext = false
    for (const {text: clause, coordinated} of scope.clauses) {
      if (!coordinated) englishContext = false
      const languages = [...clause.matchAll(english)]
      const levels = [...clause.matchAll(level)]
      if (!languages.length || !levels.length) {
        if (englishContext && levels.length === 1 && orphanLanguageRequirement(clause, levels[0]) && !foreignOwnsLevel(clause, levels[0])) {
          // Inherit the established subject only for a coordinated level phrase.
          const inherited = "English " + clause
          const language = [...inherited.matchAll(english)][0]
          const cefr = [...inherited.matchAll(level)][0]
          const target = englishQualifier(inherited, language, cefr) === "soft" ? preferred : required
          target.push(ranks[cefr[0].slice(0, 2).toUpperCase()])
          continue
        }
        englishContext = false
        // Unowned CEFR evidence cannot vanish behind a weaker requirement.
        for (const cefr of levels) {
          if (orphanLanguageRequirement(clause, cefr) && !foreignOwnsLevel(clause, cefr)) {
            uncertainLevels.push(ranks[cefr[0].slice(0, 2).toUpperCase()])
          }
        }
        continue
      }
      // One subject and one CEFR per structural unit. Distance cannot assign
      // ownership, and an ambiguous unit cannot establish a strength.
      if (languages.length !== 1 || levels.length !== 1 || foreignOwnsLevel(clause, levels[0])) {
        ambiguous = true
        englishContext = false
        continue
      }
      englishContext = true
      const target = englishQualifier(clause, languages[0], levels[0]) === "soft" ? preferred : required
      target.push(ranks[levels[0][0].slice(0, 2).toUpperCase()])
    }
  }
  // A lower unowned label cannot change a proven English minimum. Higher
  // linguistic hints remain uncertain instead of disappearing from the guard.
  const minimum = Math.max(0, ...(required.length ? required : preferred))
  if (ambiguous || uncertainLevels.some(rank => rank > minimum)) return null
  if (required.length || preferred.length) return Math.max(...(required.length ? required : preferred))
  return texts.some(text => [...text.matchAll(english)].length) && texts.some(text => [...text.matchAll(level)].length) ? null : 0
}
