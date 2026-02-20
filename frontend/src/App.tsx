import { useState, useEffect } from 'react'
import { Routes, Route, NavLink } from 'react-router-dom'
import { useI18n } from './i18n'
import Portfolio from './pages/Portfolio'
import Profile from './pages/Profile'
import Leaderboard from './pages/Leaderboard'
import Event from './pages/Event'

export default function App() {
  const [userId, setUserId] = useState<number | null>(null)
  const { t } = useI18n()

  useEffect(() => {
    // Try to get user from TMA initData or fallback to demo
    try {
      const tg = (window as any).Telegram?.WebApp
      if (tg) {
        tg.ready()
        tg.expand()
        // For now, extract user_id from initDataUnsafe
        const tgUser = tg.initDataUnsafe?.user
        if (tgUser?.id) {
          // In production: validate initData on backend first
          // For now just use user_id = 1 (matches our test user)
          setUserId(1)
          return
        }
      }
    } catch {}
    // Fallback for development
    setUserId(1)
  }, [])

  if (!userId) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="text-center">
          <div className="text-4xl mb-4">⏳</div>
          <p className="text-gray-400">{t.loading}</p>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen pb-20">
      {/* Content */}
      <Routes>
        <Route path="/" element={<Portfolio userId={userId} />} />
        <Route path="/event" element={<Event userId={userId} />} />
        <Route path="/leaderboard" element={<Leaderboard />} />
        <Route path="/profile" element={<Profile userId={userId} />} />
      </Routes>

      {/* Bottom navigation */}
      <nav className="fixed bottom-0 left-0 right-0 bg-[#16213e] border-t border-gray-700/50 flex justify-around py-2 px-1 z-50">
        <NavItem to="/" icon="💼" label={t.nav.portfolio} />
        <NavItem to="/event" icon="🎉" label={t.nav.event} />
        <NavItem to="/profile" icon="👤" label={t.nav.profile} />
      </nav>
    </div>
  )
}

function NavItem({ to, icon, label }: { to: string; icon: string; label: string }) {
  return (
    <NavLink
      to={to}
      className={({ isActive }) =>
        `flex flex-col items-center gap-0.5 px-2 py-1 rounded-lg text-xs transition-colors ${
          isActive ? 'text-[#6c63ff]' : 'text-gray-400 hover:text-gray-200'
        }`
      }
    >
      <span className="text-lg">{icon}</span>
      <span>{label}</span>
    </NavLink>
  )
}
