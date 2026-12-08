'use strict';

// These parsers accept explicit commands only; chat never executes returned code.
const MOTION_LABELS = {spin:'转圈',nod:'点头',left:'左移',right:'右移',hover:'悬停'};
const MOTION_ALIASES = {'转圈':'spin','转个圈':'spin','点头':'nod','向左':'left','左移':'left','向右':'right','右移':'right','悬停':'hover'};
function cleanCommand(text){return String(text).replace(/\s+/g,'').replace(/[。！？.!?]+$/u,'');}
function skillSteps(text){
 const steps=String(text).split(/[,，、]/u).map(word=>MOTION_ALIASES[word.trim()]);
 if(!steps.length||steps.length>8||steps.some(step=>!step))throw Error('仅支持 1～8 步：转圈、点头、向左、向右、悬停。');
 return steps;
}
function validateSkill(name,steps){
 if(!/^[\p{L}\p{N}_-]{1,24}$/u.test(name)||!Array.isArray(steps)||!steps.length||steps.length>8||steps.some(step=>!Object.hasOwn(MOTION_LABELS,step)))throw Error('动作名限 1～24 字，动作限 1～8 步白名单运动。');
 return {name,steps:[...steps]};
}
function parseSkillCommand(text){
 const value=cleanCommand(text);
 let match=/^记住动作([\p{L}\p{N}_-]{1,24})[:：](.+)$/u.exec(value);
 if(match){try{return {kind:'save',...validateSkill(match[1],skillSteps(match[2]))};}catch{return null;}}
 match=/^执行动作([\p{L}\p{N}_-]{1,24})$/u.exec(value);
 return match?{kind:'run',name:match[1]}:null;
}
function parseActionCommand(text){
 const commands={
  '起飞':'takeoff','请起飞':'takeoff','让它起飞':'takeoff','叫醒嗡嗡':'takeoff','阿钳，叫醒嗡嗡':'takeoff',
  '转圈':'spin','转个圈':'spin','让嗡嗡转个圈':'spin','让它转个圈':'spin','点头':'nod','点点头':'nod',
  '左移':'left','向左':'left','右移':'right','向右':'right','悬停':'hover','别动':'hover',
  '降落':'land','请降落':'land','让它降落':'land','让它回来休息':'land','回来休息':'land',
  '急停':'estop','停':'estop','停下':'estop','危险':'estop','别飞了':'estop',
  '翻跟头':'flip','让它翻个跟头':'flip'
 };
 return commands[cleanCommand(text)]||null;
}
if(typeof module!=='undefined')module.exports={parseSkillCommand,parseActionCommand,skillSteps,validateSkill};

if(typeof document!=='undefined'){
const $=id=>document.getElementById(id);
const ACT={takeoff:'起飞',land:'降落',...MOTION_LABELS,estop:'急停',flip:'翻跟头'};
const KEY={takeoff:'T',land:'L',spin:'S',nod:'N',left:'A',right:'D',hover:'H'};
const MOOD={calm:['#7be0a6','舒缓'],happy:['#f5c400','开心'],listen:['#9aa4b2','在听'],think:['#a98bff','思考'],angry:['#ff3b30','急躁']};
const S={mode:'sim',flying:false,srv:location.protocol.startsWith('http')?location.origin:'http://localhost:8765',ok:false,bound:false,
 lastEv:0,timer:null,heartbeat:null,cue:1,busy:false,lastWhen:0,manual:false,state:null,token:'',polling:false,beating:false,
 revision:0,epoch:0,localBusy:null,localSequence:null,localFault:false,localSkills:[],skills:[],interaction:null,voiceBubble:null,voiceHeard:''};
const session=Array.from(crypto.getRandomValues(new Uint8Array(16)),value=>value.toString(16).padStart(2,'0')).join('');
const STEPS=[
 {t:'认识角色',line:'这是阿钳，它养了一只会飞的小虫子。',host:true},
 {t:'自然对话',line:'阿钳，你好。'},
 {t:'指挥嗡嗡',line:'阿钳，叫醒嗡嗡。'},
 {t:'指挥嗡嗡',line:'让嗡嗡转个圈。'},
 {t:'指挥嗡嗡',line:'让它翻个跟头。'},
 {t:'指挥嗡嗡',line:'让它回来休息。'},
 {t:'展示兜底',line:'点右边的「起飞」，再点「急停」',host:true}];
const GROUPS=[['认识角色','介绍阿钳和嗡嗡'],['自然对话','阿钳，你好。'],['指挥嗡嗡','起飞 · 转圈 · 被拒绝 · 休息'],['展示兜底','网页按钮直接接管']];
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const local=()=>!S.bound&&S.mode==='sim';
const log=text=>{const box=$('logbox');if(box.textContent.startsWith('（'))box.textContent='';box.textContent=`${new Date().toTimeString().slice(0,8)} ${text}\n`+box.textContent.slice(0,6000);};
const tw=$('tw'),thread=$('thread');
const scroll=()=>{thread.scrollTop=thread.scrollHeight;};
function when(){const now=Date.now();if(now-S.lastWhen<60000)return;S.lastWhen=now;const div=document.createElement('div');div.className='when';div.textContent=new Date().toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'});tw.appendChild(div);}
function bubble(role,text){$('empty')?.remove();when();const who=document.createElement('div');who.className='who'+(role==='u'?' right':'');who.textContent=role==='u'?'观众':'阿钳';const content=document.createElement('div');content.className='b '+role;content.textContent=text;tw.append(who,content);scroll();return content;}
function toast(text,busy){$('ttx').textContent=text;$('toast').classList.toggle('busy',!!busy);}
function mood(name){const value=MOOD[name]||MOOD.calm;$('glow').setAttribute('fill',value[0]);$('led').setAttribute('fill',value[0]);$('tdot').style.background=value[0];$('bugMood').textContent='心情：'+value[1];$('smile').setAttribute('d',name==='angry'?'M90 102 q10 -6 20 0':'M90 98 q10 7 20 0');}
function bugState(text){$('bugState').textContent=text;}
function anim(name){const target=$('bugCard');target.classList.remove(name);void target.offsetWidth;target.classList.add(name);setTimeout(()=>target.classList.remove(name),2100);}
function card(name,source){
 $('empty')?.remove();const element=document.createElement('div');element.className='act';
 element.innerHTML='<div class="h"><b></b><span class="chip wait">请求中</span></div><div class="track"><div class="now">请求动作</div><div>服务接受</div><div>实际反馈</div></div><p></p>';
 element.querySelector('b').textContent=`请求「${ACT[name]||name}」`;element.querySelector('p').textContent=`来源：${source}`;tw.appendChild(element);scroll();
 const stages=element.querySelectorAll('.track div'),chip=element.querySelector('.chip'),note=element.querySelector('p');
 return {step(index,cls){for(let k=0;k<index;k++)if(!stages[k].className||stages[k].className==='now')stages[k].className='ok';stages[index].className=cls;for(let k=index+1;k<3;k++)stages[k].className='';},chip(text,cls){chip.textContent=text;chip.className='chip '+cls;},note(text){note.textContent=text;}};
}
function rejectCard(target,reason){target.step(1,'bad');target.chip('未执行','bad');target.note(reason);toast(reason);log('rejected: '+reason);return false;}
function precheck(name){
 if(name==='estop')return null;
 if(S.localFault)return '模拟已停控；点击“模拟”重新开始。';
 if(name==='flip')return '翻跟头在配置里禁用了，太危险';
 if(name==='takeoff'&&S.flying)return '嗡嗡已经在飞了';
 if(name!=='takeoff'&&!S.flying)return '嗡嗡还没起飞';
 if(S.localBusy&&!['land','hover'].includes(name))return '动作执行中，请稍候。';
 return null;
}
async function request(path,body,timeout=1400){
 if(!S.token)throw Error('请在“设备”中填写控制令牌并连接。');
 const response=await fetch(S.srv+path,{method:body===undefined?'GET':'POST',headers:{Authorization:'Bearer '+S.token,'Content-Type':'application/json','X-Pet-Session':session},body:body===undefined?undefined:JSON.stringify(body),cache:'no-store',signal:AbortSignal.timeout(timeout)});
 const data=await response.json();
 if(!response.ok||data.ok===false){if(data.state)applyState(data.state);throw Error(data.error||data.reason||`服务返回 ${response.status}`);}
 return data;
}
function timersOff(){clearInterval(S.timer);clearInterval(S.heartbeat);S.timer=S.heartbeat=null;}
function disconnected(reason){timersOff();S.ok=false;S.manual=false;renderDev(S.state);renderSkills();toast('连接中断，请检查服务后重新连接');log(reason);}
function applyState(state){
 S.revision++;S.state=state;S.flying=state.flying;S.mode=state.dry_run?'sim':'live';
 if(state.control_owner!=='manual'||state.error)S.manual=false;
 $('mSim').setAttribute('aria-pressed',S.mode==='sim');$('mLive').setAttribute('aria-pressed',S.mode==='live');
 const bar=$('modebar');bar.className='modebar '+S.mode;bar.textContent=(state.dry_run?'模拟模式 · 已连接模拟服务':'实机模式 · 指令会发给无人机')+(state.error?' · 已停控':'');
 bugState(state.error?'停控锁定':state.busy?'指令执行中：'+state.busy:state.flying?'已发送起飞指令':'未起飞／已发送降落');
 $('estop').textContent='急停 · 停止控制流';
 renderDev(state);renderSkills();showInteraction(state.last_interaction);renderSteps();
}
function openTab(id){for(const button of document.querySelectorAll('.tabs button')){const selected=button.dataset.t===id;button.setAttribute('aria-selected',selected);$(button.dataset.t).hidden=!selected;}}
function renderDev(state){
 const sim=local();
 const rows=sim?[['松果 CAM','bl','模拟'],['模型会话','bl','模拟'],['电脑服务','bl','模拟'],['Cardputer 桥接','bl','模拟'],['无人机遥测','n','未接入']]:[
 ['松果 CAM','n','未上报'],['模型会话',state?.voice_ready?'g':'n',state?.voice_ready?'语音心跳就绪':'等待语音'],
 ['电脑服务',S.ok?'g':'r',S.ok?'已连接':'未连接'],['Cardputer 桥接',state?.paired?'g':'n',state?.paired?'已配对':'未知'],['无人机遥测','n','未接入']];
 $('dev').replaceChildren(...rows.map(([name,colour,value])=>{const row=document.createElement('div'),label=document.createElement('span'),status=document.createElement('em'),dot=document.createElement('i');label.textContent=name;dot.className='dot '+colour;status.append(dot,document.createTextNode(value));row.append(label,status);return row;}));
 $('conn').className='conn '+(sim?'sim':S.ok?'':'off');$('connTx').textContent=sim?'模拟中':S.ok?(state?.dry_run?'模拟服务已连接':'Connected'):'未连接';
 $('acquire').disabled=!S.ok||S.manual||!!state?.error;
 $('release').disabled=!S.ok||!S.manual||S.flying||!!state?.busy||!!state?.error;
 $('ownerNote').textContent=S.manual?'当前页面已接管；请保持页面连接，失联 3 秒会锁定停控。':state?.control_owner==='manual'?'另一页面已接管。降落、急停仍可请求。':'连接服务后可接管；交还需落地确认，随后等待新的语音心跳。';
 $('srvRow').hidden=false;
 $('devNote').textContent=sim?'模拟模式下不连接任何设备。连接服务后，以服务实际模式为准。':S.ok?(state?.error?'已锁定：'+state.error:'状态来自指令推断；页面不能确认实物已落地。'):'填写地址和令牌后连接；请从控制服务根地址打开此页面。';
 $('msg').disabled=false;$('send').disabled=false;
 $('msg').placeholder=sim?'对阿钳说…（模拟语音输入）':'对阿钳说…（动作教学／调用；语音请对松果说）';
}
async function manualHeartbeat(){
 if(!S.ok||!S.manual||S.beating)return;
 S.beating=true;
 try{await request('/heartbeat',{session,connected:true,mode:'manual'},800);}catch(error){disconnected('manual heartbeat: '+error.message);}finally{S.beating=false;}
}
async function poll(){
 if(!S.ok||S.polling)return;
 S.polling=true;
 try{
  const revision=S.revision,state=await request('/state');
  if(revision===S.revision)applyState(state);
  const data=await request('/events');
  if(!data.events.length||data.events[data.events.length-1].id<S.lastEv)S.lastEv=0;
  for(const event of data.events){if(event.id>S.lastEv){handleEvent(event);S.lastEv=event.id;}}
 }catch(error){disconnected('poll: '+error.message);}finally{S.polling=false;}
}
async function connect(){
 if(S.manual){toast('本页已接管，请先降落并交还控制，再重新连接。');return;}
 const origin=$('srv').value.trim().replace(/\/$/u,'');
 if(!/^https?:/u.test(location.protocol)||origin!==location.origin){toast('请从目标服务的根地址打开此页面后连接。');return;}
 const token=$('token').value.trim();if(!token){toast('请填写控制令牌 PET_TOKEN');$('token').focus();return;}
 timersOff();S.epoch++;S.localSequence=null;S.localBusy=null;S.flying=false;S.token=token;S.srv=origin;
 try{
  const state=await request('/state');const events=await request('/events');const saved=await request('/skills');
  S.lastEv=events.events.length?events.events[events.events.length-1].id:0;S.skills=saved.skills;S.bound=S.ok=true;S.manual=false;S.interaction=null;
  applyState(state);toast(state.dry_run?'模拟服务已连接，可以手动接管':'真实服务已连接；起飞前请先手动接管');log('connected '+origin);
  S.timer=setInterval(poll,1000);S.heartbeat=setInterval(manualHeartbeat,650);
 }catch(error){S.ok=false;S.manual=false;renderDev(S.state);toast('连接失败：'+error.message);log('connection rejected');}
}
async function runAction(name,source,sequence=false){
 const label=ACT[name]||name,target=card(name,source);log(`request ${name} (${source})`);
 if(local()){
  if(S.localSequence&&!sequence&&!['land','hover','estop'].includes(name))return rejectCard(target,'组合动作执行中，请稍候。');
  const reason=precheck(name);if(reason)return rejectCard(target,reason);
  if(!sequence&&['land','hover','estop'].includes(name))S.localSequence=null;
  const epoch=++S.epoch;S.localBusy=name;
  if(name==='estop')S.localFault=true;
  if(name==='takeoff')S.flying=true;
  if(['land','estop'].includes(name))S.flying=false;
  target.step(1,'ok');target.chip('模拟执行中','sim');mood(name==='estop'?'angry':'happy');toast(`嗡嗡正在${label}（模拟）`,true);
  bugState(S.flying?'悬停中（模拟）':'在窝里休息');if(['spin','nod'].includes(name))anim(name);
  await wait(name==='spin'?2000:1100);
  if(epoch!==S.epoch){target.chip('已中断','sim');target.note('模拟动作已中断，不会恢复。');return false;}
  S.localBusy=null;target.step(2,'ok');target.chip('模拟完成','sim');target.note(`模拟${label}完成。只是动画，无人机没有动。`);mood('calm');toast(S.localFault?'模拟已停控；点击“模拟”重新开始':S.flying?'嗡嗡在悬停（模拟）':'阿钳在等你说话');return true;
 }
 if(!S.ok)return rejectCard(target,'控制服务未连接，请在“设备”中连接。');
 if(!S.manual&&!['land','estop'].includes(name))return rejectCard(target,'请先在“设备”中点击手动接管。');
 if(name==='takeoff'&&!S.state.dry_run&&!confirm('确认演示区域已准备好，请求真实无人机起飞？'))return rejectCard(target,'已取消起飞请求。');
 try{
  const result=await request('/manual-action',{name});applyState(result.state);target.step(1,'ok');target.chip('已接受','ok');target.note(`已接受「${label}」请求，执行结果请观察实物；暂无遥测。`);toast(`已接受「${label}」请求`);return true;
 }catch(error){return rejectCard(target,error.message);}
}
function renderSkills(){
 const items=local()?S.localSkills:S.skills;
 $('skillList').replaceChildren(...items.map(skill=>{const button=document.createElement('button');button.type='button';button.dataset.skill=skill.name;button.textContent=skill.name;button.title=skill.steps.map(step=>MOTION_LABELS[step]).join(' → ');button.disabled=!local()&&(!S.ok||!S.manual||!S.flying||!!S.state?.busy||!!S.state?.error);button.onclick=()=>runSkill(skill.name);return button;}));
 $('skillNote').textContent=(local()?'仅保存在当前浏览器的模拟技能。':'技能保存到服务端，重启仍保留。')+'保存只记录，不执行；最多 8 步白名单动作。';
}
async function saveSkill(name,steps,allowOverwrite=false){
 try{
  const skill=validateSkill(name,steps),items=local()?S.localSkills:S.skills,exists=items.some(item=>item.name===name);
  if(exists&&(!allowOverwrite||!confirm('已有同名动作，确认覆盖？')))throw Error('同名动作未覆盖；请在设备页确认覆盖。');
  if(local()){
   if(!exists&&items.length>=50)throw Error('最多保存 50 个动作。');
   const updated=items.filter(item=>item.name!==name).concat(skill);
   localStorage.setItem('aqian-local-skills',JSON.stringify(updated));S.localSkills=updated;
  }else{
   if(!S.ok)throw Error('请先连接控制服务。');
   await request('/skills',{...skill,overwrite:exists});S.skills=(await request('/skills')).skills;
  }
  renderSkills();bubble('a',`已保存动作“${name}”：${steps.map(step=>MOTION_LABELS[step]).join(' → ')}。没有执行。`);toast('动作已保存，没有执行');log('skill saved: '+name);return true;
 }catch(error){toast(error.message);log('skill save rejected: '+error.message);return false;}
}
async function runSkill(name){
 const target=card(name,'动作技能');
 if(local()){
  const skill=S.localSkills.find(item=>item.name===name);
  if(!skill)return rejectCard(target,'没有找到这个动作，请先教它。');
  if(!S.flying)return rejectCard(target,'请先起飞；调用技能不会自动起飞。');
  if(S.localBusy||S.localSequence)return rejectCard(target,'动作执行中，请稍候。');
  const marker=Symbol(name);S.localSequence=marker;target.step(1,'ok');target.chip('模拟执行中','sim');
  try{for(const step of skill.steps){if(S.localSequence!==marker||!await runAction(step,'动作技能',true))return rejectCard(target,'组合动作已中断，不会恢复。');}target.step(2,'ok');target.chip('模拟完成','sim');target.note('组合动作模拟完成，无人机没有动。');return true;}finally{if(S.localSequence===marker)S.localSequence=null;}
 }
 if(!S.ok||!S.manual)return rejectCard(target,'请先连接服务并手动接管。');
 try{const result=await request('/skills/run',{name,manual:true});applyState(result.state);target.step(1,'ok');target.chip('已接受','ok');target.note('组合动作请求已接受，实际效果请观察实物。');toast('组合动作已接受');return true;}catch(error){return rejectCard(target,error.message);}
}
async function talk(text){
 if(S.busy||!text.trim())return;S.busy=true;
 try{
  bubble('u',text);const skill=parseSkillCommand(text);
  if(skill){if(skill.kind==='save')await saveSkill(skill.name,skill.steps);else await runSkill(skill.name);return;}
  if(!local()){bubble('a','请直接对松果 CAM 说语音口令。这里也可以输入“记住动作…”或“执行动作…”。');return;}
  const epoch=S.epoch;
  toast('正在听你说…',true);mood('listen');await wait(600);toast('阿钳正在思考…',true);mood('think');await wait(900);
  if(epoch!==S.epoch||!local())return;
  const name=parseActionCommand(text);
  const replies={takeoff:'嗡嗡，起床啦！',spin:'好呀，让它转一圈给你看！',nod:'嗡嗡，跟大家点个头。',left:'去左边看看。',right:'去右边看看。',land:'辛苦啦，回来休息吧。',hover:'好，让它在那儿待着。',estop:'收到，马上停下！',flip:'翻跟头太危险啦，今天先不表演。'};
  bubble('a',name?replies[name]:/你好|嗨|hello/iu.test(text)?'你好呀！我是阿钳，旁边这只小家伙叫嗡嗡。':'我在听呢。动作请用独立口令，也可以教我一个新动作。');
  if(name)await runAction(name,'语音（模拟）');else{mood('calm');toast('阿钳回应了你');}
 }finally{S.busy=false;}
}
function renderSteps(){const current=STEPS[S.cue].t;$('steps').innerHTML=GROUPS.map((group,index)=>`<button class="item${group[0]===current?' on':''}" type="button" data-g="${index}"><span class="tx"><b>${index+1}. ${group[0]}</b><span>${group[1]}</span></span>${group[0]===current?'<span class="udot"></span>':''}</button>`).join('');const step=STEPS[S.cue];$('cueBtn').textContent=step.host?`（${step.line}）`:`「${step.line}」`;$('cueBtn').disabled=!!step.host||!local();}
function showInteraction(value){
 if(!value)return;
 const fingerprint=JSON.stringify(value);if(fingerprint===S.interaction)return;S.interaction=fingerprint;
 if(value.phase==='listening'){S.voiceBubble=null;S.voiceHeard='';toast('正在听你说…',true);mood('listen');return;}
 if(value.phase==='ready'){toast('语音已就绪');return;}
 if(value.heard&&value.heard!==S.voiceHeard){S.voiceBubble=null;bubble('u',value.heard);S.voiceHeard=value.heard;}
 if(value.reply){if(!S.voiceBubble)S.voiceBubble=bubble('a',value.reply);else S.voiceBubble.textContent=value.reply;scroll();toast('阿钳回应了你');mood('calm');}
}
function handleEvent(event){
 log(event.kind+' '+(event.name||event.reason||event.mode||''));
 if(['action','skill'].includes(event.kind)&&event.source==='voice'){
  const target=card(event.name,'语音');target.step(1,'ok');target.chip('已接受','ok');target.note('语音请求已接受；实际效果请观察实物。');
 }
 if(event.kind==='skill_saved')request('/skills').then(result=>{S.skills=result.skills;renderSkills();}).catch(()=>{});
 if(event.kind==='fault')toast('已停控：'+event.reason);
}
async function requestMode(mode){
 if(S.bound&&S.ok){toast(S.mode===mode?'当前已连接'+(mode==='sim'?'模拟':'真实')+'服务':'运行模式由服务决定；请按目标模式重启服务后连接。');return;}
 if(mode==='live'){if(local()&&(S.localBusy||S.localSequence)){toast('请等待模拟动作结束。');return;}S.mode='live';S.epoch++;S.flying=false;openTab('tDev');$('modebar').className='modebar live';$('modebar').textContent='实机模式 · 等待连接服务';toast('先在“设备”里填写令牌并连接控制服务');renderSteps();renderDev(null);renderSkills();return;}
 if(S.bound&&S.state?.flying&&!confirm('请观察实物并确认已落地。此操作只返回本地模拟，不会发送降落指令。'))return;
 timersOff();S.epoch++;S.bound=S.ok=S.manual=false;S.mode='sim';S.state=null;S.flying=false;S.localBusy=S.localSequence=null;S.localFault=false;
 $('modebar').className='modebar sim';$('modebar').textContent='模拟模式 · 无人机不会起飞';$('estop').textContent='急停 · 立即降落';bugState('在窝里休息');mood('calm');toast('阿钳在等你说话');renderDev(null);renderSteps();renderSkills();
}
$('steps').onclick=event=>{const button=event.target.closest('[data-g]');if(!button)return;S.cue=STEPS.findIndex(step=>step.t===GROUPS[+button.dataset.g][0]);renderSteps();};
$('cueBtn').onclick=async()=>{const step=STEPS[S.cue];if(step.host)return;await talk(step.line);S.cue=Math.min(S.cue+1,STEPS.length-1);renderSteps();};
$('form').onsubmit=event=>{event.preventDefault();const value=$('msg').value;$('msg').value='';talk(value).catch(error=>toast(error.message));};
$('ctrl').innerHTML=['takeoff','land','spin','left','nod','right','hover'].map(name=>`<button type="button" data-a="${name}">${ACT[name]}<kbd>${KEY[name]}</kbd></button>`).join('');
$('ctrl').onclick=event=>{const button=event.target.closest('[data-a]');if(button)runAction(button.dataset.a,'网页按钮');};
$('estop').onclick=$('topStop').onclick=()=>runAction('estop','急停按钮');
$('mSim').onclick=()=>requestMode('sim');$('mLive').onclick=()=>requestMode('live');
$('ping').onclick=connect;
$('srv').value=S.srv;
$('acquire').onclick=async()=>{try{const result=await request('/control',{mode:'manual',session});S.manual=true;applyState(result.state);toast('本页已接管，请保持页面连接');}catch(error){toast(error.message);}};
$('release').onclick=async()=>{if(!confirm('请观察实物，确认无人机已落地且电机停止，交还语音控制？'))return;try{const result=await request('/control',{mode:'voice',session,confirm_grounded:true});S.manual=false;applyState(result.state);toast('已交还语音，等待新的语音心跳');}catch(error){toast(error.message);}};
$('skillForm').onsubmit=event=>{event.preventDefault();try{saveSkill($('skillName').value.trim(),skillSteps($('skillSteps').value),true);}catch(error){toast(error.message);}};
$('mainItem').onclick=()=>scroll();
$('cam').closest('details').addEventListener('toggle',()=>{$('cam').style.display='none';$('cam').previousElementSibling.textContent='当前服务尚未提供摄像头图像接口；不会伪造画面。';});
document.querySelector('.tabs').onclick=event=>{const button=event.target.closest('[data-t]');if(button)openTab(button.dataset.t);};
document.addEventListener('keydown',event=>{if(event.target.closest('input,textarea,select,[contenteditable=true]')||event.metaKey||event.ctrlKey||event.altKey||event.repeat)return;const name=event.key==='Escape'?'estop':{t:'takeoff',l:'land',s:'spin',n:'nod',a:'left',d:'right',h:'hover'}[event.key.toLowerCase()];if(name){event.preventDefault();runAction(name,'键盘');}});
document.addEventListener('pointermove',event=>{const dx=Math.max(-3,Math.min(3,(event.clientX/innerWidth-.5)*8)),dy=Math.max(-2,Math.min(3,(event.clientY/innerHeight-.4)*6));for(const id of ['pl','pr'])$(id).setAttribute('transform',`translate(${dx} ${dy})`);});
try{const items=JSON.parse(localStorage.getItem('aqian-local-skills')||'[]');if(Array.isArray(items)&&items.length<=50)S.localSkills=items.map(item=>validateSkill(item.name,item.steps));}catch{S.localSkills=[];}
renderSteps();renderDev(null);renderSkills();mood('calm');
}
