(async()=>{
    const root=document.getElementById('ev-charge-dashboard');
    const dashboardScript=document.currentScript,dataBaseUrl=new URL('./data/',dashboardScript.src);
    const manifest=await fetch(new URL('manifest.json',dataBaseUrl)).then(response=>{if(!response.ok)throw new Error(`Dashboard manifest request failed (${response.status})`);return response.json()});
    let dataMode='static';
    async function fetchJson(url,timeoutMs=3000){const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),timeoutMs);try{const response=await fetch(url,{signal:controller.signal,cache:'no-cache',headers:{Accept:'application/json'}});if(!response.ok)throw new Error(`Data request failed (${response.status})`);return await response.json()}finally{clearTimeout(timer)}}
    async function loadBootstrap(){try{const live=await fetchJson('/api/dashboard/bootstrap');dataMode='live';return live}catch(error){const fallback=await fetchJson(new URL(manifest.bootstrap||'bootstrap.json',dataBaseUrl),8000);dataMode='static';return fallback}}
    let bootstrapData=await loadBootstrap(),states=bootstrapData.states,monthly=bootstrapData.monthly,operators=bootstrapData.operators;
    const versionToken=value=>value?.data_version||value?.run_id;
    const geo=await fetchJson(new URL(manifest.geometry||'germany-states.geojson',dataBaseUrl),8000);
    const fmt=d3.format(',');
    const motionOk=!window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const MAP_ZOOM_MS=680,CITY_REVEAL_GAP_MS=90;
    let selected='Germany',selectedCity='',metric='charging_points',lastMapState='Germany',resizeTimer,optionBuildToken=0,canvasRenderToken=0,canvasFrame=0,hoveredCity='',stateLoadToken=0,dataGeneration=0,refreshInFlight=false,mapRevealAt=0;
    const stateByName=new Map(states.map(d=>[d.bundesland,d]));
    const citiesByState=new Map(),cityByKey=new Map(),cityRequests=new Map(),cityFallbackStates=new Set();
    const decodeCity=d=>({bundesland:d[0],city:d[1],stations:d[2],charging_points:d[3],fast_points:d[4],hpc_points:d[5],median_power_kw:d[6],latitude:d[7],longitude:d[8],monthly:d[9],operators:d[10]});
    async function loadStateCities(name){
      if(citiesByState.has(name)&&!(dataMode==='live'&&cityFallbackStates.has(name)))return citiesByState.get(name);
      if(cityRequests.has(name))return cityRequests.get(name);
      const generation=dataGeneration;
      const request=(async()=>{
        let rows,usedFallback=false;
        if(dataMode==='live'){try{const payload=await fetchJson('/api/dashboard/cities?state='+encodeURIComponent(name),8000);rows=payload.cities}catch(error){usedFallback=true;console.warn('Live city data unavailable; using generated snapshot.',error)}}
        if(!rows){const relativePath=manifest.states[name];if(!relativePath)throw new Error('No city data file registered for '+name);rows=await fetchJson(new URL(relativePath,dataBaseUrl),8000)}
        const decoded=rows.map(decodeCity);
        if(generation===dataGeneration){citiesByState.set(name,decoded);usedFallback?cityFallbackStates.add(name):cityFallbackStates.delete(name);for(const key of cityByKey.keys())if(key.startsWith(name+'\u0001'))cityByKey.delete(key);decoded.forEach(city=>cityByKey.set(city.bundesland+'\u0001'+city.city,city))}
        return decoded
      })().finally(()=>{if(cityRequests.get(name)===request)cityRequests.delete(name)});
      cityRequests.set(name,request);return request
    }
    const nationalTotals=()=>({bundesland:'Germany',stations:d3.sum(states,d=>d.stations),charging_points:d3.sum(states,d=>d.charging_points),fast_points:d3.sum(states,d=>d.fast_points),hpc_points:d3.sum(states,d=>d.hpc_points),median_power_kw:22});
    let all=nationalTotals();
    const select=root.querySelector('#ev-state-select'),citySelect=root.querySelector('#ev-city-select'),back=root.querySelector('#ev-back'),canvas=root.querySelector('#ev-city-layer'),canvasContext=canvas.getContext('2d',{alpha:true}),dataStatus=root.querySelector('#ev-data-status'),dataDate=root.querySelector('#ev-data-date'),dataSummary=root.querySelector('#ev-data-summary');
    let canvasPoints=[],canvasLogicalWidth=1,canvasLogicalHeight=1,lastLayoutSignature='';
    function syncStateOptions(){const value=selected;select.replaceChildren(new Option('All Germany','Germany'));states.slice().sort((a,b)=>d3.ascending(a.bundesland,b.bundesland)).forEach(d=>select.add(new Option(d.bundesland,d.bundesland)));select.value=value}
    function updateDataStatus(stale=false){const version=bootstrapData.version||{},rawDate=version.source_update_date;if(rawDate){const date=new Date(rawDate+'T00:00:00Z');dataDate.textContent=new Intl.DateTimeFormat('en-GB',{day:'2-digit',month:'short',year:'numeric',timeZone:'UTC'}).format(date).toUpperCase()}else dataDate.textContent='CURRENT';dataSummary.textContent=fmt(version.charging_points??all.charging_points)+' public charging points';dataStatus.className='ev-data-status '+(stale?'is-stale':dataMode==='live'?'is-live':'is-static');dataStatus.querySelector('span').textContent=stale?'Live data · reconnecting':dataMode==='live'?'Live PostgreSQL · auto-refresh on':'Generated snapshot · fallback mode'}
    syncStateOptions();
    select.addEventListener('change',()=>pickState(select.value));
    citySelect.addEventListener('change',()=>pickCity(citySelect.value));
    back.addEventListener('click',()=>selectedCity?pickCity(''):pickState('Germany'));
    root.querySelectorAll('[data-metric]').forEach(btn=>btn.addEventListener('click',()=>{if(metric===btn.dataset.metric)return;metric=btn.dataset.metric;root.querySelectorAll('[data-metric]').forEach(b=>b.setAttribute('aria-pressed',String(b===btn)));renderMap(false);renderRanking()}));
    const colorCache={};
    const color=(name)=>{if(colorCache[name])return colorCache[name];const probe=document.createElement('span');probe.style.color=`var(${name})`;probe.style.display='none';root.appendChild(probe);const resolved=getComputedStyle(probe).color;probe.remove();colorCache[name]=resolved;return resolved};
    const cityKey=()=>selected+'\u0001'+selectedCity;
    const scopeLabel=()=>selectedCity||selected;
    const currentData=()=>selectedCity?cityByKey.get(cityKey()):selected==='Germany'?all:stateByName.get(selected);
    const escapeHtml=value=>String(value).replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
    function metricLabel(){return metric==='charging_points'?'Charging points':metric==='fast_points'?'Fast points':'HPC points'}
    function updateControls(){const inState=selected!=='Germany';citySelect.hidden=!inState;back.hidden=!inState;back.textContent=selectedCity?'\u2190 '+selected:'\u2190 All Germany';back.setAttribute('aria-label',selectedCity?'Back to '+selected:'Back to all Germany')}
    function populateCities(){
      const token=++optionBuildToken,data=(citiesByState.get(selected)||[]).slice().sort((a,b)=>d3.ascending(a.city,b.city));
      citySelect.disabled=true;citySelect.replaceChildren(new Option('Loading cities\u2026',''));
      let index=0;
      const appendChunk=()=>{
        if(token!==optionBuildToken||selected==='Germany')return;
        const fragment=document.createDocumentFragment();
        if(index===0){citySelect.replaceChildren();fragment.appendChild(new Option('All cities in '+selected,''))}
        const end=Math.min(index+260,data.length);
        for(;index<end;index++)fragment.appendChild(new Option(data[index].city,data[index].city));
        citySelect.appendChild(fragment);
        if(index<data.length){requestAnimationFrame(appendChunk);return}
        citySelect.disabled=false;citySelect.value=selectedCity;
      };
      requestAnimationFrame(appendChunk);
    }
    async function pickState(name){
      if(!stateByName.has(name)&&name!=='Germany')return;
      const loadToken=++stateLoadToken;optionBuildToken++;selected=name;selectedCity='';select.value=name;
      if(name==='Germany'){citySelect.disabled=true;citySelect.replaceChildren(new Option('Choose a city',''))}
      updateControls();
      if(name==='Germany'){renderAll(true);return}
      citySelect.disabled=true;citySelect.replaceChildren(new Option('Loading cities\u2026',''));renderAll(true);root.querySelector('#ev-map-note').textContent='Loading city data\u2026';
      try{
        await loadStateCities(name);
        if(loadToken!==stateLoadToken||selected!==name)return;
        populateCities();redrawCityCanvas();renderRanking();root.querySelector('#ev-map-note').textContent='Circle size shows '+metricLabel().toLowerCase()+' \u00b7 select any city above.'
      }catch(error){
        if(loadToken!==stateLoadToken||selected!==name)return;
        citySelect.replaceChildren(new Option('Cities unavailable',''));citySelect.disabled=true;root.querySelector('#ev-map-note').textContent='City data could not be loaded. Refresh to try again.';console.error(error)
      }
    }
    function pickCity(name){
      if(name&&!cityByKey.has(selected+'\u0001'+name))return;
      selectedCity=name;citySelect.value=name;updateControls();renderKpis();redrawCityCanvas();renderRanking();renderTrend();renderOperators()
    }
    function showTip(event,html){const tip=root.querySelector('#ev-tooltip'),box=root.querySelector('.ev-map').getBoundingClientRect();tip.innerHTML=html;tip.style.left=(event.clientX-box.left)+'px';tip.style.top=(event.clientY-box.top)+'px';tip.style.opacity=1}
    function hideTip(){root.querySelector('#ev-tooltip').style.opacity=0}
    function animateNode(node,keyframes,duration=300){if(!motionOk||!node?.animate)return;node.getAnimations().forEach(animation=>animation.cancel());node.animate(keyframes,{duration,easing:'cubic-bezier(.22,1,.36,1)'})}
    function setKpi(id,value){const node=root.querySelector(id);if(node.textContent===value)return;node.textContent=value;animateNode(node,[{opacity:.25,transform:'translateY(5px)'},{opacity:1,transform:'translateY(0)'}],260)}
    function renderKpis(){const d=currentData()||all;setKpi('#ev-kpi-points',fmt(d.charging_points));setKpi('#ev-kpi-stations',fmt(d.stations));setKpi('#ev-kpi-fast',fmt(d.fast_points));setKpi('#ev-kpi-hpc',fmt(d.hpc_points));setKpi('#ev-kpi-median',d.median_power_kw+' kW')}
    function clearCityCanvas(){canvasRenderToken++;canvasPoints=[];hoveredCity='';canvas.style.opacity='0';canvas.style.pointerEvents='none';canvas.style.cursor='default';hideTip();canvasContext.clearRect(0,0,canvas.width,canvas.height)}
    function drawCityCanvas(projection,path,feature,w,h,delay=0){
      const token=++canvasRenderToken;
      canvasPoints=[];hoveredCity='';canvas.style.opacity='0';canvas.style.pointerEvents='none';
      const paint=()=>{
        if(token!==canvasRenderToken||selected==='Germany')return;
        const stateCities=(citiesByState.get(selected)||[]).filter(d=>d.latitude!=null&&d.longitude!=null);if(!stateCities.length)return;
        const max=d3.max(stateCities,d=>d[metric])||1,radius=d3.scaleSqrt().domain([0,max]).range([2,9]);
        const bounds=path.bounds(feature),dx=bounds[1][0]-bounds[0][0],dy=bounds[1][1]-bounds[0][1],centerX=(bounds[0][0]+bounds[1][0])/2,centerY=(bounds[0][1]+bounds[1][1])/2,zoom=Math.min(10,.84/Math.max(dx/w,dy/h));
        const pixelRatio=Math.min(2,window.devicePixelRatio||1),pixelWidth=Math.max(1,Math.round(w*pixelRatio)),pixelHeight=Math.max(1,Math.round(h*pixelRatio));canvasLogicalWidth=w;canvasLogicalHeight=h;
        if(canvas.width!==pixelWidth||canvas.height!==pixelHeight){canvas.width=pixelWidth;canvas.height=pixelHeight}
        canvasContext.setTransform(pixelRatio,0,0,pixelRatio,0,0);canvasContext.clearRect(0,0,w,h);
        canvasPoints=stateCities.map(d=>{const point=projection([d.longitude,d.latitude]);return {data:d,x:w/2+zoom*(point[0]-centerX),y:h/2+zoom*(point[1]-centerY),r:radius(d[metric])}});
        canvasContext.beginPath();
        canvasPoints.forEach(point=>{if(point.data.city===selectedCity)return;canvasContext.moveTo(point.x+point.r,point.y);canvasContext.arc(point.x,point.y,point.r,0,Math.PI*2)});
        canvasContext.fillStyle=color('--ev-teal');canvasContext.globalAlpha=.62;canvasContext.fill();canvasContext.globalAlpha=1;
        const chosenPoint=selectedCity&&canvasPoints.find(point=>point.data.city===selectedCity);
        if(chosenPoint){canvasContext.beginPath();canvasContext.arc(chosenPoint.x,chosenPoint.y,chosenPoint.r+2.6,0,Math.PI*2);canvasContext.fillStyle=color('--ev-panel-2');canvasContext.fill();canvasContext.beginPath();canvasContext.arc(chosenPoint.x,chosenPoint.y,chosenPoint.r,0,Math.PI*2);canvasContext.fillStyle=color('--ev-amber');canvasContext.fill()}
        let labels=canvasPoints.slice().sort((a,b)=>d3.descending(a.data[metric],b.data[metric])).slice(0,7);if(chosenPoint&&!labels.includes(chosenPoint))labels=[...labels.slice(0,6),chosenPoint];
        canvasContext.font='600 10px "Space Grotesk", sans-serif';canvasContext.textBaseline='bottom';canvasContext.lineJoin='round';canvasContext.strokeStyle=color('--ev-panel-2');canvasContext.fillStyle=color('--ev-ink');canvasContext.lineWidth=3;
        labels.forEach(point=>{const label=point.data.city.length>17?point.data.city.slice(0,16)+'\u2026':point.data.city,x=point.x+point.r+4,y=point.y-2;canvasContext.strokeText(label,x,y);canvasContext.fillText(label,x,y)});
        requestAnimationFrame(()=>{if(token!==canvasRenderToken)return;canvas.style.opacity='1';if(!motionOk){canvas.style.pointerEvents='auto';return}window.setTimeout(()=>{if(token===canvasRenderToken)canvas.style.pointerEvents='auto'},240)});
      };
      if(delay)window.setTimeout(paint,delay);else requestAnimationFrame(paint);
    }
    function redrawCityCanvas(){
      if(selected==='Germany'){clearCityCanvas();return}
      const svg=root.querySelector('#ev-map'),w=Math.max(320,svg.clientWidth),h=Math.max(350,svg.clientHeight||460),projection=d3.geoMercator().fitExtent([[28,8],[w-28,h-22]],geo),path=d3.geoPath(projection),feature=geo.features.find(d=>d.properties.name===selected);
      const revealDelay=motionOk?Math.max(0,mapRevealAt-performance.now()):0;
      if(feature)drawCityCanvas(projection,path,feature,w,h,revealDelay)
    }
    function renderMap(animate=false){
      const svg=d3.select(root.querySelector('#ev-map')),node=svg.node(),w=Math.max(320,node.clientWidth),h=Math.max(350,node.clientHeight||460);
      clearCityCanvas();svg.selectAll('*').interrupt();svg.attr('viewBox',`0 0 ${w} ${h}`).selectAll('*').remove();
      const projection=d3.geoMercator().fitExtent([[28,8],[w-28,h-22]],geo),path=d3.geoPath(projection),group=svg.append('g');
      const stateMax=d3.max(states,d=>d[metric])||1,stateScale=d3.scaleSequential().domain([0,stateMax]).interpolator(d3.interpolateRgb(color('--ev-teal-soft'),color('--ev-teal')));
      const feature=selected==='Germany'?null:geo.features.find(d=>d.properties.name===selected);
      const transformFor=name=>{if(name==='Germany')return 'translate(0,0) scale(1)';const f=geo.features.find(d=>d.properties.name===name);if(!f)return 'translate(0,0) scale(1)';const b=path.bounds(f),dx=b[1][0]-b[0][0],dy=b[1][1]-b[0][1],x=(b[0][0]+b[1][0])/2,y=(b[0][1]+b[1][1])/2,k=Math.min(10,.84/Math.max(dx/w,dy/h));return `translate(${w/2},${h/2}) scale(${k}) translate(${-x},${-y})`};
      const targetTransform=transformFor(selected),startTransform=transformFor(lastMapState),isChanging=animate&&lastMapState!==selected,willAnimate=isChanging&&motionOk,previousState=lastMapState,targetOpacity=d=>selected==='Germany'||d.properties.name===selected?1:0;
      const paths=group.selectAll('path').data(geo.features).join('path').attr('class',d=>'ev-state'+(d.properties.name===selected?' is-selected':'' )).attr('d',path).attr('fill',d=>selected==='Germany'?stateScale((stateByName.get(d.properties.name)||{})[metric]||0):d.properties.name===selected?color('--ev-panel-2'):color('--ev-panel')).attr('opacity',d=>{if(!willAnimate)return targetOpacity(d);if(previousState==='Germany')return 1;if(selected==='Germany')return d.properties.name===previousState?1:0;return d.properties.name===previousState?1:(d.properties.name===selected ? .18 : 0)}).style('pointer-events',d=>selected==='Germany'?'auto':'none').on('mousemove',(event,d)=>{const s=stateByName.get(d.properties.name);showTip(event,`<strong>${escapeHtml(d.properties.name)}</strong><br>${fmt(s.charging_points)} points \u00b7 ${fmt(s.fast_points)} fast \u00b7 ${fmt(s.hpc_points)} HPC`)}).on('mouseleave',hideTip).on('click',(_,d)=>pickState(d.properties.name));
      group.attr('transform',willAnimate?startTransform:targetTransform);
      if(willAnimate){group.transition().duration(MAP_ZOOM_MS).ease(d3.easeCubicInOut).attr('transform',targetTransform);paths.transition().delay(selected==='Germany'?90:30).duration(selected==='Germany'?390:310).ease(d3.easeCubicOut).attr('opacity',targetOpacity);mapRevealAt=performance.now()+MAP_ZOOM_MS+CITY_REVEAL_GAP_MS}else mapRevealAt=0;
      lastMapState=selected;
      if(feature&&citiesByState.has(selected))drawCityCanvas(projection,path,feature,w,h,willAnimate?MAP_ZOOM_MS+CITY_REVEAL_GAP_MS:0);
      root.querySelector('#ev-map-title').textContent=selected==='Germany'?'Infrastructure by Bundesland':'Cities in '+selected;
      root.querySelector('#ev-map-label').textContent=metricLabel();
      root.querySelector('#ev-map-note').textContent=selected==='Germany'?'Click a Bundesland to zoom in. Register coverage is not exhaustive.':'Circle size shows '+metricLabel().toLowerCase()+' \u00b7 select any city above.';
      root.querySelector('.ev-legend').hidden=selected!=='Germany';
      svg.attr('aria-label',selected==='Germany'?'Germany choropleth map by '+metricLabel().toLowerCase():'Zoomed map of '+selected+' with selectable cities');
    }
    function renderRanking(){
      const svg=d3.select(root.querySelector('#ev-ranking')),node=svg.node(),w=Math.max(280,node.clientWidth),h=Math.max(350,node.clientHeight||460),m={t:10,r:52,b:14,l:132},name=d=>selected==='Germany'?d.bundesland:d.city;
      root.querySelector('#ev-rank-title').textContent=selected==='Germany'?'Bundesland ranking':'Top cities in '+selected;svg.attr('viewBox',`0 0 ${w} ${h}`).attr('aria-label',(selected==='Germany'?'Bundesland':'City')+' ranking chart').selectAll('*').remove();
      if(selected!=='Germany'&&!citiesByState.has(selected)){svg.append('text').attr('x',w/2).attr('y',h/2).attr('text-anchor','middle').attr('fill',color('--ev-muted')).attr('font-size',11).text('Loading city ranking\u2026');return}
      let data=(selected==='Germany'?states:(citiesByState.get(selected)||[])).slice().sort((a,b)=>d3.descending(a[metric],b[metric])).slice(0,10);const chosen=selectedCity&&cityByKey.get(cityKey());if(chosen&&!data.some(d=>d.city===chosen.city))data=[...data.slice(0,9),chosen];
      const x=d3.scaleLinear().domain([0,d3.max(data,d=>d[metric])||1]).range([m.l,w-m.r]),y=d3.scaleBand().domain(data.map(name)).range([m.t,h-m.b]).padding(.26);
      const bars=svg.selectAll('.bar').data(data).join('rect').attr('x',m.l).attr('y',d=>y(name(d))).attr('width',motionOk?0:d=>Math.max(1,x(d[metric])-m.l)).attr('height',y.bandwidth()).attr('rx',4).attr('fill',d=>selectedCity&&d.city===selectedCity?color('--ev-amber'):color('--ev-teal')).style('cursor','pointer').on('click',(_,d)=>selected==='Germany'?pickState(d.bundesland):pickCity(d.city));
      if(motionOk)bars.transition().duration(390).delay((_,i)=>i*18).ease(d3.easeCubicOut).attr('width',d=>Math.max(1,x(d[metric])-m.l));
      const labels=svg.selectAll('.label').data(data).join('text').attr('class','ev-rank-label').attr('x',m.l-7).attr('y',d=>y(name(d))+y.bandwidth()/2+3.5).attr('text-anchor','end').attr('opacity',motionOk?0:1).text(d=>name(d).length>19?name(d).slice(0,18)+'\u2026':name(d));
      const values=svg.selectAll('.value').data(data).join('text').attr('class','ev-rank-value').attr('x',d=>Math.min(w-3,x(d[metric])+6)).attr('y',d=>y(name(d))+y.bandwidth()/2+3.5).attr('opacity',motionOk?0:1).text(d=>fmt(d[metric]));
      if(motionOk){labels.transition().duration(260).delay(80).attr('opacity',1);values.transition().duration(260).delay(180).attr('opacity',1)}
    }
    function renderTrend(){
      const city=selectedCity&&cityByKey.get(cityKey()),raw=city?(city.monthly||[]).map(d=>({year_month:d[0],new_points:d[1],cumulative:d[2]})):monthly.filter(d=>d.bundesland===selected),data=raw.map(d=>({...d,date:new Date(d.year_month+'-01')})).sort((a,b)=>a.date-b.date),svg=d3.select(root.querySelector('#ev-trend')),node=svg.node(),w=Math.max(320,node.clientWidth),h=Math.max(215,node.clientHeight||250),m={t:12,r:54,b:32,l:48};
      svg.attr('viewBox',`0 0 ${w} ${h}`).selectAll('*').remove();root.querySelector('#ev-trend-label').textContent=scopeLabel()+' \u00b7 monthly and cumulative';
      if(!data.length){svg.append('text').attr('x',w/2).attr('y',h/2).attr('text-anchor','middle').attr('fill',color('--ev-muted')).attr('font-size',11).text('No commissioning dates available');return}
      let domain=d3.extent(data,d=>d.date);if(+domain[0]===+domain[1])domain=[d3.timeYear.offset(domain[0],-1),d3.timeYear.offset(domain[1],1)];const x=d3.scaleTime().domain(domain).range([m.l,w-m.r]),y=d3.scaleLinear().domain([0,(d3.max(data,d=>d.new_points)||1)*1.12]).nice().range([h-m.b,m.t]),yc=d3.scaleLinear().domain([0,(d3.max(data,d=>d.cumulative)||1)*1.05]).nice().range([h-m.b,m.t]),barWidth=Math.max(2,Math.min(7,(w-m.l-m.r)/data.length*.55));
      svg.append('g').attr('class','ev-gridline').attr('transform',`translate(${m.l},0)`).call(d3.axisLeft(y).ticks(4).tickSize(-(w-m.l-m.r)).tickFormat(''));svg.selectAll('.month').data(data).join('rect').attr('x',d=>x(d.date)-barWidth/2).attr('y',d=>y(d.new_points)).attr('width',barWidth).attr('height',d=>h-m.b-y(d.new_points)).attr('fill',color('--ev-teal')).attr('opacity',.6);svg.append('path').datum(data).attr('fill','none').attr('stroke',color('--ev-amber')).attr('stroke-width',2.4).attr('d',d3.line().x(d=>x(d.date)).y(d=>yc(d.cumulative)));svg.append('g').attr('class','ev-axis').attr('transform',`translate(0,${h-m.b})`).call(d3.axisBottom(x).ticks(w<500?4:7).tickFormat(d3.timeFormat('%Y')));svg.append('g').attr('class','ev-axis').attr('transform',`translate(${m.l},0)`).call(d3.axisLeft(y).ticks(4).tickFormat(d3.format('~s')));svg.append('g').attr('class','ev-axis').attr('transform',`translate(${w-m.r},0)`).call(d3.axisRight(yc).ticks(4).tickFormat(d3.format('~s')));animateNode(node,[{opacity:.35,transform:'translateY(5px)'},{opacity:1,transform:'translateY(0)'}],340);
    }
    function renderOperators(){const city=selectedCity&&cityByKey.get(cityKey()),rows=(city?(city.operators||[]).map(d=>({name:d[0],points:d[1],fast:d[2],hpc:d[3]})):(operators[selected]||[])).slice(0,7),body=root.querySelector('#ev-operators');root.querySelector('#ev-operator-label').textContent=scopeLabel();body.innerHTML=rows.length?rows.map((d,i)=>`<tr><td class="ev-op" title="${escapeHtml(d.name)}">${i+1}. ${escapeHtml(d.name)}</td><td>${fmt(d.points)}</td><td>${fmt(d.fast)}</td><td>${fmt(d.hpc)}</td></tr>`).join(''):'<tr><td colspan="4">No operator data available</td></tr>';animateNode(body,[{opacity:.3,transform:'translateY(5px)'},{opacity:1,transform:'translateY(0)'}],320)}
    function renderAll(animate=false){renderKpis();renderMap(animate);renderRanking();renderTrend();renderOperators()}
    async function refreshLiveData(){
      if(dataMode!=='live'||refreshInFlight||document.hidden)return;
      refreshInFlight=true;
      try{
        const version=await fetchJson('/api/dashboard/version',4000);
        if(versionToken(version)===versionToken(bootstrapData.version)){updateDataStatus(false);if(selected!=='Germany'&&cityFallbackStates.has(selected)){const rememberedCity=selectedCity;await loadStateCities(selected);if(cityFallbackStates.has(selected)){updateDataStatus(true);return}selectedCity=rememberedCity&&cityByKey.has(selected+'\u0001'+rememberedCity)?rememberedCity:'';populateCities();renderAll(false)}return}
        const next=await fetchJson('/api/dashboard/bootstrap',10000),rememberedState=stateByName.has(selected)?selected:'Germany',rememberedCity=selectedCity,selectionToken=++stateLoadToken;
        bootstrapData=next;states=next.states;monthly=next.monthly;operators=next.operators;dataGeneration++;
        stateByName.clear();states.forEach(state=>stateByName.set(state.bundesland,state));all=nationalTotals();citiesByState.clear();cityByKey.clear();cityRequests.clear();cityFallbackStates.clear();
        selected=stateByName.has(rememberedState)?rememberedState:'Germany';selectedCity='';syncStateOptions();updateControls();updateDataStatus(false);
        if(selected!=='Germany'){
          await loadStateCities(selected);
          if(selectionToken!==stateLoadToken)return;
          if(rememberedCity&&cityByKey.has(selected+'\u0001'+rememberedCity))selectedCity=rememberedCity;
          populateCities();updateControls()
        }else citySelect.replaceChildren(new Option('Choose a city',''));
        lastMapState=selected;renderAll(false);animateNode(root.querySelector('.ev-kpis'),[{opacity:.65},{opacity:1}],420)
      }catch(error){updateDataStatus(true);console.warn('Live data refresh will retry automatically.',error)}finally{refreshInFlight=false}
    }
    function hitTestCanvas(clientX,clientY){const rect=canvas.getBoundingClientRect(),x=(clientX-rect.left)*canvasLogicalWidth/rect.width,y=(clientY-rect.top)*canvasLogicalHeight/rect.height;let nearest=null,best=Infinity;for(const point of canvasPoints){const distance=Math.hypot(point.x-x,point.y-y);if(distance<=Math.max(7,point.r+5)&&distance<best){nearest=point;best=distance}}return nearest}
    canvas.addEventListener('pointermove',event=>{const clientX=event.clientX,clientY=event.clientY;if(canvasFrame)return;canvasFrame=requestAnimationFrame(()=>{canvasFrame=0;const point=hitTestCanvas(clientX,clientY);hoveredCity=point?.data.city||'';canvas.style.cursor=point?'pointer':'default';if(point)showTip({clientX,clientY},`<strong>${escapeHtml(point.data.city)}</strong><br>${fmt(point.data.charging_points)} points \u00b7 ${fmt(point.data.fast_points)} fast \u00b7 ${fmt(point.data.hpc_points)} HPC`);else hideTip()})});
    canvas.addEventListener('pointerleave',()=>{hoveredCity='';canvas.style.cursor='default';hideTip()});
    canvas.addEventListener('click',event=>{const point=hitTestCanvas(event.clientX,event.clientY);if(point)pickCity(point.data.city)});
    const getLayoutSignature=()=>['#ev-map','#ev-ranking','#ev-trend'].map(selector=>{const node=root.querySelector(selector);return Math.round(node.clientWidth)+'x'+Math.round(node.clientHeight)}).join('|');
    new ResizeObserver(()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>{const signature=getLayoutSignature();if(signature===lastLayoutSignature)return;lastLayoutSignature=signature;renderMap(false);renderRanking();renderTrend()},150)}).observe(root);
    updateDataStatus(false);updateControls();renderAll(false);lastLayoutSignature=getLayoutSignature();requestAnimationFrame(()=>root.classList.add('is-ready'));
    if(dataMode==='live'){window.setInterval(refreshLiveData,30000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshLiveData()})}
  })().catch(error=>{
    const dashboard=document.getElementById('ev-charge-dashboard');dashboard.classList.add('is-ready');dashboard.innerHTML='<div class="ev-load-error"><strong>Dashboard data could not be loaded.</strong><span>Run the dashboard through a local web server, then refresh the page.</span></div>';console.error(error)
  });
