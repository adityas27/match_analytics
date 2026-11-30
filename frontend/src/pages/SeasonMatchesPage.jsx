import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Pagination, RequestState } from '../components/RequestState.jsx'
import { useApi } from '../hooks/useApi.js'

function formatDate(value) {
  if (!value) return 'DATE TBC'
  return new Intl.DateTimeFormat('en', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(`${value}T00:00:00Z`))
}

function MatchRow({ match }) {
  const status =
    match.match_status === 'available'
      ? 'FINAL SCORE'
      : match.match_status || 'MATCH'

  return (
    <Link className="match-row" to={`/matches/${match.external_id}`}>
      <div className="match-date">
        <span>{formatDate(match.match_date)}</span>
        <small>{match.match_week ? `WEEK ${match.match_week}` : 'MATCH'}</small>
      </div>
      <div className="match-teams">
        <span>{match.home_team.name}</span>
        <span>{match.away_team.name}</span>
      </div>
      <div className="match-score" aria-label="Final score">
        <span>{match.home_score ?? '-'}</span>
        <span>{match.away_score ?? '-'}</span>
      </div>
      <div className="match-competition">
        <span>{match.competition.name}</span>
        <small>{status}</small>
      </div>
      <span className="row-arrow" aria-hidden="true">→</span>
    </Link>
  )
}

function SeasonMatchesPage() {
  const { seasonId } = useParams()
  const [page, setPage] = useState(1)
  const seasonResource = useApi(`/seasons/${seasonId}/`)
  const matchesResource = useApi(`/seasons/${seasonId}/matches/?page=${page}`)
  const matches = matchesResource.data?.results || []
  const error = seasonResource.error || matchesResource.error
  const loading = seasonResource.loading || matchesResource.loading

  return (
    <main className="page-container">
      <Link className="back-link" to="/">← ALL SEASONS</Link>
      <section className="page-intro season-intro">
        <div>
          <span className="eyebrow">SEASON / {seasonId}</span>
          <h1>{seasonResource.data?.name || 'Season matches'}</h1>
          <p className="intro-copy">Match results and metadata from this campaign.</p>
        </div>
        <div className="intro-aside">
          <span className="aside-number">{seasonResource.data?.match_count ?? '--'}</span>
          <span className="aside-label">MATCHES</span>
          <span className="aside-rule" />
          <span className="aside-note">SEASON ID {seasonId}</span>
        </div>
      </section>

      <section className="content-section" aria-labelledby="matches-heading">
        <div className="section-heading">
          <div>
            <span className="eyebrow">FIXTURES & RESULTS</span>
            <h2 id="matches-heading">Matches</h2>
          </div>
          <span className="section-count">
            {matchesResource.data?.count
              ? `${matchesResource.data.count} MATCHES`
              : 'MATCH LIST'}
          </span>
        </div>
        <RequestState
          loading={loading}
          error={error}
          empty={!loading && !error && matches.length === 0}
        >
          <div className="match-list">
            {matches.map((match) => (
              <MatchRow key={match.external_id} match={match} />
            ))}
          </div>
          <Pagination
            data={matchesResource.data}
            page={page}
            onPageChange={setPage}
          />
        </RequestState>
      </section>
    </main>
  )
}

export default SeasonMatchesPage
