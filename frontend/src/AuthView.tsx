import { useState, type FormEvent } from 'react'
import { ArrowRight, Eye, EyeOff, Loader2, Lock, Mail, Radio, ShieldCheck, Trophy, User } from 'lucide-react'

export type AuthUser = {
  id: string
  name: string
  email: string
  role: 'fan' | 'admin'
}

type Props = {
  mode: 'login' | 'signup'
  onSwitchMode: (mode: 'login' | 'signup') => void
  onAuthenticated: (token: string, user: AuthUser) => void
  api: <T>(path: string, body?: unknown, method?: string) => Promise<T>
}

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

function CricketBallMark() {
  return (
    <span className="mark auth-mark">
      <svg viewBox="0 0 40 40" aria-hidden="true">
        <circle cx="20" cy="20" r="14" fill="none" stroke="currentColor" strokeWidth="2.5" />
        <path d="M10 29 Q23 22 29 10 M13 32 Q26 25 32 13" fill="none" stroke="currentColor" strokeWidth="2" />
        <path d="m14 25 4 4m0-8 4 4m0-9 4 4m0-9 4 4" stroke="currentColor" strokeWidth="1.6" />
      </svg>
    </span>
  )
}

export default function AuthView({ mode, onSwitchMode, onAuthenticated, api }: Props) {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)
  const [loading, setLoading] = useState(false)
  const [formError, setFormError] = useState('')
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})

  const clearErrors = () => {
    setFormError('')
    setFieldErrors({})
  }

  const switchTo = (next: 'login' | 'signup') => {
    clearErrors()
    onSwitchMode(next)
  }

  const validate = () => {
    const errs: Record<string, string> = {}
    const trimmedEmail = email.trim()
    if (mode === 'signup' && !name.trim()) errs.name = 'Full name is required.'
    if (!trimmedEmail) errs.email = 'Email address is required.'
    else if (!EMAIL_RE.test(trimmedEmail)) errs.email = 'Enter a valid email address.'
    if (!password) errs.password = 'Password is required.'
    else if (mode === 'signup' && password.length < 8) errs.password = 'Password must be at least 8 characters.'
    if (mode === 'signup') {
      if (!confirmPassword) errs.confirmPassword = 'Please confirm your password.'
      else if (password !== confirmPassword) errs.confirmPassword = 'Passwords do not match.'
    }
    setFieldErrors(errs)
    return Object.keys(errs).length === 0
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setFormError('')
    if (!validate()) return
    setLoading(true)
    try {
      const payload =
        mode === 'signup'
          ? { name: name.trim(), email: email.trim().toLowerCase(), password }
          : { email: email.trim().toLowerCase(), password }
      const res = await api<{ token: string; user: AuthUser }>(`/api/auth/${mode}`, payload)
      onAuthenticated(res.token, res.user)
    } catch (err) {
      setFormError((err as Error).message || 'Authentication failed. Please try again.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="auth-shell">
      <div className="auth-layout">
        <aside className="auth-hero" aria-hidden="true">
          <div className="auth-brand">
            <CricketBallMark />
            <span>Krikbuzz<span className="brand-live"> Live</span></span>
          </div>
          <div className="live-pill"><i className="pulse" /> REAL-TIME MATCH CENTRE</div>
          <h1>Every ball.<br />Every over.<br /><span>Live.</span></h1>
          <p>
            Join fans across the stadium with instant ball-by-ball updates, over predictions,
            verified AI stats, and moderated live chat.
          </p>
          <div className="auth-features">
            <div><Radio size={17} /><span>Sub-second live commentary</span></div>
            <div><Trophy size={17} /><span>Over-by-over predictions & standings</span></div>
            <div><ShieldCheck size={17} /><span>Secure bcrypt & role-based access</span></div>
          </div>
          <svg className="auth-pitch" viewBox="0 0 360 120">
            <ellipse cx="180" cy="95" rx="165" ry="48" fill="#133a32" opacity="0.7" />
            <ellipse cx="180" cy="95" rx="115" ry="32" fill="none" stroke="#6bc5a0" opacity="0.35" />
            <path d="M168 62 L192 62 L202 115 L158 115 Z" fill="#b8a777" opacity="0.55" />
            <circle cx="235" cy="48" r="7" fill="#b7f65c" />
            <path d="M110 78 Q175 12 235 48" fill="none" stroke="#b7f65c" strokeWidth="2" strokeDasharray="5 4" opacity="0.8" />
          </svg>
        </aside>

        <section className="auth-card panel" aria-labelledby="auth-heading">
          <div className="auth-card-brand">
            <CricketBallMark />
            <span>Krikbuzz<span className="brand-live"> Live</span></span>
          </div>

          <div className="eyebrow">{mode === 'login' ? 'WELCOME BACK' : 'JOIN THE STADIUM'}</div>
          <h2 id="auth-heading">{mode === 'login' ? 'Log in to your account' : 'Create your fan account'}</h2>
          <p className="muted">
            {mode === 'login'
              ? 'Sign in to track live scores, submit predictions, and chat with fans.'
              : 'Sign up free as a fan to unlock live predictions, leaderboard, and chat.'}
          </p>

          {formError && (
            <div className="auth-alert" role="alert">
              {formError}
            </div>
          )}

          <form onSubmit={handleSubmit} className="auth-form" noValidate>
            {mode === 'signup' && (
              <div className="field-group">
                <label htmlFor="auth-name">Full Name</label>
                <div className="input-wrap">
                  <User size={16} className="input-icon" aria-hidden="true" />
                  <input
                    id="auth-name"
                    type="text"
                    autoComplete="name"
                    placeholder="e.g. Virat Sharma"
                    value={name}
                    maxLength={80}
                    aria-invalid={Boolean(fieldErrors.name)}
                    aria-describedby={fieldErrors.name ? 'err-name' : undefined}
                    onChange={e => {
                      setName(e.target.value)
                      if (fieldErrors.name) setFieldErrors(old => ({ ...old, name: '' }))
                    }}
                  />
                </div>
                {fieldErrors.name && <span id="err-name" className="field-error" role="alert">{fieldErrors.name}</span>}
              </div>
            )}

            <div className="field-group">
              <label htmlFor="auth-email">Email Address</label>
              <div className="input-wrap">
                <Mail size={16} className="input-icon" aria-hidden="true" />
                <input
                  id="auth-email"
                  type="email"
                  autoComplete="email"
                  placeholder="you@example.com"
                  value={email}
                  maxLength={160}
                  aria-invalid={Boolean(fieldErrors.email)}
                  aria-describedby={fieldErrors.email ? 'err-email' : undefined}
                  onChange={e => {
                    setEmail(e.target.value)
                    if (fieldErrors.email) setFieldErrors(old => ({ ...old, email: '' }))
                  }}
                />
              </div>
              {fieldErrors.email && <span id="err-email" className="field-error" role="alert">{fieldErrors.email}</span>}
            </div>

            <div className="field-group">
              <label htmlFor="auth-password">Password</label>
              <div className="input-wrap">
                <Lock size={16} className="input-icon" aria-hidden="true" />
                <input
                  id="auth-password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                  placeholder={mode === 'signup' ? 'At least 8 characters' : 'Enter your password'}
                  value={password}
                  maxLength={72}
                  aria-invalid={Boolean(fieldErrors.password)}
                  aria-describedby={fieldErrors.password ? 'err-password' : undefined}
                  onChange={e => {
                    setPassword(e.target.value)
                    if (fieldErrors.password) setFieldErrors(old => ({ ...old, password: '' }))
                  }}
                />
                <button
                  type="button"
                  className="pw-toggle"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  aria-pressed={showPassword}
                  onClick={() => setShowPassword(v => !v)}
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
              {fieldErrors.password && <span id="err-password" className="field-error" role="alert">{fieldErrors.password}</span>}
            </div>

            {mode === 'signup' && (
              <div className="field-group">
                <label htmlFor="auth-confirm">Confirm Password</label>
                <div className="input-wrap">
                  <Lock size={16} className="input-icon" aria-hidden="true" />
                  <input
                    id="auth-confirm"
                    type={showConfirm ? 'text' : 'password'}
                    autoComplete="new-password"
                    placeholder="Re-enter your password"
                    value={confirmPassword}
                    maxLength={72}
                    aria-invalid={Boolean(fieldErrors.confirmPassword)}
                    aria-describedby={fieldErrors.confirmPassword ? 'err-confirm' : undefined}
                    onChange={e => {
                      setConfirmPassword(e.target.value)
                      if (fieldErrors.confirmPassword) setFieldErrors(old => ({ ...old, confirmPassword: '' }))
                    }}
                  />
                  <button
                    type="button"
                    className="pw-toggle"
                    aria-label={showConfirm ? 'Hide confirm password' : 'Show confirm password'}
                    aria-pressed={showConfirm}
                    onClick={() => setShowConfirm(v => !v)}
                  >
                    {showConfirm ? <EyeOff size={16} /> : <Eye size={16} />}
                  </button>
                </div>
                {fieldErrors.confirmPassword && <span id="err-confirm" className="field-error" role="alert">{fieldErrors.confirmPassword}</span>}
              </div>
            )}

            <button type="submit" className="primary auth-submit" disabled={loading}>
              {loading ? (
                <>
                  <Loader2 size={16} className="spin" />
                  {mode === 'login' ? 'Signing in…' : 'Creating account…'}
                </>
              ) : (
                <>
                  {mode === 'login' ? 'Login' : 'Create Account'}
                  <ArrowRight size={16} />
                </>
              )}
            </button>
          </form>

          <p className="auth-switch">
            {mode === 'login' ? (
              <>
                New to Krikbuzz Live?{' '}
                <button type="button" className="link-btn" onClick={() => switchTo('signup')}>
                  Create an account
                </button>
              </>
            ) : (
              <>
                Already have an account?{' '}
                <button type="button" className="link-btn" onClick={() => switchTo('login')}>
                  Log in
                </button>
              </>
            )}
          </p>
        </section>
      </div>
    </div>
  )
}
