import { NavLink, Route, Routes } from 'react-router-dom'
import { ChicagoStar } from './components/ChicagoStar'
import { AnalyticsPage } from './pages/AnalyticsPage'
import { ForecastPage } from './pages/ForecastPage'

// The shared chrome (header + nav) plus the route table. Each page owns its
// own data fetching and layout — see pages/. The Forecast page's contents
// moved here from this file unchanged when the Analytics page was added.
export default function App() {
  return (
    <>
      <header className="site-header">
        <span className="wordmark">
          <ChicagoStar className="wordmark-star" />
          <span>Chicago</span>
          <span className="red">Crime</span>
        </span>
        <nav className="site-nav">
          <NavLink to="/" end>
            Forecast
          </NavLink>
          <NavLink to="/analytics">Analytics</NavLink>
        </nav>
      </header>

      <Routes>
        <Route path="/" element={<ForecastPage />} />
        <Route path="/analytics" element={<AnalyticsPage />} />
      </Routes>
    </>
  )
}
