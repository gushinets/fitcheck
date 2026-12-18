import type { Locale } from "@/lib/types"

export function LanguageSwitch({
  locale,
  label,
  onChange,
}: {
  locale: Locale
  label: string
  onChange: (locale: Locale) => void
}) {
  return (
    <div className="inline-flex shrink-0 rounded-full bg-secondary p-1" aria-label={label}>
      {(["ru", "en"] as const).map((option) => (
        <button
          key={option}
          type="button"
          aria-pressed={locale === option}
          onClick={() => onChange(option)}
          className={`rounded-full px-2 py-1.5 sm:px-3 text-xs font-semibold transition-colors ${
            locale === option
              ? "primary-fill"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          {option.toUpperCase()}
        </button>
      ))}
    </div>
  )
}
