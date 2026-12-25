import {useEffect, useState} from 'react'

type Pulse = {last_delivery:number|null; deliveries:number; connected_here:number; chat_last_minute:number}

export default function MatchPulse() {
  const [pulse,setPulse]=useState<Pulse|null>(null)
  const [error,setError]=useState('')
  useEffect(()=>{
    let active=true
    const refresh=async()=>{
      try {
        const response=await fetch((import.meta.env.VITE_API_URL||'')+'/api/matches/demo/pulse')
        if(!response.ok) throw new Error('Unable to load match activity.')
        const data:Pulse=await response.json()
        if(active){setPulse(data);setError('')}
      } catch {
        if(active)setError('Match activity is temporarily unavailable.')
      }
    }
    refresh()
    const timer=setInterval(refresh,5000)
    return ()=>{active=false;clearInterval(timer)}
  },[])
  return <section className="panel">
    <div className="eyebrow">MATCH ACTIVITY</div>
    <h2>Match pulse</h2>
    <p className="muted">Live activity from the match server, refreshed every five seconds.</p>
    {error&&<p role="status" className="notice">{error}</p>}
    {!pulse&&!error&&<p className="muted">Loading activity…</p>}
    {pulse&&<dl className="metric-grid">
      <div><dt>Connected fans on this server</dt><dd>{pulse.connected_here}</dd></div>
      <div><dt>Stored deliveries</dt><dd>{pulse.deliveries}</dd></div>
      <div><dt>Chat messages in the last minute</dt><dd>{pulse.chat_last_minute}</dd></div>
      <div><dt>Last delivery</dt><dd>{pulse.last_delivery?new Date(pulse.last_delivery*1000).toLocaleTimeString():'No deliveries yet'}</dd></div>
    </dl>}
  </section>
}
