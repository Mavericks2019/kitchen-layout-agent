// SVG in screen coordinates. The model, engine and exported plan stay in x,z millimetres.
const midpoint = (p,q) => [(p[0]+q[0])/2,(p[1]+q[1])/2];
const vector = (p,q) => [q[0]-p[0],q[1]-p[1]];
const length = ([x,y]) => Math.hypot(x,y);
const add = (p,v,t=1) => [p[0]+t*v[0],p[1]+t*v[1]];
const unit = v => v.map(x=>x/(length(v)||1));
const clamp = (x,lo,hi) => Math.min(hi,Math.max(lo,x));
const center = points => points.reduce((s,p)=>add(s,p,1/points.length),[0,0]);
const pt = p => p.map(n=>n.toFixed(2)).join(',');
const mm = n => Math.round(n).toLocaleString('en-US');
const polygon = (points,fill,stroke='none',w=1,extra='') =>
  `<polygon points="${points.map(pt).join(' ')}" fill="${fill}" stroke="${stroke}" stroke-width="${w}" ${extra}/>`;
const line = (p,q,color,w=1,extra='') =>
  `<path d="M${pt(p)}L${pt(q)}" fill="none" stroke="${color}" stroke-width="${w}" ${extra}/>`;
const txt = ([x,y],str,font=13,color='#475954',weight=500,extra='') =>
  `<text x="${x}" y="${y}" text-anchor="middle" dominant-baseline="central" fill="${color}" font-weight="${weight}" font-size="${font}" ${extra}>${str}</text>`;
const chip = ([x,y],w,h,fill,r,stroke='none') =>
  `<rect x="${x-w/2}" y="${y-h/2}" width="${w}" height="${h}" rx="${r}" fill="${fill}" stroke="${stroke}"/>`;

function dimension(a,b,v,offset,n,size) {
  const p=add(a,v,offset), q=add(b,v,offset);
  const axis=unit(vector(a,b)), mid=midpoint(p,q);
  const color='#778982', label=mm(n);
  const gap=(label.length*size*.61+14)/2;
  let ret='';
  for (const [base,tip] of [[a,p],[b,q]]) {
    ret+=line(add(base,v,offset*.42),add(tip,v,7),'#a5b1ac');
    const slash=add(axis,v,-1);
    ret+=line(add(tip,slash,-3.6),add(tip,slash,3.6),color,1.5);
  }
  ret+=line(p,add(mid,axis,-gap),color)+line(add(mid,axis,gap),q,color);
  const angle=Math.atan2(axis[1],axis[0])*180/Math.PI;
  return ret+txt(mid,label,size,'#53645e',550,`transform="rotate(${angle} ${mid[0]} ${mid[1]})"`);
}

function cabinetSides(points,project,z,tall=false) {
  const base=points.map(p=>project(p)), top=points.map(p=>project(p,z));
  let result='';
  const winding=base.reduce((a,[x,y],i)=>a+x*base[(i+1)%4][1]-y*base[(i+1)%4][0],0);
  for(let i=0; i<4; i++){
    const j=(i+1)%4;
    if((base[j][0]-base[i][0])*winding>=0) continue;
    const foot=add(base[i],vector(base[i],top[i]),.1);
    const end=add(base[j],vector(base[j],top[j]),.1);
    const side=base[i][1]>base[j][1];
    const fill=tall?(side?'#bdcacc':'#dbe5e6'):(side?'#85b69f':'#a6d5bb');
    result+=polygon([base[i],base[j],top[j],top[i]],'#65877c','#58766c',.8);
    result+=polygon([foot,end,top[j],top[i]],fill,'#688a7e',.75);
    const count=tall?1:Math.max(1,Math.round(length(vector(points[i],points[j]))/600));
    for(let k=1;k<count;k++){
      result+=line(add(foot,vector(foot,end),k/count),add(top[i],vector(top[i],top[j]),k/count),'#628777',.8);
    }
    if(tall) result+=line(midpoint(foot,top[i]),midpoint(end,top[j]),'#708a84',1.6);
    else result+=line(add(top[i],vector(top[i],foot),.09),add(top[j],vector(top[j],end),.09),'#729584',1);
  }
  return result;
}

function appliance(item,points) {
  const [a,b,,d]=points;
  const matrix=[...vector(a,b).map(x=>x/100),...vector(a,d).map(x=>x/72),...a].join(' ');
  let body='<rect x="1" y="1" width="98" height="70" rx="4" fill="#f6faf9" stroke="#3a5c55" stroke-width="1.5"/>';
  if(item.type==='cooktop'){
    body+='<rect x="6" y="6" width="88" height="60" rx="5" fill="#364744"/>';
    for(const x of [29,71]){
      body+=`<circle cx="${x}" cy="35" r="16" stroke="#dce6e3" stroke-width="1.6" fill="#20312d"/>
        <circle cx="${x}" cy="35" r="10" stroke="#b3c5be" fill="none"/>
        <path d="M${x-19} 35h10m18 0h10M${x} 16v10m0 18v10" stroke="#dce6e3" stroke-width="2"/>`;
    }
    body+='<circle cx="44" cy="60" r="2" fill="white"/><circle cx="56" cy="60" r="2" fill="white"/>';
  } else if (item.type==='sink'){
    body+='<rect x="8" y="13" width="84" height="52" rx="7" fill="#c2dce3" stroke="#4f7e8f" stroke-width="2"/><rect x="13" y="18" width="74" height="42" rx="5" fill="#deedf1" stroke="#9dbfc9"/><circle cx="50" cy="44" r="4" fill="#88aeb8" stroke="#577d85"/><path d="M50 8V28M39 9H61" stroke="#416b75" stroke-width="4" stroke-linecap="round"/>';
  } else {
    body+='<rect x="5" y="4" width="90" height="55" rx="3" fill="#e1e8ea" stroke="#839797"/><path d="M1 60H99M50 60V70M40 65h5m10 0h5" stroke="#566d6c" stroke-width="2"/><path d="M50 18V46M38 25L62 39M62 25L38 39M46 21l4 4 4-4M46 43l4-4 4 4" stroke="#6c888e" stroke-width="2" fill="none"/>';
  }
  return `<g transform="matrix(${matrix})">${body}</g>`;
}

export function draw(room,plan,view,W,H) {
  const {iso,dims,labels,candidates,clearance}=view;
  const small=W<455||H<525, font=small?11:13;
  const xs=room.outline.map(p=>p[0]), zs=room.outline.map(p=>p[1]);
  const L=Math.min(...xs),R=Math.max(...xs),T=Math.max(...zs),B=Math.min(...zs);
  const cx=(L+R)/2,cz=(T+B)/2;
  const rightDoor=room.doors.some(d=>d.line.every(p=>Math.abs(p[0]-R)<3));
  const topDoor=room.doors.some(d=>d.line.every(p=>Math.abs(p[1]-T)<3));
  const h=iso?850:0;
  const bounds=iso?[(room.width+room.height)*.866,(room.width+room.height)*.5+1200]:[room.width,room.height];
  const margin=small?44:66, vert=small?64:81;
  const scale=Math.max(.001,Math.min((W-margin*2)/bounds[0],(H-vert*2-(dims&&!iso?margin:0))/bounds[1]));
  const wall=clamp(scale*110,6,17);
  function project([x,z],elevation=0) {
    const dx=x-cx,dz=z-cz;
    const p=iso?[(dx+dz)*.866,(dx-dz)*.5-elevation+500]:[dx,-dz];
    return [W/2+p[0]*scale-(dims&&!iso?margin*.16*(rightDoor?-1:1):0),
            H/2+p[1]*scale+(dims&&!iso?margin*.26*(topDoor?-1:1):0)];
  }
  const floor=room.outline.map(p=>project(p)), tile=Math.max(18,600*scale);
  const bands=plan?.bands||[], items=plan?.items||[];
  const chosen=new Set(bands.map(b=>b.id));
  const offered=candidates?room.bands.filter(b=>!chosen.has(b.id)):[];
  let svg=`<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" font-family="Segoe UI, Microsoft YaHei, sans-serif">
    <defs>
      <pattern id="tile" width="${tile}" height="${tile}" patternUnits="userSpaceOnUse" x="${project([L,T])[0]}" y="${project([L,T])[1]}"><path d="M0 ${tile}V0H${tile}" fill="none" stroke="#e7ebe9" stroke-width="1.3"/></pattern>
      <pattern id="stripe" width="8" height="8" patternUnits="userSpaceOnUse"><path d="M-1 1L1 -1M0 8L8 0M7 9L9 7" stroke="#459b7a" stroke-opacity=".32" stroke-width="1"/></pattern>
      <filter id="shadow" x="-25%" y="-25%" width="150%" height="160%"><feDropShadow dx="1" dy="5" stdDeviation="7" flood-color="#1c382d" flood-opacity=".13"/></filter>
    </defs>
    <g transform="translate(${W/2+view.x} ${H/2+view.y}) scale(${view.zoom}) translate(${-W/2} ${-H/2})">`;
  svg+=polygon(floor,'#fff','#394744',wall*2,'filter="url(#shadow)" stroke-linejoin="miter"');
  svg+=polygon(floor,'#fefefd');
  if(!iso)svg+=polygon(floor,'url(#tile)');
  const doorAreas=room.doors.map(d=>JSON.stringify(d.sweep));
  for(const obs of room.obstacles) {
    const door=doorAreas.includes(JSON.stringify(obs));
    if(door&&!clearance) continue;
    svg+=polygon(obs.map(p=>project(p)),door?'#fff0ce':'#e3ded2',door?'#c89531':'#a17b58',1,'stroke-dasharray="5 3"');
  }
  if(dims&&!iso){
    const dimX=rightDoor?L:R, dimZ=topDoor?B:T;
    svg+=dimension(project([L,dimZ]),project([R,dimZ]),[0,topDoor?1:-1],margin*.8,room.width,font);
    svg+=dimension(project([dimX,B]),project([dimX,T]),[rightDoor?-1:1,0],margin*.8,room.height,font);
  }
  for(const opening of [...room.windows,...room.doors]){
    const [a,b]=opening.line.map(p=>project(p));
    const mid=midpoint(a,b);
    const dir=unit(vector(a,b));
    const normal=opening.sweep ? unit(vector(mid,center(opening.sweep.map(p=>project(p))))) :
      add([0,0],[-dir[1],dir[0]],(W/2-mid[0])*(-dir[1])+(H/2-mid[1])*dir[0]>0?1:-1);
    const outer=-wall-1;
    const rect=[add(a,normal,1),add(b,normal,1),add(b,normal,outer),add(a,normal,outer)];
    if(!opening.sweep){
      svg+=polygon(rect,'#d8f1fe','#4c9dc4',1.5);
      svg+=line(midpoint(rect[0],rect[3]),midpoint(rect[1],rect[2]),'#459cc9',1.8);
      svg+=line(mid,add(mid,normal,outer),'#4c9dc4',1.4);
    } else {
      svg+=polygon(rect,'#f5f7f6');
      svg+=line(a,b,'#9aaea6',1,'stroke-dasharray="3 3"');
      if(labels&&!iso&&length(vector(a,b))>24) {
        const p=add(mid,normal,-wall-17);
        svg+=line(p,add(p,normal,18),'#57736a',1.6);
        for(const side of [1,-1]) svg+=line(add(p,normal,18),add(add(p,normal,12),dir,side*4),'#57736a',1.6);
        if(Math.min(p[0],W-p[0])>46)svg+=txt(add(p,normal,-20),'入口',font-1,'#657970');
      }
    }
  }
  for(const b of offered){
    const p=b.polygon.map(v=>project(v));
    svg+=`<g data-band="${b.id}">${polygon(p,'#f1f4f2','#8a9d94',1.5,'stroke-dasharray="6 5"')}</g>`;
  }
  const byDepth=(a,b)=>center(a.polygon.map(p=>project(p)))[1]-center(b.polygon.map(p=>project(p)))[1];
  if(iso) for(const b of [...bands].sort(byDepth)) svg+=cabinetSides(b.polygon,project,h);
  for(const b of bands){
    const p=b.polygon.map(v=>project(v,h));
    svg+=`<g data-band="${b.id}">${polygon(p,items.length?'#deeee3':'#bce6d0','#2c9472',1.6)}${items.length?'':polygon(p,'url(#stripe)')}</g>`;
  }
  const badgeSize=small?22:27;
  if(labels&&!iso&&room.outline.length===4&&scale*Math.min(room.height,room.width)>200) {
    const mid=project([cx,cz]);
    svg+=txt(add(mid,[0,-11]),'厨房',font+3,'#495954',650);
    svg+=txt(add(mid,[0,13]),room.area.toFixed(2)+' m²',font,'#7e8c86');
  }
  if(labels&&!items.length){
    for(const b of [...offered,...bands]){
      const on=chosen.has(b.id);
      const c=center(b.polygon.map(p=>project(p,on?h:0)));
      const showLen=dims&&b.length*scale>100&&b.depth*scale>56&&!iso;
      const pos=add(c,[0,showLen?-8:0]);
      svg+=`<g data-band="${b.id}">${chip(pos,badgeSize,badgeSize,on?'#117358':'white',7,on?'#117358':'#b5c3bc')}
        ${txt(pos,b.id,font+1,on?'white':'#72837b',650)}${showLen?txt(add(c,[0,17]),mm(b.length),font-1,on?'#165f49':'#72837b',550):''}</g>`;
    }
  }
  for (const i of [...items].sort(byDepth)) {
    const top=iso&&i.type==='fridge'?1900:h;
    const points=i.polygon.map(p=>project(p,top));
    svg+=`<g data-item="${i.type}">`;
    if(top>h) svg+=cabinetSides(i.polygon,project,top,true);
    svg+=appliance(i,points);
    if(labels) {
      const c=center(points);
      const pos=iso?add(c,[0,-24]):add(c,[i.normal[0],-i.normal[1]],i.depth*scale/2+14);
      svg+=chip(pos,font*2+14,font+9,'#25483f',5)+txt(pos,i.name,font-1,'#fff',500);
    }
    svg+='</g>';
  }
  for(const u of room.utilities){
    const p=project(u.point,h);
    svg+=chip(p,10,10,'#eeaa4c',5,'#765119');
  }
  return svg+'</g></svg>';
}
