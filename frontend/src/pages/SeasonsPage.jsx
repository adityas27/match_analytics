import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Pagination, RequestState } from '../components/RequestState.jsx'
import { useApi } from '../hooks/useApi.js'

function SeasonsPage() {
  const [page, setPage] = useState(1)
  const { data, error, loading } = useApi(`/seasons/?page=${page}`)
  const seasons = data?.results || []

  return (
    <main className="page-container">
      <section className="page-intro">
        <div>
          <span className="eyebrow">THE ARCHIVE / 01</span>
          <h1>Every season<br />has a story.</h1>
          <p className="intro-copy">
            Explore competitions, match results, and the moments that shaped
            each campaign.
          </p>
        </div>
        <div className="intro-aside">
          <span className="aside-number">{data?.count ?? '--'}</span>
          <span className="aside-label">SEASONS IN THE ARCHIVE</span>
          <span className="aside-rule" />
          <span className="aside-note">StatsBomb Open Data</span>
        </div>
      </section>

      <section className="content-section" aria-labelledby="seasons-heading">
        <div className="section-heading">
          <div>
            <span className="eyebrow">BROWSE BY CAMPAIGN</span>
            <h2 id="seasons-heading">Seasons</h2>
          </div>
          <span className="section-count">
            {data?.count ? `${data.count} TOTAL` : 'SEASON INDEX'}
          </span>
        </div>

        <RequestState
          loading={loading}
          error={error}
          empty={!loading && !error && seasons.length === 0}
        >
          <div className="season-grid">
            {seasons.map((season, index) => (
              <Link
                className="season-card"
                key={season.external_id}
                to={`/seasons/${season.external_id}`}
              >
                <span className="card-index">
                  {String((page - 1) * 20 + index + 1).padStart(2, '0')}
                </span>
                <div className="season-card-main">
                  <span className="card-label">SEASON {season.external_id}</span>
                  <h3>{season.name}</h3>
                  <span className="match-count">
                    {season.match_count} {season.match_count === 1 ? 'MATCH' : 'MATCHES'}
                  </span>
                </div>
                <span className="card-arrow" aria-hidden="true">↗</span>
              </Link>
            ))}
          </div>
          <Pagination data={data} page={page} onPageChange={setPage} />
        </RequestState>
      </section>
    </main>
  )
}

export default SeasonsPage
