import { useEffect, useState } from 'react'
import { Pause, Play, RotateCcw, Shield, StepForward, Trash2, Users } from 'lucide-react'

export type AdminUser = {
  id: string
  name: string
  email: string
  role: 'fan' | 'admin'
  is_active: boolean
  created_at: number
}

type SimStatus = {
  paused: boolean
  mode: string
  deliveries: number
  state: { seq: number; innings: number; runs: number; wickets: number } | null
}

type ChatItem = { id: number; name: string; message: string }

type Props = {
  api: <T>(path: string, body?: unknown, method?: string) => Promise<T>
  currentUserId: string
  chat: ChatItem[]
  onChatDeleted: (id: number) => void
  onReset: () => void
  setNotice: (msg: string) => void
}

export default function AdminPanel({ api, currentUserId, chat, onChatDeleted, onReset, setNotice }: Props) {
  const [users, setUsers] = useState<AdminUser[]>([])
  const [sim, setSim] = useState<SimStatus | null>(null)
  const [busy, setBusy] = useState(false)

  const refresh = async () => {
    try {
      const [u, s] = await Promise.all([
        api<AdminUser[]>('/api/admin/users'),
        api<SimStatus>('/api/admin/simulator'),
      ])
      setUsers(u)
      setSim(s)
    } catch (e) {
      setNotice((e as Error).message)
    }
  }

  useEffect(() => {
    refresh()
  }, [])

  const runSimAction = async (action: 'pause' | 'resume' | 'tick' | 'reset') => {
    setBusy(true)
    try {
      const res = await api<SimStatus | { status: SimStatus }>(`/api/admin/simulator/${action}`, {})
      const nextStatus = 'status' in res ? res.status : res
      setSim(nextStatus)
      if (action === 'reset') onReset()
      setNotice(`Simulator ${action} completed.`)
    } catch (e) {
      setNotice((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const updateUser = async (u: AdminUser, patch: { role?: 'fan' | 'admin'; is_active?: boolean }) => {
    setBusy(true)
    try {
      const res = await api<{ user: AdminUser }>(`/api/admin/users/${u.id}`, patch, 'PATCH')
      setUsers(old => old.map(item => (item.id === u.id ? res.user : item)))
      setNotice(`Updated ${u.name}.`)
    } catch (e) {
      setNotice((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const deleteChat = async (id: number) => {
    setBusy(true)
    try {
      await api(`/api/admin/chat/${id}`, undefined, 'DELETE')
      onChatDeleted(id)
      setNotice('Message removed.')
    } catch (e) {
      setNotice((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="admin-stack">
      <section className="panel">
        <div className="section-top">
          <span className="icon-box lime"><Shield size={19} /></span>
          <div>
            <div className="eyebrow">SIMULATOR CONTROLS</div>
            <h2>Match engine</h2>
          </div>
        </div>
        {sim ? (
          <>
            <dl className="metric-grid">
              <div><dt>Status</dt><dd>{sim.paused ? 'Paused' : 'Running'}</dd></div>
              <div><dt>Mode</dt><dd>{sim.mode}</dd></div>
              <div><dt>Deliveries</dt><dd>{sim.deliveries}</dd></div>
              <div><dt>Score</dt><dd>{sim.state ? `${sim.state.runs}/${sim.state.wickets}` : '—'}</dd></div>
            </dl>
            <div className="admin-actions">
              {sim.paused ? (
                <button className="primary" disabled={busy} onClick={() => runSimAction('resume')}><Play size={16} /> Resume</button>
              ) : (
                <button className="outline" disabled={busy} onClick={() => runSimAction('pause')}><Pause size={16} /> Pause</button>
              )}
              <button className="outline" disabled={busy} onClick={() => runSimAction('tick')}><StepForward size={16} /> Step 1 ball</button>
              <button className="outline danger" disabled={busy} onClick={() => runSimAction('reset')}><RotateCcw size={16} /> Reset match</button>
            </div>
          </>
        ) : (
          <p className="muted">Loading simulator status…</p>
        )}
      </section>

      <section className="panel">
        <div className="section-top">
          <span className="icon-box blue"><Users size={19} /></span>
          <div>
            <div className="eyebrow">ACCESS CONTROL</div>
            <h2>User management</h2>
          </div>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>User</th>
                <th>Role</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.map(u => {
                const isSelf = u.id === currentUserId
                return (
                  <tr key={u.id}>
                    <th scope="row">
                      {u.name}
                      <small>{u.email}{isSelf ? ' · You' : ''}</small>
                    </th>
                    <td>{u.role}</td>
                    <td>{u.is_active ? 'Active' : 'Disabled'}</td>
                    <td className="row-actions">
                      <button
                        className="chip-btn"
                        disabled={busy || isSelf}
                        onClick={() => updateUser(u, { role: u.role === 'admin' ? 'fan' : 'admin' })}
                      >
                        {u.role === 'admin' ? 'Make fan' : 'Make admin'}
                      </button>
                      <button
                        className="chip-btn danger"
                        disabled={busy || isSelf}
                        onClick={() => updateUser(u, { is_active: !u.is_active })}
                      >
                        {u.is_active ? 'Disable' : 'Enable'}
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel">
        <div className="section-top">
          <span className="icon-box amber"><Trash2 size={19} /></span>
          <div>
            <div className="eyebrow">MODERATION</div>
            <h2>Fan chat messages</h2>
          </div>
        </div>
        <div className="chat-log">
          {chat.length ? (
            chat.slice().reverse().map(c => (
              <div className="comment-row" key={c.id}>
                <div style={{ flex: 1 }}>
                  <strong style={{ color: '#b7f65c', fontSize: 13 }}>{c.name}</strong>
                  <p>{c.message}</p>
                </div>
                <button className="chip-btn danger" disabled={busy} onClick={() => deleteChat(c.id)}>
                  <Trash2 size={14} /> Delete
                </button>
              </div>
            ))
          ) : (
            <p className="muted">No chat messages to moderate.</p>
          )}
        </div>
      </section>
    </div>
  )
}
