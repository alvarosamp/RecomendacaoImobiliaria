/* Crescimento por satélite no ES: células ópticas (alta/média/baixa) e fila do radar (baixa confiança). Dados reais, só no servidor local. */
'use strict';
let gesMap=null,gesLayers=null,gesCities=null,gesData=null;
const GES_COLOR={alta:'#c0392b',media:'#e67e22',baixa:'#d4ac0d'};
const GES_LABEL={alta:'Alta',media:'Média',baixa:'Baixa'};
function gesBounds(lat,lng){const dy=100/111320,dx=100/(111320*Math.cos(lat*Math.PI/180));return [[lat-dy,lng-dx],[lat+dy,lng+dx]];}
async function gesFetch(url){const r=await fetch(url);if(!r.ok)throw new Error('indisponível');return r.json();}
function gesError(){const e=$('growthes-error');e.hidden=false;e.innerHTML='<strong>Dados de satélite do ES indisponíveis.</strong><p>Esta visão só funciona no servidor local (<code>python server.py</code>) com <code>data/growth</code> e <code>data/radar</code>. Não faz parte do pacote público.</p>';}
async function openGrowthES(){
  try{
    if(!gesCities){
      gesCities=(await gesFetch('/api/growth-es')).cities;
      $('growthes-city').innerHTML=gesCities.map(c=>`<option value="${escapeHTML(c)}">${escapeHTML(c)}</option>`).join('');
      ['growthes-city','growthes-optical','growthes-radar'].forEach(id=>$(id).onchange=()=>id==='growthes-city'?gesLoad():gesDraw());
      gesMap=L.map('growthes-map',{preferCanvas:true}).setView([-20.3,-40.4],11);
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© OpenStreetMap'}).addTo(gesMap);
      gesLayers=L.layerGroup().addTo(gesMap);
    }
    $('growthes-error').hidden=true;
    await gesLoad();
  }catch(e){gesError();}
  setTimeout(()=>gesMap&&gesMap.invalidateSize(),50);
}
async function gesLoad(){gesData=await gesFetch('/api/growth-es?city='+encodeURIComponent($('growthes-city').value));gesDraw(true);}
function gesDraw(fit){
  const d=gesData;if(!d)return;gesLayers.clearLayers();const pts=[];
  const c=d.growth_summary.celulas_por_confianca;
  if($('growthes-optical').checked)d.cells.forEach(x=>{pts.push([x.lat,x.lng]);
    L.rectangle(gesBounds(x.lat,x.lng),{color:GES_COLOR[x.confianca],weight:.6,fillColor:GES_COLOR[x.confianca],fillOpacity:x.confianca==='baixa'?.3:.55})
      .bindPopup(`<strong>Óptico · confiança ${GES_LABEL[x.confianca]}</strong><br>${(x.evidencias||[]).map(escapeHTML).join('<br>')}`).addTo(gesLayers);});
  if($('growthes-radar').checked)d.radar_queue.forEach(x=>{pts.push([x.lat,x.lng]);
    L.rectangle(gesBounds(x.lat,x.lng),{color:'#2471a3',weight:.6,dashArray:'3 2',fillColor:'#2471a3',fillOpacity:.22})
      .bindPopup(`<strong>Radar · revisar depois (baixa confiança)</strong><br>Salto VV: +${x.vv_salto_db} dB; delta final-inicial: ${x.vv_delta_db} dB<br>O óptico não sinalizou alta/média nesta célula. Radar sozinho erra cerca de 1 em 5 células sem obra.`).addTo(gesLayers);});
  const rs=d.radar_summary;
  $('growthes-kpis').innerHTML=[['Óptico · alta',c.alta||0],['Óptico · média',c.media||0],['Óptico · baixa',c.baixa||0],['Radar · revisar depois',`${n(rs.fila)} (${(100*rs.fracao_fila).toFixed(0)}% das células)`]]
    .map(([k,v])=>`<div class="kpi"><span>${escapeHTML(k)}</span><strong>${typeof v==='number'?n(v):escapeHTML(v)}</strong></div>`).join('');
  $('growthes-legend').innerHTML=`Cores sólidas: óptico (vermelho alta, laranja média, amarelo baixa). Azul tracejado: fila do radar, ${escapeHTML(d.radar_meta.rule)}. Validação em amostras estratificadas do ES com rótulos simulados por IA (não é campo): pipeline alta+média sens. 67% / espec. 83%; com o radar 83% / 68%.`;
  gesReco(d.recommend);
  if(fit&&pts.length)gesMap.fitBounds(pts,{padding:[20,20]});
}

function gesReco(r){
  const el=$('growthes-reco');if(!r){el.innerHTML='';return;}
  const k=r.concorrencia,c=r.resumo.celulas,nv=r.resumo.novos_enderecos_est;
  const comp=k?`<p><strong>Concorrência (Anatel, ${escapeHTML(k.mes)}):</strong> ${n(k.provedores)} provedores, ${n(k.acessos)} acessos, ${k.ftth_pct}% fibra, HHI ${n(k.hhi)}. Maiores: ${k.principais.map(p=>`${escapeHTML(p.empresa)} ${p.share_pct}%`).join(', ')}. Dado por município, não por célula.</p>${r.velocidade?`<p><strong>Velocidade medida (${escapeHTML(r.velocidade.fonte)}):</strong> mediana ${n(r.velocidade.mediana_down_mbps)} Mbps de download nas células com teste; ${r.velocidade.p1p2_sem_teste_pct}% das células P1/P2 não têm nenhum teste e ${r.velocidade.p1p2_abaixo_100mbps_pct}% medem abaixo de 100 Mbps. Mede a internet de qualquer operadora, não a da Sintercom.</p>`:''}`:'<p>Concorrência indisponível localmente.</p>';
  const rows=r.top.map(x=>`<tr><td><strong>${escapeHTML(x.prioridade)}</strong></td><td>${x.lat.toFixed(4)}, ${x.lng.toFixed(4)}</td><td>${n(x.novos_enderecos_est)}</td><td>${x.internet_atual?`${n(x.internet_atual.down_mbps)} Mbps · ${x.internet_atual.latencia_ms} ms · ${n(x.internet_atual.testes)} testes`:'sem teste'}</td><td>${escapeHTML(x.sinais.join(' + '))}</td></tr>`).join('');
  el.innerHTML=`<h2>Onde atacar primeiro</h2><p>P1: ${n(c.P1)} células (~${n(nv.P1)} endereços novos estimados) · P2: ${n(c.P2)} (~${n(nv.P2)}) · P3: ${n(c.P3)} (~${n(nv.P3)}). ${escapeHTML(r.meta.validacao)} ${escapeHTML(r.meta.limitacoes.join(' '))}</p>${comp}<div style="overflow:auto;max-height:320px"><table><thead><tr><th>Prioridade</th><th>Local (lat, lng)</th><th>Endereços novos est.</th><th>Internet hoje (Ookla)</th><th>Sinais</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}
