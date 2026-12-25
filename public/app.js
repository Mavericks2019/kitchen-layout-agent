import { draw } from './drawing.js';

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
const names={example:'AI 示例',preview:'本地预览',ai:'DeepSeek',manual:'手动调整',local:'本地试放'};
const first='先分析厨房，选出一组合理的布置带，暂不摆放设备。';
const routeNames={official:'官方直连',relay:'中转站'};
function configureProvider(){
  const select=$('provider');
  const enabled=config.providers||{};
  for(const option of select.options){
    option.disabled=!enabled[option.value];
    option.title=option.disabled?'服务端尚未配置此线路':'';
  }
  let saved;
  try{saved=localStorage.getItem('kitchen.provider')}catch{/* Browser storage is optional. */}
  select.value=[saved,config.defaultProvider,'official'].find(key=>Object.hasOwn(routeNames,key));
  if(!enabled[select.value]&&config.configured){
    notice(routeNames[select.value]+'未配置，请手动选择可用线路。');
  }
  select.onchange=()=>{
    try{localStorage.setItem('kitchen.provider',select.value)}catch{/* Keep this tab's selection. */}
    status();
    notice('下次请求使用'+routeNames[select.value]+'，当前方案已保留。');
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
const view={x:0,y:0,zoom:1,iso:false};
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
  $('step2').disabled=busy||hasItems()||!plan()?.bands.length;
  $('next').disabled=busy||!room?.bands.length;
}
async function api(path,data){
  const res=await fetch('/api/'+path,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{});
  const value=await res.json();
  if(!res.ok) throw new Error(value.error||'请求失败');
  return value;
}
function paint(){
  if(!room) return;
  for(const id of ['dims','labels','candidates','clearance'])view[id]=$(id).checked;
  canvas.innerHTML=draw(room,plan(),view,canvas.clientWidth,canvas.clientHeight);
  $('zoom').textContent=Math.round(view.zoom*100)+'%';
  $('hover').hidden=true;
}
function fit(){ Object.assign(view,{x:0,y:0,zoom:1}); paint(); }
new ResizeObserver(paint).observe(canvas);
function decision(p) {
  if(!p)return {};
  return {bands:p.bands.map(({id,start,end})=>({id,start,end})),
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
      versions=data.example;
      cursor=versions.length-1;
      fridgeMode=now().fridgeMode||'auto';
      status(); render();
    }else store({...data.result,user:data.result.source==='example'?first:''});
    fit();
  } catch(e) {
    notice(e.message);
    if(!room) status(e.message,'error');
    else $('roomIndex').value=room.roomIndex;
  } finally {
    busy=false; controls(); $('loading').hidden=true;
  }
}
function store(entry) {
  versions.splice(cursor+1);
  versions.push({fridgeMode,...entry});
  cursor=versions.length-1;
  status(); render();
}
function selectVersion(i) {
  if(busy||i<0||i>=versions.length)return;
  cursor=i; fridgeMode=now().fridgeMode||'auto'; $('modal').close(); status(); render();
}
function updateFridge(){
  all('[data-fridge]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.fridge===fridgeMode)));
  const hasFridge=plan()?.items.some(i=>i.type==='fridge');
  const changed=hasItems()&&fridgeMode!==(now().fridgeMode||'auto');
  $('next').innerHTML=now().source==='preview'?icon('star')+'让 DeepSeek 选择布置带':
    hasItems()?(changed?'按新设置摆放设备':'重新摆放设备')+icon('redo'):'确认布置带，摆放设备'+icon('arrow');
  const tip=fridgeMode==='omit'||(!hasFridge&&fridgeMode==='auto')?'灶台远离门口':'冰箱靠入口';
  const arr=hasItems()?['水槽靠窗',tip,'加大备餐区']:[plan()?.shape==='L 型'?'改成 U 型':'改成 L 型','只选最长边','门边多留空间'];
  $('suggest').innerHTML=arr.map(s=>`<button>${s}</button>`).join('');
  $('prompt').placeholder=hasItems()?(smallKitchen?'描述调整要求，例如“水槽往窗边移”':'描述调整要求，例如“把冰箱移到入口附近”'):'说说你想怎么调整布置带…';
}
all('[data-fridge]').forEach(b=>b.onclick=()=>{
  if(busy||!smallKitchen)return;
  fridgeMode=b.dataset.fridge;
  updateFridge();
  notice((hasItems()?'下次摆放时生效。':'')+fridgeRequests[fridgeMode]);
});
function render(){
  paint();
  const v=now(), p=plan(), items=hasItems(), selected=p?.bands||[];
  $('step1').classList.toggle('selected',!items);
  $('step2').classList.toggle('selected',items);
  $('step1').querySelector('b').innerHTML=items?symbol('check'):'1';
  $('step1').title=items?'返回布置带，保留当前版本记录':'当前阶段';
  $('step2').title=items?'当前阶段':'确认布置带并由 DeepSeek 摆放设备';
  $('metrics').innerHTML=`<span>${icon('fit')}${room.area.toFixed(2)} m²</span><span>${icon('door')}${room.doors.length} 门</span><span>${icon('window')}${room.windows.length} 窗</span>`;
  $('summary').textContent=v.summary;
  const mine=v.showUser?`<p class="mine">${esc(v.user)}</p>`:'';
  const title=items?'设备布局'+(smallKitchen?(p.items.some(i=>i.type==='fridge')?' · 含冰箱':' · 无冰箱'):''):(p?.shape||'厨房')+'布置带';
  $('reply').innerHTML=`${mine}<div class="section-title">${title}<span class="source">${names[v.source]} · V${cursor+1}</span></div><p>${esc(v.reason)}</p>`;
  if(items){
    $('choices').innerHTML=p.items.map(i=>`<button class="choice item" data-item="${i.type}">${icon(i.type)}${i.name}<span class="spacer"></span><strong>${i.band} 带 · ${mm(i.width)} mm</strong>${icon('info')}</button>`).join('');
  }else{
    $('choices').innerHTML=room.bands.map(b=>{
      const s=selected.find(x=>x.id===b.id);
      return `<button class="choice ${s?'on':''}" data-band="${b.id}" aria-pressed="${!!s}" title="${s?'取消选择':'加入方案'} ${b.id} 带">
        <span class="key">${b.id}</span>${b.side}侧墙面${b.hasWindow?'<span class="tag">临窗</span>':''}
        <span class="spacer"></span><strong>${mm(s?.length??b.length)} mm</strong><span class="tick">${s?symbol('check'):''}</span></button>`;
    }).join('');
  }
  $('warnings').innerHTML=(p?.warnings||[]).map(esc).join('<br>');
  updateFridge();
  $('local').hidden=!p?.bands.length||(!smallKitchen&&(items||!!config.configured));
  controls();
  $('scroll').scrollTop=0;
  if(v.showUser) $('scroll').scrollTop=$('overview').offsetHeight+9;
}

async function ask(stage,text,showUser=false){
  if(busy||!room||!text.trim())return;
  const provider=$('provider').value;
  if(!config.configured)return status('请先在服务端配置密钥，或使用本地规则试放。','error');
  if(!config.providers?.[provider])return status('当前线路不可用，请在输入框下方选择其他线路。','error');
  const start=Date.now();
  busy=true; controls();
  const current=decision(plan());
  const waiting=()=>{
    status(`${routeNames[provider]} · 正在${stage==='bands'?'推理布置带':'摆放设备'} · ${Math.floor((Date.now()-start)/1000)} 秒`,'busy');
  };
  waiting(); poll=setInterval(waiting,1000);
  try{
    const data=await api('agent',{token,stage,provider,fridgeMode,feedback:text,...current,history:messages()});
    if($('prompt').value.trim()===text.trim())$('prompt').value='';
    store({...data,user:text,showUser});
  }catch(e){
    status(e.message,'error');
    if(stage==='items'&&!hasItems())$('local').hidden=false;
    if(showUser&&!$('prompt').value)$('prompt').value=text;
  }finally{clearInterval(poll);busy=false;controls()}
}
async function manual(bands,user,localItems=false){
  if(busy||!room)return;
  if(!bands.length)return notice('请至少保留一条布置带。');
  busy=true; controls();
  try {
    const {plan:p}=await api('plan',{token,bands,localItems,fridgeMode});
    const message=p.items.some(i=>i.type==='fridge')?'已按本地规则摆放冰箱、水槽和灶台。':
      fridgeMode==='omit'?'按你的选择省略冰箱，保留水槽和灶台。':'空间有限，优先布置水槽和灶台，未放置冰箱。';
    const reason=localItems?message+'可继续用文字请 DeepSeek 调整。':
       `已选 ${p.bands.map(b=>b.id).join('、')} 带。可以继续点选墙面，或用文字调整布置带的长度和位置。`;
    store({source:localItems?'local':'manual',plan:p,user,reason,summary:now().summary});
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
$('step2').onclick=place;
$('next').onclick=()=>{
  const value=$('prompt').value.trim();
  if(now().source==='preview')ask('bands',value||first,!!value);
  else if(hasItems())ask('items',value||('保持布置带，重新摆放设备。'+(smallKitchen?fridgeRequests[fridgeMode]:'')),!!value);
  else place();
};
$('local').onclick=()=>manual(decision(plan()).bands,'用本地规则试放设备。'+(smallKitchen?fridgeRequests[fridgeMode]:''),true);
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
  ask(hasItems()?'items':'bands',$('prompt').value.trim(),true);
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
  const trace=now()?.trace;
  modal('模型与调用信息',details([
    ['当前模型',config.model],['推理强度','max · 已开启思考模式'],
    ['下一轮线路',routeNames[$('provider').value]],
    ['可用线路',Object.keys(config.providers||{}).filter(k=>config.providers[k]).map(k=>routeNames[k]).join('、')||'本地 .env 未配置'],
    ['本轮来源',names[now()?.source]||'尚未生成'],
    ...(trace?.provider?[['实际线路',routeNames[trace.provider]]]:[]),
    ...(trace?[['返回模型',trace.model],['本轮耗时',trace.seconds+' 秒'],['调用次数',trace.attempts.length],
      ...trace.attempts.filter(a=>a.requestId).map(a=>['请求 '+a.requestId,
        '建连 '+(a.connectSeconds??'—')+' 秒，合计 '+a.elapsedSeconds+' 秒'+(a.connectionAttempts>1?'，已重连一次':'')]),
      ['Token 总量',trace.attempts.reduce((s,a)=>s+(a.tokens||0),0)||'未返回'],
      ...trace.attempts.filter(a=>a.correction).map(a=>['校验反馈',a.correction])]:[])
  ])+'<p>只有发起 AI 布局或提交反馈时，才会向所选接口发送厨房几何摘要、设备尺寸和近期对话。两条线路的密钥独立，失败时不会自动切换。调用按服务商计费。</p><p>默认示例使用已保存的模型回复。</p>');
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
    ...Object.entries(room.preferences).map(([k,v])=>[{sink:'水槽',cooktop:'灶台',fridge:'冰箱'}[k],v.width&&v.depth?size(v.width,v.depth):'未提供完整尺寸'])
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
$('choices').onclick=e=>{
  const b=e.target.closest('button'); if(!b)return;
  b.dataset.item?itemInfo(b.dataset.item):toggle(b.dataset.band);
};
$('history').onclick=()=>{
  modal('版本记录','<p>点击版本可恢复对应图纸。继续修改会从该版本重新生成。</p>'+
    versions.map((v,i)=>`<button data-index="${i}" class="record ${i===cursor?'active':''}">
      V${i+1}　${esc(v.plan?.shape)} · ${names[v.source]}${i===cursor?'　当前版本':''}
      <span>${esc(v.user||'载入户型')}</span><em>${esc(v.reason)}</em></button>`).reverse().join(''));
  all('[data-index]').forEach(el=>el.onclick=()=>selectVersion(Number(el.dataset.index)));
};
$('switch').onclick=()=>{
  modal('切换厨房户型',`<div class="search"><input id="filter" placeholder="搜索文件名、尺寸或面积" aria-label="搜索户型"><select id="batch" aria-label="批次"><option value="">所有批次</option>${
    [...new Set(samples.map(x=>x.group))].map(g=>`<option>${esc(g)}</option>`).join('')
  }</select></div><small id="found"></small><div class="results" id="results"></div>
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
for(const id of ['flat','iso']) $(id).onclick=()=>{
  view.iso=id==='iso';
  for(const k of ['flat','iso']){
    $(k).setAttribute('aria-pressed',id===k);
    $(k).classList.toggle('active',id===k);
  }
  fit();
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
let drag=null;
function highlight(id) {
  all('.highlight').forEach(el=>el.classList.remove('highlight'));
  all('.selected-hover').forEach(el=>el.classList.remove('selected-hover'));
  if(!id)return;
  all('[data-band]').forEach(el=>{
    if(el.dataset.band===id)el.classList.add(el.closest('#choices')?'selected-hover':'highlight');
  });
}
$('choices').onpointerover=e=>highlight(e.target.closest('[data-band]')?.dataset.band);
$('choices').onpointerleave=()=>highlight();
canvas.onpointerdown=e=>{
  if(e.button!==0||!room)return;
  drag={x:e.clientX,y:e.clientY,sx:view.x,sy:view.y,
    band:e.target.closest('[data-band]')?.dataset.band,item:e.target.closest('[data-item]')?.dataset.item};
  canvas.setPointerCapture(e.pointerId);
  $('hover').hidden=true;
};
canvas.onpointermove=e=>{
  if(drag) {
    const dx=e.clientX-drag.x, dy=e.clientY-drag.y;
    if(drag.moved||Math.hypot(dx,dy)>4){
      drag.moved=true;
      canvas.classList.add('dragging');
      view.x=drag.sx+dx; view.y=drag.sy+dy; paint();
    }
    return;
  }
  const id=e.target.closest('[data-band]')?.dataset.band;
  const original=room?.bands.find(b=>b.id===id);
  highlight(id); $('hover').hidden=true;
  if(!original||e.pointerType==='touch'||hasItems())return;
  const chosen=plan()?.bands.find(b=>b.id===id);
  const r=canvas.getBoundingClientRect();
  const el=$('hover');
  el.textContent=`${id} 带 · ${size(chosen?.length??original.length,original.depth)} · 点击${chosen?'取消':'选用'}`;
  el.hidden=false;
  el.style.left=Math.min(e.clientX-r.left+13,r.width-el.offsetWidth-8)+'px';
  el.style.top=Math.max(8,e.clientY-r.top-45)+'px';
};
canvas.onpointerleave=()=>{highlight();$('hover').hidden=true};
canvas.onpointerup=()=>{
  if(drag&&!drag.moved){
    if(drag.item)itemInfo(drag.item);
    else if(drag.band)toggle(drag.band);
  }
  drag=null; canvas.classList.remove('dragging');
};
canvas.onpointercancel=()=>{drag=null;canvas.classList.remove('dragging')};

function download(blob,ext){
  const url=URL.createObjectURL(blob), a=document.createElement('a');
  a.href=url; a.download=`${input.title}-V${cursor+1}.${ext}`;
  a.click(); setTimeout(()=>URL.revokeObjectURL(url),10000);
}
$('json').onclick=()=>{
  const output={schema:'kitchen-layout/1',unit:'mm',axis:['x','z'],room,
    version:cursor+1,result:now(),messages:messages()};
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
    $('model').classList.toggle('offline',!config.configured);
    $('model').querySelector('span').textContent=config.model==='deepseek-flash'?'DeepSeek Flash · Max':config.model+' · Max';
    samples=config.samples.map((s,i)=>({...s,title:`示例厨房 ${String(i+1).padStart(3,'0')}`}));
    const params=new URLSearchParams(location.search);
    const code=params.get('sample')?.toLowerCase();
    const target=code&&samples.find(s=>s.id===code||s.name.toLowerCase().includes(code));
    await load(target||samples[0],0,!!target&&params.get('view')==='items');
  }catch{
    $('loading').textContent='无法读取厨房目录，请检查本地服务后刷新。';
  }
}
init();
