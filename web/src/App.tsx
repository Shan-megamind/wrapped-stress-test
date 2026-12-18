import { useEffect, useState } from 'react'
import { Curve } from './Curve'
import { DotGrid } from './DotGrid'
import { GROUP_NAMES } from './groupNames'
import { LegendGlyph } from './Glyph'
import { Methodology } from './Methodology'
import { Selector } from './Selector'
import { GROUP_ORDER, leadPct, report, stops, type GroupKey, type Stop } from './data'

const GROUP_NOTES: Record<GroupKey, string> = {
  stayed: 'We called it, and that artist finished the year at #1.',
  lost: 'We called it, but another artist finished at #1.',
  waited: 'There was a clear March leader, but its lead ranked outside the calls we kept.',
  tied: 'Two or more artists were level at the end of March, so there was nothing to call.',
  no_plays: 'Nothing was logged January through March, so there was nothing to call.',
}

function usePrefersReducedMotion() {
  const query = '(prefers-reduced-motion: reduce)'
  const [reduced, setReduced] = useState(() => typeof window !== 'undefined' && window.matchMedia(query).matches)
  useEffect(() => {
    const mq = window.matchMedia(query)
    const on = () => setReduced(mq.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [])
  return reduced
}

function Num({ children }: { children: React.ReactNode }) {
  return <span className="num">{children}</span>
}

export default function App() {
  const [key, setKey] = useState<Stop['key']>('all')
  const reduced = usePrefersReducedMotion()
  const stop = stops.find((s) => s.key === key)!
  const { headline } = report
  const noCall = headline.eligible - headline.calls

  return (
    <main>
      <header className="hero">
        <div className="hero-text">
          <p className="source">Last.fm 1K · 2008 backtest</p>
          <h1>How early can you call someone’s top artist?</h1>
          <p className="answer">
            At the end of March, <Num>{headline.correct}</Num> of <Num>{headline.calls}</Num> calls held through December
            (<Num>{headline.accuracy_pct}%</Num>).
          </p>
          <p className="lede">
            A call names the artist a listener had played most from January 1 to the end of the month. It holds if that
            artist finished 2008 at #1. {noCall} of {headline.eligible} eligible listeners got no March call: no plays
            yet, or a tied lead.
          </p>
        </div>
        <Curve monthly={report.monthly} />
      </header>

      <section className="panel" aria-labelledby="panel-q">
        <p className="panel-tag">March · Held-out listeners</p>
        <h2 id="panel-q">What if we only called the clearest leads?</h2>
        <p className="panel-intro">
          Try the rule on {stop.eligible} listeners held out for testing. Choose how many March leaders to call based on
          the size of their lead.
        </p>

        <Selector stops={stops} value={key} onChange={setKey} />

        <div className="stats">
          <p className="stat">
            <span className="stat-pct num">{stop.accuracy_pct.toFixed(1)}%</span>
            <span className="stat-name">accuracy</span>
            <span className="stat-frac">
              {stop.correct} of {stop.calls} calls were correct
            </span>
          </p>
          <p className="stat">
            <span className="stat-pct num">{stop.coverage_pct.toFixed(1)}%</span>
            <span className="stat-name">coverage</span>
            <span className="stat-frac">
              {stop.calls} of {stop.eligible} listeners got a call
            </span>
          </p>
          {/* No filter at All calls, so no cutoff line; it still holds its space so the grid below never jumps. */}
          <p className={stop.key === 'all' ? 'cutoff is-empty' : 'cutoff'} aria-hidden={stop.key === 'all'}>
            Smallest lead among the calls kept: {leadPct((stop.key === 'all' ? stops[1] : stop).smallest_lead_share)} of
            that listener’s total plays through March.
          </p>
        </div>

        <div className="panel-body">
          <div className="grid-col">
            <DotGrid stop={stop} reducedMotion={reduced} />
            <p className="grid-caption">Each mark is one held-out listener, counted by group. Marks stay in place; only their group changes.</p>
          </div>

          <div className="readout">
            <ul className="legend">
              {GROUP_ORDER.map((g) => (
                <li key={g} className={`legend-row is-${g}`}>
                  <LegendGlyph group={g} />
                  <span className="legend-name">{GROUP_NAMES[g]}</span>
                  <span className="legend-count num">{stop.groups[g]}</span>
                  <span className="legend-note">{GROUP_NOTES[g]}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>

        <p className="takeaway">
          In this 2008 sample, stricter settings got a higher share of calls right and gave fewer listeners a prediction.
        </p>
        <p className="sr-only" aria-live="polite">
          {stop.label}: {stop.correct} of {stop.calls} calls correct, {stop.calls} of {stop.eligible} listeners got a call.
        </p>
      </section>

      <Methodology />
    </main>
  )
}
