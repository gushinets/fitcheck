import { useId } from "react"

export function ScoreGauge({ score, threshold, low, label }: {
  score: number
  threshold?: number
  low: boolean
  label: string
}) {
  const gradientId = useId()
  return (
    <div className="score-gauge" data-low={low} aria-label={label}>
      <svg viewBox="0 0 200 200" aria-hidden="true">
        <defs>
          <linearGradient id={gradientId} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop className="score-gradient-start" offset="0%" />
            <stop className="score-gradient-end" offset="100%" />
          </linearGradient>
        </defs>
        <circle className="score-track" cx="100" cy="100" r="85" fill="none" strokeWidth="12" />
        <circle cx="100" cy="100" r="85" fill="none" stroke={`url(#${gradientId})`} strokeWidth="12" pathLength="100" strokeDasharray={`${score} 100`} strokeLinecap="round" transform="rotate(-90 100 100)" visibility={score === 0 ? "hidden" : "visible"} />
        {threshold !== undefined ? <line className="score-marker" x1="100" x2="100" y1="3" y2="27" strokeWidth="3" strokeLinecap="round" transform={`rotate(${threshold * 3.6} 100 100)`} /> : null}
      </svg>
      <div className="absolute inset-0 grid place-content-center text-center">
        <div className="text-[54px] font-semibold leading-none tracking-tight tabular-nums">{score}</div>
        <div className="mt-1 text-sm text-muted-foreground">/ 100</div>
      </div>
    </div>
  )
}
