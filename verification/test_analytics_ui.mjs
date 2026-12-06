/** Offline regression tests for the embedded Analytics page; run: node test_analytics_ui.mjs */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const html=fs.readFileSync(new URL('../index.html',import.meta.url),'utf8');
const decode=s=>s.replace(/&(?:amp|lt|gt|quot|#0?39);/g,t=>({'&amp;':'&','&lt;':'<','&gt;':'>','&quot;':'"','&#39;':"'",'&#039;':"'"}[t]));
const doc=decode(html.match(/<textarea id="analyticsSource" hidden>([\s\S]*?)<\/textarea>/)[1]);
const script=[...doc.matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/g)].map(x=>x[1]).find(x=>x.includes('ANALYTICS / ROOT CAUSE ANALYSIS'));
const testScript=script.replace(/\nboot\(\);\nanalyticsRefreshTimer=setInterval\(\(\)=>boot\(\),5000\);/,'');
assert.notEqual(testScript,script,'Test isolates polling while exercising the actual page functions');

function harness(routes,preferred=null,pageScript=testScript){
  let visible=true;
  const elements=new Map();
  const byId=id=>{
    if(!elements.has(id))elements.set(id,{id,innerHTML:'',textContent:'',value:'',style:{},dataset:{},disabled:false,hidden:false,handlers:{},addEventListener(type,fn){this.handlers[type]=fn;}});
    return elements.get(id);
  };
  const store=new Map(preferred?[['blasttrace.activeAlertId',preferred]]:[]),graphs=[],requests=[];
  const context=vm.createContext({
    console,Map,Promise,Date,Number,String,Array,JSON,Math,Error,
    document:{getElementById:byId,querySelector:q=>q==='.pause'?byId('pause'):null,querySelectorAll:()=>[]},
    parent:{BLASTTRACE_API_BASE:'http://localhost:8000',getComputedStyle:()=>({display:visible?'block':'none'})},
    localStorage:{getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,String(v))},
    window:{frameElement:{},addEventListener(){},BlastTraceGraph:{mount(){throw Error("Investigate and Analytics must not mount the graph panel");}}},
    setInterval(){return 1;},clearInterval(){},
    fetch:async(url,opts={})=>{
      const path=new URL(url).pathname;requests.push({path,opts});
      let value=routes[path];
      if(typeof value==='function')value=await value(opts);
      if(value instanceof Error)throw value;
      if(value===undefined)return{ok:false,status:404,json:async()=>({detail:'not found'})};
      return{ok:true,status:200,json:async()=>value};
    }
  });
  vm.runInContext(pageScript,context);
  return{context,e:byId,store,graphs,requests,setVisible:v=>visible=v,run:()=>vm.runInContext('boot(true)',context),value:code=>vm.runInContext(code,context)};
}
const result=(id='saved')=>({alert_id:id,service:'service-a',status:'awaiting_validation',investigated_at:'2026-12-01T00:00:00Z',candidates:[{commit_id:'commit-real',ticket_id:'TASK-7',final_score:.82,semantic_score:.7,graph_score:.9,feedback_score:.5,reason:'Observed symbol matches this stored change.',diff_summary:'Real stored change'}]});
const detail=(id,triage=null)=>({alert_id:id,message:'Observed request failure',service:'service-a',severity:'critical',status:'open',sources:['appdynamics'],service_nodes:[{type:'service',id:'service-a'}],appdynamics:{business_transaction:'/search',exact_slow_function:'SearchController.query',response_time_ms:2200,baseline_time_ms:100},triage,lineages:[]});
const sf={'/api/software-factory/TASK-7':{commits:[{commit_id:'commit-real',changed_files:[{path:'src/SearchController.py',status:'modified',additions:4,deletions:2}]}]}};
let count=0;
async function test(name,fn){await fn();count++;console.log(`PASS ${name}`);}

await test('selected saved result is shown even when incident detail omits embedded triage',async()=>{
  const r=result('saved');
  const h=harness({...sf,'/api/incidents':[detail('new'),detail('saved')],'/triage':[r],'/api/incidents/saved':detail('saved')},'saved');
  await h.run();
  assert.match(h.e('primaryCause').innerHTML,/commit-real/);
  assert.match(h.e('codeEvidence').innerHTML,/src\/SearchController.py/);
  assert.equal(h.e('overallConfidence').textContent,'82%');
  assert.equal(h.graphs.length,0);
  assert.equal(h.value('currentTriageRecord.alert_id'),'saved');
  assert.equal(h.e('analyticsIncidentSelect').value,'saved');
});

await test('uninvestigated selected incident retains real metrics and never borrows another RCA',async()=>{
  const d=detail('new');d.investigation={status:'not_started',can_retry:true,message:'No investigation has run for this stored alert.'};
  const h=harness({...sf,'/api/incidents':[d,detail('saved')],'/triage':[result('saved')],'/api/incidents/new':d},'new');
  await h.run();
  assert.doesNotMatch(h.e('primaryCause').innerHTML,/commit-real/);
  assert.match(h.e('primaryCause').innerHTML,/Observed request failure/);
  assert.match(h.e('impactSummary').innerHTML,/SearchController.query/);
  assert.match(h.e('impactSummary').innerHTML,/2200 ms/);
  assert.equal(h.e('overallConfidence').textContent,'—');
  assert.equal(h.e('retryInvestigation').textContent,'Run RCA');
  assert.equal(h.e('retryInvestigation').disabled,false);
  assert.equal(h.graphs.length,0);
});

await test('no explicit incident defaults to a saved RCA instead of an unrelated uninvestigated latest alert',async()=>{
  const r=result('saved');
  const h=harness({...sf,'/api/incidents':[detail('new'),detail('saved')],'/triage':[r],'/api/incidents/saved':detail('saved',r)});
  await h.run();
  assert.equal(h.e('analyticsIncidentSelect').value,'saved');
  assert.equal(h.store.get('blasttrace.activeAlertId'),'saved');
});

await test('saved results remain accessible if graph detail lookup fails',async()=>{
  const r=result('saved');
  const h=harness({...sf,'/api/incidents':new Error('graph unavailable'),'/triage':[r],'/api/incidents/saved':new Error('graph unavailable')},'saved');
  await h.run();
  assert.match(h.e('primaryCause').innerHTML,/commit-real/);
  assert.match(h.e('analyticsStatus').textContent,/Showing the saved RCA/);
  assert.equal(h.e('retryInvestigation').hidden,true);
});

await test('a polling failure does not erase rendered candidates or confidence',async()=>{
  const r=result('saved');
  const routes={...sf,'/api/incidents':[detail('saved',r)],'/triage':[r],'/api/incidents/saved':detail('saved',r)};
  const h=harness(routes,'saved');await h.run();const before=h.e('primaryCause').innerHTML;
  routes['/api/incidents']=new Error('offline');routes['/triage']=new Error('offline');
  await h.run();
  assert.equal(h.e('primaryCause').innerHTML,before);
  assert.equal(h.e('overallConfidence').textContent,'82%');
  assert.match(h.e('analyticsStatus').textContent,/last loaded result is still displayed/);
});

await test('same-alert rerun keeps saved candidates and reports running state',async()=>{
  const r=result('saved');const d=detail('saved',r);d.investigation={status:'running',message:'Investigation in progress.',can_retry:false};
  const h=harness({...sf,'/api/incidents':[d],'/triage':[r],'/api/incidents/saved':d},'saved');
  await h.run();
  assert.match(h.e('primaryCause').innerHTML,/commit-real/);
  assert.match(h.e('analyticsStatus').textContent,/progress/);
  assert.equal(h.e('retryInvestigation').disabled,true);
});

await test('retry uses selected stored alert and exposes a failed request',async()=>{
  const d=detail('new');d.investigation={status:'not_started',can_retry:true};
  const h=harness({'/api/incidents':[d],'/triage':[],'/api/incidents/new':d,'/api/incidents/new/investigate':new Error('backend offline')},'new');
  await h.run();await h.value('retrySelectedInvestigation()');
  const request=h.requests.find(x=>x.path.endsWith('/investigate'));
  assert.equal(request.opts.method,'POST');assert.equal(request.opts.body,'{}');
  assert.match(h.e('analyticsStatus').textContent,/backend offline/);
  assert.equal(h.e('retryInvestigation').disabled,false);
});

await test('validated result remains locked and available',async()=>{
  const r=result('saved');r.status='validated';r.feedback={correct_commit_id:'commit-real'};
  const h=harness({...sf,'/api/incidents':[detail('saved',r)],'/triage':[r],'/api/incidents/saved':detail('saved',r)},'saved');await h.run();
  assert.equal(h.e('retryInvestigation').hidden,true);assert.equal(h.e('submitFeedback').disabled,true);
  assert.match(h.e('feedbackCandidates').innerHTML,/Validated by engineer/);
});

await test('hidden Analytics polling makes no requests or selection changes',async()=>{
  const h=harness({},'selected');h.setVisible(false);
  await h.value('boot()');
  assert.equal(h.requests.length,0);assert.equal(h.store.get('blasttrace.activeAlertId'),'selected');
});

await test('changing Analytics selection discards an old in-flight response',async()=>{
  const r=result('saved');const d=detail('new');
  let release;
  const routes={...sf,'/api/incidents':[detail('saved',r),d],'/triage':[r],'/api/incidents/saved':()=>new Promise(resolve=>{release=resolve;}),'/api/incidents/new':d};
  const h=harness(routes,'saved');const old=h.run();
  await new Promise(setImmediate);assert.equal(typeof release,'function');
  h.value('selectAnalyticsIncident("new")');
  assert.doesNotMatch(h.e('primaryCause').innerHTML,/commit-real/);
  release(detail('saved',r));await old;
  for(let i=0;i<10&&h.value('analyticsBusy');i++)await new Promise(setImmediate);
  assert.equal(h.value('analyticsIncidentId'),'new');
  assert.equal(h.graphs.length,0);assert.doesNotMatch(h.e('primaryCause').innerHTML,/commit-real/);
});

await test('hidden Investigate polling cannot overwrite the Analytics selection',async()=>{
  const incidentDoc=decode(html.match(/<textarea id="incidentSource" hidden>([\s\S]*?)<\/textarea>/)[1]);
  const incidentScript=[...incidentDoc.matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/g)].map(x=>x[1]).find(x=>x.includes('INCIDENT INVESTIGATION'));
  const isolated=incidentScript.replace(/\nrefreshIncidentFeed\(\);\nrefreshTimer = setInterval\(\(\)=>refreshIncidentFeed\(true\),3000\);/,'');
  assert.notEqual(isolated,incidentScript);
  const h=harness({},'analytics-choice',isolated);h.setVisible(false);
  await h.value('refreshIncidentFeed(true)');
  assert.equal(h.requests.length,0);assert.equal(h.store.get('blasttrace.activeAlertId'),'analytics-choice');
});

await test('Analytics becoming hidden during a request does not change the selected incident',async()=>{
  let release;
  const r=result('saved');
  const h=harness({'/api/incidents':()=>new Promise(resolve=>{release=resolve;}),'/triage':[r]},'saved');
  const running=h.run();await new Promise(setImmediate);
  h.setVisible(false);h.store.set('blasttrace.activeAlertId','investigate-choice');
  release([detail('saved',r)]);await running;
  assert.equal(h.store.get('blasttrace.activeAlertId'),'investigate-choice');
  assert.equal(h.graphs.length,0);
});

console.log(`${count} dashboard regression tests passed.`);
