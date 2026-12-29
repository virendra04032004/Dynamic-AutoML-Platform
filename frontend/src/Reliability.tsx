import {CheckCircle2, CircleHelp, Lightbulb, ShieldCheck, TriangleAlert} from 'lucide-react';
import type {Summary, ToolConfig} from './api';

const fmt=(v:number)=>Intl.NumberFormat('en',{maximumFractionDigits:2}).format(v);
const pct=(v:number)=>fmt(v*100)+'%';
const label=(s:string)=>s.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());

/** Measured holdout evidence, never a numeric confidence estimate for one prediction. */
export function Reliability({summary:s,config,compact=false}:{summary:Summary;config?:ToolConfig;compact?:boolean}){
 const e=s.evaluation;
 if(!e)return <div className="reliability-legacy"><CircleHelp size={18}/><p>This tool was trained by an earlier version of AutoAI. Its original test results are preserved. Create a new tool from your records to use the upgraded evaluation.</p></div>;
 const cls=s.task==='classification';
 const unit=config?.unit?' '+config.unit:'';
 const metric=cls?s.metrics.balanced_accuracy:s.metrics.mae;
 const show=(v:number)=>cls?pct(v):fmt(v)+unit;
 const better=e.gain>1e-10;
 const equal=Math.abs(e.gain)<=1e-10;
 const positive=e.importance.filter(x=>x.effect>0).slice(0,3);
 const maxEffect=Math.max(...positive.map(x=>x.effect),1e-10);
 const improvement=!cls&&e.baseline_score>0?(metric>0?Math.min(99.99,e.gain/e.baseline_score*100):100):null;
 return <div className={'reliability '+(compact?'reliability-compact':'')}>
   <div className={'reliability-banner '+(better?'positive':'neutral')}>
    {better?<CheckCircle2 size={24}/>:<TriangleAlert size={24}/>}
    <div><strong>{better?'Better than a simple rule on the test data':equal?'Matched the simple rule on the test data':'The simple rule did better on the test data'}</strong>
    <p>{better?(cls?fmt(e.gain*100)+' percentage points higher across categories.':improvement!==null?fmt(improvement)+'% lower average error.':'Lower average error.') : 'Consider improving the records before relying on this tool.'} {s.test_rows} records were kept separate from model selection.</p></div>
   </div>
   <div className="reliability-compare"><div><span>Your model</span><strong>{show(metric)}</strong><small>{cls?'Average category success':'Average absolute error'}</small></div><div><span>Simple rule</span><strong>{show(e.baseline_score)}</strong><small>{cls?'Most common category':'Typical historical value (median)'}</small></div></div>
   {cls?<div className="reliability-detail"><h3>How many answers were right?</h3><p><strong>{e.evidence.correct} of {s.test_rows}</strong> test records were classified correctly. The average across categories gives each category equal weight.</p><div className="recall-list">{e.evidence.class_results?.map(r=><div key={r.label}><span>{r.label}</span><div className="evidence-track"><i style={{width:r.total?100*r.correct/r.total+'%':'0%'}}/></div><strong>{r.correct}/{r.total}</strong></div>)}</div></div>:<div className="reliability-detail"><h3>How far off were the estimates?</h3><p>On the separate test records, the median absolute error was <strong>{fmt(e.evidence.median_error!)}{unit}</strong>. At least 8 in 10 test errors were within about <strong>{fmt(e.evidence.p80_error!)}{unit}</strong>.</p><small>These summarize past test errors, not a guaranteed range for future estimates.</small></div>}
   {!compact&&positive.length>0&&<div className="reliability-detail"><h3>Which inputs helped?</h3><p>{cls?'Drop in average category success when the field was shuffled on test records.':'Increase in average error when the field was shuffled on test records.'}</p><div className="importance-list">{positive.map(x=><div key={x.field}><span>{config?.fields.find(f=>f.name===x.field)?.label||label(x.field)}</span><div className="evidence-track"><i style={{width:100*x.effect/maxEffect+'%'}}/></div><strong>{cls?fmt(x.effect*100)+' pts':fmt(x.effect)+unit}</strong></div>)}</div><small>Relative usefulness can shift when inputs overlap. This is not cause and effect or a reason for an individual prediction.</small></div>}
   {(s.test_rows<50||cls&&e.evidence.class_results?.some(r=>r.total<10))&&<div className="reliability-method"><TriangleAlert size={16}/><span>The test has few records{cls?' for some categories':''}. Results may vary substantially on new data.</span></div>}
   <div className="reliability-advice"><Lightbulb size={21}/><div><h3>How to improve your tool</h3><ul>{e.advice.map(a=><li key={a}>{a}</li>)}</ul></div></div>
   <div className="reliability-method"><ShieldCheck size={16}/><span>{e.split==='grouped'?'Repeated input combinations kept together.':'No repeated input combinations after deduplication.'} No time-based validation.</span></div>
 </div>
}
