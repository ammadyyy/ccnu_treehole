import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, ApiError } from '../../lib/api'
import { maskLabel } from '../../lib/types'
import Button from '../../components/ui/Button'
import EmptyState from '../../components/ui/EmptyState'
import Modal from '../../components/ui/Modal'
import Spinner from '../../components/ui/Spinner'

interface AdminContentPost {
  id: number
  title: string
  body: string
  tags: string[]
  mask: { token: string; status: string; deleted?: boolean }
  commentCount: number
  deletedMaskHit: 'author' | 'comment' | 'both' | null
  createdAt: string
}

function formatTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleString('zh-CN')
}

export default function AdminContent() {
  const [qInput, setQInput] = useState('')
  const [q, setQ] = useState('')
  const [filter, setFilter] = useState('all')
  const [deletedMask, setDeletedMask] = useState(false)
  const [range, setRange] = useState('all')

  const [posts, setPosts] = useState<AdminContentPost[]>([])
  const [cursor, setCursor] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [error, setError] = useState('')

  const [deleteTarget, setDeleteTarget] = useState<AdminContentPost | null>(null)
  const [reason, setReason] = useState('')
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [opError, setOpError] = useState('')
  const [busy, setBusy] = useState(false)

  const sentinelRef = useRef<HTMLDivElement>(null)
  const loadingMoreRef = useRef(false)

  const fetchPage = useCallback(
    async (targetCursor: string | null, reset: boolean) => {
      const params = new URLSearchParams()
      if (q) params.set('q', q)
      if (filter !== 'all') params.set('filter', filter)
      if (deletedMask) params.set('deletedMask', 'true')
      if (range !== 'all') params.set('range', range)
      if (!reset && targetCursor) params.set('cursor', targetCursor)

      const res = await api.get<{ posts: AdminContentPost[]; nextCursor: string | null }>(
        `/admin/content?${params.toString()}`,
      )
      setPosts((prev) => (reset ? res.posts : [...prev, ...res.posts]))
      setCursor(res.nextCursor)
    },
    [q, filter, deletedMask, range],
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

  const openDelete = (post: AdminContentPost) => {
    setDeleteTarget(post)
    setReason('')
    setOpError('')
    setConfirmOpen(false)
  }

  const onNextConfirm = () => {
    if (reason.trim().length < 10) {
      setOpError('请填写至少 10 字的删除理由')
      return
    }
    setOpError('')
    setConfirmOpen(true)
  }

  const doDelete = async () => {
    if (!deleteTarget) return
    setBusy(true)
    setOpError('')
    try {
      await api.post(`/admin/content/${deleteTarget.id}/delete`, { reason: reason.trim() })
      setPosts((prev) => prev.filter((p) => p.id !== deleteTarget.id))
      setConfirmOpen(false)
      setDeleteTarget(null)
    } catch (e) {
      setOpError(e instanceof ApiError ? e.message : '删除失败')
    } finally {
      setBusy(false)
    }
  }

  const onSearch = (e: FormEvent) => {
    e.preventDefault()
    setQ(qInput.trim())
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-bold text-gray-900">内容管理</h1>
        <Link to="/admin" className="text-sm text-gray-600 hover:text-gray-900">
          返回后台
        </Link>
      </div>

      <form onSubmit={onSearch} className="flex gap-2">
        <input
          type="text"
          value={qInput}
          onChange={(e) => setQInput(e.target.value)}
          placeholder="搜索帖子标题或正文…"
          className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-gray-500 focus:outline-none"
        />
        <Button type="submit">搜索</Button>
      </form>

      <div className="flex flex-wrap items-center gap-3 text-sm">
        <select
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          className="rounded-md border border-gray-300 px-3 py-1.5"
        >
          <option value="all">全部帖子</option>
          <option value="posts_only">仅看 0 回应</option>
          <option value="with_comments">仅看有回应</option>
        </select>

        <select
          value={range}
          onChange={(e) => setRange(e.target.value)}
          className="rounded-md border border-gray-300 px-3 py-1.5"
        >
          <option value="all">全部时间</option>
          <option value="today">今天</option>
          <option value="7d">近 7 天</option>
          <option value="30d">近 30 天</option>
        </select>

        <label className="inline-flex items-center gap-1.5 text-gray-700">
          <input
            type="checkbox"
            checked={deletedMask}
            onChange={(e) => setDeletedMask(e.target.checked)}
            className="rounded border-gray-300"
          />
          仅看已注销面具内容
        </label>
      </div>

      {error && <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-600">{error}</p>}

      {loading ? (
        <div className="flex justify-center py-16">
          <Spinner size={28} />
        </div>
      ) : posts.length === 0 ? (
        <EmptyState title="没有匹配的内容" />
      ) : (
        <ul className="space-y-3">
          {posts.map((p) => (
            <li key={p.id} className="rounded-lg border border-gray-200 bg-white p-4">
              <div className="flex items-start justify-between gap-3">
                <div className="flex-1">
                  <Link
                    to={`/post/${p.id}`}
                    className="text-base font-semibold text-gray-900 hover:underline"
                  >
                    {p.title}
                  </Link>
                  <p className="preserve-text mt-1 text-sm text-gray-600">{p.body}</p>
                </div>
                <Button variant="danger" onClick={() => openDelete(p)}>
                  删除
                </Button>
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-gray-400">
                <span>{maskLabel(p.mask.token, p.mask.status)}</span>
                {p.deletedMaskHit && (
                  <span className="rounded bg-amber-50 px-1.5 py-0.5 text-amber-700">
                    命中已注销面具（
                    {p.deletedMaskHit === 'both'
                      ? '发帖与回应'
                      : p.deletedMaskHit === 'author'
                        ? '作者'
                        : '回应'}
                    ）
                  </span>
                )}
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

      <Modal open={deleteTarget !== null && !confirmOpen} onClose={() => setDeleteTarget(null)}>
        <div className="p-6">
          <h3 className="text-base font-semibold text-gray-900">删除帖子</h3>
          {deleteTarget && (
            <p className="mt-1 text-sm text-gray-500">《{deleteTarget.title}》</p>
          )}
          <textarea
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            rows={3}
            placeholder="请填写至少 10 字的删除理由"
            className="mt-4 w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
          />
          {opError && <p className="mt-2 text-sm text-red-600">{opError}</p>}
          <div className="mt-5 flex justify-end gap-3">
            <Button variant="secondary" onClick={() => setDeleteTarget(null)}>
              取消
            </Button>
            <Button variant="danger" onClick={onNextConfirm}>
              下一步
            </Button>
          </div>
        </div>
      </Modal>

      <Modal open={confirmOpen} onClose={() => setConfirmOpen(false)}>
        <div className="p-6">
          <h3 className="text-base font-semibold text-gray-900">二次确认删除</h3>
          <p className="mt-2 text-sm text-gray-600">
            删除后帖子正文、回应与图片均不可恢复，并将写入审计日志。确定执行吗？
          </p>
          {opError && <p className="mt-2 text-sm text-red-600">{opError}</p>}
          <div className="mt-5 flex justify-end gap-3">
            <Button variant="secondary" onClick={() => setConfirmOpen(false)}>
              取消
            </Button>
            <Button variant="danger" onClick={doDelete} loading={busy} disabled={busy}>
              确认删除
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}
