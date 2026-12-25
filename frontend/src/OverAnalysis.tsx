import {useEffect, useState} from 'react'

type Over = {over:number; runs:number; wickets:number; extras:number; legal_balls:number}
type Analysis = {innings:number|null; overs:Over[]}

export default function OverAnalysis({seq, innings}:{seq?:number; innings?:number}) {
  const [selected,setSelected]=useState(0)
  const [data,setData]=useState<Analysis|null>(null)
  const [error,setError]=useState('')
  useEffect(()=>{
    let active=true
    const url=(import.meta.env.VITE_API_URL||'')+'/api/matches/demo/analysis'+(selected?'?innings='+selected:'')
    fetch(url).then(r=>{if(!r.ok)throw new Error('Unable to load analysis');return r.json() as Promise<Analysis>})
      .then(result=>{if(active){setData(result);setError('')}})
      .catch(e=>{if(active)setError(e.message)})
    return ()=>{active=false}
  },[seq,selected])
  const max=Math.max(1,...(data?.overs.map(o=>o.runs)||[]))
  return <section className="panel">
    <div className="row-between"><h2>Runs by over</h2>
      <select aria-label="Analysis innings" value={selected} onChange={e=>{setSelected(Number(e.target.value));setData(null)}}>
        <option value={0}>Current innings</option>
        {Array.from({length:Math.max(0,(innings||1)-1)},(_,i)=><option key={i+1} value={i+1}>Innings {i+1}</option>)}
      </select>
    </div>
    {error&&<p role="status" className="notice">{error}</p>}
    {!data?<p className="muted">Loading over analysis…</p>:!data.overs.length?<p className="muted">No deliveries recorded for this innings.</p>:<>
      <p className="muted">Innings {data.innings} · {data.overs.reduce((n,o)=>n+o.runs,0)} runs · {data.overs.reduce((n,o)=>n+o.wickets,0)} wickets</p>
      <div className="over-chart" aria-label="Runs per over chart" role="img">
        {data.overs.map(o=><div className="chart-column" key={o.over} title={`Over ${o.over}: ${o.runs} runs, ${o.wickets} wickets`}>
          <span>{o.runs}</span><div className="chart-bar" style={{height:Math.max(3,120*o.runs/max)}}/>
          <small>{o.over}</small>
        </div>)}
      </div>
      <div className="table-wrap"><table><thead><tr><th>Over</th><th>Runs</th><th>Wkts</th><th>Extras</th><th>Legal balls</th></tr></thead>
        <tbody>{data.overs.map(o=><tr key={o.over}><th scope="row">{o.over}</th><td>{o.runs}</td><td>{o.wickets}</td><td>{o.extras}</td><td>{o.legal_balls}</td></tr>)}</tbody>
      </table></div>
    </>}
  </section>
}
