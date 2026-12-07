'use strict';
const $ = (id) => document.getElementById(id);
const session = Array.from(crypto.getRandomValues(new Uint8Array(16)),value=>value.toString(16).padStart(2,'0')).join('');
let token = '', connected = false, manual = false, current = null, polling = false, skills = [];
const names = {spin:'转圈',nod:'点头',left:'向左',right:'向右',hover:'悬停'};
const aliases = {...Object.fromEntries(Object.entries(names).map(([k,v])=>[v,k])),...Object.fromEntries(Object.keys(names).map(k=>[k,k]))};
function notice(text){$('notice').textContent=text;}
async function api(path, body){
  const response = await fetch(path,{method:body===undefined?'GET':'POST',headers:{'Authorization':'Bearer '+token,'Content-Type':'application/json','X-Pet-Session':session},body:body===undefined?undefined:JSON.stringify(body),signal:AbortSignal.timeout(1600),cache:'no-store'});
  const result = await response.json();
  if(!response.ok) throw new Error(result.error||'请求失败');
  return result;
}
function render(state){
  current=state;
  if(state.control_owner!=='manual'||state.error) manual=false;
  $('mode').textContent=state.dry_run?'模拟模式':'真实无人机';
  $('status').textContent=`配对：${state.paired?'已连接':'未连接'} · 控制权：${state.control_owner} · 指令状态：${state.flying?'已发送起飞':'未发送起飞 / 已发送降落'} · 动作：${state.busy||'空闲'}${state.error?' · 故障：'+state.error:''}`;
  const interaction=state.last_interaction;
  $('speech').textContent=interaction?`你说：${interaction.heard||'…'}　阿钳：${interaction.reply||'…'}`:'等待语音互动';
  $('acquire').disabled=!connected||!!state.error||manual;
  $('release').disabled=!manual||!!state.error||state.flying||!!state.busy;
  $('save-button').disabled=!connected;
  document.querySelectorAll('[data-action]').forEach(button=>{
    const action=button.dataset.action;
    button.disabled=!connected||(action==='estop'?false:action==='land'?!!state.error:!manual||!!state.error||(action==='takeoff'?state.flying||!!state.busy:!state.flying||!!state.busy));
  });
  document.querySelectorAll('[data-skill]').forEach(button=>button.disabled=!manual||!!state.error||!state.flying||!!state.busy);
}
async function refreshSkills(){
  const result=await api('/skills'); skills=result.skills;
  $('skills').replaceChildren();
  for(const skill of skills){
    const li=document.createElement('li'), text=document.createElement('span'), button=document.createElement('button');
    text.textContent=skill.name+'：'+skill.steps.map(step=>names[step]).join(' → ');
    button.textContent='执行'; button.dataset.skill=skill.name;
    button.onclick=()=>perform(async()=>{await api('/skills/run',{name:skill.name,manual:true});notice('动作序列已接受，等待实际观察。');});
    li.append(text,button); $('skills').append(li);
  }
  if(current) render(current);
}
async function perform(task){try{await task();if(connected)render(await api('/state'));}catch(error){notice(error.message);if(!connected&&current)render(current);}}
async function poll(){
  if(!connected||polling)return;
  polling=true;
  try{
    if(manual)await api('/heartbeat',{session,connected:true,mode:'manual'});
    render(await api('/state'));
    const events=(await api('/events')).events;
    $('events').replaceChildren(...events.slice(-10).reverse().map(event=>{const item=document.createElement('li');item.textContent=new Date(event.time*1000).toLocaleTimeString()+' · '+event.kind+' · '+(event.name||event.reason||event.mode||'');return item;}));
  }catch(error){
    connected=false;manual=false;
    notice('连接中断：'+error.message+'。请检查服务并重新连接；不会自动恢复控制权。');
    if(current)render(current);
  }finally{polling=false;}
}
$('connect').onsubmit=(event)=>{event.preventDefault();perform(async()=>{token=$('token').value;connected=false;manual=false;const state=await api('/state');connected=true;render(state);await refreshSkills();notice('已连接。');});};
$('acquire').onclick=()=>perform(async()=>{await api('/control',{mode:'manual',session});manual=true;notice('本页已接管，请保持页面连接。');});
$('release').onclick=()=>perform(async()=>{if(!confirm('请观察实物，确认无人机已落地且电机停止。确认交还语音？'))return;await api('/control',{mode:'voice',session,confirm_grounded:true});manual=false;notice('已交还语音，等待新的语音心跳。');});
$('actions').onclick=(event)=>{const action=event.target.dataset.action;if(!action)return;perform(async()=>{if(action==='takeoff'&&!current.dry_run&&!confirm('即将请求真实无人机起飞。确认演示区域已准备好？'))return;await api('/manual-action',{name:action});notice('已接受：'+action+'，执行结果请观察实物。');});};
$('save').onsubmit=(event)=>{event.preventDefault();perform(async()=>{const name=$('skill-name').value.trim(), steps=$('steps').value.split(/[,，、]/).map(word=>aliases[word.trim()]);if(steps.some(step=>!step))throw new Error('动作仅支持转圈、点头、向左、向右、悬停，以逗号分隔。');const overwrite=skills.some(skill=>skill.name===name);if(overwrite&&!confirm('已有同名动作，确认覆盖？'))return;await api('/skills',{name,steps,overwrite});await refreshSkills();notice('动作已保存，没有执行。');});};
setInterval(poll,800);
