import { useEffect, useState, type FormEvent } from 'react'
import { Link, useLocation } from 'react-router-dom'
import Button from '../components/ui/Button'
import { api, ApiError } from '../lib/api'
import { useAuth } from '../lib/auth'
import { PASSWORD_RE } from '../lib/password'

const inputClass =
  'mt-1 w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-gray-500 focus:outline-none'
const labelClass = 'block text-sm font-medium text-gray-700'

export default function ForgotPassword() {
  const { state } = useLocation()
  const { user, refresh } = useAuth()
  const [email, setEmail] = useState<string>(state?.email ?? '')
  const [step, setStep] = useState<'email' | 'reset' | 'done'>('email')
  const [sentTo, setSentTo] = useState('')
  const [resendAt, setResendAt] = useState(0)
  const [now, setNow] = useState(Date.now)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState<'send' | 'reset' | null>(null)
  const [error, setError] = useState('')
  const address = email.trim().toLowerCase()
  const seconds = Math.ceil((resendAt - now) / 1000)
  const coolingDown = sentTo === address && seconds > 0

  useEffect(() => {
    if (!resendAt) return
    const tick = () => {
      const time = Date.now()
      setNow(time)
      if (time >= resendAt) setResendAt(0)
    }
    const timer = window.setInterval(tick, 1000)
    document.addEventListener('visibilitychange', tick)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', tick)
    }
  }, [resendAt])

  const sendCode = async () => {
    setError('')
    if (coolingDown) {
      setStep('reset')
      return
    }
    setBusy('send')
    try {
      await api.post('/auth/forgot-password', { email: address })
      setSentTo(address)
      const time = Date.now()
      setNow(time)
      setResendAt(time + 60_000)
      setCode('')
      setStep('reset')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '发送失败，请稍后再试')
    } finally {
      setBusy(null)
    }
  }

  const onSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (busy) return
    if (step === 'email') return sendCode()
    const data = new FormData(e.currentTarget)
    const newPassword = String(data.get('newPassword') ?? '')
    if (!PASSWORD_RE.test(newPassword)) {
      setError('新密码至少 8 位，需同时包含字母和数字')
      return
    }
    if (newPassword !== data.get('confirm')) {
      setError('两次输入的新密码不一致')
      return
    }
    setError('')
    setBusy('reset')
    try {
      await api.post('/auth/reset-password', { email: address, code, newPassword })
      setCode('')
      setResendAt(0)
      setStep('done')
      if (user) await refresh()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : '重置失败，请稍后再试')
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="mx-auto max-w-sm">
      <h1 className="text-xl font-bold text-gray-900">
        {step === 'email' ? '忘记密码' : '重置密码'}
      </h1>
      {step === 'done' ? (
        <p role="status" className="mt-6 text-sm text-green-700">
          密码已重置，所有设备均已退出。请用新密码登录。
        </p>
      ) : (
        <form method="post" onSubmit={onSubmit} className="mt-6 space-y-4">
          {step === 'email' ? (
            <div>
              <label htmlFor="email" className={labelClass}>注册邮箱</label>
              <input
                id="email"
                type="email"
                autoComplete="email"
                required
                disabled={!!busy}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className={inputClass}
              />
              <p className="mt-1 text-xs text-gray-500">仅限普通用户。管理员请联系超级管理员。</p>
            </div>
          ) : (
            <>
              <div className="space-y-1 text-sm text-gray-600">
                <p role="status" className="break-all">
                  如果 {address} 已注册普通账号，你将收到一封含 6 位验证码的邮件。验证码 10 分钟内有效。
                </p>
                <button
                  type="button"
                  className="underline hover:text-gray-900"
                  disabled={!!busy}
                  onClick={() => {
                    setError('')
                    setCode('')
                    setStep('email')
                  }}
                >
                  重新填写邮箱
                </button>
              </div>
              <div>
                <label htmlFor="code" className={labelClass}>邮箱验证码</label>
                <div className="flex items-end gap-2">
                  <input
                    id="code"
                    type="text"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    pattern="[0-9]{6}"
                    title="请输入 6 位数字验证码"
                    maxLength={6}
                    autoFocus
                    required
                    disabled={!!busy}
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    className={inputClass + ' min-w-0 flex-1'}
                  />
                  <Button
                    variant="secondary"
                    disabled={coolingDown || !!busy}
                    loading={busy === 'send'}
                    onClick={sendCode}
                  >
                    {coolingDown ? seconds + ' 秒后重发' : '重新发送'}
                  </Button>
                </div>
              </div>
              <div>
                <label htmlFor="newPassword" className={labelClass}>新密码</label>
                <input
                  id="newPassword"
                  name="newPassword"
                  type="password"
                  autoComplete="new-password"
                  required
                  disabled={!!busy}
                  className={inputClass}
                />
                <p className="mt-1 text-xs text-gray-500">至少 8 位，需同时包含字母和数字</p>
              </div>
              <div>
                <label htmlFor="confirm" className={labelClass}>确认新密码</label>
                <input
                  id="confirm"
                  name="confirm"
                  type="password"
                  autoComplete="new-password"
                  required
                  disabled={!!busy}
                  className={inputClass}
                />
              </div>
            </>
          )}
          {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
          <Button
            type="submit"
            loading={step === 'email' ? busy === 'send' : busy === 'reset'}
            disabled={!!busy}
          >
            {step === 'reset' ? '重置密码' : coolingDown ? '继续输入验证码' : '发送验证码'}
          </Button>
        </form>
      )}
      <div className="mt-4 text-center text-sm">
        <Link to="/login" replace state={{ email: address }} className="text-gray-600 hover:text-gray-900">
          返回登录
        </Link>
      </div>
    </div>
  )
}
