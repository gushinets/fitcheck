export function LoadingState({ label }: { label: string }) {
  return (
    <section className="glass-panel mx-auto grid min-h-64 w-full max-w-3xl place-content-center justify-items-center gap-6 rounded-3xl p-6 text-center sm:min-h-96">
      <span className="brand-tile size-12 animate-pulse" aria-hidden="true">
        <span className="size-6 rounded-full border-2 border-white/40 border-t-white animate-spin" />
      </span>
      <p role="status" className="text-lg font-semibold">{label}</p>
      <div className="progress-track h-2 w-52 max-w-full overflow-hidden rounded-full" aria-hidden="true">
        <div className="progress-value loading-progress h-full rounded-full" />
      </div>
    </section>
  )
}
