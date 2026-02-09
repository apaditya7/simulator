import React, { useEffect, useMemo, useRef, useState } from 'react'

const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8000'
const WS_URL = import.meta.env.VITE_WS_URL || 'ws://localhost:8000/ws'

function Header() {
  return (
    <div className="header">
      <div className="title">SGX L2 Replay</div>
      <div className="tag">Deterministic snapshots • Simulated market orders</div>
    </div>
  )
}

function Controls({onNext,onReset,playing,setPlaying,speed,setSpeed}){
  return (
    <div className="toolbar">
      <button className="btn" onClick={onNext} title="Next (N)">▶ Next</button>
      <button className="btn btn-primary" onClick={()=>setPlaying(p=>!p)} title="Play/Pause (Space)">{playing? '❚❚ Pause':'► Play'}</button>
      <label className="sub" style={{display:'flex',alignItems:'center',gap:6}}>
        Speed (ms)
        <input type="number" min={50} step={50} value={speed} onChange={e=>setSpeed(Number(e.target.value)||500)} />
      </label>
      <button className="btn" onClick={onReset}>↺ Reset</button>
    </div>
  )
}

function OrderControls({onBuy,onSell}){
  const [qty, setQty] = useState(50)
  const presets = [10,50,100]
  return (
    <div className="orders">
      <input type="number" min={1} step={1} value={qty} onChange={e=>setQty(Math.max(1, Number(e.target.value)||1))} />
      <button className="btn btn-buy" onClick={()=>onBuy(qty)}>Buy</button>
      <button className="btn btn-sell" onClick={()=>onSell(qty)}>Sell</button>
      <span className="sub">Quick:</span>
      {presets.map(n=> (
        <button key={n} className="btn" onClick={()=>setQty(n)}>{n}</button>
      ))}
    </div>
  )
}

function fmt(n, d=2){
  if(n==null || Number.isNaN(n)) return '-'
  return Number(n).toFixed(d)
}

function MetricsPanel({metrics}){
  const items = [
    ['Best Bid', fmt(metrics?.best_bid,2)],
    ['Best Ask', fmt(metrics?.best_ask,2)],
    ['Mid', fmt(metrics?.mid,2)],
    ['Spread (bps)', fmt(metrics?.spread_bps,2)],
    ['Total Bid Size', fmt(metrics?.total_bid_size,0)],
    ['Total Ask Size', fmt(metrics?.total_ask_size,0)],
    ['OBI_5', fmt(metrics?.obi_5,2)],
  ]
  return (
    <div className="metrics">
      {items.map(([k,v])=> (
        <div key={k} className="metric">
          <div className="k">{k}</div>
          <div className="v">{v}</div>
        </div>
      ))}
    </div>
  )
}

function BookLadder({book, lastOrder}){
  const bid = book?.bid || []
  const ask = book?.ask || []
  const maxBid = Math.max(1, ...bid.map(r=>r.size||0))
  const maxAsk = Math.max(1, ...ask.map(r=>r.size||0))
  const touched = lastOrder?.levels_touched || 0
  const touchedSide = lastOrder?.side

  return (
    <div className="ladder">
      <div className="panel">
        <h3>Bids</h3>
        <table className="table">
          <thead>
            <tr><th align="left">Lvl</th><th align="right">Price</th><th align="right">Size</th></tr>
          </thead>
          <tbody>
            {bid.map((r, idx)=> {
              const hl = touchedSide==='sell' && idx < touched
              const w = (r.size||0) / maxBid * 100
              return (
                <tr key={'b'+r.level} className={hl? 'row-buy':''}>
                  <td>{r.level}</td>
                  <td align="right">{fmt(r.price,2)}</td>
                  <td align="right" className="size-bar" style={{position:'relative'}}>
                    <span className="bar bar-bid" style={{width: w+'%'}} />
                    <span style={{position:'relative'}}>{fmt(r.size,0)}</span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <div className="panel">
        <h3>Asks</h3>
        <table className="table">
          <thead>
            <tr><th align="left">Lvl</th><th align="right">Price</th><th align="right">Size</th></tr>
          </thead>
          <tbody>
            {ask.map((r, idx)=> {
              const hl = touchedSide==='buy' && idx < touched
              const w = (r.size||0) / maxAsk * 100
              return (
                <tr key={'a'+r.level} className={hl? 'row-sell':''}>
                  <td>{r.level}</td>
                  <td align="right">{fmt(r.price,2)}</td>
                  <td align="right" className="size-bar">
                    <span className="bar bar-ask" style={{width: w+'%'}} />
                    <span style={{position:'relative'}}>{fmt(r.size,0)}</span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function MiniChart({points=[], color='#3b82f6'}){
  const w=400, h=60, pad=4
  const clean = points.filter(Number.isFinite)
  if(clean.length<2) return <div className="chart" />
  const xs = clean.map((_,i)=> i)
  const min = Math.min(...clean), max = Math.max(...clean)
  const scaleX = (i)=> pad + i*(w-2*pad)/(clean.length-1)
  const scaleY = (v)=> h-pad - (v-min)/(max-min || 1) * (h-2*pad)
  const d = clean.map((v,i)=> `${i?'L':'M'}${scaleX(i)},${scaleY(v)}`).join(' ')
  return (
    <svg className="chart" viewBox={`0 0 ${w} ${h}`}>
      <path d={d} fill="none" stroke={color} strokeWidth="2" />
    </svg>
  )
}

function DepthMap({book}){
  const bid = book?.bid || []
  const ask = book?.ask || []
  const max = Math.max(1, ...bid.map(r=>r.size||0), ...ask.map(r=>r.size||0))
  return (
    <div className="depth-grid">
      <div className="depth-side">
        {ask.map((r)=> {
          const intensity = (r.size||0) / max
          return (
            <div key={'ask'+r.level} className="cell cell-ask" title={`A${r.level} ${fmt(r.price,2)} x ${fmt(r.size,0)}`} style={{opacity: Math.max(0.15, Math.min(0.9, intensity))}}>
              A{r.level}
            </div>
          )
        })}
      </div>
      <div className="depth-side">
        {bid.map((r)=> {
          const intensity = (r.size||0) / max
          return (
            <div key={'bid'+r.level} className="cell cell-bid" title={`B${r.level} ${fmt(r.price,2)} x ${fmt(r.size,0)}`} style={{opacity: Math.max(0.15, Math.min(0.9, intensity))}}>
              B{r.level}
            </div>
          )
        })}
      </div>
    </div>
  )
}

export default function App(){
  const [state, setState] = useState(null)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(500)
  const [toasts, setToasts] = useState([])
  const [spreadSeries, setSpreadSeries] = useState([])
  const wsRef = useRef(null)

  useEffect(()=>{
    const ws = new WebSocket(WS_URL)
    wsRef.current = ws
    ws.onmessage = (ev)=>{
      try{
        const msg = JSON.parse(ev.data)
        setState(msg)
        const sb = msg?.metrics?.spread_bps
        if(Number.isFinite(sb)){
          setSpreadSeries(s=> {
            const next = [...s, sb]
            if(next.length>120) next.shift()
            return next
          })
        }
        if(msg?.last_order){
          if(msg.last_order.filled===0){
            pushToast('Order rejected: insufficient depth', 'err')
          } else if(msg.last_order.avg_price!=null){
            pushToast(`${msg.last_order.side.toUpperCase()} ${msg.last_order.lots} @ ${fmt(msg.last_order.avg_price,2)} (cost ${fmt(msg.last_order.exec_cost,3)})`, 'ok')
          }
        }
      }catch{}
    }
    ws.onclose = ()=>{
      wsRef.current = null
    }
    return ()=>{
      ws.close()
    }
  }, [])

  // Autoplay: call next_tick on an interval
  useEffect(()=>{
    if(!playing) return
    const id = setInterval(()=>{
      fetch(`${API_BASE}/next_tick`, {method:'POST'})
    }, Math.max(50, speed))
    return ()=> clearInterval(id)
  }, [playing, speed])

  const onNext = ()=> fetch(`${API_BASE}/next_tick`, {method:'POST'})
  const onReset = ()=> fetch(`${API_BASE}/reset`, {method:'POST'})
  const onBuy = (lots)=> fetch(`${API_BASE}/market_order`, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({side:'buy', lots})})
  const onSell = (lots)=> fetch(`${API_BASE}/market_order`, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({side:'sell', lots})})

  // Toast helper
  const pushToast = (text, kind='ok')=> {
    const id = Math.random().toString(36).slice(2)
    setToasts(t=> [...t, {id, text, kind}])
    setTimeout(()=> setToasts(t=> t.filter(x=> x.id!==id)), 2500)
  }

  // Keyboard shortcuts
  useEffect(()=>{
    const onKey = (e)=>{
      if(e.code === 'Space') { e.preventDefault(); setPlaying(p=>!p); }
      if(e.key === 'n' || e.key === 'N') onNext()
      if(e.key === 'b' || e.key === 'B') onBuy(50)
      if(e.key === 's' || e.key === 'S') onSell(50)
      if(e.key === 'r' || e.key === 'R') onReset()
    }
    window.addEventListener('keydown', onKey)
    return ()=> window.removeEventListener('keydown', onKey)
  }, [])

  return (
    <div className="container">
      <Header />
      <Controls onNext={onNext} onReset={onReset} playing={playing} setPlaying={setPlaying} speed={speed} setSpeed={setSpeed} />
      <div className="sub" style={{marginBottom:8}}>Time: {state?.datetime || '-' } • Index: {state?.idx ?? '-'}</div>
      <div className="grid">
        <div>
          <div className="panel" style={{marginBottom:12}}>
            <h3>Order Controls</h3>
            <OrderControls onBuy={onBuy} onSell={onSell} />
          </div>
          <div className="panel">
            <h3>Order Book</h3>
            <BookLadder book={state?.book || {bid:[], ask:[]}} lastOrder={state?.last_order} />
          </div>
          <div className="panel" style={{marginTop:12}}>
            <h3>Depth Map</h3>
            <DepthMap book={state?.book || {bid:[], ask:[]}} />
          </div>
        </div>
        <div>
          <div className="panel" style={{marginBottom:12}}>
            <h3>Top Metrics</h3>
            <MetricsPanel metrics={state?.metrics || {}} />
          </div>
          <div className="panel">
            <h3>Spread (bps)</h3>
            <MiniChart points={spreadSeries} color={'#3b82f6'} />
          </div>
          {state?.last_order && (
            <div className="panel" style={{marginTop:12}}>
              <h3>Last Order</h3>
              <pre style={{margin:0,whiteSpace:'pre-wrap'}}>{JSON.stringify(state.last_order, null, 2)}</pre>
            </div>
          )}
        </div>
      </div>
      <div className="toast-wrap">
        {toasts.map(t=> (
          <div key={t.id} className={`toast ${t.kind}`}>{t.text}</div>
        ))}
      </div>
    </div>
  )}
