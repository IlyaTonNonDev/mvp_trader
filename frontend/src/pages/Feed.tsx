import { useState, useEffect, useCallback } from 'react'
import { getFeed, createPost, toggleLike, addComment, type FeedPost } from '../api'
import { useI18n } from '../i18n'

export default function Feed({ userId }: { userId: number }) {
  const [posts, setPosts] = useState<FeedPost[]>([])
  const [_total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [newText, setNewText] = useState('')
  const [posting, setPosting] = useState(false)
  const [commentingId, setCommentingId] = useState<number | null>(null)
  const [commentText, setCommentText] = useState('')
  const { t, locale } = useI18n()

  const loadFeed = useCallback(async () => {
    try {
      const data = await getFeed(20, 0, userId)
      setPosts(data.posts)
      setTotal(data.total)
    } catch (e) {
      console.error('Feed error', e)
    } finally {
      setLoading(false)
    }
  }, [userId])

  useEffect(() => { loadFeed() }, [loadFeed])

  async function handlePost() {
    if (!newText.trim() || posting) return
    setPosting(true)
    try {
      await createPost(userId, newText.trim())
      setNewText('')
      await loadFeed()
    } catch (e) {
      console.error('Post error', e)
    } finally {
      setPosting(false)
    }
  }

  async function handleLike(postId: number) {
    try {
      const res = await toggleLike(postId, userId)
      setPosts(prev =>
        prev.map(p =>
          p.id === postId ? { ...p, likes_count: res.likes_count, viewer_liked: res.is_liked } : p
        )
      )
    } catch (e) {
      console.error('Like error', e)
    }
  }

  async function handleComment(postId: number) {
    if (!commentText.trim()) return
    try {
      await addComment(postId, userId, commentText.trim())
      setCommentText('')
      setCommentingId(null)
      await loadFeed()
    } catch (e) {
      console.error('Comment error', e)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-[60vh]">
        <div className="text-4xl animate-pulse">⏳</div>
      </div>
    )
  }

  const dateFmt = locale === 'ru' ? 'ru' : 'en'

  return (
    <div className="p-4 space-y-4">
      <h1 className="text-2xl font-bold text-center">📰 {t.feed.title}</h1>

      {/* New post */}
      <div className="bg-[#16213e] rounded-2xl p-4">
        <textarea
          value={newText}
          onChange={e => setNewText(e.target.value)}
          placeholder={t.feed.placeholder}
          className="w-full bg-[#1a1a2e] text-white rounded-xl p-3 text-sm resize-none border border-gray-700/50 focus:border-[#6c63ff] focus:outline-none"
          rows={3}
          maxLength={2000}
        />
        <div className="flex justify-between items-center mt-2">
          <span className="text-xs text-gray-500">{newText.length}/2000</span>
          <button
            onClick={handlePost}
            disabled={posting || !newText.trim()}
            className="bg-[#6c63ff] text-white px-4 py-2 rounded-xl text-sm font-semibold disabled:opacity-50 transition-opacity"
          >
            {posting ? '⏳' : `📝 ${t.feed.publish}`}
          </button>
        </div>
      </div>

      {/* Posts */}
      {posts.length === 0 ? (
        <div className="text-center text-gray-400 py-8">
          <p className="text-4xl mb-2">📭</p>
          <p>{t.feed.noPosts}</p>
        </div>
      ) : (
        <div className="space-y-3">
          {posts.map(post => (
            <div key={post.id} className="bg-[#16213e] rounded-2xl p-4">
              {/* Author + time */}
              <div className="flex justify-between items-center mb-2">
                <span className="font-semibold text-sm">👤 {post.author_name}</span>
                <span className="text-xs text-gray-500">
                  {new Date(post.created_at).toLocaleDateString(dateFmt, { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })}
                </span>
              </div>

              {/* Text */}
              <p className="text-sm whitespace-pre-wrap">{post.text}</p>

              {/* Actions */}
              <div className="flex gap-4 mt-3">
                <button
                  onClick={() => handleLike(post.id)}
                  className="flex items-center gap-1 text-sm transition-colors hover:text-red-400"
                >
                  {post.viewer_liked ? '❤️' : '🤍'} {post.likes_count}
                </button>
                <button
                  onClick={() => setCommentingId(commentingId === post.id ? null : post.id)}
                  className="flex items-center gap-1 text-sm text-gray-400 hover:text-white transition-colors"
                >
                  💬 {post.comments_count}
                </button>
              </div>

              {/* Comments */}
              {post.recent_comments.length > 0 && (
                <div className="mt-3 space-y-2 pl-3 border-l-2 border-gray-700/50">
                  {post.recent_comments.map(c => (
                    <div key={c.id} className="text-xs">
                      <span className="font-semibold">{c.author_name}</span>
                      <span className="text-gray-400 ml-1">{c.text}</span>
                    </div>
                  ))}
                </div>
              )}

              {/* Comment input */}
              {commentingId === post.id && (
                <div className="flex gap-2 mt-3">
                  <input
                    value={commentText}
                    onChange={e => setCommentText(e.target.value)}
                    placeholder={t.feed.commentPlaceholder}
                    className="flex-1 bg-[#1a1a2e] text-white rounded-lg px-3 py-2 text-sm border border-gray-700/50 focus:border-[#6c63ff] focus:outline-none"
                    maxLength={1000}
                    onKeyDown={e => e.key === 'Enter' && handleComment(post.id)}
                  />
                  <button
                    onClick={() => handleComment(post.id)}
                    className="bg-[#6c63ff] text-white px-3 py-2 rounded-lg text-sm"
                  >
                    ↑
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
