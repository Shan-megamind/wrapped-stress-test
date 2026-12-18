import { useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import type { Stop } from './data'

/** Four fixed stops as a radio group, with an underline that slides to the selected stop. */
export function Selector({ stops, value, onChange }: { stops: Stop[]; value: Stop['key']; onChange: (k: Stop['key']) => void }) {
  const refs = useRef<(HTMLButtonElement | null)[]>([])
  const rail = useRef<HTMLDivElement>(null)
  const [bar, setBar] = useState({ x: 0, y: 0, w: 0 })
  const index = stops.findIndex((s) => s.key === value)

  useLayoutEffect(() => {
    const measure = () => {
      const el = refs.current[index]
      if (el) setBar({ x: el.offsetLeft, y: el.offsetTop + el.offsetHeight - 3, w: el.offsetWidth })
    }
    measure()
    const ro = new ResizeObserver(measure)
    if (rail.current) ro.observe(rail.current)
    return () => ro.disconnect()
  }, [index])

  const move = (to: number) => {
    const next = (to + stops.length) % stops.length
    onChange(stops[next].key)
    refs.current[next]?.focus()
  }

  const onKey = (e: KeyboardEvent<HTMLButtonElement>) => {
    const map: Record<string, number> = { ArrowRight: index + 1, ArrowDown: index + 1, ArrowLeft: index - 1, ArrowUp: index - 1, Home: 0, End: stops.length - 1 }
    if (e.key in map) {
      e.preventDefault()
      move(map[e.key])
    }
  }

  return (
    <div className="selector" ref={rail} role="radiogroup" aria-label="Which March calls to keep">
      {stops.map((s, i) => (
        <button
          key={s.key}
          ref={(el) => {
            refs.current[i] = el
          }}
          type="button"
          role="radio"
          aria-checked={s.key === value}
          aria-label={`${s.key === 'all' ? 'All available calls' : `${s.label} by lead size`}, ${s.calls} calls`}
          tabIndex={s.key === value ? 0 : -1}
          className={s.key === value ? 'stop is-on' : 'stop'}
          onClick={() => onChange(s.key)}
          onKeyDown={onKey}
        >
          {/* Long label on wide screens, short label on phones; the radio's accessible name is always the long one. */}
          <span className="stop-label stop-label-long">{s.key === 'all' ? 'All available calls' : `${s.label} by lead size`}</span>
          <span className="stop-label stop-label-short" aria-hidden="true">
            {s.key === 'all' ? 'All calls' : s.label}
          </span>
          <span className="stop-sub">{s.calls} calls</span>
        </button>
      ))}
      <span className="selector-bar" aria-hidden="true" style={{ transform: `translate(${bar.x}px, ${bar.y}px) scaleX(${bar.w})` }} />
    </div>
  )
}
