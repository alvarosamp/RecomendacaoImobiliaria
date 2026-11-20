import { useEffect, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import { api } from '../api'

const LIGHT = { sim: ['#DCFCE7', '#166534', 'Sim'], condicionado: ['#FEF3C7', '#92400E', 'Com condições'], verificar: ['#FEF3C7', '#92400E', 'Verificar'], nao: ['#FEE2E2', '#991B1B', 'Não'] }
const SAT = { version: 8, sources: { s: { type: 'raster', tileSize: 256, maxzoom: 19, tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'], attribution: 'Esri World Imagery' } }, layers: [{ id: 's', type: 'raster', source: 's' }] }
const USE_OPTIONS = [['residencial', 'Residencial'], ['comercial', 'Comercial'], ['misto', 'Uso misto'], ['industrial', 'Galpão / indústria']]
const USE_LABEL = { residencial: 'uso residencial', comercial: 'uso comercial', misto: 'uso misto', industrial: 'galpão/indústria' }
const WH_LAYERS = ['old', 'new', 'new-o', 'new-radar', 'new-pt']
const m2 = v => `${Math.round(v || 0).toLocaleString('pt-BR')} m²`
const ZONE_COLOR = ['match', ['get', 'zoning_status'], 'sim', '#16A34A', 'condicionado', '#D97706', 'nao', '#DC2626', '#64748B']

function Light({ status }) {
  const [bg, fg, label] = LIGHT[status] || LIGHT.verificar
  return <span className="badge" style={{ background: bg, color: fg, fontWeight: 700 }}>{label}</span>
}

function Block({ title, verdict, children }) {
  return <div style={{ borderTop: '1px solid var(--border, #e5e7eb)', padding: '10px 0' }}>
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}><strong>{title}</strong>{verdict && <Light status={verdict.status} />}</div>
    {children}
    {verdict?.source && <small style={{ color: '#64748B', display: 'block', marginTop: 4 }}>Fonte: {verdict.source} · <b>{verdict.trust || verdict.confidence}</b></small>}
  </div>
}

const brl = v => `R$ ${Math.round(v || 0).toLocaleString('pt-BR')}`
const pct = v => `${(v * 100).toFixed(1).replace('.', ',')}%`

// Passo 5: margem estimada com os numeros digitados. Remonta (reseta) ao trocar ponto ou uso via key.
function Viability({ site }) {
  const c = site.cost
  const built = (c && c.available !== false && c.area_m2) || site.buildable?.area_basica_m2 || site.buildable?.max_m2 || 0
  const [land, setLand] = useState(''); const [sale, setSale] = useState(''); const [cost, setCost] = useState(c?.brl_m2 ? String(c.brl_m2) : '')
  const [res, setRes] = useState(null); const [err, setErr] = useState(null)
  useEffect(() => {
    let alive = true
    setRes(null); setErr(null)
    if (!built || !(Number(sale) > 0)) return () => { alive = false }
    const t = setTimeout(() => {
      const q = new URLSearchParams({ use: site.use, built_m2: built, land_brl: Number(land) || 0, sale_brl_m2: sale, ...(Number(cost) > 0 ? { cost_brl_m2: cost } : {}) })
      api.get(`/warehouses/viability?${q}`).then(r => { if (alive) setRes(r) }).catch(e => { if (alive) setErr(e.message) })
    }, 400)
    return () => { alive = false; clearTimeout(t) }
  }, [land, sale, cost, built, site.use])
  const ok = res?.available
  const field = (label, v, set, ph) => <label style={{ display: 'block', marginBottom: 6 }}>{label}
    <input type="number" min="0" value={v} onChange={e => set(e.target.value)} placeholder={ph} style={{ width: '100%', marginTop: 4 }} /></label>
  return <>
    <Block title="5. Vale a pena?">
      {!built ? <p style={{ margin: '4px 0' }}>Informe a área do terreno para calcular.</p> : <>
        <small style={{ color: '#64748B', display: 'block', marginBottom: 6 }}>Área construída considerada: {m2(built)}</small>
        {field('Preço do terreno (R$)', land, setLand, 'ex.: 500000')}
        {field('Preço de venda por m² (R$/m²)', sale, setSale, 'ex.: 6000')}
        {field('Custo por m² (R$/m²)', cost, setCost, 'ex.: 2500')}
        {!(Number(sale) > 0) && <p style={{ margin: '4px 0' }}>Digite o preço de venda do m² para ver a margem.</p>}
        {err && <div className="error-msg">{err}</div>}
        {Number(sale) > 0 && res && !ok && <p style={{ margin: '4px 0' }}>{res.text}</p>}
        {ok && <>
          <p style={{ margin: '4px 0' }}><Light status={res.status} /> <small style={{ color: '#64748B' }}>referência, não garantia</small></p>
          <p style={{ margin: '4px 0' }}>Receita estimada: <b>{brl(res.revenue_brl)}</b> · Custo: <b>{brl(res.cost_brl)}</b></p>
          <p style={{ margin: '4px 0' }}>Margem estimada: <b>{brl(res.margin_brl)}</b> ({pct(res.margin_pct)})</p>
          <p style={{ margin: '4px 0' }}>Se o preço de venda cair 10%: margem {pct(res.margin_pct_if_price_drops_10)}</p>
          {res.assumptions?.validated === false && <small style={{ color: '#92400E', display: 'block' }}>Parâmetros ainda não validados para este uso.</small>}
          <small style={{ color: '#64748B', display: 'block' }}>Estimativa com os números digitados, não é promessa de resultado.</small>
        </>}
        <small style={{ color: '#64748B', display: 'block', marginTop: 4 }}>O radar de satélite só vê obras grandes (telhados a partir de ~1.000 m²); casas isoladas não aparecem.</small>
      </>}
    </Block>
    {ok && <div className="print-only"><p><b>Vale a pena?</b> Área {m2(built)} · terreno {brl(Number(land) || 0)} · venda {brl(Number(sale))}/m² · custo {brl(Number(cost))}/m².</p>
      <p>Receita {brl(res.revenue_brl)} · custo {brl(res.cost_brl)} · margem {brl(res.margin_brl)} ({pct(res.margin_pct)}) · se o preço cair 10%: {pct(res.margin_pct_if_price_drops_10)}{res.assumptions?.validated === false ? ' · parâmetros ainda não validados para este uso' : ''}.</p></div>}
  </>
}

export default function WarehousesPage() {
  const mapEl = useRef(null); const map = useRef(null); const marker = useRef(null)
  const [data, setData] = useState(null); const [error, setError] = useState(null)
  const [site, setSite] = useState(null); const [lot, setLot] = useState(''); const [point, setPoint] = useState(null); const [busy, setBusy] = useState(false)
  const [selected, setSelected] = useState(null)
  const [use, setUse] = useState('residencial'); const [showWh, setShowWh] = useState(false)

  useEffect(() => { api.get('/warehouses').then(d => { if (d?.detail) throw new Error(d.detail); setData(d) }).catch(e => setError(e.message)) }, [])

  const [mapReady, setMapReady] = useState(false)
  useEffect(() => {
    const m = new maplibregl.Map({ container: mapEl.current, style: SAT, center: [-45.94, -22.24], zoom: 11.5 })
    map.current = m
    m.addControl(new maplibregl.NavigationControl(), 'top-right')
    m.on('click', e => {
      const layers = ['new', 'new-pt'].filter(id => m.getLayer(id) && m.getLayoutProperty(id, 'visibility') !== 'none')
      if (layers.length && m.queryRenderedFeatures(e.point, { layers }).length) return  // clique num galpao
      setPoint({ lat: e.lngLat.lat, lon: e.lngLat.lng })
    })
    m.on('load', () => setMapReady(true))
    return () => { m.remove(); map.current = null }
  }, [])

  // Camada opcional de galpoes: entra quando o mapa e os dados estao prontos.
  useEffect(() => {
    const m = map.current
    if (!mapReady || !data || !m || m.getSource('w')) return
    m.addSource('w', { type: 'geojson', data })
    m.addLayer({ id: 'old', type: 'line', source: 'w', filter: ['==', ['get', 'status'], 'existente'], paint: { 'line-color': '#94A3B8', 'line-width': 1 } })
    m.addLayer({ id: 'new', type: 'fill', source: 'w', filter: ['==', ['get', 'status'], 'novo'], paint: { 'fill-color': ZONE_COLOR, 'fill-opacity': 0.75 } })
    m.addLayer({ id: 'new-o', type: 'line', source: 'w', filter: ['==', ['get', 'status'], 'novo'], paint: { 'line-color': '#fff', 'line-width': 2 } })
    m.addLayer({ id: 'new-radar', type: 'line', source: 'w', filter: ['==', ['get', 'new_since_last'], true], paint: { 'line-color': '#C026D3', 'line-width': 4 } })
    const points = { type: 'FeatureCollection', features: data.features.filter(f => f.properties.status === 'novo').map(f => ({ type: 'Feature', properties: f.properties, geometry: { type: 'Point', coordinates: [f.properties.lon, f.properties.lat] } })) }
    m.addSource('wp', { type: 'geojson', data: points })
    m.addLayer({ id: 'new-pt', type: 'circle', source: 'wp', maxzoom: 15, paint: { 'circle-color': ZONE_COLOR, 'circle-radius': ['interpolate', ['linear'], ['get', 'area_m2'], 1000, 6, 10000, 12], 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } })
    const pick = e => { setSelected(e.features[0].properties); e.preventDefault() }
    m.on('click', 'new-pt', pick); m.on('click', 'new', pick)
    WH_LAYERS.forEach(id => m.setLayoutProperty(id, 'visibility', showWh ? 'visible' : 'none'))
  }, [mapReady, data])


  useEffect(() => {
    const m = map.current
    if (!m || !m.getLayer('new')) return
    WH_LAYERS.forEach(id => m.setLayoutProperty(id, 'visibility', showWh ? 'visible' : 'none'))
  }, [showWh])

  useEffect(() => {
    if (!point || !map.current) return
    marker.current?.remove(); marker.current = new maplibregl.Marker({ color: '#2563EB' }).setLngLat([point.lon, point.lat]).addTo(map.current)
    setBusy(true); setSite(null)
    const q = new URLSearchParams({ lat: point.lat, lon: point.lon, use, ...(lot ? { lot_m2: lot } : {}) })
    api.get(`/warehouses/site-check?${q}`).then(setSite).catch(e => setSite({ error: e.message })).finally(() => setBusy(false))
  }, [point, lot, use])

  const s = data?.summary
  return <div className="page">
    <div className="page-hero"><div className="page-hero-eyebrow">Construção · Pouso Alegre</div>
      <h2>Onde posso construir?</h2>
      <p>Escolha o tipo de obra e clique num terreno do mapa: o plano diretor, o quanto dá para construir, o risco oficial e o acesso, com a fonte de cada resposta.</p></div>
    <div className="filters-bar"><div className="filter-group"><span className="filter-group-label">Tipo de obra</span><div className="chip-row">
      {USE_OPTIONS.map(([id, label]) => <button key={id} className={`chip ${use === id ? 'active' : ''}`} onClick={() => setUse(id)}>{label}</button>)}
    </div></div>
    <div className="filter-group"><span className="filter-group-label">Camadas</span><div className="chip-row">
      <button className={`chip ${showWh ? 'active' : ''}`} onClick={() => setShowWh(v => !v)} disabled={!data}>Galpões novos {s?.period?.[0] && s?.period?.[1] ? `${s.period[0]}–${s.period[1]}` : '2019–2024'}</button>
    </div></div></div>
    {error && <div className="error-msg">Camada de galpões indisponível: {error}</div>}
    {s && showWh && <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(170px,1fr))', gap: 12, marginBottom: 16 }}>
      <div className="opp-card"><div className="opp-cell-id">Galpões novos {s.period?.[0]}–{s.period?.[1]}</div><div style={{ fontSize: 28, fontWeight: 700 }}>{s.new_count}</div></div>
      <div className="opp-card"><div className="opp-cell-id">Área nova construída</div><div style={{ fontSize: 28, fontWeight: 700 }}>{m2(s.new_area_m2)}</div><small>área do polígono da pegada</small></div>
      <div className="opp-card"><div className="opp-cell-id">Novos em zona adequada (ZEP/ZEEP)</div><div style={{ fontSize: 28, fontWeight: 700 }}>{s.new_by_zoning?.sim?.count || 0}</div><small>{s.new_by_zoning?.condicionado?.count || 0} com condições · {s.new_by_zoning?.nao?.count || 0} em zona vetada · {s.new_by_zoning?.verificar?.count || 0} fora do mapa urbano</small></div>
    </div>}
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0,2fr) minmax(280px,1fr)', gap: 16 }} className="warehouse-grid">
      <div>
        <div ref={mapEl} style={{ height: 560, borderRadius: 12, overflow: 'hidden' }} />
        {showWh && <small style={{ display: 'block', marginBottom: 4 }}><b style={{ color: '#C026D3' }}>Radar:</b> {s.radar?.observed_at
          ? `Leitura de ${new Date(s.radar.observed_at + 'T12:00:00').toLocaleDateString('pt-BR')}`
          : 'Sem leitura registrada'}
          {s.radar?.observed_at && s.radar.new_since_last_count > 0 && `: ${s.radar.new_since_last_count} ${s.radar.new_since_last_count === 1 ? 'obra nova' : 'obras novas'} de grande porte desde a anterior (contorno roxo)`}.
          {!(s.radar?.new_since_last_count > 0) && ' Nenhuma obra nova desde a leitura anterior.'} Confiança conforme cada obra. Casas e prédios pequenos não aparecem no radar.</small>}
        {showWh && <small style={{ color: '#64748B' }}>Galpões novos coloridos pela regra do plano diretor: <b style={{ color: '#16A34A' }}>verde</b> zona de porte · <b style={{ color: '#D97706' }}>laranja</b> com condições · <b style={{ color: '#DC2626' }}>vermelho</b> zona vetada · <b style={{ color: '#64748B' }}>cinza</b> fora do mapa urbano. Contorno cinza: galpões que já existiam.</small>}
      </div>
      <aside id="site-sheet" className="opp-card" style={{ alignSelf: 'start' }}>
        {site?.overall && <div className="print-only"><h2>Ficha de terreno · {USE_LABEL[site.use] || 'obra'} · Pouso Alegre (MG)</h2>
          <p>Ponto {site.lat.toFixed(6)}, {site.lon.toFixed(6)}{site.lot_m2 ? ` · lote de ${Number(site.lot_m2).toLocaleString('pt-BR')} m²` : ''} · gerado em {new Date().toLocaleDateString('pt-BR')} pela Urbia</p>
          <p>Mapa: https://www.google.com/maps?q={site.lat.toFixed(6)},{site.lon.toFixed(6)}</p></div>}
        <label style={{ display: 'block', marginBottom: 8 }}>Área do terreno (m², opcional)
          <input type="number" min="0" value={lot} onChange={e => setLot(e.target.value)} placeholder="ex.: 1000" style={{ width: '100%', marginTop: 4 }} /></label>
        {!point && !selected && <p>Clique no mapa para avaliar um terreno{showWh ? ', ou num galpão colorido para ver por que ele foi marcado' : ''}.</p>}
        {selected && <Block title="Galpão selecionado">
          <p style={{ margin: '4px 0' }}>{m2(selected.area_m2)} · zona {selected.zone || 'fora do mapa'} · {selected.road_km ?? '?'} km da rodovia</p>
          <p style={{ margin: '4px 0' }}>Confiança <b>{selected.confidence}</b> ({JSON.parse(selected.sources || '[]').join(' + ') || selected.sources})</p>
          <ul style={{ margin: 0, paddingLeft: 18 }}>{(typeof selected.evidence === 'string' ? JSON.parse(selected.evidence) : selected.evidence || []).map(x => <li key={x}>{x}</li>)}</ul>
          <small>Confirme olhando a imagem de satélite.</small>
        </Block>}
        {busy && <div className="loading"><div className="loading-spinner" />Avaliando terreno…</div>}
        {site?.error && <div className="error-msg">{site.error}</div>}
        {site?.overall && <>
          <Block title="Resultado"><p style={{ margin: '6px 0', fontSize: 16 }}><Light status={site.overall.status} /> {site.overall.text}</p></Block>
          <Block title={`1. O plano diretor permite ${USE_LABEL[site.use] || 'esta obra'}?`} verdict={site.zoning}><p style={{ margin: '4px 0' }}>{site.zoning.text}</p>{site.buildable && <p style={{ margin: '4px 0' }}><b>{site.buildable.text}</b></p>}</Block>
          <Block title="2. O terreno ajuda?" verdict={site.risk}><ul style={{ margin: 0, paddingLeft: 18 }}>{site.risk.items.map(x => <li key={x}>{x}</li>)}</ul></Block>
          <Block title={site.use === 'industrial' ? '3. Faz sentido logístico?' : '3. Acesso'} verdict={site.logistics}><ul style={{ margin: 0, paddingLeft: 18 }}>{site.logistics.items.map(x => <li key={x}>{x}</li>)}</ul></Block>
          {site.cost && <Block title="4. Quanto custa construir?"><p style={{ margin: '4px 0' }}>{site.cost.text}</p>{site.cost.source && <small style={{ color: '#64748B' }}>Fonte: {site.cost.source}</small>}<small style={{ color: '#64748B', display: 'block' }}>Preço de venda e do terreno: você digita no passo 5; o Urbia não tem preços de mercado reais.</small></Block>}
          <Viability key={`${site.lat},${site.lon},${site.use}`} site={site} />
          <div className="print-only"><p><b>Fontes:</b> {[site.zoning?.source, site.risk?.source, site.logistics?.source, site.cost?.source].filter(Boolean).join(' · ')}</p></div>
          <small style={{ color: '#92400E' }}>{site.disclaimer}</small>
          <button className="submit-btn no-print" style={{ marginTop: 12, width: '100%' }} onClick={() => window.print()}>Baixar ficha do terreno (PDF)</button>
        </>}
      </aside>
    </div>
  </div>
}
