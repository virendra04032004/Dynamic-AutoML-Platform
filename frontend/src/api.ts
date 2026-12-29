export type Field = {name:string;kind:'number'|'category';missing:number;unique:number;examples:unknown[];categories:{label:string;count:number}[];summary?:{min:number;max:number;mean:number;median:number}};
export type Sample={id:string;name:string;description:string;goal:string;task:'regression'|'classification'|'explore';target:string|null;theme:string};
export type Dataset={id:string;name:string;sample:Sample|null;profile:{rows:number;columns:number;missing:number;duplicates:number;fields:Field[];preview:Record<string,unknown>[];insights:{title:string;text:string}[]}};
export type Schema={name:string;kind:'number'|'category';default:number|string;min?:number;max?:number;options?:string[]};
export type Summary={task:string;target:string;winner:string;training_rows:number;test_rows:number;comparison_metric:string;candidates:{name:string;score:number;spread?:number}[];metrics:Record<string,number>;schema:Schema[];baseline_selected:boolean;cautions:string[];evaluation?:Evaluation};
export type Evaluation={engine:string;folds:number;split:'grouped'|'random';baseline_score:number;gain:number;evidence:{median_error?:number;p80_error?:number;correct?:number;class_results?:{label:string;correct:number;total:number}[]};importance:{field:string;effect:number}[];advice:string[];skipped:string[];attempted:number;seconds:number;usable_rows:number};
export type Job={id:string;status:'queued'|'running'|'completed'|'failed';summary?:Summary;error?:string;progress?:{phase:"compare"|"evaluate";completed:number;total:number;candidate?:string}};
let token:string|undefined;
let pending:Promise<string>|undefined;
let generation=0;
async function session() {
  if(token)return token;
  const current=generation;
  if(!pending)pending=fetch('/api/session',{method:'POST',headers:{'X-Forma-Action':'1'}}).then(async r=>{if(!r.ok)throw new Error('Could not open a local workspace.');return (await r.json()).token as string;}).finally(()=>{if(current===generation)pending=undefined;});
  const value=await pending;if(current!==generation)throw new Error('Workspace changed. Try again.');
  token=value;
  return token;
}
export async function clearSession(){const previous=token;token=undefined;generation++;pending=undefined;if(previous)await fetch('/api/session',{method:'DELETE',headers:{'X-Workspace':previous,'X-Forma-Action':'1'}}).catch(()=>{});}
export async function request<T>(path:string,init:RequestInit={},auth=true):Promise<T>{
  const headers=new Headers(init.headers);
  if(!['GET','HEAD'].includes((init.method||'GET').toUpperCase()))headers.set('X-Forma-Action','1');
  if(auth)headers.set('X-Workspace',await session());
  if(init.body && typeof init.body==='string')headers.set('Content-Type','application/json');
  const response=await fetch('/api'+path,{...init,headers});
  if(!response.ok){let message='Something went wrong. Please try again.';try{const data=await response.json();if(typeof data.detail==='string')message=data.detail;}catch{} if(response.status===401&&auth)void clearSession();throw new Error(message);}
  return response.json() as Promise<T>;
}
export async function download(path:string,filename:string){
  const response=await fetch('/api'+path,{headers:{'X-Workspace':await session()}});
  if(!response.ok)throw new Error('Could not download the file.');
  const href=URL.createObjectURL(await response.blob());const a=document.createElement('a');a.href=href;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(href),1000);
}

export type Accent='forest'|'ocean'|'plum'|'clay';
export type ToolField={name:string;label:string;help:string;control:'number'|'slider'|'select';default:string|number};
export type ToolConfig={title:string;description:string;output_label:string;unit:string;accent:Accent;fields:ToolField[]};
export type HistoryEntry={id:number;created_at:string;value:string|number;output_label:string;unit:string};
export type SavedTool={id:string;config:ToolConfig;summary:Summary;source:string;sample:boolean;created_at:string;updated_at:string;revision:number;prediction_count:number;history?:HistoryEntry[]};
export type Prediction={value:string|number;warnings:string[]};
export type SavedPrediction=Prediction&{tool:SavedTool};

function getDeviceKey():string {
  // This is a local browser collection key, not user-account authentication.
  try{
    const existing=localStorage.getItem('forma.collection.v1');
    if(existing&&/^[a-f0-9]{64}$/.test(existing))return existing;
    const key=Array.from(crypto.getRandomValues(new Uint8Array(32)),v=>v.toString(16).padStart(2,'0')).join('');
    localStorage.setItem('forma.collection.v1',key);
    return key;
  }catch{
    throw new Error('Forma needs local browser storage to open and save your tool collection. Enable site storage and try again.');
  }
}
export async function collectionRequest<T>(path:string,init:RequestInit={},training=false):Promise<T>{
  const headers=new Headers(init.headers);
  try{headers.set('X-Forma-Device',getDeviceKey());}catch{/* Signed-in accounts do not require browser storage. */}
  return request<T>('/tools'+path,{...init,headers},training);
}

export type AccountData={user:{username:string}|null;guest_count?:number};
export type ShareStatus={published:boolean;path?:string;published_revision?:number|null;current_revision?:number;published_at?:string};
export type PublicSummary=Pick<Summary,'task'|'target'|'winner'|'schema'|'test_rows'|'evaluation'>;
export type SharedTool={config:ToolConfig;summary:PublicSummary;sample:boolean;revision:number;metric:{kind:'mae'|'balanced_accuracy';value:number}};
export async function accountRequest<T>(path:string,init:RequestInit={}):Promise<T>{
  const headers=new Headers(init.headers);
  try{headers.set('X-Forma-Device',getDeviceKey());}catch{/* Account authentication is separate. */}
  return request<T>('/auth'+path,{...init,headers},false);
}
export type ServiceStatus={status:string;version:string;mode:'local-preview'|'hosted-beta';limits:{file_mb:number;rows:number;columns:number;fields:number};registration_open:boolean};
export const getStatus=()=>request<ServiceStatus>('/health',{},false);
