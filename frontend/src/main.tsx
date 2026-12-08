import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import Dashboard from './components/Dashboard'
import Layout from './components/Layout'
import './index.css'
import Candidate from './pages/Candidate'
import Entry from './pages/Entry'
import Home from './pages/Home'
import Annotation from './pages/Annotation'
import Recruiter from './pages/Recruiter'
import Account from './pages/Account'
import Login from './pages/Login'
import { AuthProvider, RequireRole } from './auth'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
      <Routes>
        {/* entry: choose a space */}
        <Route index element={<Entry />} />
        <Route path="connexion" element={<Login />} />
        {/* the project presentation */}
        <Route element={<Layout />}>
          <Route path="presentation" element={<Home />} />
          <Route path="annotation" element={<RequireRole roles={['recruiter', 'admin']}><Annotation /></RequireRole>} />
        </Route>
        {/* the two dashboards */}
        <Route element={<RequireRole roles={['candidate']}><Dashboard role="candidat" /></RequireRole>}>
          <Route path="candidat" element={<Candidate />} />
          <Route path="candidat/donnees" element={<Account />} />
        </Route>
        <Route element={<RequireRole roles={['recruiter']}><Dashboard role="recruteur" /></RequireRole>}>
          <Route path="recruteur/donnees" element={<Account />} />
          <Route path="recruteur/:tab" element={<Recruiter />} />
        </Route>
        <Route path="recruteur" element={<Navigate to="/recruteur/offre" replace />} />
        <Route path="equite" element={<Navigate to="/recruteur/equite" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
)
