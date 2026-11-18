import { useEffect, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import { api } from '../api'

const LIGHT = { sim: ['#DCFCE7', '#166534', 'Sim'], condicionado: ['#FEF3C7', '#92400E', 'Com condições'], verificar: ['#FEF3C7', '#92400E', 'Verificar'], nao: ['#FEE2E2', '#991B1B', 'Não'] }
const SAT = { version: 8, sources: { s: { type: 'raster', tileSize: 256, maxzoom: 19, tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'], attribution: 'Esri World Imagery' } }, layers: [{ id: 's', type: 'raster', source: 's' }] }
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
    {verdict?.source && <small style={{ color: '#64748B', display: 'block', marginTop: 4 }}>Fonte: {verdict.source} · confiança {verdict.confidence}</small>}
  </div>
}

export default function WarehousesPage() {
  const mapEl = useRef(null); const map = useRef(null); const marker = useRef(null)
  const [data, setData] = useState(null); const [error, setError] = useState(null)
  const [site, setSite] = useState(null); const [lot, setLot] = useState(''); const [point, setPoint] = useState(null); const [busy, setBusy] = useState(false)
  const [selected, setSelected] = useState(null)

  useEffect(() => { api.get('/warehouses').then(d => { if (d?.detail) throw new Error(d.detail); setData(d) }).catch(e => setError(e.message)) }, [])

  useEffect(() => {
    if (!data || map.current) return
    const m = new maplibregl.Map({ container: mapEl.current, style: SAT, center: [-45.94, -22.24], zoom: 11.5 })
    map.current = m
    m.addControl(new maplibregl.NavigationControl(), 'top-right')
    m.on('load', () => {
      m.addSource('w', { type: 'geojson', data })
      m.addLayer({ id: 'old', type: 'line', source: 'w', filter: ['==', ['get', 'status'], 'existente'], paint: { 'line-color': '#94A3B8', 'line-width': 1 } })
      m.addLayer({ id: 'new', type: 'fill', source: 'w', filter: ['==', ['get', 'status'], 'novo'], paint: { 'fill-color': ZONE_COLOR, 'fill-opacity': 0.75 } })
      m.addLayer({ id: 'new-o', type: 'line', source: 'w', filter: ['==', ['get', 'status'], 'novo'], paint: { 'line-color': '#fff', 'line-width': 2 } })
      const points = { type: 'FeatureCollection', features: data.features.filter(f => f.properties.status === 'novo').map(f => ({ type: 'Feature', properties: f.properties, geometry: { type: 'Point', coordinates: [f.properties.lon, f.properties.lat] } })) }
      m.addSource('wp', { type: 'geojson', data: points })
      m.addLayer({ id: 'new-pt', type: 'circle', source: 'wp', maxzoom: 15, paint: { 'circle-color': ZONE_COLOR, 'circle-radius': ['interpolate', ['linear'], ['get', 'area_m2'], 1000, 6, 10000, 12], 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } })
      m.on('click', 'new-pt', e => { setSelected(e.features[0].properties); e.preventDefault() })
      m.on('click', 'new', e => { setSelected(e.features[0].properties); e.preventDefault() })
      m.on('mouseenter', 'new', () => { m.getCanvas().style.cursor = 'pointer' })
      m.on('mouseleave', 'new', () => { m.getCanvas().style.cursor = '' })
      m.on('click', e => { if (e.defaultPrevented) return; setPoint({ lat: e.lngLat.lat, lon: e.lngLat.lng }) })
    })
    return () => { m.remove(); map.current = null }
  }, [data])

  useEffect(() => {
    if (!point || !map.current) return
    marker.current?.remove(); marker.current = new maplibregl.Marker({ color: '#2563EB' }).setLngLat([point.lon, point.lat]).addTo(map.current)
    setBusy(true); setSite(null)
    const q = new URLSearchParams({ lat: point.lat, lon: point.lon, ...(lot ? { lot_m2: lot } : {}) })
    api.get(`/warehouses/site-check?${q}`).then(setSite).catch(e => setSite({ error: e.message })).finally(() => setBusy(false))
  }, [point, lot])

  const s = data?.summary
  return <div className="page">
    <div className="page-hero"><div className="page-hero-eyebrow">Galpões · Pouso Alegre</div>
      <h2>Onde estão surgindo galpões e onde posso construir</h2>
      <p>Clique em qualquer ponto do mapa para avaliar um terreno: plano diretor, risco oficial e logística, com a fonte de cada resposta.</p></div>
    {error && <div className="error-msg">{error}</div>}
    {s && <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(170px,1fr))', gap: 12, marginBottom: 16 }}>
      <div className="opp-card"><div className="opp-cell-id">Galpões novos {s.period?.[0]}–{s.period?.[1]}</div><div style={{ fontSize: 28, fontWeight: 700 }}>{s.new_count}</div></div>
      <div className="opp-card"><div className="opp-cell-id">Área nova construída</div><div style={{ fontSize: 28, fontWeight: 700 }}>{m2(s.new_area_m2)}</div><small>área do polígono da pegada</small></div>
      <div className="opp-card"><div className="opp-cell-id">Novos em zona adequada (ZEP/ZEEP)</div><div style={{ fontSize: 28, fontWeight: 700 }}>{s.new_by_zoning?.sim?.count || 0}</div><small>{s.new_by_zoning?.condicionado?.count || 0} com condições · {s.new_by_zoning?.nao?.count || 0} em zona vetada · {s.new_by_zoning?.verificar?.count || 0} fora do mapa urbano</small></div>
    </div>}
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0,2fr) minmax(280px,1fr)', gap: 16 }} className="warehouse-grid">
      <div>
        <div ref={mapEl} style={{ height: 560, borderRadius: 12, overflow: 'hidden' }} />
        <small style={{ color: '#64748B' }}>Galpões novos coloridos pela regra do plano diretor: <b style={{ color: '#16A34A' }}>verde</b> zona de porte · <b style={{ color: '#D97706' }}>laranja</b> com condições · <b style={{ color: '#DC2626' }}>vermelho</b> zona vetada · <b style={{ color: '#64748B' }}>cinza</b> fora do mapa urbano. Contorno cinza: galpões que já existiam.</small>
      </div>
      <aside className="opp-card" style={{ alignSelf: 'start' }}>
        <label style={{ display: 'block', marginBottom: 8 }}>Área do terreno (m², opcional)
          <input type="number" min="0" value={lot} onChange={e => setLot(e.target.value)} placeholder="ex.: 20000" style={{ width: '100%', marginTop: 4 }} /></label>
        {!point && !selected && <p>Clique no mapa para avaliar um terreno, ou num galpão colorido para ver por que ele foi marcado.</p>}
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
          <Block title="1. O plano diretor permite galpão?" verdict={site.zoning}><p style={{ margin: '4px 0' }}>{site.zoning.text}</p>{site.buildable && <p style={{ margin: '4px 0' }}><b>{site.buildable.text}</b></p>}</Block>
          <Block title="2. O terreno ajuda?" verdict={site.risk}><ul style={{ margin: 0, paddingLeft: 18 }}>{site.risk.items.map(x => <li key={x}>{x}</li>)}</ul></Block>
          <Block title="3. Faz sentido logístico?" verdict={site.logistics}><ul style={{ margin: 0, paddingLeft: 18 }}>{site.logistics.items.map(x => <li key={x}>{x}</li>)}</ul></Block>
          <small style={{ color: '#92400E' }}>{site.disclaimer}</small>
        </>}
      </aside>
    </div>
  </div>
}
