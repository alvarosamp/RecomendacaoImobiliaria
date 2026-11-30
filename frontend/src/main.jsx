import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import App from './App'
import LandingPage from './pages/LandingPage'
import { AuthProvider, AuthContext } from './contexts/AuthContext'
import './index.css'
import './product-theme.css'

// Sem tela de login: só espera a sessão de visitante ser preparada.
function SessionGate({ children }) {
  const { loading } = React.useContext(AuthContext);
  if (loading) {
    return (
      <div className="loading" style={{height: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
        <div className="loading-spinner" />
        Abrindo a Urbia…
      </div>
    );
  }
  return children;
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/app/*" element={<SessionGate><App /></SessionGate>} />
          <Route path="*" element={<Navigate to="/app" replace />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  </React.StrictMode>
)
