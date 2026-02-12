import React, { useEffect, useMemo, useRef, useState } from 'react'

const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8000'
const WS_URL = import.meta.env.VITE_WS_URL || 'ws://localhost:8000/ws'

function Header() {
  return (
    <>
      <div className="header">
        <div className="title">SGX L2 Order Book Simulator</div>
        <div className="tag">Market Quality & Execution Analysis Platform</div>
      </div>
      <div className="info-panel">
        <div className="info-title">📊 How This Works</div>
        <div className="info-content">
          <span><strong>Data:</strong> Replays 130K+ historical order book snapshots from SGX. Each snapshot shows the top 10 bid/ask price levels and available liquidity.</span>
          <span><strong>Controls:</strong> <em>Next</em> advances one snapshot | <em>Play/Pause</em> auto-replays | <em>Speed</em> controls replay rate | <em>Reset</em> returns to start</span>
          <span><strong>Simulate Orders:</strong> <em>Buy</em> executes a market order on the ask side | <em>Sell</em> executes on the bid side | Shows execution cost from consuming visible liquidity</span>
          <span><strong>Metrics:</strong> Spread (transaction cost), Depth (available liquidity), OBI_5 (order book imbalance), Execution Cost (slippage from best price)</span>
          <span><strong>Charts:</strong> Live spread and mid-price trends | Session statistics (min/max/avg) | Trade replay showing all executed orders</span>
          <span><strong>Assignment Link:</strong> Demonstrates real-time market data handling, order execution simulation, and liquidity analysis from Tasks 1 & 2</span>
        </div>
      </div>
    </>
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
    ['Best Bid', fmt(metrics?.best_bid,2), 'Highest price buyers are willing to pay'],
    ['Best Ask', fmt(metrics?.best_ask,2), 'Lowest price sellers are willing to accept'],
    ['Mid', fmt(metrics?.mid,2), 'Average of best bid and best ask'],
    ['Spread (bps)', fmt(metrics?.spread_bps,2), 'Difference between ask and bid in basis points (0.01%)'],
    ['Total Bid Size', fmt(metrics?.total_bid_size,0), 'Total quantity available to buy across all 10 levels'],
    ['Total Ask Size', fmt(metrics?.total_ask_size,0), 'Total quantity available to sell across all 10 levels'],
    ['OBI_5', fmt(metrics?.obi_5,2), 'Order Book Imbalance: (Bid₅-Ask₅)/(Bid₅+Ask₅). Positive = more bid pressure'],
  ]
  return (
    <div className="metrics">
      {items.map(([k,v,tooltip])=> (
        <div key={k} className="metric" title={tooltip}>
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
  const maxDepth = Math.max(1, ...bid.map(r=>r.size||0), ...ask.map(r=>r.size||0))
  const touched = lastOrder?.levels_touched || 0
  const touchedSide = lastOrder?.side

  // Calculate mid price
  const bestBid = bid[0]?.price || 0
  const bestAsk = ask[0]?.price || 0
  const midPrice = (bestBid + bestAsk) / 2

  return (
    <div className="ladder-vertical">
      {/* Asks - top to bottom (reversed, highest first) */}
      <div className="ladder-section ladder-asks">
        {[...ask].reverse().map((r, idx)=> {
          const originalIdx = ask.length - 1 - idx
          const hl = touchedSide==='buy' && originalIdx < touched
          const w = (r.size||0) / maxDepth * 100
          return (
            <div key={'a'+r.level} className={`ladder-row ${hl? 'ladder-row-touched':''}`}>
              <span className="ladder-bar ladder-bar-ask" style={{width: w+'%'}} />
              <span className="ladder-price ladder-price-ask">{fmt(r.price,2)}</span>
              <span className="ladder-size">{fmt(r.size,0)}</span>
            </div>
          )
        })}
      </div>

      {/* Spread / Mid Price */}
      <div className="ladder-spread">
        <div className="spread-value">{fmt(midPrice,2)}</div>
        <div className="spread-label">MID PRICE</div>
        <div className="spread-delta">{fmt(bestAsk - bestBid, 2)} spread</div>
      </div>

      {/* Bids - top to bottom */}
      <div className="ladder-section ladder-bids">
        {bid.map((r, idx)=> {
          const hl = touchedSide==='sell' && idx < touched
          const w = (r.size||0) / maxDepth * 100
          return (
            <div key={'b'+r.level} className={`ladder-row ${hl? 'ladder-row-touched':''}`}>
              <span className="ladder-bar ladder-bar-bid" style={{width: w+'%'}} />
              <span className="ladder-price ladder-price-bid">{fmt(r.price,2)}</span>
              <span className="ladder-size">{fmt(r.size,0)}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function MiniChart({points=[], color='#3b82f6', label=''}){
  const w=400, h=60, pad=4
  const clean = points.filter(Number.isFinite)
  if(clean.length<2) return <div className="chart" style={{display:'flex',alignItems:'center',justifyContent:'center',color:'#999',fontSize:12}}>Collecting data...</div>
  const xs = clean.map((_,i)=> i)
  const min = Math.min(...clean), max = Math.max(...clean)
  const scaleX = (i)=> pad + i*(w-2*pad)/(clean.length-1)
  const scaleY = (v)=> h-pad - (v-min)/(max-min || 1) * (h-2*pad)
  const d = clean.map((v,i)=> `${i?'L':'M'}${scaleX(i)},${scaleY(v)}`).join(' ')
  return (
    <div style={{position:'relative'}}>
      <svg className="chart" viewBox={`0 0 ${w} ${h}`}>
        <path d={d} fill="none" stroke={color} strokeWidth="2" />
      </svg>
      {label && <div style={{position:'absolute',top:4,right:4,fontSize:10,color:'#999',background:'rgba(255,255,255,0.8)',padding:'2px 6px',borderRadius:3}}>{label}</div>}
    </div>
  )
}

function DepthMap({book, snapshotBook, lastOrder}){
  const bid = book?.bid || []
  const ask = book?.ask || []
  const snapBid = snapshotBook?.bid || []
  const snapAsk = snapshotBook?.ask || []
  const max = Math.max(1, ...snapBid.map(r=>r.size||0), ...snapAsk.map(r=>r.size||0))

  const touchedLevels = lastOrder?.levels_touched || 0
  const touchedSide = lastOrder?.side

  return (
    <div className="depth-grid">
      <div className="depth-side">
        <div style={{fontSize:11,fontWeight:600,marginBottom:4,textAlign:'center',gridColumn:'1/-1'}}>Ask (Buy Side)</div>
        {ask.map((r, idx)=> {
          const originalSize = snapAsk[idx]?.size || 0
          const currentSize = r.size || 0
          const consumed = originalSize - currentSize
          const wasTouched = touchedSide === 'buy' && idx < touchedLevels
          const intensity = originalSize / max

          return (
            <div
              key={'ask'+r.level}
              className={`cell cell-ask ${wasTouched ? 'cell-consumed' : ''}`}
              title={`A${r.level} @ ${fmt(r.price,2)}\nOriginal: ${fmt(originalSize,0)}\nRemaining: ${fmt(currentSize,0)}\n${consumed > 0 ? `Consumed: ${fmt(consumed,0)}` : ''}`}
              style={{
                opacity: wasTouched ? 0.95 : Math.max(0.15, Math.min(0.9, intensity)),
                border: wasTouched ? '2px solid #22c55e' : '1px solid var(--border)',
              }}
            >
              <div style={{fontSize:10}}>{wasTouched ? '✓' : ''} A{r.level}</div>
              {consumed > 0 && <div style={{fontSize:9,marginTop:2}}>-{fmt(consumed,0)}</div>}
            </div>
          )
        })}
      </div>
      <div className="depth-side">
        <div style={{fontSize:11,fontWeight:600,marginBottom:4,textAlign:'center',gridColumn:'1/-1'}}>Bid (Sell Side)</div>
        {bid.map((r, idx)=> {
          const originalSize = snapBid[idx]?.size || 0
          const currentSize = r.size || 0
          const consumed = originalSize - currentSize
          const wasTouched = touchedSide === 'sell' && idx < touchedLevels
          const intensity = originalSize / max

          return (
            <div
              key={'bid'+r.level}
              className={`cell cell-bid ${wasTouched ? 'cell-consumed' : ''}`}
              title={`B${r.level} @ ${fmt(r.price,2)}\nOriginal: ${fmt(originalSize,0)}\nRemaining: ${fmt(currentSize,0)}\n${consumed > 0 ? `Consumed: ${fmt(consumed,0)}` : ''}`}
              style={{
                opacity: wasTouched ? 0.95 : Math.max(0.15, Math.min(0.9, intensity)),
                border: wasTouched ? '2px solid #dc2626' : '1px solid var(--border)',
              }}
            >
              <div style={{fontSize:10}}>{wasTouched ? '✓' : ''} B{r.level}</div>
              {consumed > 0 && <div style={{fontSize:9,marginTop:2}}>-{fmt(consumed,0)}</div>}
            </div>
          )
        })}
      </div>
    </div>
  )
}

function StatsPanel({spreadSeries, priceSeries}){
  const spreadStats = useMemo(()=>{
    const valid = spreadSeries.filter(Number.isFinite)
    if(valid.length === 0) return {min:'-',max:'-',avg:'-',current:'-'}
    return {
      min: fmt(Math.min(...valid),2),
      max: fmt(Math.max(...valid),2),
      avg: fmt(valid.reduce((a,b)=>a+b,0)/valid.length,2),
      current: fmt(valid[valid.length-1],2)
    }
  }, [spreadSeries])

  const priceStats = useMemo(()=>{
    const valid = priceSeries.filter(Number.isFinite)
    if(valid.length === 0) return {min:'-',max:'-',avg:'-',current:'-'}
    return {
      min: fmt(Math.min(...valid),2),
      max: fmt(Math.max(...valid),2),
      avg: fmt(valid.reduce((a,b)=>a+b,0)/valid.length,2),
      current: fmt(valid[valid.length-1],2)
    }
  }, [priceSeries])

  return (
    <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:12}}>
      <div>
        <h4 style={{margin:'0 0 8px 0',fontSize:13,color:'#666'}}>Spread Statistics (bps)</h4>
        <div style={{display:'grid',gridTemplateColumns:'auto 1fr',gap:'4px 12px',fontSize:12}}>
          <span style={{color:'#666'}}>Current:</span><span style={{fontWeight:600}}>{spreadStats.current}</span>
          <span style={{color:'#666'}}>Min:</span><span>{spreadStats.min}</span>
          <span style={{color:'#666'}}>Max:</span><span>{spreadStats.max}</span>
          <span style={{color:'#666'}}>Avg:</span><span>{spreadStats.avg}</span>
        </div>
      </div>
      <div>
        <h4 style={{margin:'0 0 8px 0',fontSize:13,color:'#666'}}>Mid Price Statistics</h4>
        <div style={{display:'grid',gridTemplateColumns:'auto 1fr',gap:'4px 12px',fontSize:12}}>
          <span style={{color:'#666'}}>Current:</span><span style={{fontWeight:600}}>{priceStats.current}</span>
          <span style={{color:'#666'}}>Min:</span><span>{priceStats.min}</span>
          <span style={{color:'#666'}}>Max:</span><span>{priceStats.max}</span>
          <span style={{color:'#666'}}>Avg:</span><span>{priceStats.avg}</span>
        </div>
      </div>
    </div>
  )
}

function TradeReplay({orders}){
  if(orders.length === 0) return <div style={{color:'#999',fontSize:12,padding:8}}>No orders executed yet</div>
  return (
    <div style={{maxHeight:200,overflowY:'auto',fontSize:12}}>
      <table style={{width:'100%',borderCollapse:'collapse'}}>
        <thead style={{position:'sticky',top:0,background:'white'}}>
          <tr style={{borderBottom:'1px solid #eee'}}>
            <th align="left" style={{padding:'4px 8px',fontWeight:600}}>Time</th>
            <th align="left" style={{padding:'4px 8px',fontWeight:600}}>Side</th>
            <th align="right" style={{padding:'4px 8px',fontWeight:600}}>Qty</th>
            <th align="right" style={{padding:'4px 8px',fontWeight:600}}>Avg Px</th>
            <th align="right" style={{padding:'4px 8px',fontWeight:600}}>Cost</th>
            <th align="right" style={{padding:'4px 8px',fontWeight:600}}>Lvls</th>
          </tr>
        </thead>
        <tbody>
          {orders.map((o,idx)=> (
            <tr key={idx} style={{borderBottom:'1px solid #f5f5f5'}}>
              <td style={{padding:'4px 8px',fontFamily:'monospace',fontSize:11}}>{o.time}</td>
              <td style={{padding:'4px 8px'}}>
                <span style={{
                  padding:'2px 6px',
                  borderRadius:3,
                  fontSize:11,
                  fontWeight:600,
                  background: o.side==='buy'?'#dcfce7':'#fee2e2',
                  color: o.side==='buy'?'#166534':'#991b1b'
                }}>
                  {o.side.toUpperCase()}
                </span>
              </td>
              <td align="right" style={{padding:'4px 8px'}}>{o.lots}</td>
              <td align="right" style={{padding:'4px 8px',fontFamily:'monospace'}}>{fmt(o.avg_price,2)}</td>
              <td align="right" style={{padding:'4px 8px',fontFamily:'monospace',color:o.exec_cost>0?'#dc2626':'#16a34a'}}>{fmt(o.exec_cost,3)}</td>
              <td align="right" style={{padding:'4px 8px'}}>{o.levels_touched}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function App(){
  const [state, setState] = useState(null)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(500)
  const [toasts, setToasts] = useState([])
  const [spreadSeries, setSpreadSeries] = useState([])
  const [priceSeries, setPriceSeries] = useState([])
  const [orderHistory, setOrderHistory] = useState([])
  const [updateCount, setUpdateCount] = useState(0)
  const [startTime, setStartTime] = useState(Date.now())
  const [wsStatus, setWsStatus] = useState('connecting')
  const [backendReady, setBackendReady] = useState(false)
  const wsRef = useRef(null)

  // Check if backend is ready before connecting WebSocket
  useEffect(()=>{
    let checkInterval
    const checkBackend = async () => {
      try {
        const res = await fetch(`${API_BASE}/init`)
        const data = await res.json()
        if (data.ready) {
          setBackendReady(true)
          clearInterval(checkInterval)
        }
      } catch (err) {
        // Backend not ready yet
      }
    }
    checkBackend()
    checkInterval = setInterval(checkBackend, 2000)
    return () => clearInterval(checkInterval)
  }, [])

  useEffect(()=>{
    if (!backendReady) return

    let reconnectTimeout
    let reconnectAttempts = 0
    const maxReconnectDelay = 5000

    const connect = () => {
      setWsStatus('connecting')
      const ws = new WebSocket(WS_URL)
      wsRef.current = ws
      setStartTime(Date.now())

      ws.onopen = () => {
        reconnectAttempts = 0
        setWsStatus('connected')
      }

      ws.onmessage = (ev)=>{
        try{
          const msg = JSON.parse(ev.data)
          setState(msg)
          setUpdateCount(c => c + 1)
          const sb = msg?.metrics?.spread_bps
          const mid = msg?.metrics?.mid
          if(Number.isFinite(sb)){
            setSpreadSeries(s=> {
              const next = [...s, sb]
              if(next.length>120) next.shift()
              return next
            })
          }
          if(Number.isFinite(mid)){
            setPriceSeries(s=> {
              const next = [...s, mid]
              if(next.length>120) next.shift()
              return next
            })
          }
          if(msg?.last_order){
            if(msg.last_order.filled===0){
              pushToast('Order rejected: insufficient depth', 'err')
            } else if(msg.last_order.avg_price!=null){
              pushToast(`${msg.last_order.side.toUpperCase()} ${msg.last_order.lots} @ ${fmt(msg.last_order.avg_price,2)} (cost ${fmt(msg.last_order.exec_cost,3)})`, 'ok')
              // Add to order history
              const time = new Date(msg.datetime).toLocaleTimeString()
              setOrderHistory(h=> [...h, {
                time,
                side: msg.last_order.side,
                lots: msg.last_order.lots,
                avg_price: msg.last_order.avg_price,
                exec_cost: msg.last_order.exec_cost,
                levels_touched: msg.last_order.levels_touched
              }])
            }
          }
        }catch(err){
          console.error('WebSocket message error:', err)
        }
      }

      ws.onclose = ()=>{
        wsRef.current = null
        setWsStatus('disconnected')
        // Exponential backoff reconnect
        reconnectAttempts++
        const delay = Math.min(1000 * Math.pow(2, reconnectAttempts - 1), maxReconnectDelay)
        setWsStatus('reconnecting')
        reconnectTimeout = setTimeout(connect, delay)
      }

      ws.onerror = (err)=>{
        console.error('WebSocket error:', err)
        setWsStatus('error')
      }
    }

    connect()

    return ()=>{
      if (wsRef.current) {
        wsRef.current.close()
      }
      if (reconnectTimeout) {
        clearTimeout(reconnectTimeout)
      }
    }
  }, [backendReady])

  // Autoplay: call next_tick on an interval
  useEffect(()=>{
    if(!playing) return
    const id = setInterval(()=>{
      fetch(`${API_BASE}/next_tick`, {method:'POST'})
    }, Math.max(50, speed))
    return ()=> clearInterval(id)
  }, [playing, speed])

  const onNext = ()=> fetch(`${API_BASE}/next_tick`, {method:'POST'})
  const onReset = ()=> {
    fetch(`${API_BASE}/reset`, {method:'POST'})
    setSpreadSeries([])
    setPriceSeries([])
    setOrderHistory([])
    setUpdateCount(0)
    setStartTime(Date.now())
  }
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
      // Don't trigger shortcuts if user is typing in an input
      if(e.target.tagName === 'INPUT') return

      if(e.code === 'Space') { e.preventDefault(); setPlaying(p=>!p); }
      if(e.key === 'n' || e.key === 'N') onNext()
      if(e.key === 'b' || e.key === 'B') onBuy(50)
      if(e.key === 's' || e.key === 'S') onSell(50)
      if(e.key === 'r' || e.key === 'R') onReset()
    }
    window.addEventListener('keydown', onKey)
    return ()=> window.removeEventListener('keydown', onKey)
  }, [])

  const wsStatusColor = {
    connecting: '#f59e0b',
    connected: '#16a34a',
    disconnected: '#dc2626',
    reconnecting: '#f59e0b',
    error: '#dc2626'
  }[wsStatus] || '#999'

  const wsStatusText = {
    connecting: '⟳ Connecting...',
    connected: '● Connected',
    disconnected: '○ Disconnected',
    reconnecting: '⟳ Reconnecting...',
    error: '✕ Error'
  }[wsStatus] || 'Unknown'

  if (!backendReady) {
    return (
      <div className="container" style={{display:'flex',alignItems:'center',justifyContent:'center',minHeight:'100vh',flexDirection:'column',gap:16}}>
        <div style={{fontSize:24,fontWeight:600}}>🔄 Backend Initializing...</div>
        <div style={{fontSize:14,color:'#666'}}>Loading market data and warming up the engine</div>
        <div style={{fontSize:12,color:'#999',marginTop:8}}>This may take 10-30 seconds on first load</div>
      </div>
    )
  }

  return (
    <div className="container">
      <Header />
      <Controls onNext={onNext} onReset={onReset} playing={playing} setPlaying={setPlaying} speed={speed} setSpeed={setSpeed} />
      <div className="sub" style={{marginBottom:8,display:'flex',gap:16,flexWrap:'wrap',alignItems:'center'}}>
        <span style={{color: wsStatusColor, fontWeight: 500}}>{wsStatusText}</span>
        <span>•</span>
        <span>Time: {state?.datetime || '-'}</span>
        <span>•</span>
        <span>Snapshot: {state?.idx?.toLocaleString() ?? '-'} / {state?.total_rows?.toLocaleString() ?? '-'} ({state?.progress_pct ?? 0}%)</span>
        <span>•</span>
        <span>Playback: {playing ? `${(1000/speed).toFixed(1)}× real-time` : 'Paused'}</span>
        <span>•</span>
        <span title="Updates received per second">Update Rate: {((updateCount / ((Date.now() - startTime) / 1000)) || 0).toFixed(1)} msg/s</span>
        <span>•</span>
        <span title="Server processing latency">Server: {state?.server_latency_us?.toFixed(0) ?? '-'}μs</span>
      </div>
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
            <h3>Liquidity Impact Map</h3>
            <div className="sub" style={{marginBottom:8}}>Shows which levels were consumed by last order (✓ = touched, darker = more liquidity)</div>
            <DepthMap
              book={state?.book || {bid:[], ask:[]}}
              snapshotBook={state?.snapshot_book || {bid:[], ask:[]}}
              lastOrder={state?.last_order}
            />
          </div>
        </div>
        <div>
          <div className="panel" style={{marginBottom:12}}>
            <h3>Top Metrics</h3>
            <MetricsPanel metrics={state?.metrics || {}} />
          </div>
          <div className="panel" style={{marginBottom:12}}>
            <h3>Session Statistics</h3>
            <StatsPanel spreadSeries={spreadSeries} priceSeries={priceSeries} />
          </div>
          <div className="panel" style={{marginBottom:12}}>
            <h3>Spread (bps)</h3>
            <MiniChart points={spreadSeries} color={'#3b82f6'} label={`Last 120 ticks`} />
          </div>
          <div className="panel" style={{marginBottom:12}}>
            <h3>Mid Price</h3>
            <MiniChart points={priceSeries} color={'#8b5cf6'} label={`Last 120 ticks`} />
          </div>
          <div className="panel">
            <h3>Trade Replay</h3>
            <TradeReplay orders={orderHistory} />
          </div>
        </div>
      </div>
      <div className="toast-wrap">
        {toasts.map(t=> (
          <div key={t.id} className={`toast ${t.kind}`}>{t.text}</div>
        ))}
      </div>
    </div>
  )}
