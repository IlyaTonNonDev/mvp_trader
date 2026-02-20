import { useState, useEffect } from 'react'
import { getMarketplace, type MarketplaceItem } from '../api'
import { useI18n } from '../i18n'

export default function Marketplace() {
  const [items, setItems] = useState<MarketplaceItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const { t } = useI18n()

  useEffect(() => {
    async function load() {
      try {
        const data = await getMarketplace(20, 0)
        setItems(data.items)
        setTotal(data.total)
      } catch (e) {
        console.error('Marketplace load error', e)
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

  return (
    <div className="p-4 space-y-4">
      <div className="text-center">
        <h1 className="text-2xl font-bold">🏪 {t.marketplace.title}</h1>
        <p className="text-gray-400 text-sm mt-1">{t.marketplace.strategiesCount(total)}</p>
      </div>

      {items.length === 0 ? (
        <div className="text-center text-gray-400 py-8">
          <p className="text-4xl mb-2">📭</p>
          <p>{t.marketplace.noStrategies}</p>
        </div>
      ) : (
        <div className="space-y-3">
          {items.map(item => (
            <StrategyCard key={item.pricing_id} item={item} />
          ))}
        </div>
      )}
    </div>
  )
}

function StrategyCard({ item }: { item: MarketplaceItem }) {
  const { t } = useI18n()
  const pnlColor = item.total_pnl_pct >= 0 ? '#4ade80' : '#f87171'
  const priceLabel = item.price_stars === 0 ? '🆓 Free' : `${item.price_stars}⭐${t.marketplace.perMonth}`

  return (
    <div className="bg-[#16213e] rounded-2xl p-4">
      <div className="flex justify-between items-start">
        <div>
          <h3 className="font-semibold">{item.name}</h3>
          <p className="text-xs text-gray-400 mt-0.5">
            💎 {item.asset} | 👤 {item.creator_name}
          </p>
        </div>
        <div className="text-right">
          <span className="bg-[#6c63ff]/20 text-[#6c63ff] px-2 py-1 rounded-full text-xs font-semibold">
            {priceLabel}
          </span>
        </div>
      </div>

      {item.description && (
        <p className="text-xs text-gray-300 mt-2 line-clamp-2">{item.description}</p>
      )}

      <div className="flex justify-between mt-3 text-xs text-gray-400">
        <span style={{ color: pnlColor }}>
          P&L: {item.total_pnl_pct >= 0 ? '+' : ''}{item.total_pnl_pct.toFixed(1)}%
        </span>
        <span>WR: {item.win_rate.toFixed(0)}%</span>
        <span>{item.total_trades} {t.marketplace.trades}</span>
        <span>👥 {item.subscriber_count}</span>
      </div>
    </div>
  )
}
