import { fmtInt, fmtPct, leadPct, monthShort, report } from './data'

const REPO_URL = 'https://github.com/Shan-megamind/wrapped-stress-test'
// Set once the article is published; the link is hidden while this is null.
const SUBSTACK_URL: string | null = null

const ci = (v: [number, number] | null) => (v ? `${v[0].toFixed(1)}–${v[1].toFixed(1)}%` : '—')

export function Methodology() {
  const { monthly, held_out: ho, model_comparison: mc, cohort, headline } = report
  const matched = mc.rows.filter((r) => r.split === 'test')
  const byTarget = (target: string, method: string) => matched.find((r) => r.keep_target === target && r.method === method)
  const boot = mc.bootstrap_logreg_minus_gap.by_keep_target

  return (
    <details className="method">
      <summary>
        <span className="method-title">How this was measured</span>
        <span className="method-hint">Monthly results, scoring rules, the held-out split, uncertainty, and the model we tried</span>
      </summary>

      <div className="method-body">
        <section>
          <h3>Scoring rules</h3>
          <ul>
            <li>Each row of the Last.fm 1K file is one logged play. Months and years use UTC.</li>
            <li>
              A listener’s year-end #1 is the artist with the most plays in 2008. If two or more artists tie for first, the
              listener is left out of scoring: {cohort.year_end_ties_excluded} of {cohort.listeners_with_plays} listeners,
              leaving {cohort.eligible} eligible.
            </li>
            <li>
              At the end of each month we count plays from January 1 and call the single artist with the most. A call holds
              if that artist is the year-end #1.
            </li>
            <li>No call is made when a listener has no plays yet, or when two or more artists tie for the lead.</li>
            <li>
              Accuracy is calls that held divided by calls made. Coverage is calls made divided by eligible listeners.
            </li>
            <li>Artists are matched by MusicBrainz ID ({cohort.mbid_share_pct}% of plays), otherwise by normalised name.</li>
          </ul>
        </section>

        <section>
          <h3>Every month, full cohort</h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Month</th>
                  <th scope="col">Eligible</th>
                  <th scope="col">Calls</th>
                  <th scope="col">Held</th>
                  <th scope="col">No call</th>
                  <th scope="col">Accuracy</th>
                  <th scope="col">95% confidence interval</th>
                </tr>
              </thead>
              <tbody>
                {monthly.map((m) => (
                  <tr key={m.month} className={m.month.endsWith('-03') ? 'is-march' : undefined}>
                    <th scope="row">{monthShort(m.month)}</th>
                    <td>{m.eligible}</td>
                    <td>{m.calls}</td>
                    <td>{m.correct}</td>
                    <td>{m.abstentions}</td>
                    <td>{fmtPct(m.accuracy_pct)}</td>
                    <td>{m.month.endsWith('-12') ? 'by construction' : ci(m.accuracy_ci95)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="note">December uses the whole year, so every December call holds by definition.</p>
        </section>

        <section>
          <h3>The held-out listeners</h3>
          <p>
            The {cohort.eligible} eligible listeners were shuffled with a fixed seed ({ho.seed}) and split by listener:{' '}
            {ho.train.listeners} for fitting and {ho.test.listeners} held out. The interactive panel uses only the held-out
            group: {ho.test.calls} March calls, {ho.test.no_plays} listeners with no plays yet and {ho.test.tied} with a
            tied lead.
          </p>
          <p>
            Each stop ranks the held-out calls by lead size, the gap between a listener’s #1 and #2 artist as a share of all
            their plays through March, and keeps a fixed share of them. The smallest leads kept were{' '}
            {ho.stops.map((s, i) => (
              <span key={s.key}>
                {leadPct(s.smallest_lead_share)} ({s.label.toLowerCase()}){i < ho.stops.length - 1 ? ', ' : '.'}
              </span>
            ))}{' '}
            These are observed cutoffs for this sample, not rules that carry over to other listeners.
          </p>
        </section>

        <section>
          <h3>How much uncertainty is there?</h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Group</th>
                  <th scope="col">Held / calls</th>
                  <th scope="col">Accuracy</th>
                  <th scope="col">95% confidence interval</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th scope="row">March, full cohort</th>
                  <td>
                    {headline.correct} / {headline.calls}
                  </td>
                  <td>{fmtPct(headline.accuracy_pct)}</td>
                  <td>{ci(headline.accuracy_ci95)}</td>
                </tr>
                {ho.stops.map((s) => (
                  <tr key={s.key}>
                    <th scope="row">Held-out, {s.label.toLowerCase()}</th>
                    <td>
                      {s.correct} / {s.calls}
                    </td>
                    <td>{fmtPct(s.accuracy_pct)}</td>
                    <td>{ci(s.accuracy_ci95)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="note">
            Wilson score intervals. In this sample, each stricter stop had higher accuracy, but neighbouring stops overlap;
            the pattern across all four is the observed result, not any single step.
          </p>
        </section>

        <section>
          <h3>A model didn’t beat the simple rule</h3>
          <p>
            We also trained a logistic regression on the fitting group using the lead size, total plays, active listening
            days, and whether the March leader also led at the end of February (with no leader and a tied leader marked
            explicitly). Kept at the same number of held-out calls, it showed no reliable gain over ranking by lead size.
          </p>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Keep</th>
                  <th scope="col">Lead size</th>
                  <th scope="col">Model</th>
                  <th scope="col">Model minus lead size, 95% interval</th>
                </tr>
              </thead>
              <tbody>
                {['25%', '50%', '75%'].map((t) => {
                  const g = byTarget(t, 'gap')
                  const l = byTarget(t, 'logreg')
                  const b = boot[t]
                  return (
                    <tr key={t}>
                      <th scope="row">{t} of calls</th>
                      <td>
                        {g?.correct_calls}/{g?.calls_made} ({fmtPct(g?.accuracy_pct)})
                      </td>
                      <td>
                        {l?.correct_calls}/{l?.calls_made} ({fmtPct(l?.accuracy_pct)})
                      </td>
                      <td>
                        {b.mean_diff_pts > 0 ? '+' : ''}
                        {b.mean_diff_pts.toFixed(1)} points ({b.ci95_pts[0].toFixed(1)} to {b.ci95_pts[1].toFixed(1)})
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <p className="note">
            Paired bootstrap over held-out listeners ({fmtInt(mc.bootstrap_logreg_minus_gap.resamples)} resamples). Ranking
            quality on held-out calls: lead size AUC {mc.test_auc.gap.toFixed(3)}, model {mc.test_auc.logreg.toFixed(3)}.
          </p>
        </section>

        <section>
          <h3>Data and code</h3>
          <p>
            Listening data: the Last.fm 1K dataset (Ò. Celma, 2010), {fmtInt(cohort.plays_2008)} plays in 2008 from{' '}
            {cohort.listeners_with_plays} listeners, {cohort.listeners_q1_and_q4} of them active in both the first and last
            quarter. It covers roughly a thousand self-selected Last.fm users and only what their players scrobbled, so
            gaps can mean a listener stopped logging, not stopped listening. Available for non-commercial use from{' '}
            <a href={report.dataset.source}>Zenodo</a>.
          </p>
          <p>
            Code, tests and reproduction steps: <a href={REPO_URL}>github.com/Shan-megamind/wrapped-stress-test</a>.
            {SUBSTACK_URL && (
              <>
                {' '}
                Full write-up: <a href={SUBSTACK_URL}>read the article</a>.
              </>
            )}
          </p>
        </section>
      </div>
    </details>
  )
}
