import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import './index.css'
import Candidate from './pages/Candidate'
import Fairness from './pages/Fairness'
import Home from './pages/Home'
import Recruiter from './pages/Recruiter'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Home />} />
          <Route path="candidat" element={<Candidate />} />
          <Route path="recruteur" element={<Recruiter />} />
          <Route path="equite" element={<Fairness />} />
          <Route path="*" element={<Home />} />
        </Route>
      </Routes>
    </BrowserRouter>
  </StrictMode>,
)
