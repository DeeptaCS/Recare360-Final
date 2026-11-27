export function HeartMark({ size = 32, className = '' }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" className={className} role="img" aria-label="ReCare 360 heart symbol">
      <path d="M24 42S6 31 6 18.5C6 12.7 10.3 9 15.2 9c3.5 0 6.6 1.9 8.8 5 2.2-3.1 5.3-5 8.8-5C37.7 9 42 12.7 42 18.5 42 31 24 42 24 42Z" fill="#1F66CC" />
      <path d="M10 24h8l3-6 5 11 3-5h9" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <HeartMark size={compact ? 28 : 34} />
      <div className="leading-tight">
        <div className="font-bold text-ink-900 text-[17px] tracking-tight">ReCare <span className="text-brand-600">360</span></div>
        {!compact && <div className="text-[10.5px] text-ink-500">Predict. Explain. Prevent. Coordinate.</div>}
      </div>
    </div>
  )
}

export function LoadingScreen({ label = 'Loading ReCare 360…' }: { label?: string }) {
  return (
    <div className="h-full min-h-[240px] flex flex-col items-center justify-center gap-3 text-ink-500" role="status" aria-live="polite">
      <svg width="56" height="56" viewBox="0 0 48 48">
        <path d="M24 42S6 31 6 18.5C6 12.7 10.3 9 15.2 9c3.5 0 6.6 1.9 8.8 5 2.2-3.1 5.3-5 8.8-5C37.7 9 42 12.7 42 18.5 42 31 24 42 24 42Z" fill="#DBEAFE" />
        <path className="pulse-line" d="M10 24h8l3-6 5 11 3-5h9" fill="none" stroke="#1F66CC" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span className="text-sm">{label}</span>
    </div>
  )
}
