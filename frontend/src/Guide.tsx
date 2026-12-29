import {useEffect,useRef,useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {ArrowRight,Check,ChevronDown,Download,Lightbulb,LoaderCircle,LockKeyhole,Sparkles,WandSparkles} from 'lucide-react';
import {request,type Dataset} from './api';

export type Intent='auto'|'regression'|'classification';
export type Task=Exclude<Intent,'auto'>;
type Plan={source:'local';matched:boolean;task:Intent;title:string|null;outcome:string|null;columns:{name:string;description:string;role:'input'|'outcome'}[];message:string;notes:string[]};
type Selection={target:string;task:Task;fields:string[];excluded:{name:string;reason:string}[]};
type GuideResult={source:'local'|'external'|'fallback';suggestion:Selection|null;alternatives:{name:string;task:Task}[];message:string;notes:string[];external_notice?:string};
type AIStatus={external_available:boolean;host:string|null};
const label=(s:string)=>s.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());
const answerType=(t:Intent)=>t==='regression'?'Number estimator':t==='classification'?'Category predictor':'Choose after exploring';
const errorText=(e:unknown)=>e instanceof Error?e.message:'Something went wrong.';

function downloadTemplate(plan:Plan){
  if(!plan.columns.length)return;
  const content=plan.columns.map(c=>'"'+c.name.replaceAll('"','""')+'"').join(',')+'\r\n';
  const url=URL.createObjectURL(new Blob([content],{type:'text/csv;charset=utf-8'}));
  const a=document.createElement('a');a.href=url;a.download='forma-records-template.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}

const exampleIdeas=[
  'Estimate how long a bakery order will take.',
  'Predict if a customer will renew.',
  'Estimate how many people will attend an event.',
  'Estimate electricity usage for appliances.'
];

export function IdeaPlanner({idea,intent,onIdea,onApply}:{idea:string;intent:Intent;onIdea:(s:string)=>void;onApply:(title:string|null,task:Intent)=>void}){
 const [result,setResult]=useState<{idea:string;intent:Intent;plan:Plan}|null>(null);
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState('');
 const id=useRef(0);
 useEffect(()=>()=>{id.current++;},[]);
 const active=result&&result.idea===idea&&(result.intent===intent||result.plan.task===intent||intent==='auto')?result.plan:null;
 async function plan(){
  const req=++id.current;setError('');setBusy(true);
  try{
    const response=await request<Plan>('/guide/idea',{method:'POST',body:JSON.stringify({idea,intent})},false);
    if(req===id.current)setResult({idea,intent,plan:response});
  }catch(e){if(req===id.current)setError(errorText(e));}
  finally{if(req===id.current)setBusy(false);}
 }
 return <div className="idea-planner">
   {!idea.trim()&&<div className="idea-examples"><span>Try an idea</span>{exampleIdeas.map(i=><button key={i} type="button" className="idea-chip" onClick={()=>onIdea(i)}>{i}</button>)}</div>}
   <div className="planner-trigger"><button type="button" className="outline" disabled={busy||!idea.trim()} onClick={plan}>{busy?<LoaderCircle className="spin" size={17}/>:<WandSparkles size={17}/>} {busy?'Planning…':'Help me plan my tool'}</button><span>Works offline</span></div>
   {error&&<p className="error" role="alert">{error}</p>}
   {active&&<div className="idea-plan" aria-live="polite">
     <div className="guide-heading"><span className="guide-icon"><Lightbulb size={22}/></span><div><h3>{active.title||'Start with the answer you need'}</h3><p>{active.message}</p></div></div>
     {active.matched&&<><div className="plan-outcome"><div><small>Tool type</small><strong>{answerType(active.task)}</strong></div><div><small>What it predicts</small><strong>{label(active.outcome!)}</strong></div></div>
      <details className="guide-details"><summary>Suggested spreadsheet headings ({active.columns.length}) <ChevronDown size={17}/></summary><div className="plan-columns">{active.columns.map(c=><div key={c.name}><div><strong>{label(c.name)}</strong><span className={c.role==='outcome'?'outcome-marker':'input-marker'}>{c.role==='outcome'?'Answer':'Input'}</span></div><small>{c.description}</small></div>)}</div></details></>}
     <ul className="guide-notes">{active.notes.map(n=><li key={n}>{n}</li>)}</ul>
     <div className="planner-actions">{active.task!=='auto'&&<button className="primary" onClick={()=>onApply(active.title,active.task)} type="button">Use this plan <ArrowRight size={17}/></button>}{active.columns.length>0&&<button className="outline" type="button" onClick={()=>downloadTemplate(active)}><Download size={17}/> Download blank template</button>}</div>
   </div>}
 </div>
}

export function SetupGuide({dataset,idea,intent,target,task,fields,onApply,onChoose}:{dataset:Dataset;idea:string;intent:Intent;target:string;task:Task;fields:string[];onApply:(selection:Selection,idea:string)=>void;onChoose:(name:string,task:Task)=>void}){
 const [draft,setDraft]=useState(idea);
 const [result,setResult]=useState<GuideResult|null>(null);
 const [usedIdea,setUsedIdea]=useState('');
 const [usedIntent,setUsedIntent]=useState<Intent>(intent);
 const [busy,setBusy]=useState(false);
 const [consent,setConsent]=useState(false);
 const [error,setError]=useState('');
 const count=useRef(0);
 const controller=useRef<AbortController|null>(null);
 const status=useQuery({queryKey:['guide-status'],queryFn:()=>request<AIStatus>('/guide/status',{},false),retry:false});
 async function suggest(text:string,external:boolean){
   controller.current?.abort();
   const ac=new AbortController();controller.current=ac;
   const id=++count.current;
   setBusy(true);setError('');setResult(null);
   try{
     const answer=await request<GuideResult>('/datasets/'+dataset.id+'/guide',{method:'POST',signal:ac.signal,body:JSON.stringify({idea:text,intent,external})});
     if(id===count.current){setResult(answer);setUsedIdea(text);setUsedIntent(intent);}
   }catch(e){if(id===count.current&&!ac.signal.aborted)setError(errorText(e));}
   finally{if(id===count.current)setBusy(false);}
 }
 useEffect(()=>{
   // First pass is always local. StrictMode cleanup cancels stale requests.
   void suggest(idea,false);
   return()=>{controller.current?.abort();count.current++;};
 },[dataset.id,intent]);
 const fresh=result&&usedIdea===draft&&usedIntent===intent;
 const selection=fresh?result.suggestion:null;
 const applied=selection&&selection.target===target&&selection.task===task&&selection.fields.length===fields.length&&selection.fields.every(f=>fields.includes(f));
 return <section className="setup-guide" aria-label="Forma setup guide">
  <div className="guide-heading"><span className="guide-icon"><Sparkles size={24}/></span><div><h3>Let Forma suggest a setup</h3><p>Match your idea to the fields in your spreadsheet. You stay in control of what gets trained.</p></div></div>
  <label htmlFor="guide-idea">What do you want to predict?</label><textarea id="guide-idea" maxLength={500} rows={2} disabled={busy} value={draft} onChange={e=>{setDraft(e.target.value);setConsent(false);}} placeholder="e.g. How long will my next order take?"/>
  <button className="outline" disabled={busy} type="button" onClick={()=>{setConsent(false);void suggest(draft,false);}}>{busy?<LoaderCircle size={17} className="spin"/>:<Sparkles size={17}/>} {busy?'Checking fields…':'Find a setup'}</button>
  {error&&<p role="alert" className="error">{error}</p>}
  {fresh&&<div className="guide-result" aria-live="polite">
    <div className="guide-source"><span><span className="guide-source-dot"/>{result.source==='external'?'External AI · validated locally':result.source==='fallback'?'Local fallback':'Local guidance'}</span>{selection&&<span className="guide-tool-type">{answerType(selection.task)}</span>}</div>
    {result.external_notice&&<p className="notice">{result.external_notice}</p>}
    <p>{result.message}</p>
    {selection?<><div className="suggested-output"><small>Suggested answer</small><strong>{label(selection.target)}</strong></div><div><small className="guide-small-label">Suggested inputs</small><div className="guide-fields">{selection.fields.map(f=><span key={f}>{label(f)}</span>)}</div></div>
      {selection.excluded.length>0&&<details className="guide-details"><summary>Fields to review ({selection.excluded.length}) <ChevronDown size={17}/></summary>{selection.excluded.map(f=><div key={f.name} className="excluded-field"><strong>{label(f.name)}</strong><p>{f.reason}</p></div>)}</details>}
      {applied?<p className="guide-applied"><Check size={17}/> Setup matches your choices</p>:<button type="button" className="primary" onClick={()=>onApply(selection,draft)}>Use suggested setup <ArrowRight size={17}/></button>}</>:result.alternatives.length>0&&<div className="guide-alternatives"><small>Possible answers — choose one you mean</small>{result.alternatives.map(f=><button className="outline" type="button" key={f.name+':'+f.task} onClick={()=>onChoose(f.name,f.task)}>{label(f.name)} <span>{f.task==='classification'?'Category':'Number'}</span><ArrowRight size={15}/></button>)}</div>}
    <details className="guide-details"><summary>What does this check? <ChevronDown size={17}/></summary><ul className="guide-notes">{result.notes.map(n=><li key={n}>{n}</li>)}</ul></details>
  </div>}
  {!fresh&&!busy&&!error&&<p className="muted">Find a setup again to use the revised idea.</p>}
  <details className="guide-optional">
    <summary><LockKeyhole size={16}/> Optional external AI <ChevronDown size={16}/></summary>
    {status.isLoading?<p>Checking availability…</p>:status.data?.external_available?<><p>External AI can interpret less obvious headings. Forma will send only your idea, column headings, types and eligibility flags to <strong>{status.data.host}</strong>, not spreadsheet rows or cell values. Review these items for sensitive information first. Provider fees and retention rules may apply.</p><label className="guide-consent"><input type="checkbox" checked={consent} disabled={busy} onChange={e=>setConsent(e.target.checked)}/> I agree to send this idea and column metadata for this request.</label><button className="outline" type="button" disabled={!consent||busy||!draft.trim()} onClick={()=>{setConsent(false);void suggest(draft,true);}}>Ask external AI <ArrowRight size={16}/></button></>:<p>No external provider configured. All local guidance works without a key. An optional server-side adapter can be configured by the owner; see README.</p>}
  </details>
 </section>
}
