import { useState, useEffect } from 'react'
import { getProfile, type ProfileData } from '../api'
import { PieChart, Pie, Cell, ResponsiveContainer } from 'recharts'
import { useI18n } from '../i18n'

export default function Profile({ userId }: { userId: number }) {
  const [profile, setProfile] = useState<ProfileData | null>(null)
  const [loading, setLoading] = useState(true)
  const { t, locale, setLocale } = useI18n()

  useEffect(() => {
    async function load() {
      try {
        const p = await getProfile(userId)
        setProfile(p)
      } catch (e) {
        console.error('Profile error', e)
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [userId])

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-[60vh]">
        <div className="text-4xl animate-pulse">⏳</div>
      </div>
    )
  }

  if (!profile) {
    return <div className="text-center text-red-400 p-4">{t.profile.loadError}</div>
  }

  const winData = profile.total_trades > 0
    ? [
        { name: 'Wins', value: profile.winning_trades },
        { name: 'Losses', value: profile.losing_trades },
      ]
    : [{ name: 'Empty', value: 1 }]

  const COLORS = ['#4ade80', '#f87171', '#333']

  return (
    <div className="p-4 space-y-4">
      {/* Header */}
      <div className="text-center">
        <div className="text-5xl mb-2">👤</div>
        <h1 className="text-2xl font-bold">{profile.display_name}</h1>
        {profile.bio && <p className="text-gray-400 text-sm mt-1">{profile.bio}</p>}
      </div>

      {/* Language switcher */}
      <div className="bg-[#16213e] rounded-2xl p-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="text-lg">🌐</span>
            <span className="text-sm font-medium">{t.profile.language}</span>
          </div>
          <div className="flex bg-[#1a1a2e] rounded-lg p-0.5">
            <LangButton
              label="EN"
              active={locale === 'en'}
              onClick={() => setLocale('en')}
            />
            <LangButton
              label="RU"
              active={locale === 'ru'}
              onClick={() => setLocale('ru')}
            />
          </div>
        </div>
      </div>

      {/* P&L overview */}
      <div className="bg-[#16213e] rounded-2xl p-5">
        <div className="grid grid-cols-2 gap-4">
          <div className="text-center">
            <p className="text-gray-400 text-xs">{t.profile.realizedPnl}</p>
            <p className="text-xl font-bold" style={{ color: profile.total_realized_pnl_usd >= 0 ? '#4ade80' : '#f87171' }}>
              ${profile.total_realized_pnl_usd >= 0 ? '+' : ''}{profile.total_realized_pnl_usd.toFixed(2)}
            </p>
          </div>
          <div className="text-center">
            <p className="text-gray-400 text-xs">{t.profile.unrealizedPnl}</p>
            <p className="text-xl font-bold" style={{ color: profile.total_unrealized_pnl_usd >= 0 ? '#4ade80' : '#f87171' }}>
              ${profile.total_unrealized_pnl_usd >= 0 ? '+' : ''}{profile.total_unrealized_pnl_usd.toFixed(2)}
            </p>
          </div>
        </div>
      </div>

      {/* Win rate donut */}
      {profile.total_trades > 0 && (
        <div className="bg-[#16213e] rounded-2xl p-4">
          <h2 className="text-sm font-semibold text-gray-300 mb-2 text-center">🎯 {t.profile.winRate}</h2>
          <div className="flex items-center justify-center gap-6">
            <ResponsiveContainer width={120} height={120}>
              <PieChart>
                <Pie
                  data={winData}
                  innerRadius={35}
                  outerRadius={50}
                  dataKey="value"
                  startAngle={90}
                  endAngle={-270}
                >
                  {winData.map((_, i) => (
                    <Cell key={i} fill={COLORS[i]} />
                  ))}
                </Pie>
              </PieChart>
            </ResponsiveContainer>
            <div className="space-y-2 text-sm">
              <p><span className="text-green-400">✅</span> {t.profile.profitable}: <b>{profile.winning_trades}</b></p>
              <p><span className="text-red-400">❌</span> {t.profile.unprofitable}: <b>{profile.losing_trades}</b></p>
              <p className="text-lg font-bold">{profile.win_rate.toFixed(0)}%</p>
            </div>
          </div>
        </div>
      )}

      {/* Stats */}
      <div className="grid grid-cols-2 gap-3">
        <div className="bg-[#16213e] rounded-xl p-3 text-center">
          <p className="text-xs text-gray-400">{t.profile.totalTrades}</p>
          <p className="text-2xl font-bold">{profile.total_trades}</p>
        </div>
        <div className="bg-[#16213e] rounded-xl p-3 text-center">
          <p className="text-xs text-gray-400">{t.profile.strategies}</p>
          <p className="text-2xl font-bold">{profile.active_strategies} <span className="text-sm text-gray-400">/ {profile.total_strategies}</span></p>
        </div>
        <div className="bg-[#16213e] rounded-xl p-3 text-center">
          <p className="text-xs text-gray-400">{t.profile.avgTrade}</p>
          <p className="text-lg font-bold" style={{ color: profile.avg_trade_pnl_pct >= 0 ? '#4ade80' : '#f87171' }}>
            {profile.avg_trade_pnl_pct >= 0 ? '+' : ''}{profile.avg_trade_pnl_pct.toFixed(2)}%
          </p>
        </div>
        <div className="bg-[#16213e] rounded-xl p-3 text-center">
          <p className="text-xs text-gray-400">{t.profile.openPositions}</p>
          <p className="text-2xl font-bold">{profile.open_positions_count}</p>
        </div>
      </div>

      {/* Strategy breakdown */}
      {profile.strategy_stats.length > 0 && (
        <div className="bg-[#16213e] rounded-2xl p-4">
          <h2 className="text-sm font-semibold text-gray-300 mb-3">📊 {t.profile.byStrategy}</h2>
          <div className="space-y-3">
            {profile.strategy_stats.map(s => {
              const statusDot = s.status === 'active' ? '🟢' : s.status === 'paused' ? '⏸' : '🔴'
              return (
                <div key={s.strategy_id} className="flex justify-between items-center">
                  <div>
                    <p className="text-sm font-medium">{statusDot} {s.strategy_name}</p>
                    <p className="text-xs text-gray-400">{s.asset} {s.timeframe} {s.leverage}x | {s.total_trades} {t.profile.tradesSuffix}</p>
                  </div>
                  <p className="text-sm font-semibold" style={{ color: s.realized_pnl_usd >= 0 ? '#4ade80' : '#f87171' }}>
                    ${s.realized_pnl_usd >= 0 ? '+' : ''}{s.realized_pnl_usd.toFixed(2)}
                  </p>
                </div>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}

function LangButton({ label, active, onClick }: { label: string; active: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className={`px-4 py-1.5 rounded-md text-xs font-bold transition-all ${
        active
          ? 'bg-[#6c63ff] text-white shadow-lg'
          : 'text-gray-400 hover:text-gray-200'
      }`}
    >
      {label}
    </button>
  )
}
