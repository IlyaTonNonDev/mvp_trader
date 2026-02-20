/**
 * API client for the backend.
 */

const BASE = '/api';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return res.json();
}

// ── Auth ──
export interface AuthResult {
  user_id: number;
  telegram_id: number;
  username: string | null;
  first_name: string | null;
}

export async function authTMA(initData: string): Promise<AuthResult> {
  return request('/auth/tma', {
    method: 'POST',
    body: JSON.stringify({ init_data: initData }),
  });
}

// ── Profile ──
export interface ProfileData {
  user_id: number;
  display_name: string;
  bio: string | null;
  total_realized_pnl_usd: number;
  total_unrealized_pnl_usd: number;
  total_pnl_usd: number;
  total_trades: number;
  winning_trades: number;
  losing_trades: number;
  win_rate: number;
  best_trade_pnl_pct: number;
  worst_trade_pnl_pct: number;
  avg_trade_pnl_pct: number;
  account_value: number;
  free_balance: number;
  open_positions_count: number;
  active_strategies: number;
  total_strategies: number;
  strategy_stats: StrategyStats[];
}

export interface StrategyStats {
  strategy_id: number;
  strategy_name: string;
  asset: string;
  timeframe: string;
  status: string;
  leverage: number;
  total_trades: number;
  realized_pnl_usd: number;
  win_rate: number;
}

export async function getProfile(userId: number): Promise<ProfileData> {
  return request(`/users/${userId}/profile`);
}

// ── Trades ──
export interface Trade {
  id: number;
  strategy_id: number | null;
  strategy_name: string | null;
  asset: string;
  side: string;
  action: string;
  size: number;
  entry_price: number | null;
  exit_price: number | null;
  pnl_usd: number | null;
  pnl_pct: number | null;
  leverage: number;
  created_at: string;
}

export async function getTrades(userId: number, limit = 20, offset = 0): Promise<{ trades: Trade[]; total: number }> {
  return request(`/users/${userId}/trades?limit=${limit}&offset=${offset}`);
}

// ── Leaderboard ──
export interface LeaderEntry {
  rank: number;
  user_id: number;
  display_name: string;
  total_pnl_usd: number;
  total_pnl_pct: number;
  trades: number;
  win_rate: number;
}

export async function getLeaderboard(limit = 10): Promise<LeaderEntry[]> {
  return request(`/leaderboard?limit=${limit}`);
}

// ── Event ──
export interface QuestItem {
  quest_id: number;
  slug: string;
  title: string;
  description: string;
  emoji: string;
  quest_type: string;
  target_value: number;
  current_value: number;
  points_reward: number;
  is_completed: boolean;
  is_repeatable: boolean;
}

export interface QuestsResponse {
  user_id: number;
  total_points: number;
  quests: QuestItem[];
}

export interface PointsEntry {
  amount: number;
  reason: string;
  description: string | null;
  created_at: string;
}

export interface PointsLeaderEntry {
  rank: number;
  user_id: number;
  display_name: string;
  total_points: number;
}

export async function getQuests(userId: number): Promise<QuestsResponse> {
  return request(`/event/quests/${userId}`);
}

export async function getPointsLeaderboard(limit = 20): Promise<PointsLeaderEntry[]> {
  return request(`/event/leaderboard?limit=${limit}`);
}
