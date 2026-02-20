const en = {
  // ── Common ──
  loading: 'Loading...',
  noData: 'No data yet',
  you: '(you)',

  // ── Navigation ──
  nav: {
    portfolio: 'Portfolio',
    event: 'Event',
    profile: 'Profile',
  },

  // ── Portfolio ──
  portfolio: {
    title: 'Portfolio',
    accountBalance: 'Account Balance',
    available: 'Available',
    totalPnl: 'Total P&L',
    cumulativePnl: 'Cumulative P&L',
    trades: 'Trades',
    winrate: 'Win Rate',
    positions: 'Positions',
    strategies: 'Strategies',
    bestTrade: 'Best',
    worstTrade: 'Worst',
    strategiesTitle: 'Strategies',
    recentTrades: 'Recent Trades',
    loadError: 'Failed to load portfolio',
    tradesSuffix: 'tr.',
  },

  // ── Marketplace ──
  marketplace: {
    title: 'Marketplace',
    strategiesCount: (n: number) => `${n} strategies`,
    noStrategies: 'No strategies yet',
    trades: 'trades',
    perMonth: '/mo',
  },

  // ── Feed ──
  feed: {
    title: 'Feed',
    placeholder: "What's new? Share your market thoughts...",
    publish: 'Publish',
    noPosts: 'No posts yet. Be the first!',
    commentPlaceholder: 'Comment...',
  },

  // ── Leaderboard ──
  leaderboard: {
    title: 'Top Traders',
    subtitle: 'By Realized P&L',
    noData: 'No data yet',
    trades: 'trades',
  },

  // ── Profile ──
  profile: {
    title: 'Profile',
    realizedPnl: 'Realized P&L',
    unrealizedPnl: 'Unrealized P&L',
    winRate: 'Win Rate',
    profitable: 'Profitable',
    unprofitable: 'Losing',
    totalTrades: 'Total Trades',
    strategies: 'Strategies',
    avgTrade: 'Avg. Trade',
    openPositions: 'Open Positions',
    byStrategy: 'By Strategy',
    loadError: 'Failed to load profile',
    language: 'Language',
    tradesSuffix: 'tr.',
  },

  // ── Event ──
  event: {
    title: 'Testnet Event',
    subtitle: 'Complete quests, earn points',
    points: 'Points',
    quests: 'Quests',
    rank: 'Rank',
    questsTab: 'Quests',
    leaderboardTab: 'Leaderboard',
    noLeaderboardData: 'No data yet',
    dynamic: 'dynamic',
    weekly: 'Weekly',
    questsMap: {
      deposit_testnet: {
        title: 'Get test USDC',
        description: 'Get 1000 test USDC and top up the bot. Faucet: https://app.hyperliquid-testnet.xyz/drip',
      },
      first_strategy: {
        title: 'First strategy',
        description: 'Create your first trading strategy via /strategy',
      },
      create_3_strategies: {
        title: 'Strategist',
        description: 'Create 3 trading strategies',
      },
      create_5_strategies: {
        title: 'Strategy master',
        description: 'Create 5 trading strategies',
      },
      first_trade: {
        title: 'First trade',
        description: 'Make your first trade (strategy must be active)',
      },
      complete_10_trades: {
        title: 'Active trader',
        description: 'Complete 10 trades',
      },
      complete_50_trades: {
        title: 'Veteran trader',
        description: 'Complete 50 trades',
      },
      complete_100_trades: {
        title: 'One hundred trades',
        description: 'Complete 100 trades',
      },
      complete_250_trades: {
        title: 'Trading machine',
        description: 'Complete 250 trades',
      },
      complete_500_trades: {
        title: 'Five hundred',
        description: 'Complete 500 trades',
      },
      complete_1000_trades: {
        title: 'Legend',
        description: 'Complete 1000 trades',
      },
      optimize_strategy: {
        title: 'AI optimizer',
        description: 'Use AI optimization via /optimize',
      },
      subscribe_strategy: {
        title: 'Subscriber',
        description: 'Subscribe to a strategy in the marketplace',
      },
      subscribe_3_strategies: {
        title: 'Collector',
        description: 'Subscribe to 3 strategies in the marketplace',
      },
      publish_strategy: {
        title: 'Creator',
        description: 'Publish a strategy in the marketplace via /publish',
      },
      create_post: {
        title: 'Blogger',
        description: 'Write a post in the feed via /post',
      },
      attract_1_subscriber: {
        title: 'First subscriber',
        description: 'Get 1 subscriber to your strategy in the marketplace',
      },
      attract_5_subscribers: {
        title: 'Popular creator',
        description: 'Get 5 subscribers to your strategies in the marketplace',
      },
      attract_20_subscribers: {
        title: 'Strategy guru',
        description: 'Get 20 subscribers to your strategies in the marketplace',
      },
      invite_1_friend: {
        title: 'Invite a friend',
        description: 'Invite 1 friend (counts after they earn 99 points). /referral — your link',
      },
      invite_5_friends: {
        title: 'Ambassador',
        description: 'Invite 5 friends (each must earn 99+ points). /referral — your link',
      },
      pnl_weekly_top50: {
        title: 'Top-50 by P&L (week)',
        description: 'Finish in top-50 weekly P&L. Higher rank — more points!',
      },
    },
  },
} as const

export default en
