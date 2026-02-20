import { useState, useEffect } from 'react'
import { getLeaderboard, type LeaderEntry } from '../api'
import { useI18n } from '../i18n'

export default function Leaderboard() {
  const [leaders, setLeaders] = useState<LeaderEntry[]>([])
  const [loading, setLoading] = useState(true)
  const { t } = useI18n()

  useEffect(() => {
    async function load() {
      try {
        const data = await getLeaderboard(20)
        setLeaders(data)
      } catch (e) {
        console.error('Leaderboard error', e)
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [])

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-[60vh]">
        <div className="text-4xl animate-pulse">⏳</div>
      </div>
    )
  }

  const medals = ['🥇', '🥈', '🥉']

  return (
    <div className="p-4 space-y-4">
      <div className="text-center">
        <h1 className="text-2xl font-bold">🏆 {t.leaderboard.title}</h1>
        <p className="text-gray-400 text-sm mt-1">{t.leaderboard.subtitle}</p>
      </div>

      {leaders.length === 0 ? (
        <div className="text-center text-gray-400 py-8">
          <p className="text-4xl mb-2">📊</p>
          <p>{t.leaderboard.noData}</p>
        </div>
      ) : (
        <div className="space-y-3">
          {leaders.map(l => {
            const medal = l.rank <= 3 ? medals[l.rank - 1] : `#${l.rank}`
            const pnlColor = l.total_pnl_usd >= 0 ? '#4ade80' : '#f87171'
            const isTop3 = l.rank <= 3

            return (
              <div
                key={l.user_id}
                className={`rounded-2xl p-4 ${isTop3 ? 'bg-gradient-to-r from-[#16213e] to-[#1a1a3e]' : 'bg-[#16213e]'}`}
              >
                <div className="flex items-center gap-3">
                  <span className={`text-2xl ${isTop3 ? '' : 'text-gray-500 text-lg'}`}>{medal}</span>
                  <div className="flex-1">
                    <p className="font-semibold">{l.display_name}</p>
                    <p className="text-xs text-gray-400">{l.trades} {t.leaderboard.trades} | WR: {l.win_rate.toFixed(0)}%</p>
                  </div>
                  <div className="text-right">
                    <p className="font-bold" style={{ color: pnlColor }}>
                      ${l.total_pnl_usd >= 0 ? '+' : ''}{l.total_pnl_usd.toFixed(2)}
                    </p>
                    <p className="text-xs" style={{ color: pnlColor }}>
                      {l.total_pnl_pct >= 0 ? '+' : ''}{l.total_pnl_pct.toFixed(1)}%
                    </p>
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
