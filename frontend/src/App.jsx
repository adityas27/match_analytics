import { Link, Navigate, Route, Routes } from 'react-router-dom'
import MatchDetailPage from './pages/MatchDetailPage.jsx'
import SeasonMatchesPage from './pages/SeasonMatchesPage.jsx'
import SeasonsPage from './pages/SeasonsPage.jsx'
import './App.css'

function App() {
  return (
    <div className="app-shell">
      <header className="site-header">
        <Link className="brand" to="/" aria-label="Matchday home">
          <span className="brand-mark">M</span>
          <span className="brand-copy">
            <strong>MATCHDAY</strong>
            <span>FOOTBALL INTELLIGENCE</span>
          </span>
        </Link>
        <nav aria-label="Main navigation">
          <Link to="/">Seasons</Link>
        </nav>
        <div className="header-status">
          <span className="status-dot" />
          OPEN DATA EXPLORER
        </div>
      </header>

      <Routes>
        <Route path="/" element={<SeasonsPage />} />
        <Route path="/seasons/:seasonId" element={<SeasonMatchesPage />} />
        <Route path="/matches/:matchId" element={<MatchDetailPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>

      <footer className="site-footer">
        <span>MATCHDAY / DATA EXPLORER</span>
        <span>Powered by StatsBomb Open Data</span>
      </footer>
    </div>
  )
}

export default App
