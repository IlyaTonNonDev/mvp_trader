const ru = {
  // ── Common ──
  loading: 'Загрузка...',
  noData: 'Пока нет данных',
  you: '(вы)',

  // ── Navigation ──
  nav: {
    portfolio: 'Портфель',
    event: 'Ивент',
    profile: 'Профиль',
  },

  // ── Portfolio ──
  portfolio: {
    title: 'Портфель',
    accountBalance: 'Баланс аккаунта',
    available: 'Свободно',
    totalPnl: 'Общий P&L',
    cumulativePnl: 'Кумулятивный P&L',
    trades: 'Сделок',
    winrate: 'Винрейт',
    positions: 'Позиций',
    strategies: 'Стратегий',
    bestTrade: 'Лучшая',
    worstTrade: 'Худшая',
    strategiesTitle: 'Стратегии',
    recentTrades: 'Последние сделки',
    loadError: 'Не удалось загрузить портфель',
    tradesSuffix: 'сд.',
  },

  // ── Marketplace ──
  marketplace: {
    title: 'Маркетплейс',
    strategiesCount: (n: number) => `${n} стратегий`,
    noStrategies: 'Пока нет стратегий',
    trades: 'сделок',
    perMonth: '/мес',
  },

  // ── Feed ──
  feed: {
    title: 'Лента',
    placeholder: 'Что нового? Поделитесь мыслями о рынке...',
    publish: 'Опубликовать',
    noPosts: 'Пока нет постов. Будьте первым!',
    commentPlaceholder: 'Комментарий...',
  },

  // ── Leaderboard ──
  leaderboard: {
    title: 'Топ трейдеры',
    subtitle: 'По реализованному P&L',
    noData: 'Пока нет данных',
    trades: 'сделок',
  },

  // ── Profile ──
  profile: {
    title: 'Профиль',
    realizedPnl: 'Реализованный P&L',
    unrealizedPnl: 'Нереализованный P&L',
    winRate: 'Винрейт',
    profitable: 'Прибыльных',
    unprofitable: 'Убыточных',
    totalTrades: 'Всего сделок',
    strategies: 'Стратегий',
    avgTrade: 'Ср. сделка',
    openPositions: 'Открытых позиций',
    byStrategy: 'По стратегиям',
    loadError: 'Не удалось загрузить профиль',
    language: 'Язык',
    tradesSuffix: 'сд.',
  },

  // ── Event ──
  event: {
    title: 'Testnet Event',
    subtitle: 'Выполняй задания, зарабатывай баллы',
    points: 'Баллы',
    quests: 'Задания',
    rank: 'Рейтинг',
    questsTab: 'Задания',
    leaderboardTab: 'Рейтинг',
    noLeaderboardData: 'Пока нет данных',
    dynamic: 'динам.',
    weekly: 'Еженедельно',
    questsMap: {
      deposit_testnet: {
        title: 'Получи тестовые USDC',
        description: 'Получи 1000 тестовых USDC и пополни бота. Кран: https://app.hyperliquid-testnet.xyz/drip',
      },
      first_strategy: {
        title: 'Первая стратегия',
        description: 'Создай свою первую торговую стратегию через /strategy',
      },
      create_3_strategies: {
        title: 'Стратег',
        description: 'Создай 3 торговые стратегии',
      },
      create_5_strategies: {
        title: 'Мастер стратегий',
        description: 'Создай 5 торговых стратегий',
      },
      first_trade: {
        title: 'Первая сделка',
        description: 'Соверши первую сделку (стратегия должна быть активна)',
      },
      complete_10_trades: {
        title: 'Активный трейдер',
        description: 'Соверши 10 сделок',
      },
      complete_50_trades: {
        title: 'Трейдер-ветеран',
        description: 'Соверши 50 сделок',
      },
      complete_100_trades: {
        title: 'Сотня сделок',
        description: 'Соверши 100 сделок',
      },
      complete_250_trades: {
        title: 'Машина трейдинга',
        description: 'Соверши 250 сделок',
      },
      complete_500_trades: {
        title: 'Полтысячи',
        description: 'Соверши 500 сделок',
      },
      complete_1000_trades: {
        title: 'Легенда',
        description: 'Соверши 1000 сделок',
      },
      optimize_strategy: {
        title: 'AI-оптимизатор',
        description: 'Используй AI-оптимизацию через /optimize',
      },
      subscribe_strategy: {
        title: 'Подписчик',
        description: 'Подпишись на стратегию в маркетплейсе',
      },
      subscribe_3_strategies: {
        title: 'Коллекционер',
        description: 'Подпишись на 3 стратегии в маркетплейсе',
      },
      publish_strategy: {
        title: 'Автор',
        description: 'Опубликуй стратегию в маркетплейсе через /publish',
      },
      create_post: {
        title: 'Блогер',
        description: 'Напиши пост в ленту через /post',
      },
      attract_1_subscriber: {
        title: 'Первый подписчик',
        description: 'Получи 1 подписчика на свою стратегию в маркетплейсе',
      },
      attract_5_subscribers: {
        title: 'Популярный автор',
        description: 'Получи 5 подписчиков на свои стратегии в маркетплейсе',
      },
      attract_20_subscribers: {
        title: 'Гуру стратегий',
        description: 'Получи 20 подписчиков на свои стратегии в маркетплейсе',
      },
      invite_1_friend: {
        title: 'Пригласи друга',
        description: 'Пригласи 1 друга (засчитывается после 99 баллов у друга). Команда /referral — твоя ссылка',
      },
      invite_5_friends: {
        title: 'Амбассадор',
        description: 'Пригласи 5 друзей (каждый должен набрать 99+ баллов). Команда /referral — твоя ссылка',
      },
      pnl_weekly_top50: {
        title: 'Топ-50 по P&L (неделя)',
        description: 'Попади в топ-50 по P&L за неделю. Чем выше — тем больше баллов!',
      },
    },
  },
} as const

export default ru
