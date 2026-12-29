import {useEffect,useState} from 'react';
import {ArrowLeft,ArrowRight,Check,CircleHelp,Clock3,Database,FlaskConical,Layers3,LoaderCircle,Palette,Plus,Save,Search,SlidersHorizontal,Sparkles,Trash2,WandSparkles} from 'lucide-react';
import {useQuery} from '@tanstack/react-query';
import {Reliability} from './Reliability';
import {collectionRequest,type Accent,type Prediction,type SavedTool,type PublicSummary,type Summary,type ToolConfig,type ToolField} from './api';

const humanize=(value:string)=>value.replaceAll('_',' ').replace(/^./,x=>x.toUpperCase());
const fmt=(n:number)=>Intl.NumberFormat('en',{maximumFractionDigits:3}).format(n);
const displayValue=(value:string|number)=>typeof value==='number'?fmt(value):value;
const errorMessage=(e:unknown)=>e instanceof Error?e.message:'Something went wrong.';
const accents:{id:Accent;name:string;color:string}[]=[
 {id:'forest',name:'Forest',color:'#315f48'},
 {id:'ocean',name:'Ocean',color:'#315d76'},
 {id:'plum',name:'Plum',color:'#6b4d81'},
 {id:'clay',name:'Clay',color:'#9a553d'}
];

export function makeConfig(summary:Summary,title?:string,description?:string,previous?:SavedTool):ToolConfig{
 const output=humanize(summary.target);
 const sameOutcome=previous?.summary.target===summary.target&&previous.summary.task===summary.task;
 return {title:title?.trim().slice(0,100)||output+(summary.task==='regression'?' estimator':' predictor'),
 description:description?.trim().slice(0,500)||'Enter information for a new record to estimate the outcome.',
 output_label:sameOutcome?previous!.config.output_label:output,unit:sameOutcome?previous!.config.unit:'',
 accent:previous?.config.accent||'forest',
 fields:summary.schema.map(s=>{
   const old=previous?.config.fields.find(f=>f.name===s.name);
   const oldSchema=previous?.summary.schema.find(f=>f.name===s.name);
   const base:ToolField={name:s.name,label:humanize(s.name),help:'',control:s.kind==='number'?'number':'select',default:s.default};
   if(!old||oldSchema?.kind!==s.kind)return base;
   const valid=s.kind==='number'?Number.isFinite(Number(old.default))&&Number(old.default)>=s.min!&&Number(old.default)<=s.max!:s.options?.includes(String(old.default));
   return {...base,label:old.label,help:old.help,control:old.control==='slider'&&s.min===s.max?'number':old.control,default:valid?old.default:s.default};
 })};
}

function formattedDate(iso:string){
 const date=new Date(iso);
 return Number.isNaN(date.getTime())?'Unknown date':new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeStyle:'short'}).format(date);
}
function defaults(config:ToolConfig){return Object.fromEntries(config.fields.map(f=>[f.name,f.default]));}
type PredictionFn=(values:Record<string,string|number>)=>Promise<Prediction>;

/** Reused by Tool Studio and actual saved tools, with original model field IDs. */
export function PredictionForm({config,summary,onPredict,preview=false}:{config:ToolConfig;summary:PublicSummary;onPredict:PredictionFn;preview?:boolean}){
 const [values,setValues]=useState<Record<string,string|number>>(()=>defaults(config));
 const [result,setResult]=useState<Prediction|null>(null);
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState('');
 const signature=JSON.stringify(config.fields.map(f=>[f.name,f.default,f.control]));
 useEffect(()=>{setValues(defaults(config));setResult(null);setError('');},[signature]);
 const setValue=(name:string,value:string|number)=>{setValues(prev=>({...prev,[name]:value}));setResult(null);setError('');};
 const submit=async(e:React.FormEvent)=>{
   e.preventDefault();setBusy(true);setResult(null);setError('');
   try {setResult(await onPredict(values));}
   catch(e){setError(errorMessage(e));}
   finally{setBusy(false);}
 };
 return <div className="prediction-tool" data-accent={config.accent}>
   <div className="tool-banner"><div className="tool-symbol"><WandSparkles size={25}/></div><div><h2>{config.title||'Untitled tool'}</h2>{config.description&&<p>{config.description}</p>}</div></div>
   <form className="prediction-fields" onSubmit={submit}>
    {config.fields.map((f,i)=>{
     const s=summary.schema.find(x=>x.name===f.name)!;
     const id='tool-input-'+i;
     return <div key={f.name} className="form-field">
      <label htmlFor={id}>{f.label||humanize(f.name)}</label>
      {f.help&&<p className="input-help">{f.help}</p>}
      {s.kind==='category'?<select id={id} value={values[f.name]??''} disabled={busy} onChange={e=>setValue(f.name,e.target.value)}>{s.options?.map(o=><option key={o} value={o}>{o}</option>)}</select>:
      f.control==='slider'&&s.min!==s.max?<div className="range-control"><div className="range-value"><span>{fmt(s.min!)}</span><strong>{fmt(Number(values[f.name]??f.default))}</strong><span>{fmt(s.max!)}</span></div><input id={id} type="range" min={s.min} max={s.max} step="any" value={values[f.name]??f.default} disabled={busy} onChange={e=>setValue(f.name,Number(e.target.value))}/></div>:
      <input id={id} type="number" required step="any" value={values[f.name]??''} disabled={busy} onChange={e=>setValue(f.name,e.target.value)}/>}
      {s.kind==='number'&&<small>Training range: {fmt(s.min!)} – {fmt(s.max!)}</small>}
     </div>;
    })}
    {error&&<p className="error" role="alert">{error}</p>}
    <button type="submit" className="tool-run" disabled={busy}>{busy?<><LoaderCircle size={18} className="spin"/> Calculating…</>:<>{preview?'Test prediction':'Make prediction'} <Sparkles size={18}/></>}</button>
   </form>
   <div className="tool-output" aria-live="polite"><span>{config.output_label||humanize(summary.target)}</span>{result?<><strong className="prediction-value">{displayValue(result.value)}{config.unit&&<small> {config.unit}</small>}</strong>{result.warnings.map(w=><p className="prediction-warning" key={w}>{w}</p>)}<p>Estimated by {summary.winner}. This is not a guaranteed outcome.</p>{summary.evaluation&&summary.task==='regression'&&<p>On the test records, at least 8 in 10 errors were within about {fmt(summary.evaluation.evidence.p80_error!)}{config.unit?' '+config.unit:''}. This does not predict this individual error.</p>}{summary.evaluation&&summary.task==='classification'&&<p>{summary.evaluation.evidence.correct} of {summary.test_rows} held-out answers were correct. This is not a confidence score for this prediction.</p>}</>:<p>{preview?'Test the tool with the inputs above.':'Set the inputs above to estimate an outcome.'}</p>}</div>
 </div>;
}

export function ToolStudio({initial,summary,onSave,onTest,onCancel,editing=false,sample=false}:{initial:ToolConfig;summary:Summary;onSave:(config:ToolConfig)=>Promise<void>;onTest:PredictionFn;onCancel:()=>void;editing?:boolean;sample?:boolean}){
 const [config,setConfig]=useState<ToolConfig>(()=>structuredClone(initial));
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState('');
 const [previewKey,setPreviewKey]=useState(0);
 const patch=(p:Partial<ToolConfig>)=>setConfig(c=>({...c,...p}));
 const patchField=(name:string,p:Partial<ToolField>)=>setConfig(c=>({...c,fields:c.fields.map(f=>f.name===name?{...f,...p}:f)}));
 const save=async(e:React.FormEvent)=>{
  e.preventDefault();setBusy(true);setError('');
  try{await onSave(config);}catch(e){setError(errorMessage(e));}finally{setBusy(false);}
 };
 return <section className="studio" aria-label="Tool Studio">
    <div className="studio-header"><div><span className="overline"><span/> Tool Studio</span><h1>{editing?'Make it yours again.':'Make your model a tool.'}</h1><p>Customize the experience without changing the trained model. {sample?'This tool uses fictional sample data.':''}</p></div><button className="outline" onClick={onCancel}> <ArrowLeft size={17}/> {editing?'Back to tool':'Back to results'}</button></div>
    <div className="studio-layout">
      <form className="panel studio-editor" onSubmit={save}>
        <section className="studio-section"><h2><WandSparkles size={21}/> Tool details</h2>
          <label htmlFor="tool-title">Tool name</label><input id="tool-title" required maxLength={100} value={config.title} onChange={e=>patch({title:e.target.value})}/>
          <label htmlFor="tool-description">Description</label><textarea id="tool-description" maxLength={500} rows={3} value={config.description} onChange={e=>patch({description:e.target.value})}/>
          <div className="editor-grid"><div><label htmlFor="output-label">Result label</label><input id="output-label" required maxLength={100} value={config.output_label} onChange={e=>patch({output_label:e.target.value})}/></div>{summary.task==='regression'&&<div><label htmlFor="output-unit">Unit (optional)</label><input id="output-unit" maxLength={24} placeholder="e.g. hours" value={config.unit} onChange={e=>patch({unit:e.target.value})}/><small>Display only; does not convert values.</small></div>}</div>
        </section>
        <section className="studio-section">
           <h2><SlidersHorizontal size={21}/> Input fields</h2><p>Rename fields, change how they appear, and choose their starting values.</p>
           {config.fields.map((f,i)=>{
             const s=summary.schema.find(x=>x.name===f.name)!;
             return <details className="editor-field" key={f.name} open={i===0?true:undefined}><summary><div><strong>{f.label||humanize(f.name)}</strong><small>Model input: {f.name}</small></div><span>{f.control==='number'?'Number box':f.control==='slider'?'Slider':'Dropdown'}</span></summary><div className="editor-field-body">
               <label htmlFor={'label-'+i}>Display label</label><input id={'label-'+i} required maxLength={100} value={f.label} onChange={e=>patchField(f.name,{label:e.target.value})}/>
               <label htmlFor={'help-'+i}>Helper text (optional)</label><input id={'help-'+i} maxLength={240} value={f.help} placeholder="What should someone enter?" onChange={e=>patchField(f.name,{help:e.target.value})}/>
               <div className="editor-grid"><div><label htmlFor={'control-'+i}>Control</label><select id={'control-'+i} value={f.control} onChange={e=>patchField(f.name,{control:e.target.value as ToolField['control']})}>{s.kind==='category'?<option value="select">Dropdown</option>:<><option value="number">Number box</option>{s.max!==s.min&&<option value="slider">Slider</option>}</>}</select></div>
               <div><label htmlFor={'default-'+i}>Default value</label>{s.kind==='number'?<input id={'default-'+i} type="number" step="any" required min={s.min} max={s.max} value={f.default} onChange={e=>patchField(f.name,{default:e.target.value})}/>:<select id={'default-'+i} value={f.default} onChange={e=>patchField(f.name,{default:e.target.value})}>{s.options?.map(o=><option key={o}>{o}</option>)}</select>}</div></div>
               {s.kind==='number'&&<small>Default must be in the training range ({fmt(s.min!)} – {fmt(s.max!)}).</small>}
             </div></details>;
           })}
        </section>
        <section className="studio-section">
          <h2><Palette size={21}/> Appearance</h2><fieldset className="accent-field"><legend>Tool colour</legend><div className="accent-options">{accents.map(a=><label className="accent-option" key={a.id}><input type="radio" name="accent" value={a.id} checked={config.accent===a.id} onChange={()=>patch({accent:a.id})}/><span className="accent-swatch" style={{background:a.color}}>{config.accent===a.id&&<Check size={17}/>}</span><span>{a.name}</span></label>)}</div></fieldset>
        </section>
        {error&&<p className="error" role="alert">{error}</p>}
        <div className="studio-actions"><button type="button" className="outline" onClick={onCancel}>Cancel</button><button type="submit" className="primary" disabled={busy}>{busy?<><LoaderCircle className="spin" size={17}/> Saving…</>:<><Save size={18}/> {editing?'Save changes':'Save my tool'}</>}</button></div>
        <p className="local-note">Saved to your current collection on this server. Test predictions aren't added to history.</p>
      </form>
      <div className="studio-preview"><div className="section-row"><div><h2>Live preview</h2><p>Try the actual model before saving.</p></div><button className="subtle" onClick={()=>setPreviewKey(v=>v+1)}>Reset inputs</button></div><PredictionForm key={previewKey} config={config} summary={summary} onPredict={onTest} preview/></div>
    </div>
 </section>;
}

export function SavedToolView({tool,onBack,onEdit,onRebuild,onUpdate,sharePanel}:{tool:SavedTool;onBack:()=>void;onEdit:()=>void;onRebuild:()=>void;onUpdate:(t:SavedTool)=>void;sharePanel?:React.ReactNode}){
 const [details,setDetails]=useState(false);
 const run:PredictionFn=async values=>{
    const result=await collectionRequest<Prediction&{tool:SavedTool}>('/'+tool.id+'/predict',{method:'POST',body:JSON.stringify({values})});
    onUpdate(result.tool);return result;
 };
 const s=tool.summary;
 return <section className="saved-view">
   <div className="workspace-top"><button className="subtle" onClick={onBack}><ArrowLeft size={17}/> My tools</button><button className="outline" onClick={onEdit}><SlidersHorizontal size={17}/> Customize tool</button></div>
   <div className="saved-heading"><span className="overline"><span/> {s.task==='regression'?'Estimator':'Category predictor'}</span><h1>{tool.config.title}</h1><p>{tool.sample?'Fictional sample model':'Trained from your data'} · {tool.prediction_count} saved prediction{tool.prediction_count===1?'':'s'}</p></div>
   <div className="saved-layout">
    <PredictionForm key={tool.id+':'+tool.revision} config={tool.config} summary={s} onPredict={run}/>
    <aside className="saved-sidebar">{sharePanel}
      <section className="panel side-panel"><h2><Clock3 size={20}/> Recent predictions</h2><p>Last 20 results. Input values aren't saved.</p>{!tool.history?.length?<div className="empty-history">Your results will appear here after a prediction.</div>:<ol className="history-list">{tool.history.map(h=><li key={h.id}><div><strong>{displayValue(h.value)}{h.unit?' '+h.unit:''}</strong><small>{h.output_label}</small></div><time dateTime={h.created_at}>{formattedDate(h.created_at)}</time></li>)}</ol>}</section>
      <section className="panel side-panel"><h2><Database size={20}/> About this model</h2><div className="model-facts"><div><span>Model</span><strong>{s.winner}</strong></div><div><span>{s.task==='regression'?'Holdout mean error':'Holdout balanced accuracy'}</span><strong>{s.task==='regression'?fmt(s.metrics.mae):fmt(s.metrics.balanced_accuracy*100)+'%'}</strong></div><div><span>Test records</span><strong>{s.test_rows}</strong></div><div><span>Source</span><strong>{tool.source}</strong></div></div>{s.baseline_selected&&<p className="notice">The baseline performed best. More representative information may improve predictions.</p>}<button className="subtle" onClick={()=>setDetails(!details)} aria-expanded={details}><CircleHelp size={16}/> {details?'Hide limitations':'How reliable is this?'}</button>{details&&<><Reliability summary={s} config={tool.config} compact/><ul className="caution-list">{s.cautions.map(c=><li key={c}>{c}</li>)}</ul></>}</section>
      <section className="panel side-panel"><h2><Sparkles size={20}/> Improve this tool</h2><p>Have new labeled records? Train a new version and keep the previous one for comparison.</p><button className="outline" onClick={onRebuild}>Improve with new data <ArrowRight size={16}/></button></section><p className="local-note"><Check size={16}/> Model and design are saved locally. No retraining is needed to use this tool.</p>
    </aside>
   </div>
 </section>;
}

export function ToolLibrary({onCreate,onOpen,account,onAccount}:{onCreate:()=>void;onOpen:(id:string)=>void;account:string|null;onAccount:()=>void}){
 const tools=useQuery({queryKey:['tools',account],queryFn:()=>collectionRequest<SavedTool[]>('')});
 const [search,setSearch]=useState('');
 const [filter,setFilter]=useState<'all'|'regression'|'classification'>('all');
 const [remove,setRemove]=useState<string|null>(null);
 const [deleting,setDeleting]=useState(false);
 const [error,setError]=useState('');
 const list=(tools.data||[]).filter(t=>(filter==='all'||t.summary.task===filter)&&[t.config.title,t.config.description,t.source].some(s=>s.toLowerCase().includes(search.toLowerCase().trim())));
 async function confirmDelete(id:string){
    setDeleting(true);setError('');
    try {await collectionRequest('/'+id,{method:'DELETE'});setRemove(null);await tools.refetch();}
    catch(e){setError(errorMessage(e));}
    finally{setDeleting(false);}
 }
 return <section className="collection">
    <div className="studio-header"><div><span className="overline"><span/> Your collection</span><h1>My tools.</h1><p>Make once. Use whenever you need a little clarity.</p></div><button className="primary" onClick={onCreate}><Plus size={19}/> Create a tool</button></div>
    {tools.isLoading&&<section className="panel working"><LoaderCircle className="spin"/> Loading your tools…</section>}
    {tools.isError&&<section className="panel"><p role="alert">{errorMessage(tools.error)}</p><button className="outline" onClick={()=>tools.refetch()}>Try again</button></section>}
    {error&&<p className="error" role="alert">{error}</p>}
    {tools.data&&tools.data.length===0?<section className="collection-empty"><div className="empty-symbol"><Layers3 size={42} strokeWidth={1.5}/></div><h2>Let's build something useful.</h2><p>Your saved tools will live here, ready to work with new inputs without retraining. Create an estimator or predictor from your own records or a guided example.</p><button className="primary" onClick={onCreate}>Create your first tool <ArrowRight size={18}/></button></section>:tools.data&&<>
      <div className="collection-toolbar"><div><Search size={19}/><input aria-label="Search tools" placeholder="Search your tools" value={search} onChange={e=>setSearch(e.target.value)}/></div><select aria-label="Filter tools" value={filter} onChange={e=>setFilter(e.target.value as typeof filter)}><option value="all">All tools</option><option value="regression">Estimators</option><option value="classification">Predictors</option></select></div>
      {list.length===0?<p className="panel">No tools match this search.</p>:<div className="collection-grid">{list.map(t=><article className="saved-card" data-accent={t.config.accent} key={t.id}><div className="saved-card-art"><div className="saved-card-icon">{t.summary.task==='regression'?<SlidersHorizontal size={30} strokeWidth={1.7}/>:<FlaskConical size={30} strokeWidth={1.7}/>}</div><span>{t.summary.task==='regression'?'Estimator':'Predictor'}</span></div><div className="saved-card-body"><h2>{t.config.title}</h2><p>{t.config.description||'A tool built from your data.'}</p><div className="saved-card-meta"><span>{t.prediction_count} prediction{t.prediction_count===1?'':'s'}</span><span>{t.sample?'Sample data':'Your data'}</span></div><div className="saved-card-actions"><button className="primary" onClick={()=>onOpen(t.id)}>Open tool <ArrowRight size={17}/></button><button className="icon-button" aria-label={'Delete '+t.config.title} title="Delete tool" onClick={()=>setRemove(t.id)}><Trash2 size={19}/></button></div>{remove===t.id&&<div className="delete-confirm" role="alert"><p>Delete this tool, its trained model, and its prediction history? This cannot be undone.</p><div className="button-row"><button className="outline" disabled={deleting} onClick={()=>setRemove(null)}>Cancel</button><button className="danger-button" disabled={deleting} onClick={()=>confirmDelete(t.id)}>{deleting?'Deleting…':'Delete tool'}</button></div></div>}</div></article>)}</div>}
    </>}
    {!account&&<div className="notice"><Layers3 size={20}/><span>Want to share your tools or access them from another browser? <button className="subtle" onClick={onAccount}>Sign in or create an account <ArrowRight size={15}/></button></span></div>}<p className="local-note"><Database size={16}/> {account?'Your private account collection on this server.':'This guest collection is linked to this browser. No account required.'}</p>
 </section>;
}
