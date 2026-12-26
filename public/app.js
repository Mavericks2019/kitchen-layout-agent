import { draw, thumbnail, homeView, orbit } from './drawing.js';

const paths={
  folder:'M3 6Q3 4 5 4H10L13 7H19Q21 7 21 9V18Q21 20 19 20H5Q3 20 3 18ZM3 10H21',
  down:'M6 9L12 15L18 9', up:'M12 20V4M5 11L12 4L19 11',
  upload:'M4 15V19Q4 21 6 21H18Q20 21 20 19V15M12 16V3M7 8L12 3L17 8',
  download:'M4 15V19Q4 21 6 21H18Q20 21 20 19V15M12 3V16M7 11L12 16L17 11',
  code:'M7 6L1 12L7 18M17 6L23 12L17 18M14 3L10 21',
  image:'M3 4H21V20H3ZM3 17L9 11L14 16L17 13L21 17M17 8A1 1 0 1 0 17 10A1 1 0 1 0 17 8',
  undo:'M9 5L3 10L9 15M4 10H15C20 10 21 14 21 19',redo:'M15 5L21 10L15 15M20 10H9C4 10 3 14 3 19',
  plan:'M4 3H20Q21 3 21 4V20Q21 21 20 21H4Q3 21 3 20V4Q3 3 4 3ZM3 12H10V3M10 12H13M17 12H21M10 17V21',
  cube:'M12 2L21 7V17L12 22L3 17V7ZM3 7L12 12L21 7M12 12V22',
  rotateLeft:'M3 5V11H9M3 11A9 9 0 1 1 6 19',
  rotateRight:'M21 5V11H15M21 11A9 9 0 1 0 18 19',
  layers:'M2 8L12 3L22 8L12 13ZM2 12L12 17L22 12M2 16L12 21L22 16',
  plus:'M5 12H19M12 5V19',minus:'M5 12H19',fit:'M8 3H3V8M16 3H21V8M3 16V21H8M16 21H21V16',
  star:'M10 3Q11 12 19 13Q11 14 10 22Q9 14 1 13Q9 12 10 3ZM19 1V8M15.5 4.5H22.5',
  history:'M3 5V10H8M3 10A9 9 0 1 1 4 17M12 7V12L16 14',
  arrow:'M4 12H20M14 6L20 12L14 18',info:'M12 3A9 9 0 1 0 12 21A9 9 0 1 0 12 3M12 11V16M12 7.5V8',
  x:'M6 6L18 18M6 18L18 6',check:'M4 12L10 18L20 6',
  door:'M3 21H21M6 21V4Q6 3 7 3H17Q18 3 18 4V21M14 12V13',
  window:'M4 4H20V19H4ZM2 20H22M12 4V19M4 11H20',
  fridge:'M5 5Q5 3 7 3H17Q19 3 19 5V19Q19 21 17 21H7Q5 21 5 19ZM5 11H19M9 7V8M9 14V16',
  sink:'M2 12H22M4 12V16Q4 20 8 20H16Q20 20 20 16V12M9 12V6C9 2 15 2 15 6V7',
  cooktop:'M4 5H20Q22 5 22 7V17Q22 19 20 19H4Q2 19 2 17V7Q2 5 4 5M8 9A3 3 0 1 0 8 15A3 3 0 1 0 8 9M16 9A3 3 0 1 0 16 15A3 3 0 1 0 16 9'
};
const $=id=>document.getElementById(id);
const all=selector=>document.querySelectorAll(selector);
const symbol=name=>`<svg viewBox="0 0 24 24" aria-hidden="true" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="${name==='star'?'currentColor':'none'}"><path d="${paths[name]}"/></svg>`;
const icon=name=>`<i data-i="${name}">${symbol(name)}</i>`;
all('[data-i]').forEach(el=>el.innerHTML=symbol(el.dataset.i));
const esc=s=>String(s??'').replace(/[<>&"']/g,c=>'&#'+c.charCodeAt(0)+';');
const mm=n=>Math.round(n).toLocaleString('en-US');
const size=(w,h)=>`${mm(w)} × ${mm(h)} mm`;
const names={example:'DeepSeek 示例',room:'户型输入',manual:'手动调整',geometry:'几何校验'};
const first='先分析厨房，推荐三套不同的布置带方案，暂不摆放设备。';
const serviceNames={flue:'烟道',gasPipe:'燃气管',gasMeter:'燃气表',waste:'废水立管'};
const cornerPrompt='保留布置带、设备和管线。转角矮柜的封板靠转角，实际净伸出至少 300 mm，不足时与同带紧邻的水槽或灶台合并。为封板区的管线留位。';
const stageLabels={bands:'生成布置带',items:'摆放设备',services:'布置管线',corners:'布置转角矮柜'};
const servicePrompt='保留设备和原图点位。有一个小阴角就把烟道放进去，厨房内不再放烟道。有两个则分别放烟道和废水立管。室内点位优先放在两条布置带的交集，其次沿布置带靠墙的后沿摆放。燃气管表一起放，尽量远离灶台，烟道尽量靠近灶台。废水立管无需靠近水槽，排水全程避开灶台、电器和电器柜。';
function serviceZone(entry){
  if(entry.zone==='recess')return '小阴角 '+entry.recessId+(entry.fixed?' · 原图':'');
  if(entry.fixed)return '原图';
  if(entry.zone==='junction')return entry.bandIds.join('×')+' 转角';
  if(entry.zone==='backEdge')return entry.bandIds[0]+' 带靠墙边';
  return entry.zone==='wall'?'其他墙面':'建议';
}
const routeNames={official:'官方直连',relay:'中转站',astra:'中转站'};
const requestedModel=provider=>provider==='astra'?config.astraModel||'gpt-6.3-astra':config.model;
function modelName(model){
  if(model==='gpt-6.3-astra')return 'GPT-6.3 Astra';
  if(model==='deepseek-flash')return 'DeepSeek Flash';
  return String(model||'AI');
}
const routeLabel=provider=>modelName(requestedModel(provider))+' · '+routeNames[provider];
// An existing version keeps its recorded model even when the next request changes providers.
function sourceName(version){
  if(!version)return '尚未生成';
  if(version.source==='reference')return '旧版参考';
  if(version.source!=='ai')return names[version.source]||'本地方案';
  const trace=version.trace;
  return modelName(trace?.model||trace?.requestedModel||requestedModel(trace?.provider));
}
function displayProvider(){
  const provider=$('provider').value;
  const model=modelName(requestedModel(provider));
  const route=routeLabel(provider);
  $('model').classList.toggle('offline',!config.providers?.[provider]);
  $('model').querySelector('span').textContent=model+(provider==='astra'?'':' · Max');
  $('model').title='下一轮使用 '+route+'，点击查看模型与本轮调用信息';
  $('send').setAttribute('aria-label','发送给 '+route);
  $('send').title='发送给 '+route+'（Enter 发送，Shift + Enter 换行）';
  $('generate').title='使用 '+route+' 根据输入框中的需求生成多套布置带方案';
}
function configureProvider(){
  const select=$('provider');
  const enabled=config.providers||{};
  for(const option of select.options){
    option.textContent=routeLabel(option.value);
    option.disabled=!enabled[option.value];
    option.title=option.disabled?'服务端尚未配置此模型和线路':'';
  }
  let saved;
  try{saved=localStorage.getItem('kitchen.provider')}catch{/* Browser storage is optional. */}
  select.value=[saved,config.defaultProvider,'official'].find(key=>Object.hasOwn(routeNames,key));
  displayProvider();
  if(!enabled[select.value]&&config.configured){
    notice(routeLabel(select.value)+' 未配置，请手动选择可用模型和线路。');
  }
  select.onchange=()=>{
    try{localStorage.setItem('kitchen.provider',select.value)}catch{/* Keep this tab's selection. */}
    displayProvider();
    status();
    notice('下一轮使用 '+routeLabel(select.value)+'，当前方案已保留。');
  };
}
let samples=[], config, input, room, token, busy=false, versions=[], cursor=-1, timer, poll;
let smallKitchen=false, fridgeMode='auto';
const fridgeRequests={
  auto:'优先按原有尺寸放置水槽和灶台。空间紧张时可不放冰箱，确保留出操作空间。',
  omit:'只放置水槽和灶台，不放冰箱。',
  required:'冰箱、水槽和灶台都要放置。'
};
const now=()=>versions[cursor], plan=()=>now()?.plan, hasItems=()=>!!plan()?.items.length;
const hasServices=()=>Array.isArray(plan()?.services);
// An empty cabinet list is also a completed geometry check.
const hasCorners=()=>Array.isArray(plan()?.cornerCabinets);
const currentStage=()=>hasCorners()?'corners':hasServices()?'services':hasItems()?'items':'bands';
const modeChanged=()=>hasItems()&&fridgeMode!==(now().fridgeMode||'auto');
const view={x:0,y:0,zoom:1,iso:false,...homeView};
const canvas=$('drawing');
function notice(text) {
  $('toast').textContent=text;
  $('toast').hidden=false;
  clearTimeout(timer);
  timer=setTimeout(()=>$('toast').hidden=true,4000);
}
function status(str='',kind='') {
  $('status').className=kind;
  $('status').textContent=str;
  $('status').hidden=!str;
}
function controls() {
  all('[data-control],.choice,#suggest button').forEach(el=>el.disabled=busy);
  $('undo').disabled=busy||cursor<=0;
  $('redo').disabled=busy||cursor+1>=versions.length;
  $('roomIndex').disabled=busy;
  $('send').disabled=busy||!room||!$('prompt').value.trim();
  $('export').disabled=!plan();
  $('step1').disabled=busy||!hasItems();
  $('step2').disabled=busy||(hasItems()&&!hasServices())||!plan()?.bands.length;
  $('step3').disabled=busy||!hasItems()||(hasServices()&&!hasCorners())||modeChanged();
  $('step4').disabled=busy||!hasServices()||hasCorners();
  $('next').disabled=busy||!room?.bands.length;
  $('generate').disabled=busy||!room?.bands.length;
}
async function api(path,data){
  const res=await fetch('/api/'+path,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{});
  const value=await res.json();
  if(!res.ok) throw new Error(value.error||'请求失败');
  return value;
}
function paint(){
  if(!room) return;
  for(const id of ['dims','labels','candidates','clearance','services','corners'])view[id]=$(id).checked;
  canvas.setAttribute('aria-label',view.iso?'厨房轴测图，拖动或按方向键旋转，按住 Shift 拖动平移，Home 重置视角':'厨房平面图');
  const moving=drag?.rotate&&drag.moved;
  $('angles').hidden=!moving;
  $('orbitTip').hidden=!!moving;
  if(moving)$('angles').textContent=`方位 ${Math.round(view.azimuth)%360}° · 俯角 ${Math.round(view.elevation)}°`;
  canvas.innerHTML=draw(room,plan(),moving?{...view,labels:false,moving:true}:view,canvas.clientWidth,canvas.clientHeight);
  $('zoom').textContent=Math.round(view.zoom*100)+'%';
  $('hover').hidden=true;
}
function fit(){ Object.assign(view,{x:0,y:0,zoom:1}); paint(); }
new ResizeObserver(paint).observe(canvas);
function decision(p) {
  if(!p)return {};
  return {bands:p.bands.map(({id,start,end})=>({id,start,end})),
    ...(p.serviceChoices?{serviceChoices:p.serviceChoices}:{}),
    ...(p.cornerChoices?{cornerChoices:p.cornerChoices}:{}),
    placements:p.items.length?Object.fromEntries(p.items.map(({type,band,offset,width})=>[type,{band,offset,width}])):null};
}
function messages(){
  return versions.slice(0,cursor+1).slice(-10).filter(v=>v.user).map(v=>({
    user:v.user,assistant:{summary:v.summary,reason:v.reason,...decision(v.plan)}
  }));
}
async function load(inputData,index=0,example=false) {
  if(busy)return;
  busy=true; controls(); $('modal').close();
  $('loading').hidden=false;
  try{
    const data=await api('room',{...(inputData.raw?{raw:inputData.raw}:{sample:inputData.id}),index,example});
    input=inputData; room=data.room; token=data.token;
    smallKitchen=!!data.smallKitchen;
    fridgeMode='auto';
    $('fridgeSetting').hidden=!smallKitchen;
    $('name').textContent=input.title;
    $('roomIndex').hidden=room.roomCount<2;
    $('roomIndex').innerHTML=Array.from({length:room.roomCount},(_,i)=>`<option value="${i}">厨房 ${i+1}</option>`).join('');
    $('roomIndex').value=index;
    $('prompt').value='';
    versions=[]; cursor=-1;
    if(data.example?.length){
      for(const turn of data.example)versions.push(makeVersion(turn,versions.at(-1)));
      cursor=versions.length-1;
      fridgeMode=now().fridgeMode||'auto';
      if(hasServices())$('services').checked=true;
      if(hasCorners())$('corners').checked=true;
      status(); render();
    }else store({...data.result,user:data.result.source==='example'?first:''});
    resetView();
  } catch(e) {
    notice(e.message);
    if(!room) status(e.message,'error');
    else $('roomIndex').value=room.roomIndex;
  } finally {
    busy=false; controls(); $('loading').hidden=true;
  }
}
// Versions share an immutable set of choices. Only the selected plan is sent to the model.
function makeVersion(entry,previous){
  const {alternatives=[],...v}=entry;
  if(!v.variants){
    if(v.plan?.items.length||v.source==='manual'||v.unchanged){
      v.variants=previous?.variants||[];
    }else{
      const {plan,reason,summary,source,trace}=v;
      v.variants=plan?[{plan,reason,summary,source,trace},...alternatives.map(option=>({
        ...option,summary,trace
      }))]:[];
    }
  }
  return {fridgeMode,...v};
}
function store(entry) {
  const version=makeVersion(entry,now());
  versions.splice(cursor+1);
  versions.push(version);
  cursor=versions.length-1;
  status(); render();
}
function selectVersion(i) {
  if(busy||i<0||i>=versions.length)return;
  cursor=i; fridgeMode=now().fridgeMode||'auto'; $('modal').close(); status(); render();
}
function updateActions(){
  $('fridgeSetting').hidden=!smallKitchen||hasServices();
  all('[data-fridge]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.fridge===fridgeMode)));
  const hasFridge=plan()?.items.some(i=>i.type==='fridge');
  const changed=modeChanged();
  const tip=fridgeMode==='omit'||(!hasFridge&&fridgeMode==='auto')?'灶台远离门口':'冰箱靠入口';
  let secondary='', primary, prompts, placeholder;
  switch(currentStage()){
    case 'corners': {
      const id=plan().cornerCabinets[0]?.id;
      secondary='返回管线';
      primary='重新布置转角矮柜'+icon('redo');
      prompts=id?[id+' 换个朝向','加宽净开口','优先独立成柜']:[];
      placeholder=id?`调整转角矮柜，例如“${id} 改用右封板”`:'暂无可用转角，可返回前面的步骤调整布局';
      break;
    }
    case 'services': {
      secondary='重新布置管线';
      primary='布置转角矮柜'+icon('arrow');
      const recess=plan().services.some(s=>s.zone==='recess');
      prompts=[recess?'管表靠墙角':'烟道换个角','管表远离灶台','废水立管换角'];
      placeholder=recess?'调整管线，例如“把燃气管表移到右下角”':'调整管线，例如“烟道优先右上角”';
      break;
    }
    case 'items':
      secondary=changed?'':'重新摆放设备';
      primary=changed?'按新设置摆放设备'+icon('redo'):'布置管线'+icon('arrow');
      prompts=['水槽靠窗',tip,'加大备餐区'];
      placeholder=smallKitchen?'描述调整要求，例如“水槽往窗边移”':'描述调整要求，例如“把冰箱移到入口附近”';
      break;
    default:
      primary=plan()?'确认布置带，摆放设备'+icon('arrow'):icon('star')+'生成多套布置带方案';
      prompts=plan()?[plan().shape==='L 型'?'改成 U 型':'改成 L 型','只选最长边','门边多留空间']:
        ['优先 L 型','增加备餐台面','入口留宽一些'];
      placeholder=plan()?'说说你想怎么调整布置带…':'输入布置偏好，例如“给我两套 L 型方案”';
  }
  $('rearrange').hidden=!secondary;
  $('rearrange').textContent=secondary;
  $('next').innerHTML=primary;
  $('suggest').innerHTML=prompts.map(s=>`<button>${esc(s)}</button>`).join('');
  $('prompt').placeholder=placeholder;
}
all('[data-fridge]').forEach(b=>b.onclick=()=>{
  if(busy||!smallKitchen)return;
  fridgeMode=b.dataset.fridge;
  updateActions();
  controls();
  notice((hasItems()?'下次摆放时生效。':'')+fridgeRequests[fridgeMode]);
});
function sameBands(a,b){
  return a?.bands.length===b.bands.length&&b.bands.every(w=>
    a.bands.some(x=>x.id===w.id&&x.start===w.start&&x.end===w.end));
}
function renderVariants(){
  const {variants}=now();
  $('variants').hidden=hasItems()||!plan();
  if($('variants').hidden)return;
  const active=variants.findIndex(v=>sameBands(plan(),v.plan));
  $('variantCount').textContent=active<0&&plan()?'自定义':variants.length+' 套';
  $('generate').querySelector('span').textContent=variants.length?'重新生成':'生成多套方案';
  $('variantList').innerHTML=variants.map((v,i)=>{
    const chosen=active===i;
    const walls=v.plan.bands.map(b=>b.id).join(' · ');
    const label=`方案 ${i+1} · ${v.plan.shape}`;
    const source=sourceName(v);
    return `<button class="variant" data-variant="${i}" data-control aria-pressed="${chosen}"
        aria-label="${esc(label)}，${esc(walls)} 带，${esc(source)}" title="${esc(source+' · '+v.reason)}">
      ${thumbnail(room,v.plan)}
      <span class="variant-text"><strong>${esc(label)}</strong><span>${esc(source)}<em></em>${esc(walls)}</span></span>
      <span class="variant-mark">${chosen?symbol('check'):''}</span>
    </button>`;
  }).join('');
}
$('variantList').onclick=e=>{
  const btn=e.target.closest('[data-variant]');
  if(!btn||busy||hasItems()||btn.getAttribute('aria-pressed')==='true')return;
  const variants=now().variants, i=Number(btn.dataset.variant), next=variants[i];
  store({...next,variants,user:`选择方案 ${i+1}，${next.plan.shape}，使用 ${next.plan.bands.map(b=>b.id).join('、')} 带。`});
  $('variantList').children[i]?.focus({preventScroll:true});
};
function renderSteps(){
  const step=hasCorners()?4:hasServices()?3:hasItems()?2:1;
  for(let i=1;i<=4;i++){
    const button=$('step'+i);
    button.classList.toggle('selected',step===i);
    button.classList.toggle('complete',i<step);
    if(step===i)button.setAttribute('aria-current','step');
    else button.removeAttribute('aria-current');
    button.querySelector('b').innerHTML=i<step?symbol('check'):String(i);
  }
  $('step1').title=step>1?'返回布置带，保留当前版本记录':'当前阶段';
  $('step2').title=step>2?'返回已确认的设备布局':step===2?'当前阶段':'确认布置带并摆放设备';
  $('step3').title=step>3?'返回管线，调整后可重新布置转角矮柜':step===3?'当前阶段':
    step<2?'请先摆放设备':modeChanged()?'请先应用冰箱设置':'选择管线位置';
  $('step4').title=step===4?'当前阶段':step===3?'保留当前管线，布置转角矮柜':'请先布置管线';
}
const opening=c=>Number(c.openingWidth.toFixed(2));
const mergeName=kind=>({sink:'水槽',cooktop:'灶台'})[kind];
function cornerRow(c){
  const details=[c.bandIds.join(' × '),c.partial?'局部交叠':'',mergeName(c.mergedWith)?'合并'+mergeName(c.mergedWith):''];
  return `<button class="choice corner" data-corner="${esc(c.id)}">
    <span class="key">${esc(c.id)}</span>
    <span class="corner-text">${esc(c.name)}<small>${esc(details.filter(Boolean).join(' · '))}</small></span>
    <span class="spacer"></span><strong>净开口 ${opening(c)} mm</strong>${icon('info')}</button>`;
}
function renderServices(p){
  const services=Object.entries(serviceNames).map(([key,name])=>{
    const entry=p.services.find(s=>s.type===key);
    return `<button class="choice service" data-service="${key}"><span class="swatch"></span>${name}
      <span class="spacer"></span><strong>${entry?esc(entry.location||'已有位置')+' · '+esc(serviceZone(entry)):'待核查'}</strong>${icon('info')}</button>`;
  }).join('');
  const route=p.services.find(s=>s.type==='waste')?.route;
  $('serviceNote').textContent=(route?.length?'蓝色点划线为排水路径，沿线不得放置灶台、电器或电器柜。':'')+'建议点位需现场复核。';
  if(!hasCorners()){
    $('choices').innerHTML=services;
    return;
  }
  const corners=p.cornerCabinets;
  $('choices').innerHTML=corners.map(cornerRow).join('')+
    `<details class="pipe-list"><summary>管线位置 · ${p.services.length} 处</summary>${services}</details>`;
  if(!corners.length)return;
  const reserved=corners.filter(c=>c.reservedServices?.length)
    .map(c=>`${c.id} 封板区需为${c.reservedServices.join('、')}留位。`);
  $('cornerNote').hidden=false;
  $('cornerNote').innerHTML=`<div><span>封板</span><span>柜门</span>独立柜净伸出 ≥ 300 mm</div>${esc(reserved.join(''))}`;
}
function render(){
  renderVariants();
  paint();
  const v=now(), p=plan(), items=hasItems(), selected=p?.bands||[];
  renderSteps();
  $('metrics').innerHTML=`<span>${icon('fit')}${room.area.toFixed(2)} m²</span><span>${icon('door')}${room.doors.length} 门</span><span>${icon('window')}${room.windows.length} 窗</span>`;
  $('summary').textContent=v.summary;
  const mine=v.showUser?`<p class="mine">${esc(v.user)}</p>`:'';
  const title=hasCorners()?`转角矮柜 · ${p.cornerCabinets.length} 个`:hasServices()?'管线位置示意':
    items?'设备布局'+(smallKitchen?(p.items.some(i=>i.type==='fridge')?' · 含冰箱':' · 无冰箱'):''):(p?.shape||'厨房')+'布置带';
  $('reply').innerHTML=`${mine}<div class="section-title">${esc(title)}<span class="source">${esc(sourceName(v))} · V${cursor+1}</span></div><p>${esc(v.reason)}</p>`;
  $('serviceNote').hidden=!hasServices();
  $('cornerNote').hidden=true;
  if(hasServices()){
    renderServices(p);
  }else if(items){
    $('choices').innerHTML=p.items.map(i=>`<button class="choice item" data-item="${i.type}">${icon(i.type)}${i.name}<span class="spacer"></span><strong>${i.band} 带 · ${mm(i.width)} mm</strong>${icon('info')}</button>`).join('');
  }else{
    $('choices').innerHTML=room.bands.map(b=>{
      const s=selected.find(x=>x.id===b.id);
      return `<button class="choice ${s?'on':''}" data-band="${b.id}" aria-pressed="${!!s}" title="${s?'取消选择':'加入方案'} ${b.id} 带">
        <span class="key">${b.id}</span>${b.side}侧墙面${b.hasWindow?'<span class="tag">临窗</span>':''}
        <span class="spacer"></span><strong>${mm(s?.length??b.length)} mm</strong><span class="tick">${s?symbol('check'):''}</span></button>`;
    }).join('');
  }
  $('warnings').innerHTML=[...new Set([...(p?.warnings||[]),...(v.warnings||[])])].map(esc).join('<br>');
  updateActions();
  controls();
  $('scroll').scrollTop=0;
  if(v.showUser) $('scroll').scrollTop=$('overview').offsetHeight+9;
}

async function ask(stage,text,showUser=false){
  if(busy||!room||!text.trim())return;
  const provider=$('provider').value;
  // A corner check may finish locally when there is no feasible junction.
  if(stage!=='corners'){
    if(!config.configured)return status('请先在服务端配置模型密钥。','error');
    if(!config.providers?.[provider])return status(routeLabel(provider)+' 不可用，请在输入框下方切换模型或线路。','error');
  }
  const start=Date.now();
  busy=true; controls();
  const current=decision(plan());
  const waiting=()=>{
    const label=stage==='corners'&&!config.providers?.[provider]?'几何校验':routeLabel(provider);
    status(`${label} · ${stageLabels[stage]}中 · ${Math.floor((Date.now()-start)/1000)} 秒`,'busy');
  };
  waiting(); poll=setInterval(waiting,1000);
  try{
    const data=await api('agent',{token,stage,provider,fridgeMode,feedback:text,...current,history:messages()});
    if(stage==='services')$('services').checked=true;
    if(stage==='corners')$('corners').checked=true;
    if($('prompt').value.trim()===text.trim())$('prompt').value='';
    store({...data,user:text,showUser});
  }catch(e){
    status(e.message,'error');
    if(showUser&&!$('prompt').value)$('prompt').value=text;
  }finally{clearInterval(poll);busy=false;controls()}
}
async function manual(bands,user){
  if(busy||!room)return;
  if(!bands.length)return notice('请至少保留一条布置带。');
  busy=true; controls();
  try {
    const {plan:p}=await api('plan',{token,bands,fridgeMode});
    const variants=now().variants, original=variants.find(v=>sameBands(p,v.plan));
    if(original)return store({...original,variants,user});
    const reason=`已选 ${p.bands.map(b=>b.id).join('、')} 带。可以继续点选墙面，或用文字调整布置带的长度和位置。`;
    store({source:'manual',plan:p,user,reason,summary:now().summary});
  }catch(e){notice(e.message)}finally{busy=false;controls()}
}
function toggle(id) {
  if(busy)return;
  if(hasItems())return notice('请先点击“选择布置带”返回上一步，再调整墙面。');
  const bands=decision(plan()).bands||[];
  const on=bands.some(b=>b.id===id);
  manual(on?bands.filter(b=>b.id!==id):[...bands,{id}],(on?'取消':'选中')+id+' 带');
}
function place(){
  const text=$('prompt').value.trim();
  const request=smallKitchen?'保持当前布置带，'+fridgeRequests[fridgeMode]:'保持当前布置带，摆放冰箱、水槽和灶台。优先水槽临窗，冰箱靠入口，灶台与冰箱至少留 300 mm。';
  ask('items',text||request,!!text);
}
$('step1').onclick=()=>manual(decision(plan()).bands,'返回布置带选择');
function previousStage(services){
  // Restore the preceding valid decision without an API call. A subsequent
  // edit will discard the dependent cabinets (and pipes if devices changed).
  for(let i=cursor-1;i>=0;i--){
    const p=versions[i].plan;
    if(!p?.items.length||Array.isArray(p.cornerCabinets))continue;
    if(Array.isArray(p.services)===services)return selectVersion(i);
  }
  // A saved example may only contain the final version.
  const {bands,items,shape,services:parts,serviceChoices}=plan();
  const base={bands,items,shape,warnings:[]};
  if(services)Object.assign(base,{services:parts,serviceChoices});
  const user=services?'返回管线布局':'返回设备布局';
  store({source:'manual',summary:now().summary,user,plan:base,reason:services?
    '已保留设备和管线位置。调整管线后可重新布置转角矮柜。':'已保留设备位置，调整后可重新布置管线。'});
}
$('step2').onclick=()=>hasServices()?previousStage(false):place();
function placeServices(){
  const text=$('prompt').value.trim();
  ask('services',text||servicePrompt,!!text);
}
function placeCorners(){
  const text=$('prompt').value.trim();
  ask('corners',text||cornerPrompt,!!text);
}
$('step3').onclick=()=>hasCorners()?previousStage(true):placeServices();
$('step4').onclick=placeCorners;
$('rearrange').onclick=()=>hasCorners()?previousStage(true):hasServices()?placeServices():place();
function generate(){
  const text=$('prompt').value.trim();
  ask('bands',text||first,!!text);
}
$('generate').onclick=generate;
$('next').onclick=()=>{
  if(!plan())return generate();
  if(!hasItems()||modeChanged())return place();
  if(hasServices())return placeCorners();
  placeServices();
};
$('suggest').onclick=e=>{
  const b=e.target.closest('button'); if(!b)return;
  $('prompt').value=b.textContent; controls(); $('prompt').focus();
};
$('prompt').oninput=controls;
$('prompt').onkeydown=e=>{
  if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){
    e.preventDefault(); if(!$('send').disabled)$('form').requestSubmit();
  }
};
$('form').onsubmit=e=>{
  e.preventDefault();
  ask(currentStage(),$('prompt').value.trim(),true);
};
$('undo').onclick=()=>selectVersion(cursor-1);
$('redo').onclick=()=>selectVersion(cursor+1);
document.addEventListener('keydown',e=>{
  if(e.key==='Escape')closeMenus();
  if(!(e.ctrlKey||e.metaKey)||['TEXTAREA','INPUT','SELECT'].includes(e.target.tagName)||$('modal').open)return;
  const key=e.key.toLowerCase();
  if(key==='z'||key==='y'){e.preventDefault(); selectVersion(cursor+(key==='y'||e.shiftKey?1:-1))}
});

function modal(title,content){
  $('modal').querySelector('h2').textContent=title;
  $('body').innerHTML=content;
  $('modal').showModal();
}
const details=rows=>'<dl>'+rows.map(([k,v])=>`<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')+'</dl>';
$('close').onclick=()=>$('modal').close();
$('modal').onclick=e=>{if(e.target===$('modal'))$('modal').close()};
$('model').onclick=()=>{
  if(!config)return;
  const provider=$('provider').value;
  const trace=now()?.source==='geometry'?null:now()?.trace;
  const attempts=trace?.attempts||[];
  const available=Object.keys(routeNames).filter(key=>config.providers?.[key]);
  const upcoming=details([
    ['模型',modelName(requestedModel(provider))],
    ['线路',routeNames[provider]+(config.providers?.[provider]?'':' · 未配置')],
    ...(provider==='astra'?[]:[['推理强度','Max · 已开启思考模式']]),
    ['可用选项',available.map(routeLabel).join('、')||'服务器未配置']
  ]);
  const recorded=details([
    ['来源',sourceName(now())],
    ...(trace?.provider?[['实际线路',routeNames[trace.provider]]]:[]),
    ...(trace?.requestedModel?[['请求模型',trace.requestedModel]]:[]),
    ...(trace?[['返回模型',trace.model],['本轮耗时',trace.seconds+' 秒'],['调用次数',attempts.length],
      ...attempts.filter(a=>a.requestId).map(a=>['请求 '+a.requestId,
        '建连 '+(a.connectSeconds??'—')+' 秒，合计 '+a.elapsedSeconds+' 秒'+(a.connectionAttempts>1?'，已重连一次':'')]),
      ['Token 总量',attempts.reduce((s,a)=>s+(a.tokens||0),0)||'未返回'],
      ...attempts.filter(a=>a.correction).map(a=>['校验反馈',a.correction])]:[])
  ]);
  modal('模型与调用信息','<h3>下一轮请求</h3>'+upcoming+
    '<h3>当前版本'+(now()?' · V'+(cursor+1):'')+'</h3>'+recorded+
    (now()?.source==='example'?'<p>此版本使用已保存的 DeepSeek 示例，载入时无需调用模型。</p>':'')+
    (now()?.source==='geometry'?'<p>此版本由本地几何校验生成，本轮未调用模型。</p>':'')+
    '<p>发起 AI 布局或提交反馈时，厨房几何摘要、设备尺寸和近期对话会发送至所选接口。更换模型会保留这些上下文。请求失败时不会自动切换线路，调用按服务商计费。</p>');
};
$('info').onclick=()=>{
  if(!room)return;
  const services=room.serviceLabels.filter(n=>!room.utilities.some(u=>u.name===n));
  modal('户型输入',details([
    ['文件',input.name],['数据来源',input.group||'本机导入'],
    ['轮廓尺寸',size(room.width,room.height)],['净面积',room.area.toFixed(2)+' m²'],
    ['门洞宽度',room.doors.map(d=>mm(d.width)+' mm').join('、')||'未检测到'],
    ['窗户宽度',room.windows.map(w=>mm(w.width)+' mm').join('、')||'未检测到'],
    ['布置带深度',room.bands[0]?.depth?room.bands[0].depth+' mm':'无可用墙段'],
    ['已定位管线',room.utilities.map(u=>u.name).join('、')||'未提供实测坐标'],
    ['仅有标签',services.join('、')||'无'],
    ...Object.entries({sink:'水槽',cooktop:'灶台',fridge:'冰箱',corner:'转角矮柜'}).filter(([k])=>room.preferences[k])
      .map(([k,label])=>{
        const v=room.preferences[k];
        return [label,v.width&&v.depth?size(v.width,v.depth):'未提供完整尺寸'];
      })
  ])+'<p>尺寸按厨房地面轮廓计算。图面向右为 +x，向上为 +z，门洞向内预留 800 mm。</p><div class="note">本图用于布局讨论。未定位的烟道、给排水、燃气和设备安装条件需现场核对。</div>');
};
function itemInfo(id) {
  const i=plan()?.items.find(x=>x.type===id);
  if(!i)return;
  const b=room.bands.find(b=>b.id===i.band);
  modal(i.name+'位置',details([['所在墙面',i.band+' 带 · '+b.side+'侧墙面'],['预留尺寸',size(i.width,i.depth)],
    ['起始偏移',mm(i.offset)+' mm'],['基准点',('上下'.includes(b.side)?'从左向右':'从上向下')+'，按原始带起点计算'],
    ['贴墙起点',i.polygon[0].map(mm).join(' / ')+' mm（x / z）']])+'<p>可在输入框中描述希望移动的方向、距离或目标墙面。</p>');
}
function serviceInfo(key) {
  const s=(plan()?.services||room.fixedServices||[]).find(part=>part.type===key);
  if(!s)return modal(serviceNames[key],'<p>当前布局未能安排此点位，请查看管线提示或返回上一步调整设备。</p>');
  const measured=s.fixed!==false;
  const route=s.route||[];
  const rows=[
    ['来源',measured?'原图已有点位 · 位置锁定':hasCorners()?'沿用上一步的管线布局':sourceName(now())+' 建议点位'],
    ['位置',s.location||'原图位置'],
    ['中心坐标',`x = ${mm(s.point[0])} mm，z = ${mm(s.point[1])} mm`]
  ];
  if(s.zone)rows.push(['布置区域',serviceZone(s)]);
  if(s.zone==='recess')rows.push(['所在空间',key==='flue'?'厨房轮廓外的凹口，室内不再放烟道':'厨房轮廓外的凹口']);
  if(s.polygon?.length&&s.width&&s.depth) rows.push(['平面占位',size(s.width,s.depth)]);
  if(Number.isFinite(s.cooktopGap))rows.push(['距灶台边缘','约 '+mm(s.cooktopGap)+' mm']);
  if(key==='waste'){
    const distance=route.reduce((total,p,i)=>i?total+Math.hypot(p[0]-route[i-1][0],p[1]-route[i-1][1]):0,0);
    rows.push(['沿墙路径',route.length?'水槽至立管，约 '+mm(distance)+' mm':'尚未确认']);
      rows.push(['路径校验',route.length?'已避开图中已定位的灶台、电器和电器柜':
        hasServices()?'未找到可用路径，请检查设备布局':'布置管线时检查灶台、电器和电器柜']);
      if(room.unlocatedApplianceCabinet)rows.push(['电器柜','存在未定位标签，需预留路径并复核']);
  }
  modal(serviceNames[key],details(rows)+'<p>建议点位按平面占位绘制，实际管径、设备安装条件和管线走向需现场核实。</p>');
}
function cornerInfo(id){
  const c=plan()?.cornerCabinets?.find(item=>item.id===id);
  if(!c)return;
  const rows=[
    ['相交布置带',c.bandIds.join(' × ')+(c.partial?' · 局部交叠':'')],
    ['交叠尺寸',c.junctionSize.map(v=>Number(v.toFixed(2))).join(' × ')+' mm'],
    ['柜体所在侧',c.band+' 带 · '+(c.panel==='left'?'左封板':'右封板')],
    ['宽 × 深 × 高',[c.width,c.depth,c.height].map(mm).join(' × ')+' mm'],
    ['封板宽度',Number(c.panelWidth.toFixed(2))+' mm'],
    ...(c.mergedWith?[['合并前净伸出',c.extensionBeforeMerge+' mm（不足 300 mm）']]:[]),
    [c.mergedWith?'合并后净开口':'净伸出',opening(c)+' mm'],
    ['柜体形式',c.mergedWith?'与'+mergeName(c.mergedWith)+'合并':'独立转角矮柜'],
    ...(c.bimcode?[['BIM 编码',c.bimcode]]:[])
  ];
  const reserved=c.reservedServices?.length?`<div class="note">请在封板区为${esc(c.reservedServices.join('、'))}预留空间。</div>`:'';
  modal(c.id+' · '+c.name,details(rows)+
    '<p>站在厨房内面向柜门判断左右。棕色标示封板，绿色标示柜门。</p>'+reserved);
}
$('choices').onclick=e=>{
  const b=e.target.closest('button'); if(!b)return;
  if(b.dataset.corner)return cornerInfo(b.dataset.corner);
  if(b.dataset.service)return serviceInfo(b.dataset.service);
  b.dataset.item?itemInfo(b.dataset.item):toggle(b.dataset.band);
};
$('history').onclick=()=>{
  modal('版本记录','<p>点击版本可恢复对应图纸。继续修改会从该版本重新生成。</p>'+
    versions.map((v,i)=>`<button data-index="${i}" class="record ${i===cursor?'active':''}">
      V${i+1}　${v.plan?.cornerCabinets?'转角矮柜':v.plan?.services?'管线示意':v.plan?.items.length?'设备布局':esc(v.plan?.shape||'未选墙面')} · ${esc(sourceName(v))}${v.trace?.provider?' · '+esc(routeNames[v.trace.provider]):''}${i===cursor?'　当前版本':''}
      <span>${esc(v.user||'载入户型')}</span><em>${esc(v.reason)}</em></button>`).reverse().join(''));
  all('[data-index]').forEach(el=>el.onclick=()=>selectVersion(Number(el.dataset.index)));
};
const cornerExamples=[
  {code:'3459cd39',number:570,title:'570 左上小阴角'},
  {code:'df37bb68',number:620,title:'620 左下小阴角'},
  {code:'double-recess',title:'双阴角 · 整墙门洞'}
];
function sampleByCode(code){
  if(!code)return;
  const example=cornerExamples.find(s=>s.code===code);
  if(example&&!example.number)return {id:code,title:example.title,name:code+'.json',group:'合成测试户型'};
  const match=samples.find(s=>s.id===code||s.name.toLowerCase().includes(code));
  if(!match&&example)return samples.find(s=>s.group==='all1'&&s.name===`InGeminiData_${example.number}.json`);
  return match;
}
$('switch').onclick=()=>{
  const cornerLinks=cornerExamples.filter(e=>sampleByCode(e.code)).map(e=>
    `<a href="?sample=${e.code}&amp;view=corners" target="_blank" rel="noopener" title="在新标签页查看转角矮柜">${e.title} ↗</a>`).join('');
  modal('切换厨房户型',`<div class="search"><input id="filter" placeholder="搜索文件名、尺寸或面积" aria-label="搜索户型"><select id="batch" aria-label="批次"><option value="">所有批次</option>${
    [...new Set(samples.map(x=>x.group))].map(g=>`<option>${esc(g)}</option>`).join('')
  }</select></div><div class="sample-links"><small id="found"></small>
    ${cornerLinks}</div>
    <div class="results" id="results"></div>
    <p>切换户型会开启新会话，请先导出需要保留的方案。</p>`);
  function filter(){
    const q=$('filter').value.trim().toLowerCase();
    const list=samples.filter(x=>(!$('batch').value||x.group===$('batch').value)&&
      [x.name,x.group,x.title,x.area,x.width,x.height].join(' ').toLowerCase().includes(q));
    $('found').textContent=`共 ${list.length} 份厨房输入`;
    $('results').innerHTML=list.map(x=>`<button class="record ${x.id===input?.id?'active':''}" data-sample="${x.id}">${x.title}　${x.area.toFixed(2)} m²　${size(x.width,x.height)}
      <span>${esc(x.group)} / ${esc(x.name)}</span></button>`).join('');
    $('results').scrollTop=0;
  }
  filter(); $('filter').oninput=filter; $('batch').onchange=filter;
  $('results').onclick=e=>{
    const id=e.target.closest('button')?.dataset.sample;
    if(id)load(samples.find(s=>s.id===id));
  };
  $('filter').focus();
};
$('roomIndex').onchange=()=>load(input,Number($('roomIndex').value));
$('import').onclick=()=>$('file').click();
$('file').onchange=async()=>{
  const file=$('file').files[0];
  if(!file)return;
  $('file').value='';
  if(file.size>15*1024*1024)return notice('请选择不超过 15 MB 的厨房 JSON 文件。');
  try{
    const raw=JSON.parse((await file.text()).replace(/^\uFEFF/,''));
    await load({raw,name:file.name,title:file.name.replace(/\.json$/i,'')});
  }catch{notice('文件无法解析，请选择有效的 UTF-8 厨房 JSON。')}
};

function closeMenus(){all('.menu').forEach(m=>m.hidden=true)}
document.addEventListener('click',e=>{
  const menu=e.target.closest('.drop')?.querySelector('.menu');
  const open=menu?.hidden; closeMenus();
  if(menu&&open)menu.hidden=false;
});
$('layerMenu').onclick=e=>e.stopPropagation();
$('layerMenu').onchange=paint;
function setProjection(id){
  view.iso=id==='iso';
  $('planLegend').hidden=view.iso;
  $('cameraTools').hidden=!view.iso;
  for(const k of ['flat','iso']){
    $(k).setAttribute('aria-pressed',id===k);
    $(k).classList.toggle('active',id===k);
  }
  fit();
}
for(const id of ['flat','iso']) $(id).onclick=()=>setProjection(id);
function resetView(){
  Object.assign(view,homeView);
  fit();
}
function turn(dx,dy){
  Object.assign(view,orbit(view.azimuth-dx,view.elevation+dy));
  paint();
}
$('homeView').onclick=resetView;
$('turnLeft').onclick=()=>turn(-45,0);
$('turnRight').onclick=()=>turn(45,0);
canvas.onkeydown=e=>{
  if(!view.iso||e.altKey||e.ctrlKey||e.metaKey)return;
  const delta={ArrowLeft:[-10,0],ArrowRight:[10,0],ArrowUp:[0,5],ArrowDown:[0,-5]}[e.key];
  if(delta)turn(...delta);
  else if(e.key==='Home')resetView();
  else return;
  e.preventDefault();
};
function scaleBy(factor,dx=0,dy=0) {
  const z=Math.min(4,Math.max(.45,view.zoom*factor));
  view.x=dx+(view.x-dx)*z/view.zoom;
  view.y=dy+(view.y-dy)*z/view.zoom;
  view.zoom=z; paint();
}
$('plus').onclick=()=>scaleBy(1.15);
$('minus').onclick=()=>scaleBy(1/1.15);
$('fit').onclick=$('zoom').onclick=fit;
canvas.addEventListener('wheel',e=>{
  if(e.ctrlKey)return;
  e.preventDefault();
  const r=canvas.getBoundingClientRect();
  scaleBy(e.deltaY<0?1.1:1/1.1,e.clientX-r.left-r.width/2,e.clientY-r.top-r.height/2);
},{passive:false});
let drag=null, frame=0;
function queuePaint(){
  if(!frame)frame=requestAnimationFrame(()=>{frame=0;paint()});
}
function highlight(id,attr='band') {
  all('.highlight').forEach(el=>el.classList.remove('highlight'));
  all('.selected-hover').forEach(el=>el.classList.remove('selected-hover'));
  if(!id)return;
  all('[data-'+attr+']').forEach(el=>{
    if(el.dataset[attr]===id)el.classList.add(el.closest('#choices')?'selected-hover':'highlight');
  });
}
function markTarget(target){
  const corner=target.closest('[data-corner]')?.dataset.corner;
  if(corner)return highlight(corner,'corner');
  highlight(target.closest('[data-band]')?.dataset.band);
}
$('choices').onpointerover=e=>markTarget(e.target);
$('choices').onpointerleave=()=>highlight();
canvas.onpointerdown=e=>{
  if(drag||!room||(e.button!==0&&!(view.iso&&e.button===1)))return;
  if(e.button===1)e.preventDefault();
  drag={id:e.pointerId,x:e.clientX,y:e.clientY,sx:view.x,sy:view.y,
    rotate:view.iso&&!e.shiftKey&&e.button===0,azimuth:view.azimuth,elevation:view.elevation,
    sensitivity:180/Math.min(540,Math.max(260,canvas.clientWidth*.75)),
    service:e.target.closest('[data-service]')?.dataset.service,
    corner:e.target.closest('[data-corner]')?.dataset.corner,
    band:e.target.closest('[data-band]')?.dataset.band,item:e.target.closest('[data-item]')?.dataset.item};
  canvas.setPointerCapture(e.pointerId);
  $('hover').hidden=true;
};
canvas.onpointermove=e=>{
  if(drag) {
    if(e.pointerId!==drag.id)return;
    const dx=e.clientX-drag.x, dy=e.clientY-drag.y;
    if(drag.moved||Math.hypot(dx,dy)>4){
      drag.moved=true;
      canvas.classList.add('dragging');
      if(drag.rotate){
        Object.assign(view,orbit(drag.azimuth-dx*drag.sensitivity,drag.elevation+dy*drag.sensitivity*.65));
      }else{
        view.x=drag.sx+dx; view.y=drag.sy+dy;
      }
      queuePaint();
    }
    return;
  }
  markTarget(e.target);
  $('hover').hidden=true;
  if(e.pointerType==='touch')return;
  const cId=e.target.closest('[data-corner]')?.dataset.corner;
  const cabinet=plan()?.cornerCabinets?.find(c=>c.id===cId);
  const r=canvas.getBoundingClientRect();
  const el=$('hover');
  if(cabinet){
    el.textContent=`${cabinet.id} · ${cabinet.name} · 净开口 ${opening(cabinet)} mm`;
  }else{
    const id=e.target.closest('[data-band]')?.dataset.band;
    const original=room?.bands.find(b=>b.id===id);
    if(!original||hasItems())return;
    const chosen=plan()?.bands.find(b=>b.id===id);
    el.textContent=`${id} 带 · ${size(chosen?.length??original.length,original.depth)} · 点击${chosen?'取消':'选用'}`;
  }
  el.hidden=false;
  el.style.left=Math.max(8,Math.min(e.clientX-r.left+13,r.width-el.offsetWidth-8))+'px';
  el.style.top=Math.max(8,e.clientY-r.top-45)+'px';
};
canvas.onpointerleave=()=>{highlight();$('hover').hidden=true};
function endDrag(e){
  if(!drag||e.pointerId!==drag.id)return;
  const target=drag;
  drag=null;
  canvas.classList.remove('dragging');
  if(target.moved){
    cancelAnimationFrame(frame);
    frame=0;
    paint();
  }else if(e.type==='pointerup'&&e.button===0){
    if(target.service)serviceInfo(target.service);
    else if(target.corner)cornerInfo(target.corner);
    else if(target.item)itemInfo(target.item);
    else if(target.band)toggle(target.band);
  }
}
canvas.onpointerup=canvas.onpointercancel=canvas.onlostpointercapture=endDrag;

function download(blob,ext){
  const url=URL.createObjectURL(blob), a=document.createElement('a');
  a.href=url; a.download=`${input.title}-V${cursor+1}.${ext}`;
  a.click(); setTimeout(()=>URL.revokeObjectURL(url),10000);
}
$('json').onclick=()=>{
  const {variants,...result}=now();
  const output={schema:'kitchen-layout/1',unit:'mm',axis:['x','z'],room,
    version:cursor+1,result,messages:messages()};
  download(new Blob([JSON.stringify(output,null,2)],{type:'application/json'}),'json');
};
function sheet() {
  const content=draw(room,plan(),{...view,zoom:1,x:0,y:0},1300,1050);
  return new Blob([content.replace('<defs>','<rect width="100%" height="100%" fill="white"/><defs>')],{type:'image/svg+xml;charset=utf-8'});
}
$('svg').onclick=()=>download(sheet(),'svg');
$('png').onclick=async()=>{
  const url=URL.createObjectURL(sheet()), img=new Image();
  try{
    img.src=url; await img.decode();
    const c=document.createElement('canvas'); c.width=2600;c.height=2100;
    c.getContext('2d').drawImage(img,0,0,c.width,c.height);
    c.toBlob(blob=>blob?download(blob,'png'):notice('图片导出失败，请尝试 SVG。'));
  }catch{ notice('图片导出失败，请尝试 SVG。') }
  finally{URL.revokeObjectURL(url)}
};

async function init(){
  controls();
  try{
    config=await api('catalog');
    configureProvider();
    samples=config.samples.map((s,i)=>({...s,title:`示例厨房 ${String(i+1).padStart(3,'0')}`}));
    const params=new URLSearchParams(location.search);
    const code=params.get('sample')?.toLowerCase();
    const target=sampleByCode(code);
    const stage=params.get('view');
    if(params.get('iso')==='1')setProjection('iso');
    await load(target||samples[0],0,!!target&&(['corners','services'].includes(stage)?stage:stage==='items'));
  }catch{
    $('loading').textContent='无法读取厨房目录，请检查本地服务后刷新。';
  }
}
init();
