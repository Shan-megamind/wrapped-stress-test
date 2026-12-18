import { useMemo, useState } from 'react'
import { GROUP_ORDER, dotGroups, stippleCells, sweepDelays, type GroupKey, type Stop } from './data'
import { GlyphShape } from './Glyph'
import { GROUP_NAMES } from './groupNames'

const COLS = 20
const CELL = 16
const BLOCK_GAP = 6 // extra space after every 5 columns / rows, so tens are countable

function position(i: number) {
  const c = i % COLS
  const r = Math.floor(i / COLS)
  return {
    x: c * CELL + Math.floor(c / 5) * BLOCK_GAP + CELL / 2,
    y: r * CELL + Math.floor(r / 5) * BLOCK_GAP + CELL / 2,
  }
}

/**
 * 241 fixed positions. Each position renders all five shapes and shows the one for its current group,
 * so a change is a cross-fade in place: positions never move, and the last 55 never change.
 */
export function DotGrid({ stop, reducedMotion }: { stop: Stop; reducedMotion: boolean }) {
  const groups = useMemo(() => dotGroups(stop), [stop])
  // Delays depend on the previous stop, so keep it in state and update it during render (React's
  // "storing information from previous renders" pattern): the new delays land in the same commit.
  const [sweep, setSweep] = useState<{ key: string; id: number; groups: GroupKey[]; delays: number[]; stipple: number[] }>(
    () => ({ key: stop.key, id: 0, groups, delays: new Array(groups.length).fill(0), stipple: [] }),
  )
  if (sweep.key !== stop.key) {
    setSweep({
      key: stop.key,
      id: sweep.id + 1,
      groups,
      delays: sweepDelays(sweep.groups, groups, reducedMotion),
      stipple: stippleCells(sweep.groups, groups, reducedMotion),
    })
  }
  const current = sweep.key === stop.key
  const delays = current ? sweep.delays : new Array(groups.length).fill(0)
  const stipple = current ? sweep.stipple : []

  const n = groups.length
  const rows = Math.ceil(n / COLS)
  const width = COLS * CELL + Math.floor((COLS - 1) / 5) * BLOCK_GAP
  const height = rows * CELL + Math.floor((rows - 1) / 5) * BLOCK_GAP
  const summary = GROUP_ORDER.map((g) => `${GROUP_NAMES[g]} ${stop.groups[g]}`).join(', ')

  return (
    <svg className="dot-grid" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${n} held-out listeners: ${summary}.`}>
      <defs>
        {/* Two ordered-dither densities on a 4px tile; userSpaceOnUse keeps every cell in the same phase. */}
        <pattern id="dither-sparse" width="4" height="4" patternUnits="userSpaceOnUse">
          <rect width="1.4" height="1.4" />
        </pattern>
        <pattern id="dither-dense" width="4" height="4" patternUnits="userSpaceOnUse">
          <rect x="2" y="2" width="1.4" height="1.4" />
        </pattern>
      </defs>
      {groups.map((g, i) => {
        const { x, y } = position(i)
        const d = delays[i]
        return (
          <g key={i} transform={`translate(${x} ${y})`}>
            {GROUP_ORDER.map((shape) => (
              <GlyphShape
                key={shape}
                group={shape}
                className={shape === g ? 'dot on' : 'dot'}
                style={d ? { transitionDelay: `${d}ms` } : undefined}
              />
            ))}
          </g>
        )
      })}
      {/* The stipple front: one short flash per cell crossing the "Chose to wait" boundary, keyed by sweep so it restarts. */}
      <g className="stipple-layer" aria-hidden="true">
        {stipple.map((i) => {
          const { x, y } = position(i)
          return (
            <g key={`${sweep.id}-${i}`} className="stipple" transform={`translate(${x} ${y})`}>
              <rect className="stipple-sparse" x={-6} y={-6} width={12} height={12} style={{ animationDelay: `${delays[i]}ms` }} />
              <rect className="stipple-dense" x={-6} y={-6} width={12} height={12} style={{ animationDelay: `${delays[i]}ms` }} />
            </g>
          )
        })}
      </g>
    </svg>
  )
}
