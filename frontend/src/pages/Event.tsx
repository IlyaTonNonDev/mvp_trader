import { useState, useEffect } from 'react'
import { getQuests, getPointsLeaderboard, type QuestItem, type QuestsResponse, type PointsLeaderEntry } from '../api'
import { useI18n } from '../i18n'

export default function Event({ userId }: { userId: number }) {
  const [data, setData] = useState<QuestsResponse | null>(null)
  const [leaders, setLeaders] = useState<PointsLeaderEntry[]>([])
  const [tab, setTab] = useState<'quests' | 'leaderboard'>('quests')
  const [loading, setLoading] = useState(true)
  const { t } = useI18n()

  useEffect(() => {
    async function load() {
      try {
        const [questsData, lbData] = await Promise.all([
          getQuests(userId),
          getPointsLeaderboard(20),
        ])
        setData(questsData)
        setLeaders(lbData)
      } catch (e) {
        console.error('Event load error', e)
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

  const completed = data?.quests.filter(q => q.is_completed).length ?? 0
  const total = data?.quests.length ?? 0

  return (
    <div className="p-4 space-y-4">
      {/* Header */}
      <div className="text-center">
        <h1 className="text-2xl font-bold">🎉 {t.event.title}</h1>
        <p className="text-gray-400 text-sm mt-1">
          {t.event.subtitle}
        </p>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-3 gap-3">
        <div className="bg-[#16213e] rounded-xl p-3 text-center">
          <div className="text-xl font-bold text-yellow-400">
            {(data?.total_points ?? 0).toLocaleString()}
          </div>
          <div className="text-xs text-gray-400">⭐ {t.event.points}</div>
        </div>
        <div className="bg-[#16213e] rounded-xl p-3 text-center">
          <div className="text-xl font-bold text-green-400">
            {completed}/{total}
          </div>
          <div className="text-xs text-gray-400">📋 {t.event.quests}</div>
        </div>
        <div className="bg-[#16213e] rounded-xl p-3 text-center">
          <div className="text-xl font-bold text-purple-400">
            #{leaders.find(l => l.user_id === userId)?.rank ?? '—'}
          </div>
          <div className="text-xs text-gray-400">🏅 {t.event.rank}</div>
        </div>
      </div>

      {/* Tab switcher */}
      <div className="flex bg-[#16213e] rounded-xl p-1">
        <button
          onClick={() => setTab('quests')}
          className={`flex-1 py-2 rounded-lg text-sm font-medium transition-colors ${
            tab === 'quests' ? 'bg-[#6c63ff] text-white' : 'text-gray-400'
          }`}
        >
          📋 {t.event.questsTab}
        </button>
        <button
          onClick={() => setTab('leaderboard')}
          className={`flex-1 py-2 rounded-lg text-sm font-medium transition-colors ${
            tab === 'leaderboard' ? 'bg-[#6c63ff] text-white' : 'text-gray-400'
          }`}
        >
          🏆 {t.event.leaderboardTab}
        </button>
      </div>

      {/* Content */}
      {tab === 'quests' ? (
        <QuestList quests={data?.quests ?? []} />
      ) : (
        <PointsLB leaders={leaders} userId={userId} />
      )}
    </div>
  )
}

function QuestList({ quests }: { quests: QuestItem[] }) {
  return (
    <div className="space-y-2">
      {quests.map(q => (
        <QuestCard key={q.quest_id} quest={q} />
      ))}
    </div>
  )
}

function QuestCard({ quest }: { quest: QuestItem }) {
  const { t } = useI18n()
  const questsMap = t.event.questsMap as Record<string, { title: string; description: string }> | undefined
  const questText = questsMap?.[quest.slug]
  const title = questText?.title ?? quest.title
  const description = questText?.description ?? quest.description
  const progress = quest.target_value > 0
    ? Math.min(100, (quest.current_value / quest.target_value) * 100)
    : 0

  return (
    <div className={`bg-[#16213e] rounded-xl p-4 ${quest.is_completed ? 'opacity-70' : ''}`}>
      <div className="flex justify-between items-start">
        <div className="flex-1">
          <div className="flex items-center gap-2">
            <span className="text-lg">{quest.emoji}</span>
            <h3 className="font-semibold text-sm">
              {title}
              {quest.is_completed && ' ✅'}
            </h3>
          </div>
          <p className="text-xs text-gray-400 mt-1">{description}</p>
        </div>
        <div className="text-right ml-3">
          <span className="text-yellow-400 font-bold text-sm">
            {quest.points_reward > 0 ? `+${quest.points_reward}` : t.event.dynamic}
          </span>
          <div className="text-xs text-gray-500">⭐</div>
        </div>
      </div>

      {/* Progress bar */}
      {!quest.is_completed && quest.target_value > 1 && (
        <div className="mt-3">
          <div className="flex justify-between text-xs text-gray-400 mb-1">
            <span>{quest.current_value}/{quest.target_value}</span>
            <span>{Math.round(progress)}%</span>
          </div>
          <div className="h-1.5 bg-gray-700 rounded-full overflow-hidden">
            <div
              className="h-full bg-[#6c63ff] rounded-full transition-all"
              style={{ width: `${progress}%` }}
            />
          </div>
        </div>
      )}

      {quest.is_repeatable && (
        <div className="mt-2 text-xs text-purple-400">🔄 {t.event.weekly}</div>
      )}
    </div>
  )
}

function PointsLB({ leaders, userId }: { leaders: PointsLeaderEntry[]; userId: number }) {
  const { t } = useI18n()
  const medals = ['🥇', '🥈', '🥉']

  return (
    <div className="space-y-2">
      {leaders.length === 0 ? (
        <div className="text-center text-gray-400 py-8">
          <p className="text-4xl mb-2">🏆</p>
          <p>{t.event.noLeaderboardData}</p>
        </div>
      ) : (
        leaders.map(entry => {
          const isMe = entry.user_id === userId
          return (
            <div
              key={entry.user_id}
              className={`flex items-center gap-3 p-3 rounded-xl ${
                isMe ? 'bg-[#6c63ff]/20 border border-[#6c63ff]/50' : 'bg-[#16213e]'
              }`}
            >
              <div className="w-8 text-center text-lg font-bold">
                {entry.rank <= 3 ? medals[entry.rank - 1] : `#${entry.rank}`}
              </div>
              <div className="flex-1">
                <div className="font-semibold text-sm">
                  {entry.display_name}
                  {isMe && <span className="text-[#6c63ff] ml-1">{t.you}</span>}
                </div>
              </div>
              <div className="text-yellow-400 font-bold">
                {entry.total_points.toLocaleString()} ⭐
              </div>
            </div>
          )
        })
      )}
    </div>
  )
}
