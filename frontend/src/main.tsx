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

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        {/* entry: choose a space */}
        <Route index element={<Entry />} />
        {/* the project presentation */}
        <Route element={<Layout />}>
          <Route path="presentation" element={<Home />} />
          <Route path="annotation" element={<Annotation />} />
        </Route>
        {/* the two dashboards */}
        <Route element={<Dashboard role="candidat" />}>
          <Route path="candidat" element={<Candidate />} />
        </Route>
        <Route element={<Dashboard role="recruteur" />}>
          <Route path="recruteur/:tab" element={<Recruiter />} />
        </Route>
        <Route path="recruteur" element={<Navigate to="/recruteur/offre" replace />} />
        <Route path="equite" element={<Navigate to="/recruteur/equite" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  </StrictMode>,
)
