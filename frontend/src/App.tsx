import {useEffect, useRef, useState, type FormEvent} from 'react'
import OverAnalysis from './OverAnalysis'
import MatchPulse from './MatchPulse'
import AdminPanel from './AdminPanel'
import AuthView, {type AuthUser} from './AuthView'
import {Activity, ArrowRight, Bell, Bot, ChevronRight, CircleDot, Clock, Loader2, LogOut, MapPin, MessageCircle, Mic, Radio, Send, Sparkles, Target, Trophy, UserCheck, Wifi} from 'lucide-react'

type Ball = {seq:number; innings:number; runs:number; wickets:number; legal_count:number; legal:boolean; kind:string; bat:number; extra:number; over:number; ball_in_over:number; commentary?:string}
type Chat = {id:number; name:string; message:string}
type Leader = {name:string; points:number}
type Summary = {innings:number|null; highlights:string[]}
type Scorecard = {innings:number|null; team?:string; runs:number; wickets:number; legal_count:number; extras:number; batters:{name:string; runs:number; balls:number; fours:number; sixes:number; out:boolean; strike_rate:number|null}[]}
type SpeechResult = {results:{[index:number]:{[index:number]:{transcript:string}}}}
type SpeechInput = {lang:string; onresult:((event:SpeechResult)=>void)|null; onerror:((event:{error:string})=>void)|null; start:()=>void}
type SpeechWindow = Window & {SpeechRecognition?:new()=>SpeechInput; webkitSpeechRecognition?:new()=>SpeechInput}
type Page = 'Match centre'|'Scorecard'|'Analysis'|'Match pulse'|'Predictions'|'Leaderboard'|'Fan chat'|'Match AI'|'Admin'

const basePages:Page[] = ['Match centre','Scorecard','Analysis','Match pulse','Predictions','Leaderboard','Fan chat','Match AI']
const base = import.meta.env.VITE_API_URL || ''

const urlBase64ToUint8Array = (base64String:string) => {
  const padding = '='.repeat((4 - base64String.length % 4) % 4)
  const b64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/')
  const raw = window.atob(b64)
  return Uint8Array.from([...raw].map(c => c.charCodeAt(0)))
}

const label = (b:Ball) => b.kind === 'wicket' ? 'W' : b.kind === 'wide' ? 'Wd' : b.kind === 'no_ball' ? 'Nb' : String(b.bat)
const tone = (b:Ball) => b.kind === 'wicket' ? 'wicket' : !b.legal ? 'extra' : b.bat >= 4 ? 'boundary' : b.bat ? 'run' : 'dot'
const overText = (n:number) => Math.floor(n/6)+'.'+n%6
const nextOver = (b:Ball) => Math.floor(b.legal_count/6) + (b.legal && b.legal_count%6===0 ? 0 : 1)

function Mark() {
  return <span className="mark"><svg viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="14" fill="none" stroke="currentColor" strokeWidth="2.5"/><path d="M10 29 Q23 22 29 10 M13 32 Q26 25 32 13" fill="none" stroke="currentColor" strokeWidth="2"/><path d="m14 25 4 4m0-8 4 4m0-9 4 4m0-9 4 4" stroke="currentColor" strokeWidth="1.6"/></svg></span>
}
function Stadium() {
  return <svg className="stadium" viewBox="0 0 420 240" aria-hidden="true">
    <defs><radialGradient id="field"><stop stopColor="#32996f"/><stop offset="1" stopColor="#103c36"/></radialGradient><linearGradient id="stands" x2="0" y2="1"><stop stopColor="#385b62"/><stop offset="1" stopColor="#101f2e"/></linearGradient><filter id="glow"><feGaussianBlur stdDeviation="4"/></filter></defs>
    <ellipse cx="214" cy="138" rx="191" ry="84" fill="#10232d" stroke="#385763" strokeWidth="2"/>
    <ellipse cx="214" cy="131" rx="180" ry="75" fill="url(#stands)" stroke="#52717a"/>
    {[0,1,2,3,4].map(i=><ellipse key={i} cx="214" cy={131+i*2} rx={173-i*7} ry={69-i*5} fill="none" stroke="#668084" opacity={.55-i*.04}/>)}
    <ellipse cx="214" cy="140" rx="145" ry="53" fill="url(#field)" stroke="#6bc5a0" strokeWidth="1.5"/>
    <ellipse cx="214" cy="140" rx="132" ry="46" fill="none" stroke="#8ad4aa" opacity=".45"/>
    <path d="M87 137 Q144 113 213 105 Q280 110 340 137 M87 146 Q150 168 214 174 Q280 169 341 146" stroke="#65b78a" opacity=".25" fill="none"/>
    <path d="M202 119 229 119 221 160 193 160Z" fill="#b8a777" stroke="#d0c38e"/><path d="m201 124 26 0m-32 31 27 0" stroke="#f1e5ba"/>
    {[47,369].map(x=><g key={x}><path d={`M${x} 111 l0 -72 m-10 72 10 -72 10 72`} stroke="#52717a" fill="none" strokeWidth="2"/><rect x={x-17} y="29" width="34" height="13" rx="3" fill="#c4ffe1" filter="url(#glow)" opacity=".7"/><rect x={x-16} y="30" width="32" height="11" rx="2" fill="#a4f7c7"/><path d={`M${x-12} 35 h24`} stroke="#fff" strokeWidth="3" strokeDasharray="4 3"/></g>)}
  </svg>
}

export default function App() {
  const [page,setPage] = useState<Page>('Match centre')
  const [authMode,setAuthMode] = useState<'login'|'signup'>(()=>
    window.location.pathname === '/signup' ? 'signup' : 'login'
  )
  const [authReady,setAuthReady] = useState(false)
  const [ball,setBall] = useState<Ball|null>(()=>{
    try {return JSON.parse(localStorage.getItem('lastScore') || 'null')} catch {return null}
  })
  const [recent,setRecent] = useState<Ball[]>([])
  const [connection,setConnection] = useState('Connecting')
  const [error,setError] = useState('')
  const [token,setToken] = useState(()=>localStorage.getItem('authToken') || '')
  const [user,setUser] = useState<AuthUser|null>(null)
  const [choice,setChoice] = useState<number|null>(null)
  const [notice,setNotice] = useState('')
  const [leaders,setLeaders] = useState<Leader[]>([])
  const [chat,setChat] = useState<Chat[]>([])
  const [message,setMessage] = useState('')
  const [question,setQuestion] = useState('')
  const [answers,setAnswers] = useState<{q:string;a:string}[]>([])
  const [busy,setBusy] = useState(false)
  const [summary,setSummary] = useState<Summary>({innings:null,highlights:[]})
  const [card,setCard] = useState<Scorecard|null>(null)
  const [cardInnings,setCardInnings] = useState(0)
  const [notifications,setNotifications] = useState(false)
  const cursor = useRef(0)
  const chatCursor = useRef(0)
  const notifyRef = useRef(false)
  const tokenRef = useRef(token)
  tokenRef.current = token

  const api = async <T,>(path:string, body?:unknown, method?:string):Promise<T> => {
    const headers:Record<string,string> = {}
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    if (tokenRef.current) headers['Authorization'] = `Bearer ${tokenRef.current}`
    const res = await fetch(base + path, {
      method: method || (body === undefined ? 'GET' : 'POST'),
      headers,
      credentials: 'include',
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    if (!res.ok) {
      const data = await res.json().catch(()=>({}))
      throw new Error(typeof data.detail === 'string' ? data.detail : 'Request failed')
    }
    return res.json()
  }

  const pushPath = (path:string) => {
    if (window.location.pathname !== path) window.history.replaceState(null, '', path)
  }

  // Restore session on page refresh (works via HttpOnly cookie or Bearer token)
  useEffect(()=>{
    let active = true
    api<{user:AuthUser}>('/api/auth/me')
      .then(r => {
        if (!active) return
        setUser(r.user)
        if (window.location.pathname === '/login' || window.location.pathname === '/signup') {
          if (r.user.role === 'admin') { setPage('Admin'); pushPath('/admin') }
          else { setPage('Match centre'); pushPath('/') }
        } else if (window.location.pathname === '/admin' && r.user.role === 'admin') {
          setPage('Admin')
        }
      })
      .catch(() => {
        if (!active) return
        localStorage.removeItem('authToken')
        setToken('')
        setUser(null)
        if (window.location.pathname !== '/signup') pushPath('/login')
      })
      .finally(() => { if (active) setAuthReady(true) })
    return () => { active = false }
  },[])

  // Keep live WebSocket/polling running once authenticated
  useEffect(()=>{
    if (!user) return
    let stopped=false, socket:WebSocket|undefined, timer:ReturnType<typeof setTimeout>|undefined, pollTimer:ReturnType<typeof setInterval>|undefined
    let wsFailures = 0

    const startPolling = () => {
      if (stopped || pollTimer) return
      setConnection('Live (poll)')
      setError('')
      pollTimer = setInterval(async () => {
        if (stopped) return
        try {
          const [balls, chats] = await Promise.all([
            api<Ball[]>('/api/matches/demo/balls?since=' + cursor.current),
            api<Chat[]>('/api/matches/demo/chat'),
          ])
          if (stopped) return
          if (balls.length) {
            const latestBall = balls[balls.length - 1]
            cursor.current = latestBall.seq
            setBall(latestBall)
            setRecent(old => [...old.filter(b => !balls.some(n => n.seq === b.seq)), ...balls].slice(-60))
          }
          setChat(chats)
          chatCursor.current = chats[chats.length - 1]?.id || 0
        } catch {
          if (!stopped) setConnection('Reconnecting')
        }
      }, 2500)
    }

    const connect = () => {
      if(stopped) return
      if (wsFailures >= 2) { startPolling(); return }
      const origin = base || window.location.origin
      const url = new URL('/ws',origin); url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
      url.searchParams.set('matchId','demo'); url.searchParams.set('since',String(cursor.current))
      url.searchParams.set('chatSince',String(chatCursor.current))
      socket = new WebSocket(url)
      socket.onopen = ()=>{wsFailures=0;setConnection('Live');setError('')}
      socket.onmessage = e=>{
        const data = JSON.parse(e.data)
        if(data.type === 'ball' && data.seq > cursor.current) {
          if(cursor.current && data.kind==='wicket' && notifyRef.current && 'Notification' in window && Notification.permission==='granted') {
            const options={body:`Score ${data.runs}/${data.wickets}`}
            if('serviceWorker' in navigator) navigator.serviceWorker.ready.then(reg=>reg.showNotification('Wicket!',options)).catch(()=>{})
            else {try {new Notification('Wicket!',options)} catch {}}
          }
          cursor.current=data.seq; setBall(data); setRecent(old=>[...old,data].slice(-60))
        } else if(data.type === 'chat') {
          chatCursor.current=Math.max(chatCursor.current,data.id)
          setChat(old=>[...old.filter(c=>c.id!==data.id),data].slice(-50))
        } else if(data.type === 'chat_deleted') {
          setChat(old=>old.filter(c=>c.id!==data.id))
        } else if(data.type==='commentary') {
          setRecent(old=>old.map(b=>b.seq===data.seq?{...b,commentary:data.commentary}:b))
        }
      }
      socket.onclose=()=>{
        if(!stopped){
          wsFailures += 1
          if (wsFailures >= 2) startPolling()
          else { setConnection('Reconnecting'); timer=setTimeout(connect,2000) }
        }
      }
      socket.onerror=()=>socket?.close()
    }
    const start=async()=>{
      try {
        const matches=await api<{state:Ball|null}[]>('/api/matches')
        if(stopped)return
        const state=matches[0]?.state
        if(state && cursor.current===0) {
          const history=await api<Ball[]>('/api/matches/demo/balls?since='+Math.max(0,state.seq-60))
          if(stopped)return
          if(history.length){setRecent(history);setBall(history[history.length-1]);cursor.current=history[history.length-1].seq}
        }
        const history=await api<Chat[]>('/api/matches/demo/chat')
        if(stopped)return
        setChat(history);chatCursor.current=history[history.length-1]?.id||0;connect()
      } catch {if(!stopped){setError('Unable to reach the match server.');setConnection('Reconnecting');timer=setTimeout(start,2500)}}
    }
    start()
    return ()=>{stopped=true;if(timer)clearTimeout(timer);if(pollTimer)clearInterval(pollTimer);socket?.close()}
  },[user?.id])

  useEffect(()=>{if(ball) localStorage.setItem('lastScore',JSON.stringify(ball))},[ball])
  useEffect(()=>{
    if(!user) return
    const refresh=()=>api<Summary>('/api/matches/demo/summary').then(setSummary).catch(()=>{})
    refresh()
    const timer=setInterval(refresh,15000)
    return ()=>clearInterval(timer)
  },[user?.id,ball?.innings])

  const toggleNotifications=async()=>{
    if(!('Notification' in window)){setNotice('Notifications are unavailable in this browser.');return}
    if(notifications){
      notifyRef.current=false; setNotifications(false)
      if('serviceWorker' in navigator){
        try {
          const reg = await navigator.serviceWorker.ready
          const sub = await reg.pushManager.getSubscription()
          if(sub){
            await api('/api/push/unsubscribe',{endpoint:sub.endpoint})
            await sub.unsubscribe()
          }
        } catch {}
      }
      setNotice('Wicket alerts disabled.')
      return
    }
    const permission=await Notification.requestPermission()
    if(permission!=='granted'){setNotice('Notification permission was not granted.');return}
    notifyRef.current=true; setNotifications(true)
    try {
      const vapid = await api<{publicKey:string|null;enabled:boolean}>('/api/push/vapid-key')
      if(vapid.enabled && vapid.publicKey && 'serviceWorker' in navigator && 'PushManager' in window){
        const reg = await navigator.serviceWorker.ready
        let sub = await reg.pushManager.getSubscription()
        if(!sub){
          sub = await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:urlBase64ToUint8Array(vapid.publicKey)})
        }
        const json = sub.toJSON()
        if(json.endpoint && json.keys?.p256dh && json.keys?.auth){
          await api('/api/push/subscribe',{endpoint:json.endpoint,keys:{p256dh:json.keys.p256dh,auth:json.keys.auth}})
          setNotice('Background wicket push notifications enabled.')
          return
        }
      }
    } catch {}
    setNotice('Wicket notifications enabled.')
  }

  const voice=()=>{
    const Speech=(window as SpeechWindow).SpeechRecognition || (window as SpeechWindow).webkitSpeechRecognition
    if(!Speech){setNotice('Voice input is unavailable in this browser.');return}
    const input=new Speech();input.lang='en-US'
    input.onresult=e=>setQuestion(e.results[0][0].transcript)
    input.onerror=e=>setNotice('Voice input failed: '+e.error)
    try {input.start();setNotice('Listening…')} catch {setNotice('Unable to start voice input.')}
  }

  useEffect(()=>{
    if(user && page==='Leaderboard') api<Leader[]>('/api/matches/demo/leaderboard').then(setLeaders).catch(e=>setNotice(e.message))
  },[user?.id,page,ball?.seq])
  useEffect(()=>{
    if(!user || page!=='Scorecard') return
    let active=true
    api<Scorecard>('/api/matches/demo/scorecard'+(cardInnings?'?innings='+cardInnings:''))
      .then(data=>{if(active)setCard(data)}).catch(e=>{if(active)setNotice(e.message)})
    return ()=>{active=false}
  },[user?.id,page,cardInnings,ball?.seq])

  const navigate=(p:Page)=>{
    setPage(p); setNotice('')
    if (p === 'Admin') pushPath('/admin')
    else if (p === 'Match centre') pushPath('/')
  }

  const handleAuthenticated = (newToken: string, authedUser: AuthUser) => {
    localStorage.setItem('authToken', newToken)
    setToken(newToken)
    setUser(authedUser)
    setNotice('')
    if (authedUser.role === 'admin') {
      setPage('Admin')
      pushPath('/admin')
    } else {
      setPage('Match centre')
      pushPath('/')
    }
  }

  const logout = async () => {
    try { await api('/api/auth/logout', {}) } catch {}
    localStorage.removeItem('authToken')
    setToken('')
    setUser(null)
    setPage('Match centre')
    setAuthMode('login')
    pushPath('/login')
    setNotice('')
  }

  const predict=async()=>{
    if(choice===null||!ball){setNotice('Choose a run bucket first.');return}
    setBusy(true)
    try {await api('/api/matches/demo/predictions',{choice,innings:ball.innings,over:nextOver(ball)});setNotice('Prediction submitted.');setChoice(null)}
    catch(e){setNotice((e as Error).message)} finally {setBusy(false)}
  }

  const sendChat=async(e:FormEvent)=>{
    e.preventDefault()
    if(!message.trim()){setNotice('Enter a message.');return}
    setBusy(true)
    try {await api('/api/matches/demo/chat',{message:message.trim()});setMessage('');setNotice('')}
    catch(err){setNotice((err as Error).message)} finally {setBusy(false)}
  }

  const ask=async(q:string)=>{
    if(!q.trim())return
    setBusy(true)
    try {const r=await api<{answer:string}>('/api/matches/demo/ask',{question:q});setAnswers(old=>[...old,{q,a:r.answer}]);setQuestion('');setNotice('')}
    catch(e){setNotice((e as Error).message)} finally {setBusy(false)}
  }

  if (!authReady) {
    return (
      <div className="auth-shell">
        <div className="auth-loading" role="status">
          <Loader2 size={24} className="spin" />
          <span>Loading Krikbuzz Live…</span>
        </div>
      </div>
    )
  }

  if (!user) {
    return (
      <AuthView
        mode={authMode}
        onSwitchMode={next => { setAuthMode(next); pushPath(next === 'signup' ? '/signup' : '/login') }}
        onAuthenticated={handleAuthenticated}
        api={api}
      />
    )
  }

  const navPages:Page[] = user.role === 'admin' ? [...basePages, 'Admin'] : basePages

  const predictionCard=<section className="panel prediction">
    <div className="section-top"><span className="icon-box lime"><Target size={19}/></span><div><div className="eyebrow">PLAY ALONG</div><h2>Over prediction</h2></div></div>
    <p className="muted">{ball?`Innings ${ball.innings} · Over ${nextOver(ball)+1}. Predict the runs before it starts.`:'Predict the runs in the next over and earn points.'}</p>
    <div className="bucket-row">{['0–5','6–10','11+'].map((v,i)=><button key={v} aria-pressed={choice===i} className={choice===i?'selected':''} onClick={()=>setChoice(i)}>{v}<small>runs</small></button>)}</div>
    <button className="primary" disabled={busy||!ball} onClick={predict}>Submit as {user.name} <ArrowRight size={16}/></button>
  </section>

  const aiCard=<section className="panel ai-card">
    <div className="section-top"><span className="icon-box violet"><Sparkles size={19}/></span><div><div className="eyebrow">MATCH INTELLIGENCE</div><h2>Ask the Match AI</h2></div></div>
    <p className="muted">Get instant answers from the live match data.</p>
    <button className="outline" onClick={()=>navigate('Match AI')}><Bot size={17}/> Open AI assistant <ArrowRight size={16}/></button>
  </section>

  return <><header><div className="header-inner"><button className="brand" onClick={()=>navigate('Match centre')}><Mark/><span>Krikbuzz<span className="brand-live"> Live</span></span></button>
    <nav aria-label="Main navigation">{navPages.map(p=><button key={p} aria-current={page===p?'page':undefined} className={page===p?'active':''} onClick={()=>navigate(p)}>{p}</button>)}</nav>
    <div className="header-actions">
      <div className="header-status" role="status"><i className={connection.startsWith('Live')?'pulse':'offline'}/>{connection}</div>
      <div className="user-pill">
        <UserCheck size={14}/><span>{user.name}</span>{user.role==='admin'&&<b className="role-tag">ADMIN</b>}
        <button className="icon-btn" title="Log out" aria-label="Log out" onClick={logout}><LogOut size={15}/></button>
      </div>
    </div></div></header>

    <main><div className="breadcrumb"><span>CRICKET</span><ChevronRight size={13}/><span>LIVE EXPERIENCE</span></div>
    <div className="page-heading"><div><h1>{page}</h1><p>{page==='Match centre'?'Your real-time cricket dashboard.':page==='Scorecard'?'Batting figures from recorded deliveries.':page==='Predictions'?'Make your next-over picks.':page==='Leaderboard'?'Fan standings for this match.':page==='Fan chat'?'Join the match conversation.':page==='Admin'?'Manage users, chat moderation, and simulator.':'Explore verified match statistics.'}</p></div>
      <span className="edition"><Radio size={15}/> LIVE COVERAGE</span></div>
    {error&&<div role="status" className="notice">{ball?'Showing the last saved score. ':''}{error} Retrying automatically.</div>}
    {notice&&<div role="status" className="notice">{notice}</div>}
    {page==='Match centre' ? <div className="dashboard"><div className="main-column">
      <section className="score-card">
        <div className="score-top"><span className="live-pill"><i className="pulse"/> LIVE MATCH</span><span className="match-format">T20 · DEMO SERIES</span></div>
        <div className="score-body"><div className="score-info"><div className="team-caption">BATTING</div>
          <h2>{ball && ball.innings%2===0?'Delhi Falcons':'Mumbai Meteors'}</h2>
          <div className="big-score">{ball?ball.runs:'—'}<span>/{ball?.wickets??0}</span></div>
          <div className="score-meta"><span><Clock size={15}/> {ball?overText(ball.legal_count):'0.0'} overs</span><b/><span><Activity size={15}/> RR {ball?.legal_count?(ball.runs*6/ball.legal_count).toFixed(2):'0.00'}</span></div>
        </div><Stadium/></div>
        <div className="score-footer"><span><MapPin size={15}/> Wankhede Stadium</span><span>Innings {ball?.innings??1}</span></div>
      </section>
      <section className="panel over-panel"><div className="row-between"><div className="section-top compact"><span className="icon-box lime"><CircleDot size={18}/></span><div><div className="eyebrow">BALL BY BALL</div><h2>Recent deliveries</h2></div></div><span className="subtle">Latest first</span></div>
        <div className="balls">{recent.slice(-12).reverse().map(b=><span title={'Delivery '+b.seq} key={b.seq} className={'ball '+tone(b)}>{label(b)}</span>)}{!recent.length&&<span className="muted">Waiting for deliveries…</span>}</div>
      </section>
      <section className="panel commentary"><div className="section-top"><span className="icon-box blue"><MessageCircle size={18}/></span><div><div className="eyebrow">LIVE FEED</div><h2>Commentary</h2></div><span className="feed-live"><i className="pulse"/> LIVE</span></div>
        {recent.slice(-8).reverse().map(b=><div className="comment-row" key={b.seq}><span className="over-index">{b.over}.{b.ball_in_over}</span><span className={'ball small '+tone(b)}>{label(b)}</span><p>{b.commentary||'Delivery recorded.'}</p></div>)}
        {!recent.length&&<p className="muted">Loading commentary…</p>}
      </section>
    </div><aside>{predictionCard}{aiCard}<section className="panel quick"><div className="section-top"><span className="icon-box amber"><Trophy size={18}/></span><div><div className="eyebrow">FAN STANDINGS</div><h2>Leaderboard</h2></div></div><button className="text-link" onClick={()=>navigate('Leaderboard')}>View standings <ArrowRight size={16}/></button></section>
      <section className="panel"><button className="outline" aria-pressed={notifications} onClick={toggleNotifications}><Bell size={17}/> {notifications?'Disable wicket alerts':'Enable wicket alerts'}</button></section>
      {summary.highlights.length>0&&<section className="panel"><div className="eyebrow">INNINGS {summary.innings}</div><h2>Innings highlights</h2><ul>{summary.highlights.map(h=><li key={h}>{h}</li>)}</ul></section>}
      </aside></div>
      : <div className="single">
        {page==='Match pulse'&&<MatchPulse/>}
        {page==='Analysis'&&<OverAnalysis seq={ball?.seq} innings={ball?.innings}/>}
        {page==='Scorecard'&&<section className="panel">
          <div className="row-between"><h2>Batting scorecard</h2>
            <select aria-label="Select innings" value={cardInnings} onChange={e=>{setCardInnings(Number(e.target.value));setCard(null)}}>
              <option value={0}>Current innings</option>
              {Array.from({length:Math.max(0,(ball?.innings||1)-1)},(_,i)=><option key={i+1} value={i+1}>Innings {i+1}</option>)}
            </select>
          </div>
          {card?<><p className="muted">{card.team} · {card.runs}/{card.wickets} · {overText(card.legal_count)} overs</p>
            <div className="table-wrap"><table><thead><tr><th>Batter</th><th>R</th><th>B</th><th>4s</th><th>6s</th><th>SR</th></tr></thead>
              <tbody>{card.batters.map(p=><tr key={p.name}><th scope="row">{p.name}<small>{p.out?'Out':'Not out'}</small></th><td>{p.runs}</td><td>{p.balls}</td><td>{p.fours}</td><td>{p.sixes}</td><td>{p.strike_rate??'—'}</td></tr>)}</tbody></table></div>
            <p className="muted">Extras · {card.extras}</p></>:<p className="muted">Loading scorecard…</p>}
        </section>}
        {page==='Predictions'&&predictionCard}
        {page==='Leaderboard'&&<section className="panel"><div className="section-top"><span className="icon-box amber"><Trophy size={19}/></span><h2>Fan standings</h2></div>{leaders.length?leaders.map((l,i)=><div className="comment-row" key={l.name}><b>#{i+1}</b><p>{l.name}</p><strong>{l.points} pts</strong></div>):<p className="muted">No settled predictions yet.</p>}</section>}
        {page==='Fan chat'&&<section className="panel"><div className="section-top"><span className="icon-box blue"><MessageCircle size={19}/></span><h2>Match conversation</h2></div>
          <div className="chat-log">{chat.length?chat.map(c=><div className="chat-line" key={c.id}><strong>{c.name}</strong><p>{c.message}</p></div>):<p className="muted">Be the first fan to comment.</p>}</div>
          <form onSubmit={sendChat}><input aria-label="Chat message" placeholder={`Message as ${user.name}`} value={message} maxLength={500} onChange={e=>setMessage(e.target.value)}/><button className="primary" disabled={busy}>Send message <Send size={16}/></button></form></section>}
        {page==='Match AI'&&<section className="panel"><div className="section-top"><span className="icon-box violet"><Sparkles size={19}/></span><h2>Match assistant</h2></div>
          <div className="suggestions">{['Who is the top scorer?','What is the run rate?','What happened in the last over?'].map(q=><button key={q} disabled={busy} onClick={()=>ask(q)}>{q}</button>)}</div>
          {answers.map((a,i)=><div className="chat-line" key={i}><strong>{a.q}</strong><p>{a.a}</p></div>)}
          <form onSubmit={e=>{e.preventDefault();ask(question)}}><input aria-label="Ask about this match" placeholder="Ask about this match" value={question} maxLength={500} onChange={e=>setQuestion(e.target.value)}/><button type="button" className="outline" onClick={voice}><Mic size={16}/> Voice input</button><button className="primary" disabled={busy}>Ask question <Send size={16}/></button></form></section>}
        {page==='Admin'&&user.role==='admin'&&<AdminPanel api={api} currentUserId={user.id} chat={chat} onChatDeleted={id=>setChat(old=>old.filter(c=>c.id!==id))} onReset={()=>{cursor.current=0;setRecent([]);setBall(null)}} setNotice={setNotice}/>}
      </div>}
    <footer><span>Krikbuzz Live</span><span><Wifi size={14}/> {connection} feed</span></footer>
    </main></>
}
