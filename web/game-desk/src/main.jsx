import { createRoot } from 'react-dom/client'
import { lazy, Suspense } from 'react'
import App from './App.jsx'
import './styles.css'

const BlindReplay = lazy(() => import('./BlindReplay.jsx'))
const view = window.location.pathname === '/blind'
  ? <Suspense fallback={<p>Loading blind replay…</p>}><BlindReplay /></Suspense>
  : <App />

createRoot(document.getElementById('root')).render(view)
