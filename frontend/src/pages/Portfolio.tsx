import { useState, useEffect } from 'react'
import { getProfile, getTrades, type ProfileData, type Trade } from '../api'
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts'
import { useI18n } from '../i18n'

export default function Portfolio({ userId }: { userId: number }) {
  const [profile, setProfile] = useState<ProfileData | null>(null)
  const [trades, setTrades] = useState<Trade[]>([])
  const [loading, setLoading] = useState(true)
  const { t } = useI18n()

  useEffect(() => {
    async function load() {
      try {
        const [p, tr] = await Promise.all([
          getProfile(userId),
          getTrades(userId, 50),
        ])
        setProfile(p)
        setTrades(tr.trades)
      } catch (e) {
        console.error('Failed to load portfolio', e)
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [userId])

  if (loading) return <Loading />
  if (!profile) return <ErrorMsg msg={t.portfolio.loadError} />

  // Build cumulative PnL chart data from closed trades
  const closedTrades = trades.filter(t => t.action === 'close' && t.pnl_usd !== null)
  let cumPnl = 0
  const chartData = closedTrades.reverse().map((t, i) => {
    cumPnl += t.pnl_usd || 0
    return {
      name: `#${i + 1}`,
      pnl: +cumPnl.toFixed(2),
    }
  })

  const totalPnlColor = profile.total_pnl_usd >= 0 ? '#4ade80' : '#f87171'

  return (
    <div className="p-4 space-y-4">
      {/* Header */}
      <div className="text-center">
        <h1 className="text-2xl font-bold">💼 {t.portfolio.title}</h1>
        <p className="text-gray-400 text-sm mt-1">{profile.display_name}</p>
      </div>

      {/* Balance card */}
      <div className="bg-[#16213e] rounded-2xl p-5">
        <div className="text-center">
          <p className="text-gray-400 text-sm">{t.portfolio.accountBalance}</p>
          <p className="text-3xl font-bold mt-1">${profile.account_value.toLocaleString('en', { minimumFractionDigits: 2 })}</p>
        </div>
        <div className="grid grid-cols-2 gap-4 mt-4">
          <div className="text-center">
            <p className="text-gray-400 text-xs">{t.portfolio.available}</p>
            <p className="text-lg font-semibold text-green-400">${profile.free_balance.toFixed(2)}</p>
          </div>
          <div className="text-center">
            <p className="text-gray-400 text-xs">{t.portfolio.totalPnl}</p>
            <p className="text-lg font-semibold" style={{ color: totalPnlColor }}>
              ${profile.total_pnl_usd >= 0 ? '+' : ''}{profile.total_pnl_usd.toFixed(2)}
            </p>
          </div>
        </div>
      </div>

      {/* PnL Chart */}
      {chartData.length > 1 && (
        <div className="bg-[#16213e] rounded-2xl p-4">
          <h2 className="text-sm font-semibold text-gray-300 mb-3">📈 {t.portfolio.cumulativePnl}</h2>
          <ResponsiveContainer width="100%" height={180}>
            <LineChart data={chartData}>
              <XAxis dataKey="name" tick={{ fontSize: 10, fill: '#888' }} />
              <YAxis tick={{ fontSize: 10, fill: '#888' }} />
              <Tooltip
                contentStyle={{ background: '#1a1a2e', border: '1px solid #333', borderRadius: 8 }}
                labelStyle={{ color: '#888' }}
              />
              <Line
                type="monotone"
                dataKey="pnl"
                stroke={cumPnl >= 0 ? '#4ade80' : '#f87171'}
                strokeWidth={2}
                dot={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Stats grid */}
      <div className="grid grid-cols-3 gap-3">
        <StatCard label={t.portfolio.trades} value={profile.total_trades.toString()} />
        <StatCard label={t.portfolio.winrate} value={`${profile.win_rate.toFixed(0)}%`} />
        <StatCard label={t.portfolio.positions} value={profile.open_positions_count.toString()} />
        <StatCard label={t.portfolio.strategies} value={`${profile.active_strategies}/${profile.total_strategies}`} />
        <StatCard label={t.portfolio.bestTrade} value={`${profile.best_trade_pnl_pct >= 0 ? '+' : ''}${profile.best_trade_pnl_pct.toFixed(1)}%`} color="#4ade80" />
        <StatCard label={t.portfolio.worstTrade} value={`${profile.worst_trade_pnl_pct.toFixed(1)}%`} color="#f87171" />
      </div>

      {/* Active strategies */}
      {profile.strategy_stats.length > 0 && (
        <div className="bg-[#16213e] rounded-2xl p-4">
          <h2 className="text-sm font-semibold text-gray-300 mb-3">🤖 {t.portfolio.strategiesTitle}</h2>
          <div className="space-y-3">
            {profile.strategy_stats.map(s => (
              <div key={s.strategy_id} className="flex justify-between items-center">
                <div>
                  <p className="font-medium text-sm">{s.strategy_name}</p>
                  <p className="text-xs text-gray-400">{s.asset} {s.timeframe} {s.leverage}x</p>
                </div>
                <div className="text-right">
                  <p className="text-sm font-semibold" style={{ color: s.realized_pnl_usd >= 0 ? '#4ade80' : '#f87171' }}>
                    ${s.realized_pnl_usd >= 0 ? '+' : ''}{s.realized_pnl_usd.toFixed(2)}
                  </p>
                  <p className="text-xs text-gray-400">{s.total_trades} {t.portfolio.tradesSuffix} | {s.win_rate.toFixed(0)}%</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Recent trades */}
      {trades.length > 0 && (
        <div className="bg-[#16213e] rounded-2xl p-4">
          <h2 className="text-sm font-semibold text-gray-300 mb-3">📜 {t.portfolio.recentTrades}</h2>
          <div className="space-y-2">
            {trades.slice(0, 10).map(t => (
              <div key={t.id} className="flex justify-between items-center text-sm">
                <div className="flex items-center gap-2">
                  <span>{t.action === 'open' ? '🟢' : t.pnl_usd && t.pnl_usd > 0 ? '✅' : '❌'}</span>
                  <span className="font-medium">{t.action.toUpperCase()} {t.side.toUpperCase()}</span>
                  <span className="text-gray-400">{t.asset}</span>
                </div>
                {t.pnl_usd !== null && (
                  <span style={{ color: t.pnl_usd >= 0 ? '#4ade80' : '#f87171' }}>
                    ${t.pnl_usd >= 0 ? '+' : ''}{t.pnl_usd.toFixed(2)}
                  </span>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function StatCard({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <div className="bg-[#16213e] rounded-xl p-3 text-center">
      <p className="text-xs text-gray-400">{label}</p>
      <p className="text-lg font-bold mt-0.5" style={color ? { color } : undefined}>{value}</p>
    </div>
  )
}

function Loading() {
  const { t } = useI18n()
  return (
    <div className="flex items-center justify-center min-h-[60vh]">
      <div className="text-center">
        <div className="text-4xl animate-pulse">⏳</div>
        <p className="text-gray-400 mt-2">{t.loading}</p>
      </div>
    </div>
  )
}

function ErrorMsg({ msg }: { msg: string }) {
  return (
    <div className="flex items-center justify-center min-h-[60vh]">
      <p className="text-red-400">{msg}</p>
    </div>
  )
}
