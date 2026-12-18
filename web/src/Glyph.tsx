import type { CSSProperties } from 'react'
import type { GroupKey } from './data'

/** One shape per group so the grid reads without colour: circle, diamond, ring, square, dash. */
export function GlyphShape({ group, className, style }: { group: GroupKey; className?: string; style?: CSSProperties }) {
  const cls = `g-${group}${className ? ` ${className}` : ''}`
  switch (group) {
    case 'stayed':
      return <circle className={cls} style={style} r={5.4} />
    case 'lost':
      return <path className={cls} style={style} d="M0 -6.2 L6.2 0 L0 6.2 L-6.2 0 Z" />
    case 'waited':
      return <circle className={cls} style={style} r={4.5} />
    case 'tied':
      return <rect className={cls} style={style} x={-3.8} y={-3.8} width={7.6} height={7.6} />
    case 'no_plays':
      return <rect className={cls} style={style} x={-4.2} y={-1.2} width={8.4} height={2.4} rx={1.2} />
  }
}

export function LegendGlyph({ group }: { group: GroupKey }) {
  return (
    <svg className="legend-glyph" viewBox="-8 -8 16 16" width="16" height="16" aria-hidden="true">
      <GlyphShape group={group} />
    </svg>
  )
}
