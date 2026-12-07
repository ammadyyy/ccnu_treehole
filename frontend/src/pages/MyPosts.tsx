import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, ApiError } from '../lib/api'
import { imageUrl, maskLabel, type PostCard, type PostListResult } from '../lib/types'
import Button from '../components/ui/Button'
import ConfirmDialog from '../components/ui/ConfirmDialog'
import EmptyState from '../components/ui/EmptyState'
import Spinner from '../components/ui/Spinner'

function formatTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleString('zh-CN')
}

export default function MyPosts() {
  const [searchParams, setSearchParams] = useSearchParams()
  const maskId = searchParams.get('maskId')

  const [posts, setPosts] = useState<PostCard[]>([])
  const [cursor, setCursor] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [error, setError] = useState('')
  const [deleteTarget, setDeleteTarget] = useState<PostCard | null>(null)
  const [deleting, setDeleting] = useState(false)

  const sentinelRef = useRef<HTMLDivElement>(null)
  const loadingMoreRef = useRef(false)

  const fetchPage = useCallback(
    async (targetCursor: string | null, reset: boolean) => {
      const params = new URLSearchParams()
      if (maskId) params.set('maskId', maskId)
      if (!reset && targetCursor) params.set('cursor', targetCursor)
      const qs = params.toString()
      const res = await api.get<PostListResult>(qs ? `/me/posts?${qs}` : '/me/posts')
      setPosts((prev) => (reset ? res.posts : [...prev, ...res.posts]))
      setCursor(res.nextCursor)
    },
    [maskId],
  )

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError('')
    fetchPage(null, true)
      .catch((e: Error) => {
        if (!cancelled) setError(e instanceof ApiError ? e.message : '加载失败')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [fetchPage])

  useEffect(() => {
    if (loading || !cursor) return
    const el = sentinelRef.current
    if (!el) return
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting && !loadingMoreRef.current) {
          loadingMoreRef.current = true
          setLoadingMore(true)
          fetchPage(cursor, false)
            .catch(() => {})
            .finally(() => {
              loadingMoreRef.current = false
              setLoadingMore(false)
            })
        }
      },
      { rootMargin: '200px' },
    )
    obs.observe(el)
    return () => obs.disconnect()
  }, [loading, cursor, fetchPage])

  const onDeletePost = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    setError('')
    try {
      await api.del(`/posts/${deleteTarget.id}`)
      setPosts((prev) => prev.filter((p) => p.id !== deleteTarget.id))
      setDeleteTarget(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '删除失败')
    } finally {
      setDeleting(false)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-bold text-gray-900">我的帖子</h1>
        <Link to="/me/masks" className="text-sm text-gray-600 hover:text-gray-900">
          我的面具
        </Link>
      </div>

      {maskId && (
        <div className="flex items-center justify-between rounded-md bg-gray-100 px-3 py-2 text-xs text-gray-600">
          <span>当前仅显示指定面具的历史帖子</span>
          <button
            type="button"
            onClick={() => setSearchParams({})}
            className="text-gray-800 underline"
          >
            查看全部面具
          </button>
        </div>
      )}

      {error && <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-600">{error}</p>}

      {loading ? (
        <div className="flex justify-center py-16">
          <Spinner size={28} />
        </div>
      ) : posts.length === 0 ? (
        <EmptyState title="还没有发布过帖子" description="去写树洞发第一篇吧" />
      ) : (
        <ul className="space-y-3">
          {posts.map((p) => (
            <li key={p.id} className="rounded-lg border border-gray-200 bg-white p-4">
              <div className="flex items-start justify-between gap-3">
                <Link to={`/post/${p.id}`} className="flex-1 hover:underline">
                  <div className="text-base font-semibold text-gray-900">{p.title}</div>
                </Link>
                <Button variant="danger" onClick={() => setDeleteTarget(p)}>
                  删除
                </Button>
              </div>
              {p.thumbnail && (
                <Link to={`/post/${p.id}`} className="mt-3 block overflow-hidden rounded-md">
                  <img
                    src={imageUrl(p.thumbnail)}
                    alt={p.title}
                    loading="lazy"
                    className="max-h-48 w-full object-contain"
                  />
                </Link>
              )}
              <p className="preserve-text mt-2 text-sm text-gray-600">{p.excerpt}</p>
              <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-gray-400">
                <span>{maskLabel(p.mask.token, p.mask.status)}</span>
                {p.tags.map((t) => (
                  <span key={t} className="rounded bg-gray-100 px-1.5 py-0.5 text-gray-500">
                    {t}
                  </span>
                ))}
                <span>{p.commentCount} 回应</span>
                <span>{formatTime(p.createdAt)}</span>
              </div>
            </li>
          ))}
        </ul>
      )}

      {cursor && (
        <div ref={sentinelRef} className="flex justify-center py-4">
          {loadingMore ? <Spinner /> : null}
        </div>
      )}

      <ConfirmDialog
        open={deleteTarget !== null}
        title="删除帖子"
        message={
          deleteTarget
            ? `确定删除《${deleteTarget.title}》吗？删除后不可恢复，正文、全部回应和图片都会被彻底删除。`
            : ''
        }
        confirmText={deleting ? '删除中…' : '删除'}
        danger
        onConfirm={onDeletePost}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  )
}
