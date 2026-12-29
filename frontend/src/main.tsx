import React, {lazy, Suspense, useEffect, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {QueryClient,QueryClientProvider,useQuery} from '@tanstack/react-query';
import {ArrowDownRight,ArrowLeft,ArrowRight,ArrowUpRight,BarChart3,BrainCircuit,CalendarDays,Check,CircleHelp,Database,Download,FileSpreadsheet,Flower2,Layers3,Lightbulb,LoaderCircle,Plus,ShieldCheck,SlidersHorizontal,Sparkles,UploadCloud,WandSparkles,X} from 'lucide-react';
const ComparisonChart=lazy(()=>import('./ComparisonChart'));
import {request,download,clearSession,collectionRequest,accountRequest,getStatus,type AccountData,type Dataset,type Sample,type Job,type Summary,type SavedTool,type ToolConfig,type Prediction} from './api';
import {ToolStudio,ToolLibrary,SavedToolView,makeConfig} from './ToolStudio';
import {AccountPage} from './Account';
import {SharePanel,SharedPage} from './Sharing';
import {Reliability} from './Reliability';
import {IdeaPlanner, SetupGuide} from './Guide';
import './styles.css';

const queryClient=new QueryClient({defaultOptions:{queries:{retry:false,refetchOnWindowFocus:false}}});
const label=(s:string)=>s.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());
const fmt=(n:number)=>Intl.NumberFormat('en',{maximumFractionDigits:2}).format(n);
const errorText=(err:unknown)=>err instanceof Error?err.message:'Something went wrong.';
type Stage='explore'|'create'|'data'|'goal'|'results'|'studio'|'library'|'saved'|'edit'|'account';
const stageNames=['Inspect data', 'Define outcome', 'Train & review', 'Customize tool'];

function Logo(){return <span className="brand"><span className="logo-mark" aria-hidden="true"><i/><i/><i/></span><span>forma<span className="dot">.</span></span></span>}
function Busy({children}:{children:React.ReactNode}){return <><LoaderCircle size={17} className="spin"/>{children}</>}
function App(){
 const [stage,setStage]=useState<Stage>('explore');
 const [data,setData]=useState<Dataset|null>(null);
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState('');
 const [target,setTarget]=useState('');
 const [fields,setFields]=useState<string[]>([]);
 const [task,setTask]=useState<'regression'|'classification'>('regression');
 const [job,setJob]=useState<Job|null>(null);
 const [selected,setSelected]=useState<SavedTool|null>(null);
 const [rebuildFrom,setRebuildFrom]=useState<SavedTool|null>(null);
 const [draftTitle,setDraftTitle]=useState('');
 const [draftDescription,setDraftDescription]=useState('');
 const [intent,setIntent]=useState<'auto'|'regression'|'classification'>('auto');
 const [draftStage,setDraftStage]=useState<Stage>('data');
 const [details,setDetails]=useState(false);
 const [showHelp,setShowHelp]=useState(false);
 const [drag,setDrag]=useState(false);
 const input=useRef<HTMLInputElement>(null);
 const service=useQuery({queryKey:['service'],queryFn:getStatus,staleTime:60000});
 const beta=service.data?.mode==='hosted-beta';
 const fileMB=service.data?.limits.file_mb||5;
 const account=useQuery({queryKey:['account'],queryFn:()=>accountRequest<AccountData>('/me'),refetchOnWindowFocus:true});
 const username=account.data?.user?.username||null;
 const previousAccount=useRef<string|null|undefined>(undefined);
 const identityEpoch=useRef(0);
 const resetPrivate=()=>{identityEpoch.current++;setData(null);setJob(null);setSelected(null);setRebuildFrom(null);setDraftTitle('');setDraftDescription('');setTarget('');setFields([]);setIntent('auto');setError('');setBusy(false);void clearSession();queryClient.removeQueries({queryKey:['tools']});queryClient.removeQueries({queryKey:['share']});};
 useEffect(()=>{if(!account.data)return;if(previousAccount.current!==undefined&&previousAccount.current!==username){resetPrivate();setStage('account');}previousAccount.current=username;},[account.data,username]);
 const onAccount=()=>{if(data&&!window.confirm('Changing account will discard your unsaved draft. Continue?'))return;changeStage('account');};
 const onAccountChanged=async()=>{resetPrivate();await queryClient.cancelQueries({queryKey:['account']});await account.refetch();changeStage('account');};
 const sampleList=useQuery({queryKey:['samples'],queryFn:()=>request<Sample[]>('/samples',{},false)});
 useEffect(()=>{if(!showHelp)return;const key=(e:KeyboardEvent)=>{if(e.key==='Escape')setShowHelp(false);};window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key);},[showHelp]);
 const changeStage=(s:Stage)=>{setStage(s);if(['data','goal','results','studio'].includes(s))setDraftStage(s);setError('');setDetails(false);window.scrollTo({top:0,behavior:'smooth'});};
 const run=async(fn:()=>Promise<void>)=>{setBusy(true);setError('');try{await fn();}catch(e){setError(errorText(e));}finally{setBusy(false);}};
 const chooseTarget=(name:string,d:Dataset,kind?:'regression'|'classification')=>{
   setTarget(name);
   setFields(name?d.profile.fields.filter(f=>f.name!==name&&f.unique>1&&(f.kind==='number'||f.unique<=40)&&!/(^|[_\s-])(id|uuid|email|phone|address|actual|final|outcome|result|after|completed|target|label|post|paid)([_\s-]|$)/i.test(f.name)).map(f=>f.name):[]);
   const f=d.profile.fields.find(f=>f.name===name);setTask(kind || (f?.kind==='category'||(f?.unique??0)<5?'classification':'regression'));
 };
 const open=(d:Dataset)=>{
   setData(d);setJob(null);
   const old=!d.sample?rebuildFrom:null;
   const matchingTarget=old&&d.profile.fields.some(f=>f.name===old.summary.target);
   const proposed=d.sample?.target||(matchingTarget?old!.summary.target:'');
   chooseTarget(proposed,d,d.sample?(d.sample.task==='explore'?undefined:d.sample.task):(intent==='auto'?undefined:intent));
   if(old&&matchingTarget){
     const matching=old.summary.schema.map(f=>f.name).filter(name=>d.profile.fields.some(f=>f.name===name&&f.unique>1&&(f.kind==='number'||f.unique<=40)));
     // Preserve prior inputs where still available, but require user review on the goal screen.
     if(matching.length)setFields(matching);
   }
   changeStage('data');
 };
 const chooseSample=(sample:Sample)=>run(async()=>{
   if(data&&!window.confirm('Start a new draft? Your unsaved training session will be discarded. Saved tools are kept.'))return;
   clearSession();
   setRebuildFrom(null);
   setDraftTitle(sample.id==='bakery'?'Order completion estimator':sample.id==='subscription'?'Customer renewal predictor':sample.id==='event'?'Event turnout estimator':'Survey response predictor');
   setDraftDescription(sample.description);
   open(await request<Dataset>('/samples/'+sample.id,{method:'POST'}));
 });
 const upload=(file?:File)=>{if(!file||busy)return;run(async()=>{if(beta&&!username)throw new Error('Sign in before uploading your records, or try a sample.');if(file.size>fileMB*1024*1024)throw new Error('Choose a file smaller than '+fileMB+' MB.');const form=new FormData();form.append('file',file);open(await request<Dataset>('/datasets',{method:'POST',body:form}));});};
 const reset=()=>{
   if(data&&!window.confirm('Start a new draft? Your unsaved training session will be discarded. Saved tools are kept.'))return;
   clearSession();setData(null);setJob(null);setRebuildFrom(null);setDraftTitle('');setDraftDescription('');setIntent('auto');changeStage('create');
 };
 const rebuild=(tool:SavedTool)=>{
   if(data&&!window.confirm('Discard the unsaved draft and create a new version? Your saved tools will remain.'))return;
   clearSession();setData(null);setJob(null);setRebuildFrom(tool);
   setDraftTitle(tool.config.title.slice(0,86)+' (new version)');setDraftDescription(tool.config.description);
   setIntent(tool.summary.task==='classification'?'classification':'regression');changeStage('create');
 };
 const openSaved=(id:string)=>run(async()=>{const epoch=identityEpoch.current;const next=await collectionRequest<SavedTool>('/'+id);if(epoch===identityEpoch.current){setSelected(next);changeStage('saved');}});
 const saveDraft=async(config:ToolConfig)=>{
   if(!job)throw new Error('Train a model first.');
   const epoch=identityEpoch.current;
   const t=await collectionRequest<SavedTool>('',{method:'POST',body:JSON.stringify({job_id:job.id,config})},true);
   if(epoch!==identityEpoch.current)return;
   setSelected(t);setData(null);setJob(null);setRebuildFrom(null);clearSession();queryClient.invalidateQueries({queryKey:['tools']});changeStage('saved');
 };
 const saveEdit=async(config:ToolConfig)=>{
   if(!selected)throw new Error('Open a tool first.');
   const epoch=identityEpoch.current;
   const t=await collectionRequest<SavedTool>('/'+selected.id,{method:'PUT',body:JSON.stringify({config,revision:selected.revision})});
   if(epoch!==identityEpoch.current)return;
   setSelected(t);queryClient.invalidateQueries({queryKey:['tools']});changeStage('saved');
 };
 const createTraining=()=>run(async()=>{if(!data||!target||!fields.length)return;let j=await request<Job>('/jobs',{method:'POST',body:JSON.stringify({dataset_id:data.id,target,task,fields})});setJob(j);changeStage('results');});
 useEffect(()=>{
   if(stage!=='results'||!job||!['queued','running'].includes(job.status))return;
   let cancelled=false;const timer=setInterval(async()=>{try{const next=await request<Job>('/jobs/'+job.id);if(!cancelled){setJob(next);}}catch(e){if(!cancelled){setError(errorText(e));setJob(old=>old?{...old,status:'failed'}:old);}}},500);
   return ()=>{cancelled=true;clearInterval(timer);};
 },[stage,job?.id,job?.status]);
 const showDataset=['data','goal','results'].includes(stage)&&data;
 const draftOpen=!!data;
 const renderEpoch=identityEpoch.current;
 return <>
  <header className="site-header"><div className="header-inner"><button className="logo-button" onClick={()=>changeStage('explore')} aria-label="Forma home"><Logo/></button><nav aria-label="Main navigation"><button className={stage==='explore'?'active':''} onClick={()=>changeStage('explore')}>Discover</button><button className={stage==='create'||['data','goal','results','studio'].includes(stage)?'active':''} onClick={()=>draftOpen?changeStage(draftStage):changeStage('create')}>{draftOpen?'Resume draft':'Create'}</button><button className={['library','saved','edit'].includes(stage)?'active':''} onClick={()=>changeStage('library')} disabled={account.isLoading}><Layers3 size={17}/><span>My tools</span></button><button className={'account-nav '+(stage==='account'?'active':'')} disabled={busy||account.isLoading} onClick={onAccount}>{username?'Account':'Sign in'}</button></nav></div></header>
  <main className={'main '+(stage==='explore'?'landing':'workspace')}>
   {error&&<div role="alert" className="error"><span>{error}</span><button onClick={()=>setError('')} aria-label="Dismiss error"><X size={17}/></button></div>}
   {stage==='explore'&&<>
    <section className="hero tool-first-hero">
      <div className="hero-copy"><h1>Your data.<br/>Your ideas.<br/><em>Your tools.</em></h1><p className="lede">Create your own intelligent tools from the information you already have. Estimate outcomes, make predictions, and use them whenever you need — no coding required.</p><div className="hero-actions"><button className="primary" onClick={reset}>Create your own tool <ArrowUpRight size={19}/></button><a className="text-link" href="#examples">Try an example <ArrowDownRight size={16}/></a></div><div className="trust"><ShieldCheck size={17}/><span>{beta?'Free beta · Try examples without an account':'Local preview · No account or API key needed'}</span></div></div>
      <div className="hero-art tool-hero-art" aria-label="Illustration showing a spreadsheet transformed into an order estimator">
        <div className="art-top"><div className="tiny-logo"><span/><span/><span/></div><span>FROM DATA TO TOOL</span></div>
        <div className="art-sheet mini-sheet"><div className="sheet-header"><FileSpreadsheet size={24}/><div><strong>Orders.csv</strong><small>Your past order records</small></div></div><div className="sheet-rows">{[5,7,4].map((n,i)=><div className="sheet-row" key={i}><span>{String(i+1).padStart(2,'0')}</span><i style={{width:n*9+'%'}}/><b/><b/></div>)}</div></div>
        <div className="art-connector"><span/><WandSparkles size={23}/><span/></div>
        <div className="hero-tool-card"><div className="hero-tool-heading"><div className="hero-tool-icon"><SlidersHorizontal size={23}/></div><div><strong>Order estimator</strong><small>Example tool layout</small></div></div><div className="mini-fields"><div><span>Items in order</span><b>24</b></div><div><span>Workers</span><b>2</b></div></div><div className="mini-result"><span>Estimated completion time</span><span className="mini-result-placeholder">Calculated by your model</span></div></div>
        <div className="art-caption">A useful application, built from what you know.</div>
      </div>
    </section>
    <section id="examples" className="examples tool-examples"><div className="section-heading section-row"><div><h2>What could you create?</h2><p>Start with a guided example and turn fictional records into a working tool.</p></div><span className="quiet-tag">No upload required</span></div>
      {sampleList.isLoading&&<p><LoaderCircle className="spin" size={20}/> Loading examples…</p>}{sampleList.isError&&<div className="error">Couldn't connect to Forma. The server may be waking up. <button onClick={()=>sampleList.refetch()}>Retry</button></div>}
      <div className="example-grid">{sampleList.data?.map(s=><button className={'example-card '+s.theme} key={s.id} disabled={busy} onClick={()=>chooseSample(s)}><div className="example-visual">{s.id==='bakery'?<><div className="order-art"><span/><span/><span/><span/></div><Flower2 size={46} strokeWidth={1.25}/></>:s.id==='subscription'?<><div className="customer-art"><span/><span/><span/></div><BrainCircuit size={46} strokeWidth={1.25}/></>:s.id==='event'?<><div className="event-art"><span/><span/><span/><span/><span/><span/></div><CalendarDays size={42} strokeWidth={1.3}/></>:<><div className="survey-art"><i/><i/><i/><i/></div><BarChart3 size={46} strokeWidth={1.25}/></>}</div><div className="example-copy"><span className="eyebrow">{s.task==='explore'?'Data explorer':s.task==='classification'?'Category predictor':'Number estimator'}</span><h3>{s.name}</h3><p>{s.description}</p><span className="example-link">{s.task==='explore'?'Explore records':'Build this tool'} <ArrowRight size={17}/></span></div></button>)}</div>
    </section>
    <section className="how"><div className="section-heading"><h2>Make once. Use whenever you need.</h2></div><div className="how-grid">{[{icon:<Lightbulb/>,title:'Start with an idea',text:'Decide what outcome you want to estimate or predict.'},{icon:<Database/>,title:'Bring your data',text:'AutoAI learns from your existing records and tests its predictions.'},{icon:<Layers3/>,title:'Make it yours',text:'Customize your tool, save it, and use it again with new inputs.'}].map(x=><div key={x.title}><div className="how-icon">{x.icon}</div><h3>{x.title}</h3><p>{x.text}</p></div>)}</div><button className="subtle" onClick={()=>changeStage('library')}>Explore your collection <ArrowRight size={17}/></button></section>
   </>}
   {stage==='create'&&<section className="create-page">
     <button className="subtle" onClick={()=>changeStage('explore')}><ArrowLeft size={17}/> Discover</button>
     <div className="studio-header"><div><h1>{rebuildFrom?'Improve your tool with new data.':'What would you like to build?'}</h1><p>{rebuildFrom?'Upload labeled records to train a fresh version. Your current tool stays unchanged.':'Describe your idea, then bring the records AutoAI can learn from.'}</p></div></div>
     <section className="panel create-panel">
     {rebuildFrom&&<div className="notice"><Layers3 size={19}/><span>New version of <strong>{rebuildFrom.config.title}</strong>. We will keep compatible display settings and preselect matching input fields. Review them before training.</span></div>}
     <label htmlFor="idea-description">What should it help you do? (optional)</label><textarea id="idea-description" maxLength={500} value={draftDescription} onChange={e=>setDraftDescription(e.target.value)} placeholder="e.g. Estimate the time needed to complete a new customer order." rows={3}/>
     {!rebuildFrom&&<IdeaPlanner idea={draftDescription} intent={intent} onIdea={setDraftDescription} onApply={(title,type)=>{if(title&&!draftTitle.trim())setDraftTitle(title);setIntent(type);}}/>}
     <fieldset><legend>Choose a tool type</legend><div className="create-type-grid">{([{id:'regression',title:'Number estimator',detail:'Estimate price, duration, quantity, or another number.',icon:<SlidersHorizontal size={24}/>},{id:'classification',title:'Category predictor',detail:'Predict a status, yes/no answer, or category.',icon:<BrainCircuit size={24}/>},{id:'auto',title:'Decide after exploring',detail:'Inspect your data before choosing an outcome.',icon:<BarChart3 size={24}/>} ] as const).map(t=><label key={t.id} className={'create-type '+(intent===t.id?'selected':'')}><input type="radio" name="tool-type" checked={intent===t.id} onChange={()=>setIntent(t.id)}/><span className="create-type-icon">{t.icon}</span><strong>{t.title}</strong><small>{t.detail}</small></label>)}</div></fieldset>
     <label htmlFor="idea-title">Tool name (optional)</label><input id="idea-title" maxLength={100} value={draftTitle} onChange={e=>setDraftTitle(e.target.value)} placeholder="e.g. Order completion estimator"/>
     <h2 className="bring-heading">Bring your past records</h2><p>Include some records with the outcome you want to predict.</p>
     {beta&&<div className="notice"><ShieldCheck size={19}/><span>Use non-sensitive data only. The beta accepts up to {service.data?.limits.rows.toLocaleString()} rows, {service.data?.limits.columns} columns and {fileMB} MB. Drafts can expire and are lost when the service restarts.</span></div>}
     {beta&&!username&&<div className="notice"><span>Sign in to upload your own data. <button className="subtle" onClick={onAccount}>Sign in or create an account <ArrowRight size={16}/></button></span></div>}
     <div className="upload-zone" onDragOver={e=>{e.preventDefault();setDrag(true);}} onDragLeave={()=>setDrag(false)} onDrop={e=>{e.preventDefault();setDrag(false);upload(e.dataTransfer.files[0]);}} data-drag={drag}><div className="upload-icon"><UploadCloud size={25}/></div><div><strong>Drop in your data</strong><p>CSV or Excel · Up to {fileMB} MB</p></div><button className="primary" disabled={busy||!!(beta&&!username)||service.isLoading} onClick={()=>input.current?.click()}>{busy?<Busy>Opening your data</Busy>:<>Choose file <ArrowRight size={16}/></>}</button></div>
     <input ref={input} type="file" accept=".csv,.xlsx" hidden onChange={e=>{upload(e.target.files?.[0]);e.target.value='';}}/>
     <button className="subtle" onClick={()=>changeStage('explore')}>Don't have records? Try a sample on Discover <ArrowRight size={16}/></button>
     </section>
   </section>}
   {(stage==='account'||stage==='library')&&account.isError&&<section className="panel"><h2>Couldn't check your account</h2><p>The service may be waking up. Try again in a moment.</p><button className="outline" onClick={()=>account.refetch()}>Try again</button></section>}
   {stage==='account'&&!account.isError&&<AccountPage beta={!!beta} registrationOpen={service.data?.registration_open!==false} account={account.data} onChanged={onAccountChanged} onLibrary={()=>changeStage('library')}/>}
   {stage==='library'&&account.data&&<ToolLibrary key={username?'account:'+username:'guest'} account={username} onAccount={onAccount} onCreate={reset} onOpen={openSaved}/>}
   {stage==='saved'&&selected&&<SavedToolView sharePanel={<SharePanel key={selected.id+':'+selected.revision+':'+username} tool={selected} account={username} onAccount={onAccount} beta={!!beta}/>} tool={selected} onBack={()=>changeStage('library')} onEdit={()=>changeStage('edit')} onRebuild={()=>rebuild(selected)} onUpdate={t=>{const current=identityEpoch.current;if(current===renderEpoch){setSelected(t);queryClient.invalidateQueries({queryKey:['tools']});}}}/>}
   {stage==='edit'&&selected&&<ToolStudio key={selected.id+':'+selected.revision} initial={selected.config} summary={selected.summary} sample={selected.sample} editing onSave={saveEdit} onTest={values=>collectionRequest<Prediction>('/'+selected.id+'/preview',{method:'POST',body:JSON.stringify({values})})} onCancel={()=>changeStage('saved')}/>}
   {stage==='studio'&&job?.summary&&<ToolStudio key={job.id} initial={makeConfig(job.summary,draftTitle,draftDescription,rebuildFrom||undefined)} summary={job.summary} sample={!!data?.sample} onSave={saveDraft} onTest={values=>request<Prediction>('/jobs/'+job.id+'/predict',{method:'POST',body:JSON.stringify({values})})} onCancel={()=>changeStage('results')}/>}
   {showDataset&&<>
    <div className="workspace-top"><button className="subtle" onClick={()=>changeStage('explore')}><ArrowLeft size={17}/> Back to explore</button><button className="subtle" onClick={reset}><Plus size={17}/> New workspace</button></div>
    <div className="workspace-heading"><div><span className="overline"><span/>{data.sample?'Sample project':'Your spreadsheet'}</span><h1>{draftTitle.trim()||data.name}</h1><p className="muted">Source: {data.name}</p>{data.sample&&<p className="muted">Fictional records · computed results</p>}</div><span className="quiet-tag">{beta?'Temporary workspace':'Temporary local workspace'}</span></div>
    <div className="steps" aria-label="Workflow progress">{stageNames.map((name,i)=>{const active=['data','goal','results','studio'].indexOf(stage);return <div key={name} className={'step '+(i===active?'current':i<active?'done':'')}><span>{i<active?<Check size={15}/>:i+1}</span><b>{name}</b></div>})}</div>
    {stage==='data'&&<>
     <section className="panel"><div className="section-row"><div><h2>Meet your data</h2><p>Review what AutoAI found, then define the tool you want.</p></div><button className="primary" onClick={()=>changeStage('goal')}>Define my tool <ArrowRight size={18}/></button></div><div className="stats">{[['Records',data.profile.rows],['Fields',data.profile.columns],['Blank cells',data.profile.missing],['Repeated rows',data.profile.duplicates]].map(([name,n])=><div key={name}><span>{name}</span><strong>{fmt(Number(n))}</strong></div>)}</div><button className="subtle" disabled={busy} onClick={()=>run(()=>download('/datasets/'+data.id+'/export','forma-data.csv'))}><Download size={16}/> Download CSV</button>{data.profile.duplicates>0&&<button className="text-link" disabled={busy} onClick={()=>run(()=>download('/datasets/'+data.id+'/export?deduplicate=true','forma-unique-rows.csv'))}>Download a copy without exact duplicate rows <Download size={16}/></button>}</section>
     <section className="insight-grid">{data.profile.insights.map((ins,i)=><article className="insight" key={i}><Lightbulb size={22}/><h3>{ins.title}</h3><p>{ins.text}</p></article>)}</section>
     <details className="panel data-details"><summary><h2>Explore your records</h2><FileSpreadsheet size={21}/></summary><p>First {data.profile.preview.length} rows. Scroll to see every field.</p><div className="table-wrap"><table><thead><tr>{data.profile.fields.map(f=><th key={f.name}>{label(f.name)}</th>)}</tr></thead><tbody>{data.profile.preview.map((row,i)=><tr key={i}>{data.profile.fields.map(f=><td key={f.name}>{row[f.name]==null?<span className="muted">—</span>:String(row[f.name])}</td>)}</tr>)}</tbody></table></div></details>
     <details className="panel data-details"><summary><h2>Look closer at every field</h2><BarChart3 size={21}/></summary><div className="field-grid">{data.profile.fields.map(f=><article key={f.name} className="field-card"><h3>{label(f.name)}</h3><p className="muted">{f.kind==='number'?'Number':'Category'} · {f.unique} distinct · {f.missing} blank</p>{f.summary?<div className="small-stat"><span>Median <strong>{fmt(f.summary.median)}</strong></span><span>Range <strong>{fmt(f.summary.min)} – {fmt(f.summary.max)}</strong></span></div>:<div className="tiny-bars">{f.categories.slice(0,4).map(c=><div key={c.label}><span>{c.label}</span><i style={{width:(c.count/data.profile.rows*100)+'%'}}/><b>{c.count}</b></div>)}</div>}</article>)}</div></details>
     <div className="next-panel"><div><h2>Ready to build your tool?</h2><p>Pick an outcome and AutoAI will compare models.</p></div><button className="primary" onClick={()=>changeStage('goal')}>Choose a goal <ArrowRight size={18}/></button></div>
    </>}
    {stage==='goal'&&<section className="panel goal-panel"><h2>Define the answer your tool should give.</h2><p>Select an outcome you already know in your historical records. AutoAI will learn from it.</p>{rebuildFrom&&<div className="notice"><CircleHelp size={18}/><span>Review the matched fields for this new version. New data can change results; different test datasets cannot be compared directly.</span></div>}<SetupGuide key={data.id} dataset={data} idea={draftDescription} intent={data.sample&&data.sample.task!=='explore'?data.sample.task:intent} target={target} task={task} fields={fields} onApply={(suggestion,idea)=>{setTarget(suggestion.target);setTask(suggestion.task);setFields(suggestion.fields);setDraftDescription(idea);}} onChoose={(name,kind)=>{setTarget(name);setTask(kind);setFields([]);}}/><div className="manual-setup-heading"><h3>Review your setup</h3><p>Select the answer and the information your tool can actually use.</p></div><label htmlFor="target">Outcome field</label><select id="target" value={target} onChange={e=>chooseTarget(e.target.value,data)}><option value="">Choose an outcome</option>{data.profile.fields.map(f=><option key={f.name} value={f.name}>{label(f.name)}</option>)}</select><fieldset><legend>What kind of answer is it?</legend><div className="radio-tiles"><label className={task==='regression'?'selected':''}><input type="radio" checked={task==='regression'} onChange={()=>setTask('regression')}/> <span><strong>A number</strong><small>Time, quantity, rating, price</small></span></label><label className={task==='classification'?'selected':''}><input type="radio" checked={task==='classification'} onChange={()=>setTask('classification')}/> <span><strong>A category</strong><small>Yes/no, status, type</small></span></label></div></fieldset><fieldset><legend>What information is useful at prediction time?</legend>{beta&&<p>Choose up to {service.data?.limits.fields} inputs. {fields.length} selected.</p>}<p className="muted">Only select fields you would actually know before the outcome. Avoid IDs and information recorded after the event.</p><div className="check-grid">{data.profile.fields.filter(f=>f.name!==target).map(f=><label key={f.name}><input type="checkbox" checked={fields.includes(f.name)} onChange={e=>setFields(prev=>e.target.checked?[...prev,f.name]:prev.filter(v=>v!==f.name))}/>{label(f.name)}</label>)}</div></fieldset><div className="notice"><ShieldCheck size={19}/><span>AutoAI compares several model settings, keeps identical input combinations together, then checks the selected model on separate records. Chronological forecasting is not supported yet.</span></div><div className="button-row"><button className="outline" onClick={()=>changeStage('data')}>Back</button><button className="primary" disabled={busy||!target||!fields.length||fields.length>(service.data?.limits.fields||50)} onClick={createTraining}>{busy?<Busy>Starting training</Busy>:<>Train and build my tool <ArrowRight size={18}/></>}</button></div></section>}
    {stage==='results'&&<>
      {job?.status==='queued'||job?.status==='running'?<section className="panel working" role="status"><div className="working-icon"><LoaderCircle className="spin" size={34}/></div><h2>{job.status==='queued'?'Waiting for a worker':'AutoAI is comparing models'}</h2><p>{job.progress?.phase==='evaluate'?'Checking the selected model on records it has not seen.':job.progress?.candidate?'Comparing '+job.progress.candidate+' with the other candidates.':'Preparing a fair evaluation and learning from your records.'}</p>{job.progress&&<div className="training-progress"><progress max={job.progress.total} value={job.progress.completed}/><small>{job.progress.completed} of {job.progress.total} candidate evaluations attempted{job.progress.phase==='evaluate'?' · final reliability check':''}</small></div>}<small>Live status from the backend.</small></section>:job?.status==='failed'?<section className="panel"><h2>Training didn't finish</h2><p>{job.error||'The run could not finish. Try adjusting your inputs.'}</p><button className="primary" onClick={()=>changeStage('goal')}>Review goal</button></section>:job?.summary?<Results summary={job.summary} details={details} setDetails={setDetails} onContinue={()=>changeStage('studio')} onBack={()=>changeStage('goal')}/>:<section className="panel"><h2>No model trained yet</h2><button className="primary" onClick={()=>changeStage('goal')}>Choose a goal</button></section>}
    </>}
   </>}
  </main>
  <footer><Logo/><span>Powered by AutoAI · {beta?'Public beta':'Local preview'} v0.6</span><button className="subtle" onClick={()=>setShowHelp(true)}>About this project</button></footer>
  {showHelp&&<div className="modal-backdrop" onClick={()=>setShowHelp(false)}><section className="modal" role="dialog" aria-modal="true" aria-label="About Forma" onClick={e=>e.stopPropagation()}><button autoFocus className="close" aria-label="Close" onClick={()=>setShowHelp(false)}><X/></button><Logo/><h2>Your data. Your ideas. Your tools.</h2><p>Forma is an evolving project built on a college AutoML prototype. It currently supports real spreadsheet profiling, classification, regression, model comparison and prediction tools.</p><p>Draft datasets and unsaved runs are temporary. Saved tools, fitted models, and recent prediction results persist in a private {beta?'hosted PostgreSQL database':'local SQLite database'} linked to your browser or signed-in account. Unlisted shared links are optional and revocable on this server. Local guidance needs no external AI. Optional configured external AI only receives your idea and field metadata after explicit consent. {beta?'This is a limited public beta. Use non-sensitive records; drafts may expire. Account recovery is not yet available.':'This local preview is intended for private use and non-sensitive data.'}</p><button className="primary" onClick={()=>setShowHelp(false)}>Got it</button></section></div>}
 </>;
}
function Results({summary:s,details,setDetails,onContinue,onBack}:{summary:Summary;details:boolean;setDetails:(v:boolean)=>void;onContinue:()=>void;onBack:()=>void}){
 const classification=s.task==='classification';
 const e=s.evaluation;
 return <>
 <section className="panel result-hero"><div><span className="overline"><span/> Training complete</span><h2>{s.baseline_selected?'A simple baseline performed best':'Your model is ready.'}</h2><p>AutoAI compared {s.candidates.length} model configurations and tested the selected one on separate records.</p></div><div className="result-metric"><strong>{classification?fmt(s.metrics.balanced_accuracy*100)+'%':fmt(s.metrics.mae)}</strong><span>{classification?'Average category success':'Average absolute error'}</span><small>On {s.test_rows} unseen records</small></div></section>
 <section className="panel reliability-panel"><div className="section-row"><div><h2>Can you rely on your tool?</h2><p>See how it performed before you put it to work.</p></div></div><Reliability summary={s}/></section>
 <section className="panel model-review">
 <div className="section-row"><div><h2>Behind the results</h2><p>{s.winner} selected using {e?.folds||3}-fold cross-validation{e?' · '+e.attempted+' candidate configurations attempted':''}.</p></div><button className="outline" aria-expanded={details} onClick={()=>setDetails(!details)}>{details?'Hide':'See'} technical details <ArrowDownRight size={16}/></button></div>
 {details&&<div className="technical"><h3>Model comparison</h3><p>{s.comparison_metric}. Selection uses training folds, not the test set.</p><Suspense fallback={<p>Loading comparison chart…</p>}><ComparisonChart data={s.candidates} classification={classification}/></Suspense><div className="table-wrap"><table><thead><tr><th>Model</th><th>CV score</th><th>Fold spread (SD)</th></tr></thead><tbody>{s.candidates.map(c=><tr key={c.name}><td>{c.name} {c.name===s.winner&&<span className="quiet-tag">Selected</span>}</td><td>{fmt(c.score)}</td><td>{c.spread===undefined?'—':fmt(c.spread)}</td></tr>)}</tbody></table></div><p>{s.training_rows} training rows · {s.test_rows} test rows{e?' · '+e.seconds+'s engine time':''}</p>{e?.skipped.length? <p>Skipped configurations: {e.skipped.join(', ')}.</p>:null}{Object.entries(s.metrics).map(([k,v])=><p key={k}>{label(k)}: <strong>{fmt(v)}</strong></p>)}<ul>{s.cautions.map(c=><li key={c}>{c}</li>)}</ul></div>}</section>
 <div className="next-panel"><div><h2>Now make the tool yours.</h2><p>Personalize the form, test a prediction, and save it to your collection.</p></div><div className="button-row"><button className="outline" onClick={onBack}>Change goal</button><button className="primary" onClick={onContinue}>Customize my tool <ArrowRight size={18}/></button></div></div></>;
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><QueryClientProvider client={queryClient}>{window.location.pathname.startsWith('/share/')?<SharedPage slug={window.location.pathname.split('/')[2]||''}/>:<App/>}</QueryClientProvider></React.StrictMode>);
