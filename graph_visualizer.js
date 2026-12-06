/* BlastTrace live graph panels. Nodes/edges originate exclusively in Relate snapshots or
   successful backend mutations. Animation is a replay of recorded application events. */
(function () {
  'use strict';
  const colors = {'jira ticket':'#b7791f',jira:'#b7791f',file:'#16876c',commit:'#16876c',pr:'#8563bc',deployment:'#8563bc',microservice:'#3479c9',service:'#3479c9',environment:'#64748b',alert:'#d55a55',unknown:'#64748b'};
  const label = s => String(s || '').replace(/_/g,' ');
  const nodeKind = n => String(n?.type || n?.properties?.node_type || '').toLowerCase();
  const isService = n => ['microservice','service'].includes(nodeKind(n));
  const isTicket = n => ['jira ticket','jira'].includes(nodeKind(n));
  function graphAdjacency(nodes, edges) {
    const adjacency=new Map([...nodes.keys()].map(id=>[id,[]]));
    for(const edge of edges.values()) {
      if(!nodes.has(edge.source)||!nodes.has(edge.target))continue;
      adjacency.get(edge.source).push({edge,to:edge.target,forward:true});
      adjacency.get(edge.target).push({edge,to:edge.source,forward:false});
    }
    return adjacency;
  }
  // Follow only the stored delivery directions. A service can lead to its
  // deployments, but never to every indexed file, ticket or alert using it.
  // These paths are display context until the backend has evaluated candidates.
  function recordedDeliveryPaths(nodes, edges, anchor) {
    if(!nodes.has(anchor))return [];
    const adjacency=graphAdjacency(nodes,edges), services=new Map(), queue=[];
    for(const {edge,to,forward} of adjacency.get(anchor)||[]) {
      if(forward&&edge.relationship==='fired_on'&&isService(nodes.get(to))) {
        const path={path_ids:[anchor,to],edges:[edge]};services.set(to,path);queue.push(to);
      }
    }
    for(let i=0;i<queue.length;i++) {
      const service=queue[i],base=services.get(service);
      for(const {edge,to,forward} of adjacency.get(service)||[]) {
        if(forward&&edge.relationship==='depends_on'&&isService(nodes.get(to))&&!services.has(to)) {
          services.set(to,{path_ids:[...base.path_ids,to],edges:[...base.edges,edge]});queue.push(to);
        }
      }
    }
    const paths=[],seen=new Set();
    const save=(base,ids,extra,commit=null)=>{
      const path_ids=[...base.path_ids,...ids],key=path_ids.join('\n');
      if(seen.has(key))return;seen.add(key);
      paths.push({commit_id:commit?.properties?.commit_id||commit?.label||null,
        path_ids,edges:[...base.edges,...extra],evidence_source:'stored_delivery_context'});
    };
    for(const [service,base] of services) {
      let hasDeployment=false;
      for(const {edge:de,to:dep,forward} of adjacency.get(service)||[]) {
        if(forward||de.relationship!=='updates'||nodeKind(nodes.get(dep))!=='deployment')continue;
        hasDeployment=true;let hasPr=false;
        for(const {edge:pe,to:pr,forward:pf} of adjacency.get(dep)||[]) {
          if(nodeKind(nodes.get(pr))!=='pr'||!((pf&&pe.relationship==='contains_pr')||(!pf&&pe.relationship==='deployed_in')))continue;
          hasPr=true;let hasCommit=false;
          for(const {edge:ce,to:commit,forward:cf} of adjacency.get(pr)||[]) {
            if(nodeKind(nodes.get(commit))!=='commit'||!((cf&&ce.relationship==='contains_commit')||(!cf&&ce.relationship==='included_in')))continue;
            hasCommit=true;save(base,[dep,pr,commit],[de,pe,ce],nodes.get(commit));
          }
          if(!hasCommit)save(base,[dep,pr],[de,pe]);
        }
        if(!hasPr)save(base,[dep],[de]);
      }
      if(!hasDeployment)save(base,[],[]);
    }
    return paths;
  }
  function scopedLifecycleNodes(nodes,edges,mode,anchor,paths=[],chosen='',rankedIds=null) {
    if(mode==='all')return new Set(nodes.keys());
    const keep=new Set();if(!anchor||!nodes.has(anchor))return keep;keep.add(anchor);
    const adjacency=graphAdjacency(nodes,edges);
    if(mode==='ticket') {
      // Preserve the Software Factory view, including its delivery lineage.
      const allowed=new Set(['matched_code','predicted_impact','affects','implemented_by','fixes_ticket','included_in','contains_commit','deployed_in','contains_pr','updates','runs_in','received','belongs_to_service']);
      const queue=[anchor];
      for(let i=0;i<queue.length;i++) {
        const from=queue[i],f=nodes.get(from);
        if(isService(f)||nodeKind(f)==='environment')continue;
        for(const {edge,to} of adjacency.get(from)||[]) {
          const t=nodes.get(to);
          if(keep.has(to)||!allowed.has(edge.relationship)||!t)continue;
          if(nodeKind(t)==='file'&&edge.relationship!=='matched_code')continue;
          if(isTicket(t)&&to!==anchor)continue;
          keep.add(to);queue.push(to);
        }
      }
      return keep;
    }
    const add=id=>{if(nodes.has(id))keep.add(id);};
    // Always retain the selected alert and the service it actually fired on.
    for(const {edge,to,forward} of adjacency.get(anchor)||[]) {
      if(forward&&edge.relationship==='fired_on'&&isService(nodes.get(to)))add(to);
    }
    for(const path of paths.filter(p=>!chosen||String(p.commit_id)===String(chosen))) {
      const ids=new Set(path.path_ids||[]);if(!ids.has(anchor))continue;
      // A stale record cannot add an unconnected node after an edge was removed.
      const reached=new Set([anchor]),queue=[anchor];
      for(let i=0;i<queue.length;i++)for(const {to} of adjacency.get(queue[i])||[]) {
        if(!ids.has(to)||reached.has(to)||nodeKind(nodes.get(to))==='alert')continue;
        reached.add(to);queue.push(to);add(to);
      }
    }
    // A validation is a real relationship for this incident. Other alerts'
    // validation links remain outside this investigation's graph.
    for(const {edge,to,forward} of adjacency.get(anchor)||[]) {
      if(!forward||!['validated_cause','rejected_cause'].includes(edge.relationship)||nodeKind(nodes.get(to))!=='commit')continue;
      const commit=nodes.get(to);
      if(rankedIds&&!rankedIds.has(String(commit.properties?.commit_id||commit.label)))continue;
      if(!chosen||String(commit.properties?.commit_id||commit.label)===String(chosen))add(to);
    }
    const commits=[...keep].filter(id=>nodeKind(nodes.get(id))==='commit');
    const tickets=new Set();
    for(const commit of commits)for(const {edge,to,forward} of adjacency.get(commit)||[]) {
      const target=nodes.get(to);
      if(isTicket(target)&&((forward&&edge.relationship==='fixes_ticket')||(!forward&&edge.relationship==='implemented_by'))) {add(to);tickets.add(to);}
      if(forward&&edge.relationship==='changed_file'&&nodeKind(target)==='file')add(to);
    }
    // Expand only explicit matched code and predicted impact for those tickets.
    for(const ticket of tickets)for(const {edge,to,forward} of adjacency.get(ticket)||[]) {
      if(!forward)continue;
      if(edge.relationship==='matched_code'&&nodeKind(nodes.get(to))==='file')add(to);
      if(['predicted_impact','affects'].includes(edge.relationship)&&isService(nodes.get(to)))add(to);
    }
    // Files, services and environments are boundary nodes, never fan-out roots.
    for(const id of [...keep])for(const {edge,to,forward} of adjacency.get(id)||[]) {
      const from=nodes.get(id),target=nodes.get(to);
      if(nodeKind(from)==='file'&&forward&&edge.relationship==='belongs_to_service'&&isService(target))add(to);
      if(isService(from)&&forward&&edge.relationship==='runs_in'&&nodeKind(target)==='environment')add(to);
      if(nodeKind(from)==='deployment'&&!forward&&edge.relationship==='received'&&nodeKind(target)==='environment')add(to);
    }
    return keep;
  }
  // Scoped graph styling only. Reuse the existing BlastTrace palette and typography.
  const css = `
  .btg-split{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px;align-items:start}.btg-content,.btg-right{min-width:0}.btg-right{position:sticky;top:76px}.btg-content>.workspace{grid-template-columns:minmax(0,1fr)!important;gap:12px}.btg-content>.workspace>*{order:initial!important;min-width:0}.btg-content>.dashboard{grid-template-columns:minmax(0,1fr)!important;grid-template-areas:"summary" "live" "backend" "rca" "service" "trace" "actions"!important}.btg-content>.grid{grid-template-columns:minmax(0,1fr)!important}.btg-content>.grid>*{grid-column:1!important;grid-row:auto!important;min-width:0}
  .btg{font:inherit;font-size:13px;line-height:1.45;color:var(--navy,#0a2455);background:var(--card,#fff);border:1px solid var(--line,#dce5f3);border-radius:14px;padding:16px;min-width:0;margin:0;box-sizing:border-box;text-align:left;letter-spacing:normal;box-shadow:0 12px 36px rgba(34,64,123,.055)}
  .btg *{box-sizing:border-box}.btg h2{font:inherit;font-size:19px;font-weight:700;margin:0;color:var(--navy,#0a2455);letter-spacing:0}.btg p{margin:5px 0;color:var(--muted,#6a7895);font-size:12px}.btg-head,.btg-controls,.btg-counts,.btg-legend{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.btg-head{justify-content:space-between}.btg-counts{margin:10px 0}.btg-counts span{border:1px solid var(--line,#dce5f3);background:var(--soft,#edf3ff);padding:6px 9px;border-radius:7px}.btg button,.btg select,.btg input,.btg-replay button{font:inherit;font-size:12px;color:var(--navy,#0a2455);background:#fff;border:1px solid var(--line,#d5e1f3);border-radius:7px;padding:8px 10px;cursor:pointer;max-width:100%}.btg input{cursor:text;flex:1;min-width:100px}.btg button:hover,.btg-replay button:hover{background:var(--soft,#edf3ff)}.btg button:disabled,.btg-replay button:disabled{opacity:.45;cursor:not-allowed}.btg button.active{border-color:var(--blue,#1761f6);color:var(--blue,#1761f6)}.btg-status{font-size:12px;color:var(--blue,#1761f6);min-height:20px;margin:7px 0;overflow-wrap:anywhere}.btg-grid{display:flex;flex-direction:column;gap:10px;min-width:0}.btg-canvas{height:clamp(340px,49vh,580px);min-width:0;position:relative;background-color:#fbfdff;background-image:radial-gradient(#d9e4f3 .75px,transparent .75px);background-size:18px 18px;border:1px solid var(--line,#dce5f3);border-radius:9px;overflow:hidden}.btg-side{display:flex;flex-direction:column;gap:8px;min-width:0}.btg-box{border:1px solid var(--line,#dce5f3);border-radius:8px;padding:9px;min-width:0;background:#f8faff}.btg-box summary{font-size:12px;font-weight:600;cursor:pointer;color:var(--navy,#0a2455)}.btg pre{white-space:pre-wrap;overflow-wrap:anywhere;font:11px/1.5 ui-monospace,Consolas,monospace;margin:8px 0 0;color:var(--navy,#0a2455);max-height:160px;overflow:auto}.btg-log{max-height:180px;overflow:auto;display:flex;flex-direction:column;gap:5px;margin-top:7px}.btg-log button{text-align:left;padding:7px 8px;white-space:normal;overflow-wrap:anywhere}.btg-log small{color:var(--muted,#6a7895);display:block;font-size:10px}.btg-legend{margin-top:10px;font-size:11px;color:var(--muted,#6a7895)}.btg-dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:4px}.btg-note{color:var(--muted,#6a7895)!important}.btg-empty{position:absolute;inset:0;display:grid;place-items:center;text-align:center;pointer-events:none;color:var(--muted,#6a7895);padding:15px;z-index:2}.btg-overlay{position:fixed;inset:0;z-index:100000;background:#f0f5fdf5;overflow:auto;padding:24px;display:none}.btg-overlay.open{display:block}.btg-overlay>.btg{max-width:1500px;margin:0 auto}.btg-overlay .btg-canvas{height:min(68vh,700px)}.btg-replay{margin:0 0 12px;padding:12px 14px;border:1px solid var(--line,#dce5f3);border-radius:12px;background:var(--card,#fff);color:var(--navy,#0a2455)}.btg-replay-controls{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0}.btg-replay button{color:var(--blue,#1761f6);font-weight:600}.btg-replay p{font-size:12px;color:var(--muted,#6a7895);margin:4px 0}.btg-replay-status{min-height:18px;font-size:12px;color:var(--blue,#1761f6);overflow-wrap:anywhere}.btg-metric{font-size:12px;padding:8px 10px;background:var(--soft,#edf3ff);border-radius:7px;margin:6px 0;color:var(--navy,#0a2455);overflow-wrap:anywhere}
  @media(max-width:1050px){.btg-split{grid-template-columns:1fr}.btg-right{position:static}.btg-canvas{height:440px}}@media(max-width:600px){.btg-canvas{height:340px}.btg-overlay{padding:8px}}
  `;
  function prepareSplit(doc,host,mode){
    if(mode==='all'||host.closest('.btg-right'))return;
    const selectors=mode==='ticket'?['.workspace','#timeline']:host.id==='btg-analytics'?['main>.grid']:['main>.dashboard'];
    const sections=selectors.map(x=>doc.querySelector(x)).filter(Boolean);if(!sections.length)return;
    const first=sections[0],wrap=el(doc,'div','btg-split'),content=el(doc,'div','btg-content'),right=el(doc,'aside','btg-right');
    first.before(wrap);wrap.append(content,right);for(const section of sections)content.append(section);right.append(host);
  }
  function installStyle(doc) { if(doc.getElementById('btg-style'))return;const s=doc.createElement('style');s.id='btg-style';s.textContent=css;doc.head.append(s); }
  function el(doc,tag,cls,text) { const e=doc.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e; }
  function mount(host, mode='all', anchor=null, record=null) {
    if(!host)return;
    if(host._btg){host._btg.setContext(anchor,record);return host._btg;}
    const doc=host.ownerDocument, win=doc.defaultView;
    installStyle(doc);prepareSplit(doc,host,mode);host.classList.add('btg');
    const add=(p,tag,cls,t)=>{const e=el(doc,tag,cls,t);p.append(e);return e;};
    const header=add(host,'div','btg-head'), titlebox=add(header,'div');
    add(titlebox,'h2','',mode==='all'?'Knowledge Graph · Relate':mode==='ticket'?'Connected change evidence':'RCA · Graph evidence');
    add(titlebox,'p','',mode==='all'?'Watch actual graph mutations and inspect stored relationships.':mode==='ticket'?'Matched code, predicted impact and recorded delivery lineage.':'Selected incident: related Jira, code, delivery and RCA evidence.');
    const buttons=add(header,'div','btg-controls');
    const fit=add(buttons,'button','','Fit graph'), pause=add(buttons,'button','','Pause updates'), step=add(buttons,'button','','Step event'), refresh=add(buttons,'button','','Resync');step.disabled=true;
    const fitEvidence=mode==='alert'?add(buttons,'button','','Fit evidence'):null;
    const indexButton=mode==='all'?add(buttons,'button','','Index repository'):null;
    const stats=add(host,'div','btg-counts');const status=add(host,'div','btg-status','Connecting to Relate…');status.setAttribute('role','status');status.setAttribute('aria-live','polite');
    const tools=add(host,'div','btg-controls');const search=add(tools,'input');search.placeholder='Find node or relationship…';search.setAttribute('aria-label','Search graph');
    const typeFilter=add(tools,'select');typeFilter.setAttribute('aria-label','Filter node type');
    const opt=(select,value,text)=>{const o=el(doc,'option','',text);o.value=value;select.append(o);};opt(typeFilter,'','All entity types');
    const candidate=add(tools,'select');candidate.setAttribute('aria-label','RCA candidate');opt(candidate,'','All candidate paths');candidate.hidden=mode!=='alert';
    const grid=add(host,'div','btg-grid'), canvas=add(grid,'div','btg-canvas'), empty=add(canvas,'div','btg-empty','Waiting for graph data…');
    const side=add(grid,'div','btg-side'), inspect=add(side,'details','btg-box');add(inspect,'summary','','Selected evidence');const details=add(inspect,'pre','','Select any node, edge, or execution event.');
    const logBox=add(side,'details','btg-box');add(logBox,'summary','','Recorded execution trace');const log=add(logBox,'div','btg-log');
    const metric=el(doc,'div','btg-metric','Waiting for recorded graph operations…');host.insertBefore(metric,grid);
    const legend=add(host,'div','btg-legend');for(const [name,color] of Object.entries({Jira:colors.jira,File:colors.file,Service:colors.service,'Commit / PR':colors.commit,Deployment:colors.deployment,Alert:colors.alert})){const t=add(legend,'span');const d=add(t,'i','btg-dot');d.style.background=color;t.append(doc.createTextNode(name));}add(legend,'span','','Dashed = prediction or semantic match · Solid = recorded link · Green/red = engineer validation/rejection');
    const note=add(host,'p','btg-note','Graph paths show connectivity, not proof of causation. APM/replayed inputs retain their original provenance.');
    let cy=null, nodes=new Map(),edges=new Map(),cursor=0,session=null,history=[],queue=[],busy=false,paused=false,disposed=false,started=false,fitNext=true,selectedEvent=null,activeAnchor=anchor,currentRecord=record,paths=[],ranks=[],displayedTriage=null,lastRendered='',lastPollError='',lastSnapshotAt=0,lastSize='';
    const apiBase=(()=>{try{return (win.parent.BLASTTRACE_API_BASE||win.BLASTTRACE_API_BASE||'http://localhost:8000').replace(/\/$/,'');}catch(_){return 'http://localhost:8000';}})();
    async function get(path,opts={}){const response=await fetch(apiBase+path,{...opts,cache:'no-store'});if(!response.ok){let msg=await response.text();throw Error(`${response.status}: ${msg.slice(0,180)}`);}return response.json();}
    function anchorId(){
      if(activeAnchor===null||activeAnchor===undefined)return null;
      const key=String(activeAnchor),kind=mode==='ticket'?'jira':'alert';
      if(nodes.has(key))return key;
      return [...nodes.values()].find(n=>{
        const p=n.properties||{}, type=String(n.type||'');
        return (kind==='alert'?type==='alert'||p.alert_id!=null:type==='jira'||type==='jira ticket'||p.jira_id!=null)
          && [n.label,p.alert_id,p.jira_id,p.ticket_id].some(v=>v!=null&&String(v)===key);
      })?.id||null;
    }
    function contextPaths(){
      const a=anchorId(), record=currentRecord?.triage||currentRecord;
      const recordId=currentRecord?.alert_id??record?.alert_id;
      const selectedId=nodes.get(a)?.properties?.alert_id??activeAnchor;
      const sameIncident=recordId==null||String(recordId)===String(selectedId)||String(recordId)===String(a);
      const triage=sameIncident?record:null;displayedTriage=triage;
      const relevant=history.filter(e=>a&&e.anchor===a);
      const latestQuery=[...relevant].reverse().find(e=>e.action==='candidate_query');
      const run=relevant.filter(e=>!latestQuery||e.seq>=latestQuery.seq);
      const pe=[...run].reverse().find(e=>e.action==='candidate_paths');
      const re=[...run].reverse().find(e=>e.action==='rca_ranked');
      const saved=Array.isArray(triage?.graph_evidence)?triage.graph_evidence:[];
      // Historical records may only expose lineages. Highlight existing stored edges,
      // never manufacture a node or an edge from an old record.
      const reconstructed=(sameIncident?currentRecord?.lineages||[]:[]).map(l=>({commit_id:l.commit_id,
        path_ids:(l.nodes||[]).map(n=>n.node_id).filter(id=>nodes.has(id)),
        edges:(l.edges||[]).map(e=>[...edges.values()].find(x=>
          ((x.source===e.from&&x.target===e.to)||(x.source===e.to&&x.target===e.from))&&
          (!e.relationship||e.relationship===x.relationship))).filter(Boolean),
        evidence_source:l.evidence_source||'reconstructed_current_graph'}));
      const hasSavedRanking=Array.isArray(triage?.candidates)&&triage.candidates.length>0;
      const rankedIds=new Set((triage?.candidates||[]).map(c=>String(c.commit_id)));
      // A failed or running retry may retain a previous successful result. Keep its
      // graph evidence together with the ranked record shown by the dashboard.
      const captured=(hasSavedRanking?saved.filter(p=>rankedIds.has(String(p.commit_id))):(pe?.paths||saved)).map(p=>({...p,evidence_source:'captured_during_rca'}));
      const historical=hasSavedRanking?reconstructed.filter(p=>rankedIds.has(String(p.commit_id))):reconstructed;
      paths=captured.length?captured:historical;
      ranks=hasSavedRanking?triage.candidates:(re?.candidates||triage?.candidates||[]);
      if(!paths.length&&mode==='alert') {
        paths=recordedDeliveryPaths(nodes,edges,a);
        if(hasSavedRanking) {
          const ids=new Set(triage.candidates.map(c=>String(c.commit_id)));
          paths=paths.filter(p=>ids.has(String(p.commit_id)));
        }
      }
    }
    function selectContext(){
      contextPaths();
      let chosen=candidate.value;
      if(chosen&&!paths.some(p=>String(p.commit_id)===chosen)) {
        chosen='';candidate.value='';delete candidate.dataset.manual;
      }
      // Open on the primary ranked change. An explicit candidate or "All" choice
      // remains stable across polling and resync for this same incident.
      if(!candidate.dataset.manual) {
        const primary=ranks.find(c=>paths.some(p=>String(p.commit_id)===String(c.commit_id)));
        chosen=primary?String(primary.commit_id):'';
      }
      const rankedIds=displayedTriage?.candidates?.length?new Set(displayedTriage.candidates.map(c=>String(c.commit_id))):null;
      return scopedLifecycleNodes(nodes,edges,mode,anchorId(),paths,chosen,rankedIds);
    }
    function layout(){if(!cy||!cy.nodes().length||!canvas.clientWidth||!canvas.clientHeight)return;const n=cy.nodes().length;if(fitNext){cy.layout({name:n>140?'concentric':'cose',animate:false,fit:true,padding:42,randomize:true,nodeRepulsion:11000,idealEdgeLength:120,componentSpacing:100,gravity:.12,numIter:450,minNodeSpacing:30}).run();fitNext=false;}else{cy.fit(undefined,45);}}
    function newPosition(n){const related=[...edges.values()].filter(e=>e.source===n.id||e.target===n.id).map(e=>cy.getElementById(e.source===n.id?e.target:e.source)).find(e=>e.length);const base=related?related.position():{x:cy.width()/2||200,y:cy.height()/2||200};const hash=[...n.id].reduce((v,c)=>(v*31+c.charCodeAt(0))>>>0,0);const angle=(hash%360)*Math.PI/180;let pos={x:base.x+120*Math.cos(angle),y:base.y+120*Math.sin(angle)};for(let i=0;i<12&&cy.nodes().some(e=>Math.hypot(e.position('x')-pos.x,e.position('y')-pos.y)<70);i++){pos={x:base.x+(120+i*15)*Math.cos(angle+i*1.2),y:base.y+(120+i*15)*Math.sin(angle+i*1.2)};}return pos;}
    function showDetail(value,open=false){const pretty=(v)=>typeof v==='object'?JSON.stringify(v,null,2):String(v??'—');if(value?.properties){const {properties,...rest}=value;details.textContent=Object.entries({...rest,...properties}).filter(([k])=>k!=='id').map(([k,v])=>`${label(k)}: ${pretty(v)}`).join('\n');}else{details.textContent=JSON.stringify(value,null,2);}if(open)inspect.open=true;}

    function render(){if(!cy||disposed||!host.isConnected)return;const keep=selectContext();const q=search.value.trim().toLowerCase();const a=anchorId();let available=[...nodes.values()].filter(n=>keep.has(n.id));const preferred=new Set([a,...paths.flatMap(p=>p.path_ids||[]),...(selectedEvent?.nodes||[]).map(n=>n.id),...(selectedEvent?.edges||[]).flatMap(e=>[e.source,e.target])]);available.sort((x,y)=>(preferred.has(y.id)?1:0)-(preferred.has(x.id)?1:0)||(x.type==='file'?1:0)-(y.type==='file'?1:0)||x.id.localeCompare(y.id));
      const availableTypes=new Set(available.map(n=>n.type));const f=availableTypes.has(typeFilter.value)?typeFilter.value:'';if(typeFilter.value!==f)typeFilter.value=f;
      let selected=available.filter(n=>(!f||n.type===f)&&(!q||JSON.stringify(n).toLowerCase().includes(q)||[...edges.values()].some(e=>(e.source===n.id||e.target===n.id)&&e.relationship.toLowerCase().includes(q))));
      const ids=new Set(selected.map(n=>n.id));const visibleEdges=[...edges.values()].filter(e=>ids.has(e.source)&&ids.has(e.target));
      const currentType=typeFilter.value, types=[...new Set(available.map(n=>n.type))].sort();if(typeFilter.options.length!==types.length+1||types.some((t,i)=>typeFilter.options[i+1]?.value!==t)){typeFilter.replaceChildren();opt(typeFilter,'','All entity types');for(const t of types)opt(typeFilter,t,label(t));typeFilter.value=types.includes(currentType)?currentType:'';}
      const selectedCandidate=candidate.value, candidateIds=[...new Set(paths.map(p=>p.commit_id).filter(id=>id!==null&&id!==undefined&&id!=='').map(String))];const key=candidateIds.join('|')+'|'+ranks.map(r=>r.rank+':'+r.commit_id).join('|');if(candidate.dataset.key!==key){candidate.replaceChildren();opt(candidate,'','All candidate paths');for(const id of candidateIds){const r=ranks.find(x=>String(x.commit_id)===id);opt(candidate,id,`${r?.rank?'#'+r.rank+' · ':''}${id}${r?.final_score!=null?' · '+r.final_score:''}`);}const primary=ranks.find(r=>candidateIds.includes(String(r.commit_id)));candidate.value=!candidate.dataset.manual&&primary?String(primary.commit_id):candidateIds.includes(selectedCandidate)?selectedCandidate:'';candidate.dataset.key=key;}
      const chosen=candidate.value;const pathNodes=new Set(),pathEdges=new Set();for(const p of paths.filter(p=>!chosen||String(p.commit_id)===chosen)){for(const id of p.path_ids||[])pathNodes.add(id);for(const e of p.edges||[])pathEdges.add(e.id);}
      const focusNodes=new Set(selectedEvent?.nodes?.map(n=>n.id)||[]), focusEdges=new Set(selectedEvent?.edges?.map(e=>e.id)||[]);if(selectedEvent?.anchor)focusNodes.add(selectedEvent.anchor);for(const e of selectedEvent?.edges||[]){focusNodes.add(e.source);focusNodes.add(e.target);}for(const p of selectedEvent?.paths||[]){for(const id of p.path_ids||[])focusNodes.add(id);for(const e of p.edges||[])focusEdges.add(e.id);}
      const signature=selected.map(n=>n.id).join('\n')+'|'+visibleEdges.map(e=>e.id).join('\n');let topology=signature!==lastRendered;lastRendered=signature;
      cy.batch(()=>{const desired=new Set([...ids,...visibleEdges.map(e=>e.id)]);cy.elements().filter(e=>!desired.has(e.id())).remove();for(const n of selected){const data={id:n.id,label:n.properties?.demo_scenario?label(n.properties.demo_scenario):String(n.label||n.id).split(/[\\/]/).pop(),color:colors[n.type]||colors.unknown,kind:n.type,record:n};const old=cy.getElementById(n.id);if(old.length)old.data(data);else{const pos=newPosition(n);cy.add({group:'nodes',data,position:pos});}}
        for(const e of visibleEdges){const data={id:e.id,source:e.source,target:e.target,label:e.relationship,record:e,dashed:['matched_code','predicted_impact','affects'].includes(e.relationship)?'dashed':'solid'};const old=cy.getElementById(e.id);if(old.length)old.data(data);else cy.add({group:'edges',data});}
        cy.elements().removeClass('path focus root dim quiet excluded');const excluded=new Set(displayedTriage?.selection?.excluded?.map(c=>String(c.commit_id))||[]);const lastFilter=[...history].reverse().find(e=>e.anchor===a&&e.action==='candidate_query');if(!displayedTriage?.candidates?.length)for(const c of lastFilter?.excluded||[])excluded.add(String(c.commit_id));for(const n of selected)if(n.type==='commit'&&excluded.has(String(n.properties?.commit_id||n.label)))cy.getElementById(n.id).addClass('excluded');if(visibleEdges.length>35)cy.edges().addClass('quiet');for(const id of pathNodes)cy.getElementById(id).addClass('path');for(const id of pathEdges)cy.getElementById(id).addClass('path').removeClass('quiet');for(const id of focusNodes)cy.getElementById(id).addClass('focus');for(const id of focusEdges)cy.getElementById(id).addClass('focus').removeClass('quiet');if(a)cy.getElementById(a).addClass('root');});
      if(topology||fitNext){layout();}empty.style.display=selected.length?'none':'grid';empty.textContent=!activeAnchor&&mode!=='all'?(mode==='ticket'?'Select a ticket first.':'Select an incident to see its related graph.'):!a&&mode!=='all'?'Waiting for the selected incident to appear in Relate.':nodes.size?'No nodes match the selected filters.':'No nodes are stored in Relate yet.';
      const relatedEdges=[...edges.values()].filter(e=>keep.has(e.source)&&keep.has(e.target));
      stats.replaceChildren();for(const t of [mode==='all'?`${nodes.size} nodes in Relate`:`${available.length} related nodes`,`${relatedEdges.length} related relationships`,`${selected.length} nodes visible`,`${visibleEdges.length} relationships visible`])add(stats,'span','',t);
      if(mode==='alert'){
        const historical=paths.some(p=>p.evidence_source==='reconstructed_current_graph');
        const absent=paths.some(p=>(p.edges||[]).some(e=>!edges.has(e.id)));
        const pending=paths.some(p=>p.evidence_source==='stored_delivery_context');
        const delivered=paths.some(p=>(p.path_ids||[]).some(id=>nodeKind(nodes.get(id))==='commit'));
        note.textContent='Only this incident’s related lifecycle is shown. '+(pending?(delivered?'Recorded delivery context is visible; these links alone do not establish an eligible RCA candidate. ':'No recorded deployment / PR / commit path reaches this alert yet. '):historical?'Older paths are reconstructed from current records. ':paths.length?'Captured investigation paths: '+paths.length+'. ':'No candidate evidence is stored yet. ')+(absent?'Some captured edges are no longer present. ': '')+'Dashed predictions are not deployment evidence. Connectivity is not proof of cause.';
      }
      const relevant=history.filter(e=>mode==='all'||e.anchor===a);const qevent=[...relevant].reverse().find(e=>e.action==='candidate_query');const latest=[...relevant].reverse().find(e=>['rca_ranked','rca_no_candidates','rca_no_vector_match','rca_error','blast_radius_ready','candidate_query','candidate_paths','semantic_commit_search','semantic_code_search','index_finished'].includes(e.action));
      const selection=displayedTriage?.selection, savedRanked=!!displayedTriage?.candidates?.length;
      const eligible=savedRanked?selection?.eligible:qevent?.candidates?.length??selection?.eligible;
      const total=savedRanked?selection?.total_commits:qevent?.total_commits??selection?.total_commits;
      const removed=savedRanked?selection?.excluded?.length:qevent?.excluded?.length??selection?.excluded?.length;
      const learned=ranks.find(c=>String(c.commit_id)===String(candidate.value))||ranks.find(c=>c.feedback_confirmed||c.feedback_rejected);
      metric.textContent=(eligible!=null?`Graph filter: ${total??'—'} stored commits → ${eligible} eligible · ${removed??'—'} excluded. `:'')+(selection?.shortlisted!=null?`${selection.shortlisted} shortlisted. `:'')+(learned&&(learned.feedback_confirmed||learned.feedback_rejected)?`Matching feedback: ${learned.feedback_confirmed||0} confirmed / ${learned.feedback_rejected||0} rejected · score ${learned.feedback_baseline} → ${learned.feedback_score}. `:'')+(latest?eventText(latest)+' · '+eventSummary(latest):displayedTriage?.rca_message||'Watch stored graph connections appear as inputs are processed.');
      if(selectedEvent){showDetail(selectedEvent);}else if(chosen){showDetail({candidate:ranks.find(r=>String(r.commit_id)===chosen),captured_path:paths.find(p=>String(p.commit_id)===chosen)});}

    }
    function eventText(e){return ({demo_alert_replay:'Replayed APM fixture',rca_no_candidates:'No connected commits',rca_no_vector_match:'No matching commit vectors',rca_error:'RCA failed',node_created:'Node created',node_updated:'Node updated',relationship_created:'Relationship created',relationship_updated:'Relationship updated',relationships_removed:'Relationships removed',candidate_query:'Relate graph eligibility filter',evidence_recorded:'Stored evidence relationship',semantic_search_warning:'Semantic retrieval warning',candidate_paths:'Captured graph paths',semantic_code_search:'ChromaDB code matches',semantic_commit_search:'ChromaDB commit matches',blast_radius_ready:'Predicted blast radius',code_match_recorded:'Matched-code evidence stored',blueprint_ready:'Test blueprint stored',rca_ranked:'RCA ranked',engineer_feedback:'Engineer feedback recorded',index_started:'Indexing started',index_progress:'File processed',index_finished:'Indexing finished',graph_reset:'Graph reset'})[e.action]||label(e.action);}
    function eventSummary(e){if(e.action==='demo_alert_replay')return e.fixture||e.scenario;if(e.action==='rca_error'||e.action==='semantic_search_warning')return e.message||'See backend logs';if(e.action==='index_progress')return `${e.processed}/${e.total_files} · ${e.file_path}`;if(e.action==='index_finished')return `${e.stats?.updated||0} updated · ${e.stats?.unchanged||0} unchanged · ${e.stats?.errors||0} errors`;if(e.action==='blast_radius_ready')return (e.services||[]).join(', ')||'No matched services';if(e.action==='candidate_paths')return `${e.paths?.length||0} captured paths`;if(e.action==='semantic_commit_search'||e.action==='rca_ranked')return `${e.candidates?.length||0} commits`;if(e.action==='semantic_code_search')return `${e.matches?.length||0} matched files / service pairs`;if(e.action==='rca_no_candidates'||e.action==='rca_no_vector_match')return e.message||'No ranking generated';if(e.action==='candidate_query')return `${e.candidates?.length||0} eligible · ${e.excluded?.length||0} excluded · ${e.elapsed_ms} ms (graph read + filter)`;return e.edges?.map(x=>`${x.source.split('::').pop()} —${x.relationship}→ ${x.target.split('::').pop()}`).join('; ')||e.nodes?.map(n=>n.label).join(', ')||e.file_path||e.anchor?.split('::').pop()||'';}
    function eventRelated(e,keep=selectContext()) {
      if(mode==='all')return true;
      const a=anchorId();if(!a)return false;
      if(e.anchor===a)return true;
      if(e.anchor) {
        const n=nodes.get(e.anchor);
        if(keep.has(e.anchor)&&!isService(n)&&nodeKind(n)!=='environment')return true;
        if(nodeKind(n)==='alert'||isTicket(n))return false;
      }
      return (e.nodes||[]).some(n=>keep.has(n.id)&&!isService(n)&&nodeKind(n)!=='environment')||
        (e.edges||[]).some(x=>keep.has(x.source)&&keep.has(x.target));
    }
    function logRender(){const keep=selectContext();const relevant=history.filter(e=>eventRelated(e,keep));log.replaceChildren();for(const e of relevant.slice(-32).reverse()){const b=add(log,'button',selectedEvent?.seq===e.seq?'active':'',eventText(e));add(b,'small','',`#${e.seq} · ${new Date(e.at).toLocaleTimeString()} ${eventSummary(e)}`);b.onclick=()=>{selectedEvent=e;showDetail(e,true);render();logRender();};}if(!relevant.length)add(log,'p','','No recorded events for this view in the current backend session.');}
    function apply(e){if(e.action==='graph_reset'){nodes.clear();edges.clear();history=[];currentRecord=null;displayedTriage=null;paths=[];ranks=[];fitNext=true;}for(const n of e.nodes||[])nodes.set(n.id,n);for(const x of e.edges||[])edges.set(x.id,x);for(const id of e.removed_edges||[])edges.delete(id);history.push(e);if(history.length>10000)history.shift();const relevant=eventRelated(e);if(relevant)selectedEvent=e;return relevant;}
    function drain(single=false){
      if(disposed||(paused&&!single)||!host.isConnected||!queue.length)return;
      let latest=null,count=single?queue.length:queue.length>160?25:queue.length>30?6:1;
      while(count--&&queue.length){const event=queue.shift();if(apply(event)){latest=event;if(single)break;}}
      render();logRender();
      status.textContent=queue.length?`Applying recorded changes · ${queue.length} queued`:latest?`Live · ${eventText(latest)} ${eventSummary(latest)}`:'Live · selected graph is up to date';
    }
    async function sync(force=false){
      const snap=await get('/api/graph');
      const changedSession=session!==snap.session;
      nodes=new Map(snap.nodes.map(n=>[n.id,n]));edges=new Map(snap.edges.map(e=>[e.id,e]));
      cursor=snap.cursor;session=snap.session;queue=[];lastSnapshotAt=Date.now();started=true;
      if(changedSession||force){history=[];selectedEvent=null;fitNext=true;}
      const prior=await get(`/api/graph/events?after=${Math.max(0,cursor-100)}`);
      if(prior.session===session){const bySeq=new Map(history.map(e=>[e.seq,e]));for(const e of prior.events)if(e.seq<=cursor)bySeq.set(e.seq,e);history=[...bySeq.values()].sort((a,b)=>a.seq-b.seq).slice(-10000);}
      render();logRender();status.textContent='Live · connected to Relate';
    }
    async function poll(){
      if(disposed||busy||!host.isConnected||doc.visibilityState==='hidden'||!host.getClientRects().length||(win.frameElement&&win.frameElement.style.display==='none'))return;
      busy=true;
      try{
        if(!started)await sync(true);
        const result=await get(`/api/graph/events?after=${cursor}`);
        if(result.session!==session||result.gap){await sync(true);status.textContent='Resynchronised with Relate (session changed or trace expired)';}
        else{
          queue.push(...result.events);cursor=result.cursor;
          if(paused){status.textContent=`Paused · ${queue.length} recorded events ready to step`;step.disabled=!queue.length;}
          else if(!queue.length){
            // A full snapshot reconciles writes from the indexer or another process,
            // and stale views after re-opening an iframe. Never discard paused events.
            if(Date.now()-lastSnapshotAt>10000)await sync();
            else status.textContent='Live · connected to Relate';
          }
        }
        if(indexButton){const state=await get('/api/graph/index-status');indexButton.disabled=!state.configured||state.running;indexButton.textContent=state.running?'Indexing…':state.configured?'Index repository':'Set BLASTTRACE_REPO_PATH';}
        lastPollError='';
      }catch(err){lastPollError=err.message;status.textContent='Graph connection error: '+err.message;}finally{busy=false;}
    }
    if(!win.cytoscape){empty.textContent='Graph library failed to load. Check your network connection or use the local Cytoscape script.';status.textContent='Graph renderer unavailable';return;}
    cy=win.cytoscape({container:canvas,elements:[],style:[{selector:'node',style:{'background-color':'data(color)','border-color':'data(color)','border-width':2,'background-opacity':.19,'label':'data(label)','color':'#0a2455','font-size':12,'text-valign':'bottom','text-margin-y':6,'text-wrap':'ellipsis','text-max-width':145,'width':44,'height':44,'text-outline-color':'#fbfdff','text-outline-width':2}},{selector:'edge',style:{'curve-style':'bezier','line-color':'#a0b1cb','target-arrow-color':'#8195b5','target-arrow-shape':'triangle','arrow-scale':.8,'width':1.4,'line-style':'data(dashed)','label':'data(label)','font-size':10,'color':'#435c82','text-background-color':'#fbfdff','text-background-opacity':.9,'text-background-padding':2,'text-rotation':'autorotate'}},{selector:'edge[label = "validated_cause"]',style:{'line-color':'#16876c','target-arrow-color':'#16876c','width':2.2}},{selector:'edge[label = "rejected_cause"]',style:{'line-color':'#d55a55','target-arrow-color':'#d55a55','width':2.2}},{selector:'node.path',style:{'border-color':'#1761f6','border-width':3,'background-opacity':.35}},{selector:'edge.path',style:{'line-color':'#1761f6','target-arrow-color':'#1761f6','width':3}},{selector:'node.excluded',style:{'border-style':'dashed','border-color':'#94a3b8','background-opacity':.12}},{selector:'node.root',style:{'width':54,'height':54,'border-width':3}},{selector:'node.focus',style:{'overlay-color':'#b7791f','overlay-opacity':.18,'overlay-padding':8,'border-width':4}},{selector:'edge.focus',style:{'line-color':'#b7791f','target-arrow-color':'#b7791f','width':4}},{selector:'edge.quiet',style:{'label':''}},{selector:'edge.quiet:selected',style:{'label':'data(label)'}},{selector:'.dim',style:{'opacity':.18}},{selector:':selected',style:{'border-color':'#1761f6','border-width':3,'line-color':'#1761f6'}}],minZoom:.01,maxZoom:4,layout:{name:'preset'}});
    cy.on('tap','node,edge',evt=>{selectedEvent=null;showDetail(evt.target.data('record'),true);logRender();});
    fit.onclick=()=>cy.fit(undefined,45);if(fitEvidence)fitEvidence.onclick=()=>{const evidence=cy.elements('.path, .root');if(evidence.length)cy.fit(evidence,65);else cy.fit(undefined,45);};pause.onclick=()=>{paused=!paused;pause.textContent=paused?'Resume updates':'Pause updates';step.disabled=!paused||!queue.length;status.textContent=paused?'Paused · waiting for recorded events':'Resuming…';poll();};step.onclick=()=>{if(paused){drain(true);step.disabled=!queue.length;status.textContent=`Paused · ${queue.length} recorded events ready to step`;}};refresh.onclick=()=>{if(!busy){busy=true;sync(true).catch(e=>status.textContent=e.message).finally(()=>busy=false);}};search.oninput=()=>{fitNext=true;render();};typeFilter.onchange=()=>{fitNext=true;render();};candidate.onchange=()=>{candidate.dataset.manual='1';selectedEvent=null;fitNext=true;render();logRender();};
    if(indexButton)indexButton.onclick=async()=>{indexButton.disabled=true;try{await get('/api/graph/index',{method:'POST'});status.textContent='Indexing requested · watching actual graph mutations';}catch(e){status.textContent=e.message;indexButton.disabled=false;}};
    let pt=win.setInterval(poll,1200),dt=win.setInterval(drain,180);win.addEventListener('pagehide',()=>{disposed=true;win.clearInterval(pt);win.clearInterval(dt);cy.destroy();},{once:true});
    if(win.ResizeObserver)new win.ResizeObserver(()=>{const size=canvas.clientWidth+'x'+canvas.clientHeight;if(canvas.clientWidth&&canvas.clientHeight&&size!==lastSize){lastSize=size;cy.resize();if(fitNext)layout();else if(cy.nodes().length)cy.fit(undefined,45);}}).observe(canvas);
    host._btg={counts(){return {nodes:cy.nodes().length,edges:cy.edges().length};},setContext(a,r){if(a!==activeAnchor){activeAnchor=a;selectedEvent=null;fitNext=true;candidate.value='';delete candidate.dataset.manual;delete candidate.dataset.key;search.value='';typeFilter.value='';}currentRecord=r||null;render();logRender();},refresh:()=>poll(),async ready(){for(let i=0;i<100;i++){if(started&&!busy)return;if(!busy)await poll();if(started&&!busy)return;if(lastPollError)throw Error(lastPollError);await new Promise(r=>win.setTimeout(r,100));}throw Error('Graph did not connect; check backend.');}};poll();return host._btg;
  }
  window.BlastTraceGraph={mount,open(){let overlay=document.getElementById('btg-overlay');if(!overlay){installStyle(document);overlay=el(document,'div','btg-overlay');overlay.id='btg-overlay';const close=el(document,'button','','← Back to BlastTrace');close.style.cssText='margin:0 0 10px;color:#0a2455;background:#fff;border:1px solid #dce5f3;padding:9px 14px;border-radius:7px;cursor:pointer';overlay.append(close);const host=el(document,'section');overlay.append(host);document.body.append(overlay);close.onclick=()=>overlay.classList.remove('open');overlay.classList.add('open');mount(host);}else{overlay.classList.add('open');overlay.querySelector('.btg')?._btg?.refresh();}}};
})();
