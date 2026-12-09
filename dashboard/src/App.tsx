import { NavLink, Route, Routes } from 'react-router-dom'
import CollectionStatus from './components/status/CollectionStatus'
import LinePage from './pages/lines/LinePage'
import SavedPage from './pages/saved/SavedPage'
import SearchPage from './pages/search/SearchPage'
import StationPage from './pages/stations/StationPage'
import StationsPage from './pages/stations/StationsPage'

export default function App() {
  return (
    <div className="app">
      <header className="app-header">
        <NavLink to="/" className="brand" end>
          Bahn Delay Tracker
        </NavLink>
        <nav aria-label="Main">
          <NavLink to="/" end>
            Search
          </NavLink>
          <NavLink to="/saved">Saved</NavLink>
          <NavLink to="/stations">Stations</NavLink>
        </nav>
      </header>
      <main className="app-main">
        <Routes>
          <Route path="/" element={<SearchPage />} />
          <Route path="/saved" element={<SavedPage />} />
          <Route path="/stations" element={<StationsPage />} />
          <Route path="/stations/:eva" element={<StationPage />} />
          <Route path="/lines/:line" element={<LinePage />} />
          <Route path="*" element={<p>Page not found.</p>} />
        </Routes>
      </main>
      <footer className="app-footer">
        <CollectionStatus />
        Data: <a href="https://developers.deutschebahn.com/">Deutsche Bahn Timetables API</a> (© DB
        InfraGO AG), licensed under{' '}
        <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. Delay figures are derived
        from that data. Deutsche Bahn does not endorse this project. Connection ratings are
        predictions from past delays, not a guarantee, and this site does not replace the official{' '}
        <a href="https://www.bahn.de/service/mobile/db-navigator">DB Navigator</a> app or bahn.de for
        live journey information.
      </footer>
    </div>
  )
}
