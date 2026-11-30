// Parallel WorkBuddy desktop conversations; UI operations remain serialized.
import {chromium} from 'playwright-core';
import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import {fileURLToPath} from 'node:url';
import os from 'node:os';
import {execFile} from 'node:child_process';
import {promisify} from 'node:util';
const root=path.dirname(fileURLToPath(import.meta.url));
const args=process.argv.slice(2);
const opt=(k,d)=>args.includes(k)?args[args.indexOf(k)+1]:d;
const auto=args.includes('--auto');
const concurrency=Number(opt('--concurrency',auto?'120':'3'));
const timeout=Number(opt('--timeout-minutes','25'))*60000;
if(!Number.isInteger(concurrency)||concurrency<1||concurrency>120||!Number.isFinite(timeout)||timeout<=0)throw Error('concurrency must be 1..120; timeout must be positive');
const manifest=JSON.parse(await fs.readFile(path.join(root,'manifest.json'),'utf8'));
const statePath=path.join(root,'state.json');
const state=JSON.parse(await fs.readFile(statePath,'utf8'));
if(!args.includes('--execute')){console.log(JSON.stringify({concurrency,total:manifest.length,completed:Object.values(state).filter(s=>s.status==='completed_unscored').length}));process.exit(0);}
const lockPath=path.join(root,'run.lock');
const lock=await fs.open(lockPath,'wx').catch(()=>{throw Error('Existing run.lock: do not run two schedulers');});
await lock.writeFile(String(process.pid));await lock.close();
const save=async()=>{await fs.writeFile(statePath+'.tmp',JSON.stringify(state,null,2));await fs.rename(statePath+'.tmp',statePath);};
for(const sig of ['SIGINT','SIGTERM'])process.on(sig,async()=>{await fs.unlink(lockPath).catch(()=>{});process.exit(130);});
const delay=ms=>new Promise(r=>setTimeout(r,ms));
let browser;
try{
 browser=await chromium.connectOverCDP('http://127.0.0.1:9228');
 let page;
 for(const candidate of browser.contexts().flatMap(c=>c.pages())){
  if(await candidate.getByRole('tab',{name:'新建任务',exact:true}).count()){page=candidate;break;}
 }
 if(!page)throw Error('WorkBuddy main window missing');
 page.setDefaultTimeout(30000);
 const stop=()=>page.getByRole('button',{name:'停止',exact:true}).filter({visible:true});
 const selected=()=>page.locator('.cb-agent-card[data-selected="true"]');
 const slots=new Map();
 let ceiling=concurrency,target=auto?3:concurrency,lastRamp=0;
 const exec=promisify(execFile);
 const capacityError=text=>/并发任务数已达上限|已达到最大并发|同时运行的任务已达|too many concurrent|concurrency limit/i.test(text);
 const accountError=text=>/可用积分已耗尽|积分已用完|积分不足|余额不足|额度不足|insufficient balance|Payment Required|请求失败|网络连接失败/.test(text);
 async function resources(){
  const {stdout}=await exec('/usr/bin/memory_pressure',[],{timeout:5000});
  const m=stdout.match(/System-wide memory free percentage:\s*(\d+)%/);
  return {freePercent:m?Number(m[1]):0,load:os.loadavg()[0],cores:os.cpus().length};
 }
 const record=id=>path.join(root,'records',state[id]?.attempt||'',id.replaceAll('/','--'));
 async function select(task){
  const id=state[task.id].conversation_id;
  if(!/^[a-f0-9-]{36}$/.test(id||''))throw Error('Missing/invalid conversation id for '+task.id);
  const card=page.locator(`.cb-agent-card[data-conversation-id="${id}"]`);
  for(let i=0;await card.count()===0&&i<10;i++){
   const more=page.getByRole('button',{name:/^查看更多 \(\d+\)$/}).filter({visible:true});
   if(!await more.count())break;await more.first().click();
  }
  if(await card.count()!==1)throw Error('Conversation card unavailable; stopping safely: '+task.id);
  // Prompts may be collapsed by the client; confirm the visible card's stable ID.
  for(let i=0;i<60;i++){
   if(i%10===0)await card.click();
   if(await card.getAttribute('data-selected')==='true'){
    await delay(500);return;
   }
   await delay(250);
  }
  throw Error('Conversation selection did not settle: '+task.id);
 }
 for(const task of manifest){
  const s=state[task.id];if(s?.status!=='submitted')continue;
  if(!s.conversation_id){
   if(!args.includes('--adopt-current'))throw Error('Existing submitted task needs --adopt-current: '+task.id);
   const text=await page.locator('body').innerText();
   if(!text.includes('这是一个独立的评测任务：'+task.id+'。'))throw Error('Current UI is not pending task '+task.id);
   s.conversation_id=await selected().getAttribute('data-conversation-id');await save();
  }
  slots.set(task.id,{task,idle:0});
 }
 if(slots.size>concurrency)throw Error('More active conversations than requested concurrency');
 target=Math.max(target,slots.size);
 // Interleave Web and Office so both tracks make progress immediately.
 const queues=['web','office'].map(d=>manifest.filter(t=>t.domain===d&&(!state[t.id]||state[t.id].status==='queued_capacity')));
 const queue=[];while(queues.some(q=>q.length))for(const q of queues)if(q.length)queue.push(q.shift());
 async function submit(task){
  if(accountError(await page.locator('body').innerText()))throw Error('Account/network error before submission; batch stopped');
  await page.getByRole('tab',{name:'新建任务',exact:true}).click();
  if(accountError(await page.locator('body').innerText()))throw Error('Account/network error on new-task screen; batch stopped');
  const picker=page.getByRole('button',{name:/^Select model:/});
  await picker.waitFor({state:'visible'});
  if(!/^Select model: Deepseek-V4\.1-Flash$/i.test(await picker.getAttribute('aria-label')||'')){
   await picker.click();
   await page.getByText(/^Deepseek-V4\.1-Flash(?:\s|$)/i).filter({visible:true}).first().click();
  }
  await page.getByRole('button',{name:/^Select model: Deepseek-V4\.1-Flash$/i}).waitFor({state:'visible'});
  const editor=page.locator('[contenteditable="true"][role="textbox"]');
  if(await editor.count()!==1)throw Error('Ambiguous editor');
  const originalPrompt=await fs.readFile(task.prompt_file,'utf8');
  const prompt=(task.resume?'这是一次因客户端额度中断后的续跑。工作目录中可能已有交付物和半成品。先核对已有文件与下列要求，仅补齐未完成或不正确的部分，不要从头重建已经正确的内容。\n\n':'')+originalPrompt;
  try{await fs.access(path.join(task.workspace,'_workbuddy_done.json'));throw Error('Untracked marker exists '+task.id);}catch(e){if(e.code!=='ENOENT')throw e;}
  await editor.fill(prompt);
  const send=page.getByRole('button',{name:'发送',exact:true});
  // The composer updates its send state asynchronously after a long prompt fill.
  for(let i=0;i<120&&!await send.isEnabled();i++)await delay(250);
  if(!await send.isEnabled())throw Error('Send disabled');
  state[task.id]={status:'submitted',attempt:task.attempt,prompt_sha256:crypto.createHash('sha256').update(prompt).digest('hex'),started_at:new Date().toISOString(),workspace:task.workspace,score:null};await save();
  await send.click();
  if(accountError(await page.locator('body').innerText())){
   state[task.id].status='needs_review';state[task.id].error='client quota/network error on submission';await save();throw Error(state[task.id].error);
  }
  try{await selected().waitFor({state:'visible',timeout:60000});}
  catch(e){
   if(capacityError(await page.locator('body').innerText())){
    state[task.id].status='queued_capacity';await save();
    ceiling=target=Math.max(1,slots.size);console.log('CLIENT_CAPACITY '+ceiling);return false;
   }throw e;
  }
  state[task.id].conversation_id=await selected().getAttribute('data-conversation-id');await save();
  await page.screenshot({path:record(task.id)+'-start.png'});
  slots.set(task.id,{task,idle:0});console.log('SUBMITTED '+task.id+' '+state[task.id].conversation_id);return true;
 }
 while(queue.length||slots.size){
  if(auto&&Date.now()-lastRamp>=20000){
   const r=await resources();lastRamp=Date.now();
   if(r.freePercent<25||r.load>r.cores*1.5)target=Math.max(1,target-1);
   else target=Math.min(ceiling,target+1);
   console.log('AUTO_CAPACITY '+JSON.stringify({target,ceiling,...r}));
  }
  while(queue.length&&slots.size<target){
   const task=queue.shift();if(!await submit(task)){queue.unshift(task);break;}
  }
  for(const [id,slot]of slots){
   const s=state[id];await select(slot.task);
   const text=await page.locator('body').innerText();await fs.writeFile(record(id)+'.txt',text);
   if(accountError(text))throw Error('Account/network error; batch stopped: '+id);
   const done=await fs.readFile(path.join(slot.task.workspace,'_workbuddy_done.json'),'utf8').then(JSON.parse).then(v=>v.done===true).catch(()=>false);
   const running=await stop().count();slot.idle=done&&!running?slot.idle+1:0;
   if(slot.idle>=2){
    s.status='completed_unscored';s.finished_at=new Date().toISOString();await save();
    await page.screenshot({path:record(id)+'-finish.png'});slots.delete(id);console.log('COMPLETED_UNSCORED '+id);
   }else if(Date.now()-Date.parse(s.started_at)>timeout){
    if(running)await stop().click();s.status='needs_review';s.error='task timeout';await save();
    await page.screenshot({path:record(id)+'-timeout.png'});slots.delete(id);console.log('TIMEOUT '+id);
   }
  }
  console.log('PROGRESS '+JSON.stringify({completed:Object.values(state).filter(s=>s.status==='completed_unscored').length,active:slots.size,queued:queue.length,target}));
  if(slots.size)await delay(5000);
 }
}finally{if(browser)await browser.close();await fs.unlink(lockPath).catch(()=>{});}
