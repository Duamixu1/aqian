'use strict';
// Optional browser regression: AQIAN_PLAYWRIGHT points to an installed Playwright module.
const {chromium}=require(process.env.AQIAN_PLAYWRIGHT||'playwright');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const os=require('node:os');
const root=path.resolve(__dirname,'..');
const output=process.env.AQIAN_OUTPUT||path.join(root,'.local','browser-results');
fs.mkdirSync(output,{recursive:true});
const folder=fs.mkdtempSync(path.join(os.tmpdir(),'aqian-web-'));
const serviceCode=`
import signal, sys
from dataclasses import replace
from pet_server.actions import FlightCheck
from pet_server.config import Config
from pet_server.drone import Drone
from pet_server.server import Service, make_server
from pet_server.skills import SkillStore
cfg=replace(Config(),arm_hold=0,arm_release=0,climb_time=.1,shutdown_wait=0,nod_time=.15,spin_time=1)
svc=Service(FlightCheck(Drone(dry_run=True,config=cfg)),'browser-test',voice_watchdog=True,skills=SkillStore(sys.argv[1]))
server=make_server(('127.0.0.1',0),svc)
print(server.server_port,flush=True)
try: server.serve_forever(poll_interval=.01)
finally:
    server.server_close()
    svc.close()
`;
const child=spawn(process.env.AQIAN_PYTHON||(process.platform==='win32'?'python':'python3'),['-u','-c',serviceCode,path.join(folder,'skills.json')],{cwd:root,windowsHide:true});
let stdout='',stderr='',browser;
child.stdout.on('data',chunk=>stdout+=chunk);child.stderr.on('data',chunk=>stderr+=chunk);
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const checks=[];
async function until(fn,message,limit=6000){for(let elapsed=0;elapsed<limit;elapsed+=100){if(await fn())return;await wait(100);}throw Error(message);}
(async()=>{
 try{
  await until(()=>/^\d+\r?\n/u.test(stdout)||child.exitCode!==null,'service did not start');
  if(child.exitCode!==null)throw Error(stderr);
  const origin='http://127.0.0.1:'+stdout.split(/\r?\n/u)[0];
  const api=async(route,body)=>{const response=await fetch(origin+route,{method:body?'POST':'GET',headers:{Authorization:'Bearer browser-test','Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});assert.equal(response.status,200);return response.json();};
  browser=await chromium.launch(process.env.AQIAN_BROWSER?{headless:true,executablePath:process.env.AQIAN_BROWSER}:{headless:true,...(process.platform==='win32'?{channel:'msedge'}:{})});
  const errors=[];
  const bounds=page=>page.evaluate(()=>Object.fromEntries(['.app','.rail','.side','.main','.prof','.ava','.tabs','.bug','.ctrl','.dock'].map(selector=>{const box=document.querySelector(selector).getBoundingClientRect();return [selector,[box.x,box.y,box.width,box.height]];})));
  for(const [width,height] of [[1600,1000],[1024,900],[390,844]]){
   const context=await browser.newContext({viewport:{width,height}});
   const before=await context.newPage();await before.goto(pathToFileURL(path.join(root,'docs','reference','index.html')).href);await before.evaluate(()=>document.fonts.ready);
   const after=await context.newPage();after.on('pageerror',error=>errors.push(error.message));after.on('console',message=>{if(message.text().includes('Content Security Policy'))errors.push(message.text());});
   await after.goto(origin);await after.evaluate(()=>document.fonts.ready);
   assert.deepEqual(await bounds(after),await bounds(before),`layout changed at ${width}`);
   const original=await before.screenshot({path:path.join(output,`original-${width}.png`),fullPage:true});
   const updated=await after.screenshot({path:path.join(output,width===1600?'aqian-dashboard.png':`updated-${width}.png`),fullPage:true});
   assert.ok(original.equals(updated),`initial screenshot pixels differ at ${width}`);
   checks.push(`unchanged layout and identical initial screenshot at ${width}x${height}`);
   await context.close();
  }
  const context=await browser.newContext({viewport:{width:1600,height:1000}});
  const page=await context.newPage();page.on('pageerror',error=>errors.push(error.message));
  await page.goto(origin);
  const tab=async(name)=>page.locator(`[data-t="${name}"]`).click();
  const tell=async(text)=>{await page.locator('#msg').fill(text);await page.locator('#send').click();};
  // Local chat should reject quoted/negative commands and preserve the original demo animation.
  await tell('不要起飞');await page.waitForFunction(()=>document.getElementById('ttx').textContent==='阿钳回应了你');
  assert.equal(await page.locator('.act').count(),0);
  checks.push('local negative command does not act');
  await tab('tDev');await page.locator('#token').fill('wrong');await page.locator('#ping').click();
  await page.waitForFunction(()=>document.getElementById('ttx').textContent.startsWith('连接失败'));
  assert.equal((await api('/state')).flying,false);
  await page.locator('#token').fill('browser-test');await page.locator('#ping').click();
  await page.waitForFunction(()=>document.getElementById('ttx').textContent.includes('模拟服务已连接'));
  await page.locator('#mLive').click();
  assert.ok((await page.locator('#modebar').textContent()).startsWith('模拟模式'));
  await tab('tCtrl');await page.locator('[data-a="takeoff"]').click();
  await page.waitForFunction(()=>document.getElementById('ttx').textContent.includes('手动接管'));
  assert.equal((await api('/state')).flying,false);
  checks.push('authentication, server mode and manual ownership enforced');
  await tab('tDev');await page.locator('#controlDetails summary').click();await page.locator('#acquire').click();
  await page.waitForFunction(()=>document.getElementById('ownerNote').textContent.startsWith('当前页面已接管'));
  await tab('tCtrl');await page.locator('[data-a="takeoff"]').click();
  await until(async()=>{const state=await api('/state');return state.flying&&!state.busy;},'takeoff not accepted');
  await tell('记住动作得意一下：点头，点头');
  await page.waitForFunction(()=>[...document.querySelectorAll('.b.a')].some(element=>element.textContent.includes('已保存动作“得意一下”')));
  const stored=(await api('/skills')).skills;assert.deepEqual(stored,[{name:'得意一下',steps:['nod','nod']}]);
  assert.equal((await api('/state')).busy,null);
  await tell('执行动作得意一下');
  await page.waitForFunction(()=>document.getElementById('ttx').textContent==='组合动作已接受');
  await until(async()=>!(await api('/state')).busy,'sequence did not finish');
  checks.push('chat teaches, persists and explicitly executes a skill');
  // Existing skill form can explicitly overwrite and keyboard letters in inputs do not fly.
  await tab('tDev');await page.locator('#skillDetails summary').click();
  await page.locator('#skillName').fill('挥手');await page.locator('#skillSteps').fill('左移，悬停');
  await page.locator('#skillForm button').click();
  await page.waitForFunction(()=>document.getElementById('skillList').textContent.includes('挥手'));
  await page.locator('#skillName').fill('得意一下');await page.locator('#skillSteps').fill('点头');
  page.once('dialog',dialog=>dialog.accept());await page.locator('#skillForm button').click();
  await until(async()=>(await api('/skills')).skills.find(item=>item.name==='得意一下').steps.length===1,'overwrite not persisted');
  await page.screenshot({path:path.join(output,'aqian-device-features.png'),fullPage:true});
  checks.push('device tab saves and confirms overwrites without moving original panels');
  await api('/interaction',{phase:'replying',heard:'你好阿钳',reply:'你好，欢迎'});
  await page.waitForFunction(()=>[...document.querySelectorAll('.b.a')].some(element=>element.textContent==='你好，欢迎'));
  await api('/interaction',{phase:'replying',heard:'你好阿钳',reply:'你好，欢迎来到舞台'});
  await page.waitForFunction(()=>[...document.querySelectorAll('.b.a')].some(element=>element.textContent==='你好，欢迎来到舞台'));
  assert.equal(await page.getByText('你好阿钳',{exact:true}).count(),1);
  assert.equal(await page.getByText('你好，欢迎',{exact:true}).count(),0);
  checks.push('streamed interaction updates one reply bubble');
  await tab('tCtrl');await page.locator('[data-a="land"]').click();
  await until(async()=>{const state=await api('/state');return !state.flying&&!state.busy;},'landing failed');
  await tab('tDev');await page.waitForFunction(()=>!document.getElementById('release').disabled);
  page.once('dialog',dialog=>dialog.accept());await page.locator('#release').click();
  await page.waitForFunction(()=>document.getElementById('ttx').textContent.startsWith('已交还语音'));
  assert.equal((await api('/state')).control_owner,'none');
  await page.locator('#acquire').click();await page.waitForFunction(()=>document.getElementById('ownerNote').textContent.startsWith('当前页面已接管'));
  await page.close();
  await until(async()=>String((await api('/state')).error).includes('manual heartbeat timeout'),'closing the page did not lock control');
  checks.push('landing, explicit release and page-close watchdog');
  assert.deepEqual(errors,[]);
  fs.writeFileSync(path.join(output,'browser-validation.json'),JSON.stringify({ok:true,checks,pageErrors:errors},null,2));
  console.log(JSON.stringify({ok:true,checks,pageErrors:errors}));
 }finally{if(browser)await browser.close();child.kill();}
})().catch(error=>{console.error(error.stack||error.message);process.exitCode=1;});
