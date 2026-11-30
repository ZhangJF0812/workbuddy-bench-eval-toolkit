import { chromium } from 'playwright-core';
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import crypto from 'node:crypto';
const root = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const value = (key, fallback) => args.includes(key) ? args[args.indexOf(key)+1] : fallback;
const manifest = JSON.parse(await fs.readFile(path.resolve(root,value('--manifest','manifest.json')), 'utf8'));
const limit = Number(value('--limit',manifest.length));
const timeout = Number(value('--timeout-minutes','25')) * 60000;
if (!Number.isInteger(limit) || limit < 1 || !Number.isFinite(timeout) || timeout <= 0) throw new Error('Invalid limit/timeout');
if (!args.includes('--inspect') && !args.includes('--execute')) {
  console.log(JSON.stringify({mode:'dry-run',tasks:manifest.length,selected:Math.min(limit,manifest.length),model:'Deepseek-V4.1-Flash',directModelApi:false},null,2));
  process.exit(0);
}
const stateFile = path.join(root,'state.json');
const lockFile = path.join(root,'run.lock');
let ownsLock = false;
if(args.includes('--execute')) {
  try { const h=await fs.open(lockFile,'wx');await h.writeFile(String(process.pid));await h.close();ownsLock=true; }
  catch(e){throw new Error('已有运行锁。请确认没有脚本运行后再移除 run.lock；避免重复提交。');}
  for(const signal of ['SIGINT','SIGTERM'])process.on(signal,async()=>{
    if(ownsLock)await fs.unlink(lockFile).catch(()=>{});
    process.exit(130);
  });
}
const state = await fs.readFile(stateFile,'utf8').then(JSON.parse).catch(e=>{if(e.code==='ENOENT')return {};throw e;});
async function save() {
  await fs.writeFile(stateFile+'.tmp', JSON.stringify(state,null,2));
  await fs.rename(stateFile+'.tmp',stateFile);
}
let browser;
for (let attempt=0;attempt<15;attempt++) {
  try { browser=await chromium.connectOverCDP('http://127.0.0.1:9228');break; }
  catch(e) {if(attempt===14){if(ownsLock)await fs.unlink(lockFile).catch(()=>{});throw new Error('请先运行 start-workbuddy.command；桌面连接失败：'+e.message);}await new Promise(r=>setTimeout(r,1000));}
}
try {
  let page;
  for(let attempt=0;attempt<15;attempt++) {
    page=browser.contexts().flatMap(c=>c.pages()).find(p=>p.url().includes('renderer/index.html'));
    if(page)break;
    await new Promise(r=>setTimeout(r,1000));
  }
  if (!page) throw new Error('没有找到 WorkBuddy 主窗口');
  if (process.argv.includes('--inspect')) {
    console.log(JSON.stringify(await page.evaluate(() => ({
      buttons: [...document.querySelectorAll('button,[role="button"],[role="tab"]')].map(e => ({text:e.innerText, label:e.getAttribute('aria-label'), role:e.getAttribute('role')})),
      editors: [...document.querySelectorAll('textarea,[contenteditable="true"]')].map(e=>({tag:e.tagName,role:e.getAttribute('role'),label:e.getAttribute('aria-label'),placeholder:e.getAttribute('placeholder')}))
    })), null, 2));
  } else {
    // Operate only rendered UI; no private IPC or model endpoint calls.
    const active = () => page.getByRole('button',{name:/^(停止|停止生成|停止任务|Stop)( |$)/}).filter({visible:true});
    const ui = () => page.locator('body').innerText();
    const evidence = path.join(root,'records');
    await fs.mkdir(evidence,{recursive:true});
    let submitted=0;
    for(const task of manifest) {
      if(submitted>=limit)break;
      const prompt=await fs.readFile(task.prompt_file,'utf8');
      const hash=crypto.createHash('sha256').update(prompt).digest('hex');
      const prior=state[task.id];
      if(prior?.status==='completed_unscored' && prior.prompt_sha256===hash)continue;
      if(prior)throw new Error(`${task.id} 已有 ${prior.status} 状态；请先核对 records，避免重复提交。`);
      if(await active().count())throw new Error('客户端当前有任务执行中，停止批量提交。');
      await page.getByRole('tab',{name:'新建任务',exact:true}).click();
      const model=page.getByRole('button',{name:'Select model: Deepseek-V4.1-Flash',exact:true});
      await model.waitFor({state:'visible',timeout:10000});
      const editor=page.locator('[contenteditable="true"][role="textbox"]');
      if(await editor.count()!==1)throw new Error('输入框不唯一，停止以免投递到错误会话。');
      const marker=path.join(task.workspace,'_workbuddy_done.json');
      try {await fs.access(marker);throw new Error('工作目录已有完成标记，请核对后再运行：'+task.id);}
      catch(e){if(e.code!=='ENOENT')throw e;}
      await editor.fill(prompt);
      const send=page.getByRole('button',{name:'发送',exact:true});
      await send.waitFor({state:'visible'});
      if(!await send.isEnabled())throw new Error('发送按钮不可用');
      const record=path.join(evidence,task.id.replaceAll('/','--'));
      state[task.id]={status:'submitted',prompt_sha256:hash,started_at:new Date().toISOString(),workspace:task.workspace,score:null};
      await save();
      await send.click();
      submitted++;
      console.log('SUBMITTED '+task.id);
      await page.screenshot({path:record+'-start.png'});
      let idle=0;
      const start=Date.now();
      try {
        while(Date.now()-start<timeout) {
          await new Promise(r=>setTimeout(r,5000));
          const text=await ui();
          await fs.writeFile(record+'.txt',text);
          // A persistent account/runtime error must halt the batch, not mark it successful.
          if(/可用积分已耗尽|积分已用完|积分不足|余额不足|额度不足|insufficient balance|Payment Required|请求失败|网络连接失败/.test(text))throw new Error('客户端报告额度或网络错误，请查看记录');
          const done=await fs.readFile(marker,'utf8').then(JSON.parse).then(x=>x.done===true).catch(()=>false);
          const running=await active().count();
          idle=done && !running ? idle+1 : 0;
          if(idle>=3) {
            state[task.id].status='completed_unscored';
            state[task.id].finished_at=new Date().toISOString();
            await save();
            await page.screenshot({path:record+'-finish.png'});
            console.log('COMPLETED_UNSCORED '+task.id);
            break;
          }
        }
        if(state[task.id].status!=='completed_unscored')throw new Error('任务超时；不会自动重复提交，也不会跳去下一题');
      } catch(e) {
        state[task.id].status='needs_review';state[task.id].error=e.message;await save();
        await page.screenshot({path:record+'-error.png'}).catch(()=>{});
        throw e;
      }
    }
    console.log('本批结束。交付物位于各题 workspace，执行记录位于 records。分数尚未评审。');
  }
} finally { await browser.close();if(ownsLock)await fs.unlink(lockFile).catch(()=>{}); }
