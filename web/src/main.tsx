import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './fonts/fonts.css'
import './index.css'
import Gate from './auth/Gate.tsx'
import DemoApp from './demo/DemoApp.tsx'
import { RECORDED } from './demo/mode.ts'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {RECORDED ? <DemoApp /> : <Gate />}
  </StrictMode>,
)
