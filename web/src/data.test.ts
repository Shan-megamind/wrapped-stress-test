import { describe, expect, it } from 'vitest'
import { DOT_FADE_MS, MAX_STAGGER_MS, STIPPLE_MS, TRANSITION_MS, dotGroups, report, stippleCells, stops, sweepDelays } from './data'

describe('report aggregates', () => {
  it('headline matches the full-cohort March backtest', () => {
    expect(report.schema_version).toBe(1)
    expect(report.headline).toMatchObject({ correct: 265, calls: 601, eligible: 802, accuracy_pct: 44.1 })
    expect(report.monthly).toHaveLength(12)
    expect(report.monthly[11].accuracy_pct).toBe(100)
  })

  it('has the four agreed stops with the expected counts', () => {
    const got = stops.map((s) => [s.key, s.correct, s.calls, s.eligible, s.groups.stayed, s.groups.lost, s.groups.waited, s.groups.tied, s.groups.no_plays])
    expect(got).toEqual([
      ['all', 86, 186, 241, 86, 100, 0, 6, 49],
      ['top75', 71, 140, 241, 71, 69, 46, 6, 49],
      ['top50', 53, 93, 241, 53, 40, 93, 6, 49],
      ['top25', 30, 46, 241, 30, 16, 140, 6, 49],
    ])
    expect(stops.map((s) => [s.accuracy_pct, s.coverage_pct])).toEqual([
      [46.2, 77.2],
      [50.7, 58.1],
      [57.0, 38.6],
      [65.2, 19.1],
    ])
  })

  it('accuracy and coverage equal the fractions shown', () => {
    for (const s of stops) {
      expect(s.accuracy_pct).toBeCloseTo((100 * s.correct) / s.calls, 1)
      expect(s.coverage_pct).toBeCloseTo((100 * s.calls) / s.eligible, 1)
      expect(s.calls + s.groups.waited).toBe(s.available_calls)
    }
  })
})

describe('dot grid', () => {
  it('renders exactly 241 positions and keeps the last 55 anchored', () => {
    const all = stops.map(dotGroups)
    for (const g of all) expect(g).toHaveLength(241)
    const tail = all.map((g) => g.slice(186).join(','))
    expect(new Set(tail).size).toBe(1)
    expect(all[0].slice(186, 192).every((g) => g === 'tied')).toBe(true)
    expect(all[0].slice(192).every((g) => g === 'no_plays')).toBe(true)
  })

  it('only changing positions get a delay, and the whole change fits the 400 ms budget', () => {
    expect(DOT_FADE_MS + MAX_STAGGER_MS).toBeLessThanOrEqual(TRANSITION_MS)
    expect(TRANSITION_MS).toBeLessThanOrEqual(400)
    for (const a of stops) {
      for (const b of stops) {
        const pa = dotGroups(a)
        const pb = dotGroups(b)
        const d = sweepDelays(pa, pb, false)
        expect(Math.max(...d) + DOT_FADE_MS).toBeLessThanOrEqual(TRANSITION_MS)
        d.forEach((v, i) => {
          if (pa[i] === pb[i]) expect(v).toBe(0)
        })
        expect(d.slice(186).every((v) => v === 0)).toBe(true)
      }
    }
  })

  it('stipple only marks cells crossing the Chose to wait boundary and ends within 400 ms', () => {
    for (const a of stops) {
      for (const b of stops) {
        const pa = dotGroups(a)
        const pb = dotGroups(b)
        const d = sweepDelays(pa, pb, false)
        const cells = stippleCells(pa, pb, false)
        const expected = pa.flatMap((g, i) => (g !== pb[i] && (g === 'waited' || pb[i] === 'waited') ? [i] : []))
        expect(cells).toEqual(expected)
        expect(cells.every((i) => i < 186)).toBe(true)
        for (const i of cells) expect(d[i] + STIPPLE_MS).toBeLessThanOrEqual(TRANSITION_MS)
      }
    }
    // All -> Top 25%: 140 calls move into Chose to wait, so 140 cells flash.
    expect(stippleCells(dotGroups(stops[0]), dotGroups(stops[3]), false)).toHaveLength(140)
  })

  it('reduced motion removes every delay and every stipple flash', () => {
    const d = sweepDelays(dotGroups(stops[0]), dotGroups(stops[3]), true)
    expect(d.every((v) => v === 0)).toBe(true)
    expect(stippleCells(dotGroups(stops[0]), dotGroups(stops[3]), true)).toEqual([])
  })
})
