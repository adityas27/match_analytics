import { Link, useParams } from 'react-router-dom'
import { RequestState } from '../components/RequestState.jsx'
import { useApi } from '../hooks/useApi.js'

function formatDate(value) {
  if (!value) return 'Not recorded'
  return new Intl.DateTimeFormat('en', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(`${value}T00:00:00Z`))
}

function formatMinute(event) {
  if (event.minute == null) return 'Time N/A'
  return `${event.minute}${event.second ? `:${String(event.second).padStart(2, '0')}` : ''}'`
}

function MatchDetailPage() {
  const { matchId } = useParams()
  const { data: match, error, loading } = useApi(`/matches/${matchId}/`)
  const goals = match?.goals
  const scoreAvailable = match?.home_score != null && match?.away_score != null
  const statusLabel =
    match?.match_status === 'available' && scoreAvailable
      ? 'Final score'
      : match?.match_status || 'Match details'

  return (
    <main className="page-container">
      <Link
        className="back-link"
        to={match ? `/seasons/${match.season.external_id}` : '/'}
      >
        ← {match ? match.season.name.toUpperCase() : 'BACK TO SEASONS'}
      </Link>
      <RequestState loading={loading} error={error} empty={false}>
        {match && (
          <>
            <section className="match-hero">
              <div className="match-hero-meta">
                <span className="eyebrow">{match.competition.name}</span>
                <span className="hero-divider" />
                <span className="eyebrow">{match.season.name}</span>
                {match.match_week && (
                  <>
                    <span className="hero-divider" />
                    <span className="eyebrow">WEEK {match.match_week}</span>
                  </>
                )}
              </div>
              <div className="scoreboard">
                <div className="score-team">
                  <span className="team-side">HOME</span>
                  <h1>{match.home_team.name}</h1>
                  <span className="team-country">
                    {match.home_team.country_name || 'HOME TEAM'}
                  </span>
                </div>
                <div className="score-center">
                  <span className="score-numbers">
                    <span>{match.home_score ?? '-'}</span>
                    <i>:</i>
                    <span>{match.away_score ?? '-'}</span>
                  </span>
                  <span className="score-caption">{statusLabel}</span>
                </div>
                <div className="score-team score-team-away">
                  <span className="team-side">AWAY</span>
                  <h1>{match.away_team.name}</h1>
                  <span className="team-country">
                    {match.away_team.country_name || 'AWAY TEAM'}
                  </span>
                </div>
              </div>
              <div className="match-hero-footer">
                <span>{formatDate(match.match_date)}</span>
                <span>{match.kick_off || 'Kick-off not recorded'}</span>
                <span>MATCH ID {match.external_id}</span>
              </div>
            </section>

            <section className="detail-grid">
              <div className="detail-panel goals-panel">
                <div className="section-heading">
                  <div>
                    <span className="eyebrow">THE SCORELINE</span>
                    <h2>Goals overview</h2>
                  </div>
                  <span className="goal-total">{goals?.total ?? 0}</span>
                </div>
                <div className="goal-score-strip">
                  <div>
                    <span>{match.home_team.name}</span>
                    <strong>{goals?.home ?? '-'}</strong>
                  </div>
                  <div>
                    <span>{match.away_team.name}</span>
                    <strong>{goals?.away ?? '-'}</strong>
                  </div>
                </div>
                <div className="goal-timeline">
                  {goals?.events?.length ? (
                    goals.events.map((goal, index) => (
                      <div
                        className="goal-event"
                        key={`${goal.minute}-${goal.second}-${index}`}
                      >
                        <span className="goal-minute">{formatMinute(goal)}</span>
                        <span className="goal-marker" />
                        <div>
                          <strong>{goal.player || 'Unknown scorer'}</strong>
                          <span>{goal.team || 'Team not recorded'}</span>
                        </div>
                        {goal.own_goal && <span className="own-goal-tag">OWN GOAL</span>}
                      </div>
                    ))
                  ) : (
                    <p className="empty-note">
                      No goal-event details are available in the imported match
                      events.
                    </p>
                  )}
                </div>
              </div>

              <aside className="detail-panel metadata-panel">
                <span className="eyebrow">MATCH FILE</span>
                <h2>Metadata</h2>
                <dl className="metadata-list">
                  <div><dt>Competition</dt><dd>{match.competition.name}</dd></div>
                  <div><dt>Country</dt><dd>{match.competition.country_name || 'Not recorded'}</dd></div>
                  <div><dt>Season</dt><dd>{match.season.name}</dd></div>
                  <div><dt>Date</dt><dd>{formatDate(match.match_date)}</dd></div>
                  <div><dt>Kick-off</dt><dd>{match.kick_off || 'Not recorded'}</dd></div>
                  <div><dt>Match week</dt><dd>{match.match_week ?? 'Not recorded'}</dd></div>
                  <div><dt>Stage</dt><dd>{match.metadata?.competition_stage || 'Not recorded'}</dd></div>
                  <div><dt>Stadium</dt><dd>{match.metadata?.stadium || 'Not recorded'}</dd></div>
                  <div><dt>Referee</dt><dd>{match.metadata?.referee || 'Not recorded'}</dd></div>
                  <div><dt>Data status</dt><dd>{match.match_status || 'Not recorded'}</dd></div>
                  <div><dt>360 status</dt><dd>{match.match_status_360 || 'Not recorded'}</dd></div>
                </dl>
              </aside>
            </section>
          </>
        )}
      </RequestState>
    </main>
  )
}

export default MatchDetailPage
