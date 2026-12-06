/** Regression tests for the production graph scope. Run: node test_graph_scope.mjs */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source = fs.readFileSync(new URL('../graph_visualizer.js',import.meta.url),'utf8');
// Expose the production pure functions only in this test VM; the shipped UI has no test API.
const instrumented = source.replace('window.BlastTraceGraph={mount,',
  'window.BlastTraceGraph={scopedLifecycleNodes,recordedDeliveryPaths,mount,');
assert.notEqual(source,instrumented,'Could not locate graph module');
const sandbox={window:{}};vm.runInNewContext(instrumented,sandbox);
const {scopedLifecycleNodes:scope,recordedDeliveryPaths:delivery}=sandbox.window.BlastTraceGraph;
const nodes=new Map(),edges=new Map();
function node(id,type,properties={}) {nodes.set(id,{id,type,label:id,properties});return id;}
function edge(from,to,relationship) {const id=relationship+'|'+from+'|'+to;edges.set(id,{id,source:from,target:to,relationship});return edges.get(id);}
node('alert-a','alert');node('alert-b','alert');node('service','microservice');node('other-service','microservice');node('env','environment');
edge('alert-a','service','fired_on');edge('alert-b','service','fired_on');edge('service','env','runs_in');edge('other-service','env','runs_in');
for(const name of ['a','b']) {
  node('jira-'+name,'jira ticket');node('commit-'+name,'commit',{commit_id:'commit-'+name});node('pr-'+name,'pr');node('dep-'+name,'deployment');
  node('match-'+name,'file');node('change-'+name,'file');
  edge('commit-'+name,'jira-'+name,'fixes_ticket');edge('jira-'+name,'match-'+name,'matched_code');edge('jira-'+name,'service','predicted_impact');
  edge('commit-'+name,'change-'+name,'changed_file');edge('match-'+name,'service','belongs_to_service');edge('change-'+name,'service','belongs_to_service');
  edge('dep-'+name,'service','updates');edge('env','dep-'+name,'received');
}
// Exercise both storage orientations used by the existing API.
edge('dep-a','pr-a','contains_pr');edge('pr-a','commit-a','contains_commit');
edge('pr-b','dep-b','deployed_in');edge('commit-b','pr-b','included_in');
node('predicted-only-ticket','jira ticket');edge('predicted-only-ticket','service','predicted_impact');
for(let i=0;i<300;i++) {node('unrelated-file-'+i,'file');edge('unrelated-file-'+i,'service','belongs_to_service');}
node('other-deployment','deployment');edge('env','other-deployment','received');edge('other-deployment','other-service','updates');
const allDelivery=delivery(nodes,edges,'alert-a');
assert.deepEqual([...allDelivery.map(p=>p.commit_id)].sort(),['commit-a','commit-b']);
let kept=scope(nodes,edges,'alert','alert-a',allDelivery);
for(const id of ['alert-a','service','env','jira-a','match-a','change-a','dep-a','pr-a','commit-a','jira-b','match-b','change-b','dep-b','pr-b','commit-b'])assert(kept.has(id),'Missing lifecycle '+id);
for(const id of ['alert-b','predicted-only-ticket','other-service','other-deployment','unrelated-file-0','unrelated-file-299'])assert(!kept.has(id),'Unrelated hub expansion '+id);
console.log('PASS: real delivery before RCA, both edge orientations, 300 unrelated indexed files excluded');

kept=scope(nodes,edges,'alert','alert-a',allDelivery,'commit-a');
assert(kept.has('jira-a')&&kept.has('match-a')&&kept.has('change-a'));
assert(!kept.has('jira-b')&&!kept.has('commit-b')&&!kept.has('pr-b')&&!kept.has('dep-b'));
console.log('PASS: candidate selector narrows to its Jira/code/delivery lifecycle');

const captured=allDelivery.filter(p=>p.commit_id==='commit-a').map(p=>({...p,evidence_source:'captured_during_rca'}));
kept=scope(nodes,edges,'alert','alert-a',captured);
assert(!kept.has('commit-b')&&!kept.has('match-b'));
edge('alert-a','commit-a','validated_cause');edge('alert-b','commit-b','rejected_cause');
kept=scope(nodes,edges,'alert','alert-a',captured);
assert(kept.has('commit-a')&&!kept.has('alert-b')&&!kept.has('commit-b'));
console.log('PASS: captured investigation and selected alert feedback exclude other incidents');

const ticket=scope(nodes,edges,'ticket','jira-a',[]);
assert(ticket.has('match-a')&&ticket.has('commit-a')&&ticket.has('dep-a'));
assert(!ticket.has('jira-b')&&!ticket.has('unrelated-file-10')&&!ticket.has('alert-b'));
assert.equal(scope(nodes,edges,'alert',null,[]).size,0);
assert.equal(scope(nodes,edges,'all',null,[]).size,nodes.size);
console.log('PASS: Software Factory remains contextual, no selected incident stays empty, explicit all-graph stays complete');

const onlyNodes=new Map([['new-alert',{id:'new-alert',type:'alert'}],['svc',{id:'svc',type:'service'}]]);
const onlyEdges=new Map([['fired',{id:'fired',source:'new-alert',target:'svc',relationship:'fired_on'}]]);
const partial=delivery(onlyNodes,onlyEdges,'new-alert');
assert.equal(scope(onlyNodes,onlyEdges,'alert','new-alert',partial).size,2);
assert.equal(partial[0].commit_id,null);
console.log('PASS: missing delivery retains truthful alert/service context without inventing a Jira');

// Directed dependency traversal includes the actual downstream delivery and terminates on cycles.
node('dependent','service');edge('service','dependent','depends_on');edge('dependent','service','depends_on');
node('dep-c','deployment');node('pr-c','pr');node('commit-c','commit',{commit_id:'commit-c'});
edge('dep-c','dependent','updates');edge('dep-c','pr-c','contains_pr');edge('pr-c','commit-c','contains_commit');
node('reverse-service','service');edge('reverse-service','service','depends_on');
node('dep-reverse','deployment');node('pr-reverse','pr');node('commit-reverse','commit',{commit_id:'commit-reverse'});
edge('dep-reverse','reverse-service','updates');edge('dep-reverse','pr-reverse','contains_pr');edge('pr-reverse','commit-reverse','contains_commit');
const withDependency=delivery(nodes,edges,'alert-a');
assert(withDependency.some(p=>p.commit_id==='commit-c'));
assert(!withDependency.some(p=>p.commit_id==='commit-reverse'));
console.log('PASS: service dependency direction and cycles handled without cross-service leakage');

// Exercise the actual mount-local contextPaths implementation with its production
// lexical inputs. This catches graph/record disagreement during retries and resync.
const contextSource=source.slice(source.indexOf('    function contextPaths(){'),source.indexOf('    function selectContext(){'));
function evidenceContext(currentRecord,history,anchor='alert-a') {
  const context={nodes,edges,currentRecord,history,activeAnchor:anchor,mode:'alert',paths:[],ranks:[],displayedTriage:null,
    anchorId:()=>anchor,recordedDeliveryPaths:delivery};
  vm.runInNewContext(contextSource+'\ncontextPaths();',context);
  return context;
}
const newRun=[
  {seq:100,anchor:'alert-a',action:'candidate_query'},
  {seq:101,anchor:'alert-a',action:'candidate_paths',paths:allDelivery.filter(p=>p.commit_id==='commit-b')},
  {seq:102,anchor:'alert-a',action:'rca_ranked',candidates:[{commit_id:'commit-b',rank:1}]}
];
const savedA={alert_id:'alert-a',triage:{alert_id:'alert-a',candidates:[{commit_id:'commit-a',rank:1}],graph_evidence:captured}};
let context=evidenceContext(savedA,newRun);
assert.deepEqual([...context.paths.map(p=>p.commit_id)],['commit-a']);
assert.equal(context.ranks[0].commit_id,'commit-a');
console.log('PASS: running or failed rerun cannot replace the displayed saved RCA graph with new unrelated paths');

context=evidenceContext({alert_id:'alert-a',triage:{alert_id:'alert-a',candidates:[{commit_id:'commit-a',rank:1}]}},newRun);
assert.deepEqual([...context.paths.map(p=>p.commit_id)],['commit-a']);
assert(context.paths.every(p=>p.evidence_source==='stored_delivery_context'));
console.log('PASS: older ranked record without captured evidence reconstructs only its ranked candidate IDs');

context=evidenceContext(null,newRun);
assert.deepEqual([...context.paths.map(p=>p.commit_id)],['commit-b']);
assert.equal(context.ranks[0].commit_id,'commit-b');
context=evidenceContext(savedA,[]);
assert.deepEqual([...context.paths.map(p=>p.commit_id)],['commit-a']);
console.log('PASS: unsaved investigation follows live paths; saved graph survives a cleared event session');

context=evidenceContext({alert_id:'alert-b',triage:{alert_id:'alert-b',candidates:[{commit_id:'commit-a',rank:1}],graph_evidence:captured}},newRun);
assert.equal(context.ranks[0].commit_id,'commit-b');
console.log('PASS: mismatched incident record cannot supply ranks or captured paths to the selected graph');

const selectorSource=source.slice(source.indexOf('    function selectContext(){'),source.indexOf('    function layout(){'));
const selector={nodes,edges,currentRecord:savedA,history:newRun,activeAnchor:'alert-a',mode:'alert',paths:[],ranks:[],displayedTriage:null,
  candidate:{value:'removed-candidate',dataset:{manual:'1'}},anchorId:()=> 'alert-a',recordedDeliveryPaths:delivery,scopedLifecycleNodes:scope};
vm.runInNewContext(contextSource+'\n'+selectorSource+'\nselected=selectContext();',selector);
assert.equal(selector.candidate.value,'');
assert(selector.selected.has('commit-a')&&!selector.selected.has('commit-b'));
console.log('PASS: obsolete candidate selection resets to the current incident scope instead of an empty graph');

const rankedOnly={alert_id:'alert-a',triage:{alert_id:'alert-a',
  candidates:[{commit_id:'commit-a',rank:1},{commit_id:'commit-b',rank:2}],
  graph_evidence:withDependency}};
context=evidenceContext(rankedOnly,[]);
assert.deepEqual([...context.paths.map(p=>p.commit_id)].sort(),['commit-a','commit-b']);
assert(!context.paths.some(p=>p.commit_id==='commit-c'));
console.log('PASS: extra eligible commits beyond the ranked shortlist are excluded from saved RCA graph scope');

function selectedEvidence(record,candidate) {
  const inputs={nodes,edges,currentRecord:record,history:[],activeAnchor:'alert-a',mode:'alert',paths:[],ranks:[],displayedTriage:null,
    candidate,anchorId:()=> 'alert-a',recordedDeliveryPaths:delivery,scopedLifecycleNodes:scope};
  vm.runInNewContext(contextSource+'\n'+selectorSource+'\nselected=selectContext();',inputs);
  return inputs;
}
let primaryView=selectedEvidence(rankedOnly,{value:'',dataset:{}});
assert(primaryView.selected.has('jira-a')&&primaryView.selected.has('commit-a'));
assert(!primaryView.selected.has('jira-b')&&!primaryView.selected.has('commit-c'));
console.log('PASS: default selected incident graph opens on its primary ranked Jira lifecycle');

const allChoice={value:'',dataset:{manual:'1'}};
let allView=selectedEvidence(rankedOnly,allChoice);
assert(allView.selected.has('commit-a')&&allView.selected.has('commit-b')&&!allView.selected.has('commit-c'));
allView=selectedEvidence({...rankedOnly,triage:{...rankedOnly.triage,candidates:[...rankedOnly.triage.candidates].reverse()}},allChoice);
assert(allView.selected.has('commit-a')&&allView.selected.has('commit-b')&&!allView.selected.has('commit-c'));
assert.equal(allChoice.dataset.manual,'1');
const manualView=selectedEvidence(rankedOnly,{value:'commit-b',dataset:{manual:'1'}});
assert(manualView.selected.has('commit-b')&&!manualView.selected.has('commit-a'));
console.log('PASS: explicit All or candidate choice persists across polling and ranking order changes');

// Old feedback edges must not reintroduce a candidate absent from the displayed record.
edge('alert-a','commit-c','rejected_cause');
const filteredFeedbackView=selectedEvidence(rankedOnly,{value:'',dataset:{manual:'1'}});
assert(!filteredFeedbackView.selected.has('commit-c'));
console.log('PASS: legacy feedback edges cannot reintroduce a candidate outside the saved ranked shortlist');
