import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from './auth'
import Layout from './components/Layout'
import { LoadingScreen } from './components/Logo'
import Login from './pages/Login'
import Overview from './pages/Overview'
import Patients from './pages/Patients'
import PatientProfile from './pages/PatientProfile'
import RiskIntelligence from './pages/RiskIntelligence'
import Worklist from './pages/Worklist'
import PatientSummary from './pages/PatientSummary'
import LikelyToReturn from './pages/LikelyToReturn'
import DischargeReadiness from './pages/DischargeReadiness'
import ClinicianReview from './pages/ClinicianReview'
import Coordination from './pages/Coordination'
import Companion from './pages/Companion'
import Analytics from './pages/Analytics'
import Settings from './pages/Settings'

export default function App() {
  const { user, loading } = useAuth()
  if (loading) return <LoadingScreen />
  if (!user) return <Routes><Route path="*" element={<Login />} /></Routes>
  const canReview = user.role !== 'coordinator'
  return (
    <Routes>
      <Route path="summary/:id" element={<PatientSummary />} />
      <Route element={<Layout />}>
        <Route index element={<Overview />} />
        <Route path="patients" element={<Patients />} />
        <Route path="patients/:id" element={<PatientProfile />} />
        <Route path="risk" element={<RiskIntelligence />} />
        <Route path="worklist" element={<Worklist />} />
        <Route path="likely-to-return" element={<LikelyToReturn />} />
        <Route path="readiness" element={<DischargeReadiness />} />
        <Route path="review" element={canReview ? <ClinicianReview /> : <Navigate to="/" />} />
        <Route path="review/:id" element={canReview ? <ClinicianReview /> : <Navigate to="/" />} />
        <Route path="coordination" element={<Coordination />} />
        <Route path="companion" element={<Companion />} />
        <Route path="analytics" element={canReview ? <Analytics /> : <Navigate to="/" />} />
        <Route path="settings" element={<Settings />} />
        <Route path="*" element={<Navigate to="/" />} />
      </Route>
    </Routes>
  )
}
