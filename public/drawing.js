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

function appliance(item,points,merged=false) {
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
  // Keep the door edge visible below a sink or burner sharing this cabinet.
  if(merged)body=`<g transform="translate(3 2) scale(.94 .91)">${body}</g>`;
  return `<g transform="matrix(${matrix})">${body}</g>`;
}

const serviceStyle = {
  flue:     ['烟道',    '#a94d31', '#f8dfd1'],
  gasPipe:  ['燃气管',  '#a9670a', '#ffedac'],
  gasMeter: ['燃气表',  '#7553a7', '#ede3f9'],
  waste:    ['废水立管','#1769a5', '#daedfc']
};
const box=([x,y],w,h)=>[x-w/2,y-h/2,x+w/2,y+h/2];
const extent=(points,pad=0)=>{
  const xs=points.map(p=>p[0]), ys=points.map(p=>p[1]);
  return [Math.min(...xs)-pad,Math.min(...ys)-pad,Math.max(...xs)+pad,Math.max(...ys)+pad];
};
const overlaps=([l,t,r,b],[x,y,u,v])=>l<u&&r>x&&t<v&&b>y;
const orient=([x,y],[u,v],[a,b])=>(u-x)*(b-y)-(v-y)*(a-x);
const crosses=(p,q,[a,b])=>orient(p,q,a)*orient(p,q,b)<0&&orient(a,b,p)*orient(a,b,q)<0;
function crossesBox([a,b],[x,y,u,v]) {
  const corners=[[x,y],[u,y],[u,v],[x,v]];
  return corners.some((p,i)=>crosses(a,b,[p,corners[(i+1)%4]]));
}

// Search for short, non-crossing leaders in screen space. In particular the gas
// riser and meter can be only a few pixels apart in a small kitchen preview.
function annotations(W,H,avoid,small) {
  const leaders=[], font=small?10:12;
  return (p,label,color,radius,solid=false,hidden=false,outline=[])=>{
    const w=font*label.length+14,h=font+9;
    let best;
    for(const gap of [9,24,44,68,96,128,164]) {
      for(let i=0;i<16;i++){
        const angle=i*Math.PI/8, dir=[Math.cos(angle),Math.sin(angle)];
        const pos=add(p,dir,gap+radius+Math.abs(dir[0])*w/2+Math.abs(dir[1])*h/2);
        pos[0]=clamp(pos[0],w/2+5,W-w/2-5);
        pos[1]=clamp(pos[1],h/2+(small?57:69),H-h/2-69);
        const bounds=box(pos,w+6,h+6);
        const end=[clamp(p[0],pos[0]-w/2+2,pos[0]+w/2-2),clamp(p[1],pos[1]-h/2+2,pos[1]+h/2-2)];
        const size=length(vector(p,end));
        if(best && size>best.score) continue;
        const mid=box(midpoint(p,end),2,2);
        let score=size+Math.abs(dir[1])*4+(size<radius+4?500:0);
        for(const rect of avoid) {
          if(overlaps(bounds,rect)) score+=300;
          if(overlaps(mid,rect)) score+=16;
        }
        for(const leader of leaders) {
          // Keep adjacent fixture labels readable even when both leaders
          // are squeezed between the top of a corner and the toolbar.
          if(overlaps(bounds,leader.bounds))score+=5000;
          if(crosses(p,end,leader.segment))score+=180;
          if(crossesBox([p,end],leader.bounds)||crossesBox(leader.segment,bounds))score+=400;
        }
        if(!best||score<best.score) best={score,pos,end,bounds};
      }
    }
    avoid.push(best.bounds);
    leaders.push({segment:[p,best.end],bounds:best.bounds});
    // End the leader at the cap boundary so the sink, burner rings and
    // meter face stay readable. Hidden objects have no visible boundary.
    const ray=vector(p,best.end);
    let start=add(p,unit(ray),radius);
    if(!hidden)for(let i=0;i<outline.length;i++){
      const a=outline[i], edge=vector(a,outline[(i+1)%outline.length]);
      const det=cross(ray,edge);
      if(Math.abs(det)<1e-6)continue;
      const t=cross(vector(p,a),edge)/det, u=cross(vector(p,a),ray)/det;
      if(t>0&&t<1&&u>=0&&u<=1){start=add(p,ray,t);break}
    }
    return line(start,best.end,'#fff',3.5)+line(start,best.end,color,1.25,hidden?'stroke-dasharray="3 3"':'')+
      chip(best.pos,w,h,solid?color:'#fff',5,color)+txt(best.pos,label,font,solid?'#fff':color,650);
  };
}

// The projection and the visibility tests share one orthographic camera.
// One unit of projected vertical height stays one unit until the final fit.
const COUNTER=850, SECTION=1150, FRIDGE=1900;
const DEG=Math.PI/180;
export const homeView={azimuth:45,elevation:Math.atan(1/Math.SQRT2)/DEG};
export function orbit(azimuth,elevation){
  return {azimuth:((azimuth%360)+360)%360,elevation:clamp(elevation,12,80)};
}
function cameraFor(view){
  const {azimuth,elevation}=orbit(view.azimuth??homeView.azimuth,view.elevation??homeView.elevation);
  const c=Math.cos(azimuth*DEG), s=Math.sin(azimuth*DEG);
  const tilt=Math.tan(elevation*DEG);
  // Preserve the original .866 / .5 drafting projection at the home angle.
  const span=(.866/Math.sqrt(.75))/Math.cos(elevation*DEG);
  return {
    across:([x,z])=>(c*x+s*z)*span,
    depth:([x,z])=>(s*x-c*z)*tilt,
    ray:[s/tilt,-c/tilt],right:[c,s],span,tilt
  };
}
const interpolate=(a,b,t)=>add(a,vector(a,b),t);
const cross=([x,y],[u,v])=>x*v-y*u;
function inside(poly,[x,y]){
  let hit=false;
  for(let i=0,j=poly.length-1;i<poly.length;j=i++){
    const [a,b]=poly[i], [c,d]=poly[j];
    if((b>y)!==(d>y)&&x<a+(c-a)*(y-b)/(d-b))hit=!hit;
  }
  return hit;
}

function counterPieces(band,fridge) {
  const points=band.polygon;
  if(!fridge||fridge.band!==band.id)return [points];
  const [a,b,c,d]=points, axis=vector(a,b);
  const span=length(axis);
  const offsets=fridge.polygon.map(p=>{
    const [x,y]=vector(a,p);
    return clamp((x*axis[0]+y*axis[1])/(span*span),0,1);
  });
  const lo=Math.min(...offsets), hi=Math.max(...offsets);
  const pieces=[];
  if(lo*span>.01)pieces.push([a,interpolate(a,b,lo),interpolate(d,c,lo),d]);
  if((1-hi)*span>.01)pieces.push([interpolate(a,b,hi),b,c,interpolate(d,c,hi)]);
  return pieces;
}

const PANEL='#925a28', DOOR='#216b60';
const cornerLabel=c=>c.panel==='left'?'左封板':'右封板';
// The front runs come from the planner. Project them back to the wall, but
// hatch only the actual intersection, which can be narrower than the panel.
function cornerFootprint(c,run){
  const back=vector(c.polygon[3],c.polygon[0]);
  const [a,b]=run;
  return [add(a,back),add(b,back),b,a];
}

function cornerTop(c,project,h){
  const screen=points=>points.map(p=>project(p,h));
  const panel=screen(cornerFootprint(c,c.panelLine));
  const door=screen(cornerFootprint(c,c.doorLine));
  const junction=screen(c.junction);
  const [a,b,d,e]=door;
  let svg=polygon(door,'#b9dfcf',DOOR,1.2)+polygon(panel,'#f4dfbe',PANEL,1.2);
  svg+=polygon(junction,'url(#junction)',PANEL,.95,'stroke-dasharray="4 2"');
  svg+=line(panel[3],panel[2],PANEL,3)+line(e,d,DOOR,3);
  if(!c.mergedWith){
    const pair=c.openingWidth>600;
    if(pair)svg+=line(midpoint(a,b),midpoint(e,d),DOOR,1,'stroke-dasharray="3 2"');
    const u=interpolate(e,a,.11), v=interpolate(d,b,.11);
    for(const t of pair?[.36,.64]:[.5]){
      svg+=line(interpolate(u,v,t-.095),interpolate(u,v,t+.095),DOOR,2,'stroke-linecap="round"');
    }
  }
  return svg;
}

// Only decorate front edges actually exposed by the adjoining cabinets. The
// depth sorter still owns all visibility decisions, including partial occlusion.
function cornerSide(c,p,q,project){
  const axis=unit(vector(p,q)), span=length(vector(p,q));
  function face(run,panel) {
    if(run.some(a=>Math.abs(cross(vector(p,a),axis))>.05))return '';
    const stations=run.map(a=>vector(p,a).reduce((s,x,i)=>s+x*axis[i],0));
    const lo=Math.max(0,Math.min(...stations)), hi=Math.min(span,Math.max(...stations));
    if(hi-lo<.1)return '';
    const at=(t,h)=>project(add(p,axis,lo+t*(hi-lo)),h);
    const color=panel?PANEL:DOOR;
    let svg=polygon([at(0,85),at(1,85),at(1,790),at(0,790)],panel?'#dbb58a':'#91cbb7',color,1);
    if(!panel) {
      const pair=hi-lo>600;
      if(pair)svg+=line(at(.5,85),at(.5,790),color,1);
      for(const t of pair?[.36,.64]:[.5]){
        svg+=line(at(t-.095,705),at(t+.095,705),color,2,'stroke-linecap="round"');
      }
    }
    return svg;
  }
  const front=face(c.panelLine,true)+face(c.doorLine,false);
  return front?`<g data-corner="${c.id}">${front}</g>`:'';
}

function isoBodies(bands,items,services,corners,{across,ray}) {
  const bodies=[];
  const fridge=items.find(i=>i.type==='fridge');
  for(const b of bands){
    // Project inset fronts (e.g. a 580 mm cabinet under a 600 mm top) to the
    // exposed counter face. Plan lines retain their actual installation depth.
    const fronts=corners.filter(c=>c.band===b.id).map(c=>{
      const inset=b.depth-c.depth;
      if(!inset)return c;
      const outward=p=>add(p,b.normal,inset);
      return {...c,panelLine:c.panelLine.map(outward),doorLine:c.doorLine.map(outward)};
    });
    for(const poly of counterPieces(b,fridge)){
      bodies.push({kind:'band',id:b.id,poly,fronts,low:0,high:COUNTER});
    }
  }
  for(const corner of corners){
    bodies.push({kind:'corner',id:corner.id,corner,poly:corner.polygon,
      label:cornerLabel(corner),color:PANEL,low:COUNTER,high:COUNTER});
  }
  for(const item of items){
    const tall=item===fridge;
    bodies.push({kind:'item',id:item.type,poly:item.polygon,item,merged:corners.some(c=>c.mergedWith===item.type),
      low:tall?0:COUNTER,high:tall?FRIDGE:COUNTER});
  }
  for(const s of services){
    const [label,color,fill]=serviceStyle[s.type];
    const pipe=s.type==='gasPipe'||s.type==='waste';
    let poly=s.polygon?.length>=3?s.polygon:[];
    if(pipe&&poly.length){
      const r=Math.min(s.width||length(vector(poly[0],poly[1])),
                       s.depth||length(vector(poly[1],poly[2])))/2;
      poly=Array.from({length:24},(_,i)=>add(s.point,[Math.cos(i*Math.PI/12),Math.sin(i*Math.PI/12)],r));
    }
    const onCounter=poly.every(p=>bands.some(b=>inside(b.polygon,interpolate(p,s.point,.001))));
    const rim=pipe&&poly.length?Math.max(...poly.map(p=>Math.abs(across(p)-across(s.point)))):0;
    let high=poly.length?SECTION:COUNTER;
    // A full-height shaft outside the kitchen can sit directly behind the
    // fridge. Raise its cut plane only if the usual section is obscured.
    if(s.zone==='recess'&&fridge&&s.height>=FRIDGE&&poly.length){
      const sight=add(s.point,ray,FRIDGE-SECTION);
      const edge=fridge.polygon;
      if(inside(edge,sight)||edge.some((a,i)=>crosses(s.point,sight,[a,edge[(i+1)%edge.length]]))){
        high=FRIDGE;
      }
    }
    bodies.push({kind:'service',id:s.type,poly,point:s.point,label,color,fill,pipe,rim,
      low:s.type==='gasMeter'||onCounter?COUNTER:0,high});
  }
  return bodies.sort((a,b)=>a.kind.localeCompare(b.kind)||a.id.localeCompare(b.id));
}

// Intersect a footprint edge with the other active solids. Neighbouring
// cabinets often occupy the same corner. Neither interior panels nor shared
// boundaries belong to the outside of the assembled cabinetry.
function exposedEdges(bodies,{across,depth}){
  const edges=[];
  for(const [index,body] of bodies.entries()){
    const {poly}=body, others=bodies.filter(b=>b!==body);
    const sign=Math.sign(poly.reduce((s,p,i)=>s+cross(p,poly[(i+1)%poly.length]),0));
    for(let i=0;i<poly.length;i++){
      const a=poly[i], b=poly[(i+1)%poly.length], v=vector(a,b), span=length(v);
      if(span<.01)continue;
      const outward=unit([sign*v[1],-sign*v[0]]);
      const cuts=[0,1];
      for(const other of others){
        const ring=other.poly;
        for(let j=0;j<ring.length;j++){
          const c=ring[j], d=ring[(j+1)%ring.length], w=vector(c,d), ac=vector(a,c);
          const det=cross(v,w);
          if(Math.abs(det)>1e-7){
            const t=cross(ac,w)/det, u=cross(ac,v)/det;
            if(t>0&&t<1&&u>=-1e-6&&u<=1+1e-6)cuts.push(t);
          }else if(Math.abs(cross(ac,v))<.01*span){
            for(const p of [c,d]){
              const [x,y]=vector(a,p), t=(x*v[0]+y*v[1])/(span*span);
              if(t>0&&t<1)cuts.push(t);
            }
          }
        }
      }
      cuts.sort((x,y)=>x-y);
      let start=null;
      for(let j=1;j<cuts.length;j++){
        const lo=cuts[j-1], hi=cuts[j];
        if((hi-lo)*span<.005)continue;
        const mid=interpolate(a,b,(lo+hi)/2);
        const outside=add(mid,outward,.01), inset=add(mid,outward,-.01);
        const covered=bodies.some((o,k)=>o!==body&&(inside(o.poly,outside)||
          (k<index&&inside(o.poly,inset))));
        if(!covered&&start===null)start=lo;
        if(covered&&start!==null){emit(start,lo);start=null}
      }
      if(start!==null)emit(start,1);
      function emit(lo,hi){
        const p=interpolate(a,b,lo), q=interpolate(a,b,hi);
        const u=across(p), v=across(q);
        edges.push({body,i,p,q,outward,front:(v-u)*sign>1e-6,
          left:Math.min(u,v),right:Math.max(u,v),
          at:x=>depth(p)+(depth(q)-depth(p))*(x-u)/(v-u)});
      }
    }
  }
  return edges;
}

function orderedSides(edges) {
  const faces=edges.filter(e=>e.front);
  const sorted=[], visited=new Set();
  // Projected face intervals form a partial order. A long panel can extend
  // to either side of a short one, so comparing their centres is insufficient.
  function paint(face){
    if(visited.has(face))return;
    visited.add(face);
    for(const other of faces){
      if(visited.has(other))continue;
      const l=Math.max(face.left,other.left), r=Math.min(face.right,other.right);
      if(r-l<.001)continue;
      const x=(l+r)/2;
      if(other.at(x)<face.at(x))paint(other);
    }
    sorted.push(face);
  }
  faces.forEach(paint);
  return sorted;
}

function isoSide(edge,low,high,project,{across,right}) {
  const {p,q,body,i}=edge;
  const a=project(p,low), b=project(q,low), c=project(q,high), d=project(p,high);
  // Soft key light from screen left. Use the world normal, including each
  // facet on round pipes, so lighting changes continuously through a turn.
  const [nx,nz]=edge.outward;
  const light=clamp(.5-.48*(nx*right[0]+nz*right[1])-.12*nz,0,1);
  const quad=[a,b,c,d];
  if(body.kind==='service'){
    const {color,fill,pipe,rim}=body;
    const silhouette=pt=>!pipe||Math.abs(across(pt)-across(body.point))>=rim-.001;
    let svg=polygon(quad,fill,fill,1);
    svg+=polygon(quad,color,'none',0,`opacity="${(.24-.21*light).toFixed(3)}"`);
    if(low===body.low)svg+=line(a,b,color,.9);
    if(silhouette(p))svg+=line(a,d,color,1);
    if(silhouette(q))svg+=line(b,c,color,1);
    return svg;
  }
  const tall=body.kind==='item';
  const shade=(dark,bright)=>'rgb('+dark.map((v,k)=>Math.round(v+(bright[k]-v)*light)).join(',')+')';
  const fill=tall?shade([161,180,185],[229,238,239]):shade([102,155,136],[184,225,199]);
  const border=tall?'#657e81':'#587e6f';
  let svg=polygon(quad,fill,fill,1);
  if(low===0){
    const kick=tall?76:85;
    svg+=polygon([a,b,project(q,kick),project(p,kick)],tall?'#728789':'#628676',border,.6);
  }
  svg+=line(a,d,border,.85)+line(b,c,border,.85);
  if(tall){
    if(low<740&&high>=740)svg+=line(project(p,740),project(q,740),border,i===2?1.4:1);
    if(i===2&&high===FRIDGE){
      const handle=interpolate(p,q,.13);
      svg+=line(project(handle,1210),project(handle,1610),border,2,'stroke-linecap="round"');
    }
  }else{
    svg+=polygon(quad,'url(#cabinetLight)');
    const count=i===2?Math.max(1,Math.round(length(vector(p,q))/600)):1;
    for(let k=1;k<count;k++){
      const x=interpolate(p,q,k/count);
      svg+=line(project(x,85),project(x,790),'#628777',.8);
    }
    svg+=polygon([project(p,790),project(q,790),c,d],shade([165,193,181],[222,238,229]),border,.7);
    svg+=line(project(p,776),project(q,776),'#214c42',1.6,'opacity=".28"');
    for(const c of body.fronts)svg+=cornerSide(c,p,q,project);
  }
  return svg;
}

// Keep the floor grid in world space and clip soft contact shadows to the room.
function isoFloor(floor,bodies,project,moving){
  const origin=project([0,0]);
  const matrix=[...vector(origin,project([1,0])),...vector(origin,project([0,1])),...origin];
  const bases=bodies.filter(b=>!b.low&&b.poly.length);
  let svg=`<defs>
    <pattern id="isoTile" width="600" height="600" patternUnits="userSpaceOnUse" patternTransform="matrix(${matrix.join(' ')})">
      <path d="M0 600V0H600" fill="none" stroke="#dde5df" stroke-width="12"/>
    </pattern>
    <linearGradient id="cabinetLight" x1="0" x2="0" y1="0" y2="1">
      <stop stop-color="#fff" stop-opacity=".12"/><stop offset=".52" stop-color="#fff" stop-opacity="0"/>
      <stop offset="1" stop-color="#0e4338" stop-opacity=".13"/>
    </linearGradient>
    <clipPath id="floorClip">${polygon(floor,'white')}</clipPath>
    <filter id="contact" x="-35%" y="-45%" width="170%" height="190%"><feGaussianBlur stdDeviation="4"/></filter>
  </defs>`+polygon(floor,'url(#isoTile)');
  if(!moving&&bases.length){
    svg+='<g clip-path="url(#floorClip)" pointer-events="none"><g filter="url(#contact)" opacity=".22">';
    for(const b of bases){
      svg+=polygon(b.poly.map(p=>project(p)),'#203b33','#203b33',7,'stroke-linejoin="round"');
    }
    svg+='</g></g>';
  }
  return svg;
}

function isoCap(body,points,project,striped) {
  if(body.kind==='corner')return cornerTop(body.corner,project,body.high);
  if(body.kind==='band'){
    return polygon(points,striped?'#bce6d0':'#deeee3',striped?'#2c9472':'#deeee3',1)+
      (striped?polygon(points,'url(#stripe)'):'');
  }
  if(body.kind==='item'){
    const shell=body.id==='fridge'?polygon(points,'#e9f0f0','#657e81',1.4):'';
    return shell+appliance(body.item,points,body.merged);
  }
  const {color,fill,id}=body, p=project(body.point,body.high);
  if(!points.length)return chip(p,10,10,fill,5,color);
  let svg=polygon(points,fill,color,1.4);
  if(id==='flue'&&points.length===4)svg+=line(points[0],points[2],color,1.2)+line(points[1],points[3],color,1.2);
  if(id==='gasMeter')svg+=chip(p,9,9,'#fff',5,color)+line(p,add(p,[2.6,-2.8]),color,1.3);
  return svg;
}

function isoScene(bodies,project,labels,striped,W,H,small,avoid,camera){
  let svg='';
  const faces=[], marks=[];
  function group(body,content){
    return `<g data-${body.kind}="${body.id}">${content}</g>`;
  }
  for(const [low,high] of [[0,COUNTER],[COUNTER,SECTION],[SECTION,FRIDGE]]){
    const edges=exposedEdges(bodies.filter(b=>b.low<=low&&b.high>=high),camera);
    for(const edge of orderedSides(edges)){
      svg+=group(edge.body,isoSide(edge,low,high,project,camera));
      const {p,q}=edge;
      faces.push([project(p,low),project(q,low),project(q,high),project(p,high)]);
    }
    for(const body of bodies.filter(b=>b.high===high)){
      const points=body.poly.map(p=>project(p,high));
      svg+=group(body,isoCap(body,points,project,striped));
      if(points.length)faces.push(points);
      if(labels&&body.kind!=='band'){
        const cap=body.corner?cornerFootprint(body.corner,body.corner.panelLine).map(q=>project(q,high)):points;
        const p=body.point?project(body.point,high):center(cap);
        const bottom=body.poly.map(q=>project(q,body.low));
        avoid.push(points.length?extent([...points,...bottom],1):box(p,12,12));
        marks.push({body,p,points:cap,from:faces.length});
      }
    }
    if(high===COUNTER&&!striped){
      for(const {body,p,q} of edges){
        if(body.kind==='band')svg+=group(body,line(project(p,high),project(q,high),'#288b6c',1.3));
      }
    }
  }

  // Labels stay clickable even when a tall appliance hides a fixture.
  // Prefer a visible point on the cap, otherwise use a dashed leader.
  const annotate=annotations(W,H,avoid,small);
  marks.sort((a,b)=>Number(!!a.body.corner)-Number(!!b.body.corner));
  for(const {body,p,points,from} of marks){
    const anchors=[p,...points.map(q=>interpolate(p,q,.73))];
    const blockers=faces.slice(from);
    const anchor=anchors.find(a=>!blockers.some(poly=>inside(poly,a)));
    const label=body.item?.name||body.label;
    const color=body.color||'#25483f';
    const hidden=!anchor;
    const title=hidden?label+'（被遮挡）':label;
    svg+=group(body,`<title>${title}</title>`+annotate(anchor||p,label,color,2,!!body.item,hidden,points));
  }
  return svg;
}

// Plan symbols for service locations. Points without a footprint only get a marker.
function serviceMark(service,project,scale,small) {
  const {type,point}=service, [label,color,fill]=serviceStyle[type];
  const p=project(point), top=(service.polygon||[]).map(q=>project(q));
  const pipe=type==='gasPipe'||type==='waste';
  const min=small?4:5;
  const radius=pipe&&top.length?Math.max(min,Math.min(service.width||0,service.depth||0)*scale/2):min;
  let svg='';
  if(pipe) {
    svg+=`<circle cx="${p[0]}" cy="${p[1]}" r="${radius}" fill="${fill}" stroke="${color}" stroke-width="1.7"/>`;
    if(type==='gasPipe')svg+=chip(p,radius,radius,color,radius/2);
  }else{
    if(top.length)svg+=polygon(top,fill,color,1.6);
    if(type==='flue'&&top.length===4)svg+=line(top[0],top[2],color,1.3)+line(top[1],top[3],color,1.3);
    else if(type==='gasMeter'){
      svg+=chip(p,2*radius,2*radius,'white',radius,color)+line(p,add(p,[.58,-.6],radius),color,1.6);
    }else svg+=chip(p,2*radius,2*radius,fill,1,color);
  }
  return {type,p,svg,label,color,radius,outline:top};
}

function serviceLayer(services,project,labels,scale,avoid,small,annotate) {
  const marks=services.map(s=>serviceMark(s,project,scale,small));
  let svg='', routeLabel=null;
  const route=services.find(s=>s.type==='waste')?.route;
  if(route?.length>1) {
    const points=route.map(p=>project(p)), path=points.map(pt).join(' ');
    svg+=`<g fill="none" stroke-linecap="round" stroke-linejoin="round" pointer-events="none">
      <polyline points="${path}" stroke="#fff" stroke-width="4"/>
      <polyline points="${path}" stroke="${serviceStyle.waste[1]}" stroke-width="2" stroke-dasharray="7 4 1 4"/></g>`;
    let longest=0;
    for(let i=1;i<points.length;i++){
      const a=points[i-1], b=points[i], span=length(vector(a,b));
      if(span>longest) { longest=span; routeLabel=midpoint(a,b); }
      avoid.push(extent([a,b],2));
    }
  }
  for(const m of marks){
    avoid.push(box(m.p,2*m.radius+2,2*m.radius+2));
    if(m.outline.length)avoid.push(extent(m.outline));
  }
  // Draw large footprints first so a narrow pipe remains a usable click target.
  for(const m of marks.sort((a,b)=>Number(a.type==='gasPipe')-Number(b.type==='gasPipe'))){
    svg+=`<g data-service="${m.type}" cursor="pointer"><title>${m.label}</title>${m.svg}`;
    if(labels){
      svg+=annotate(m.p,small&&m.type==='waste'?'废水':m.label,m.color,m.radius);
      if(m.type==='waste'&&routeLabel) svg+=annotate(routeLabel,'排水示意',m.color,0);
    }
    svg+='</g>';
  }
  return svg;
}

// Keep each comparison diagram on the same scale, independent of the main view.
export function thumbnail(room,plan) {
  const xs=room.outline.map(p=>p[0]), zs=room.outline.map(p=>p[1]);
  const cx=(Math.min(...xs)+Math.max(...xs))/2, cz=(Math.min(...zs)+Math.max(...zs))/2;
  const scale=56/Math.max(room.width,room.height);
  const project=([x,z])=>[32+(x-cx)*scale,32+(cz-z)*scale];
  const outline=room.outline.map(project);
  let svg='<svg class="thumbnail" aria-hidden="true" viewBox="0 0 64 64" stroke-linejoin="round">';
  svg+=polygon(outline,'white');
  for(const band of plan.bands)svg+=polygon(band.polygon.map(project),'#94d4b6','#399875',.9);
  svg+=polygon(outline,'none','#455852',2.4);
  for(const door of room.doors)svg+=line(...door.line.map(project),'white',3.1);
  for(const win of room.windows)svg+=line(...win.line.map(project),'#72bee2',2.8);
  return svg+'</svg>';
}

export function draw(room,plan,view,W,H) {
  const {iso,dims,labels,candidates,clearance}=view;
  const small=W<455||H<525, font=small?11:13;
  const xs=room.outline.map(p=>p[0]), zs=room.outline.map(p=>p[1]);
  const L=Math.min(...xs),R=Math.max(...xs),T=Math.max(...zs),B=Math.min(...zs);
  const cx=(L+R)/2,cz=(T+B)/2;
  const rightDoor=room.doors.some(d=>d.line.every(p=>Math.abs(p[0]-R)<3));
  const topDoor=room.doors.some(d=>d.line.every(p=>Math.abs(p[1]-T)<3));
  const h=iso?COUNTER:0;
  const bands=plan?.bands||[], items=plan?.items||[];
  const corners=view.corners===false?[]:(plan?.cornerCabinets||[]);
  const services=[];
  if(view.services!==false){
    for(const s of [...(plan?.services||[]),...(room.fixedServices||[])]){
      if(!s.point||!Object.hasOwn(serviceStyle,s.type))continue;
      if(!services.some(v=>v.type===s.type&&length(vector(v.point,s.point))<2))services.push(s);
    }
  }
  const camera=iso?cameraFor(view):null;
  const bodies=iso?isoBodies(bands,items,services,corners,camera):[];
  const recesses=services.filter(s=>s.zone==='recess'&&s.recessPolygon?.length>=3);
  // Fit the swept radius of each height level. A full turn keeps the same
  // pivot and zoom, even when the tallest appliance changes sides.
  const ground=[...room.outline,...recesses.flatMap(s=>s.recessPolygon)];
  let [x0,y0,x1,y1]=extent(ground);
  if(iso){
    const radius=p=>Math.hypot(p[0]-cx,p[1]-cz);
    const origin=[cx,cz];
    let r=Math.max(...ground.map(radius)), top=r*camera.tilt;
    for(const body of bodies){
      const reach=Math.max(...(body.poly.length?body.poly:[body.point]).map(radius));
      r=Math.max(r,reach);
      top=Math.max(top,reach*camera.tilt+body.high);
    }
    x0=camera.across(origin)-r*camera.span;
    x1=camera.across(origin)+r*camera.span;
    y0=camera.depth(origin)-top;
    y1=camera.depth(origin)+r*camera.tilt;
  }
  const bounds=[x1-x0,y1-y0];
  const margin=small?44:66, vert=small?64:81;
  const scale=Math.max(.001,Math.min((W-margin*2)/bounds[0],(H-vert*2-(dims&&!iso?margin:0))/bounds[1]));
  const wall=clamp(scale*110,6,17);
  function project([x,z],elevation=0) {
    const p=iso?[camera.across([x,z])-(x0+x1)/2,camera.depth([x,z])-elevation-(y0+y1)/2]:
      [x-(x0+x1)/2,(y0+y1)/2-z];
    return [W/2+p[0]*scale-(dims&&!iso?margin*.16*(rightDoor?-1:1):0),
            H/2+p[1]*scale+(dims&&!iso?margin*.26*(topDoor?-1:1):0)];
  }
  const floor=room.outline.map(p=>project(p)), tile=Math.max(18,600*scale);
  const avoid=[];
  if(!iso) floor.forEach((p,i)=>avoid.push(extent([p,floor[(i+1)%floor.length]],wall/2)));
  const chosen=new Set(bands.map(b=>b.id));
  const offered=candidates?room.bands.filter(b=>!chosen.has(b.id)):[];
  let svg=`<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" font-family="Segoe UI, Microsoft YaHei, sans-serif">
    <defs>
      <pattern id="tile" width="${tile}" height="${tile}" patternUnits="userSpaceOnUse" x="${project([L,T])[0]}" y="${project([L,T])[1]}"><path d="M0 ${tile}V0H${tile}" fill="none" stroke="#e7ebe9" stroke-width="1.3"/></pattern>
      <pattern id="stripe" width="8" height="8" patternUnits="userSpaceOnUse"><path d="M-1 1L1 -1M0 8L8 0M7 9L9 7" stroke="#459b7a" stroke-opacity=".32" stroke-width="1"/></pattern>
      <pattern id="junction" width="7" height="7" patternUnits="userSpaceOnUse"><path d="M-1 1L1 -1M0 7L7 0M6 8L8 6" stroke="${PANEL}" stroke-opacity=".46" stroke-width="1.3"/></pattern>
      <filter id="shadow" x="-25%" y="-25%" width="150%" height="160%"><feDropShadow dx="1" dy="5" stdDeviation="7" flood-color="#1c382d" flood-opacity=".13"/></filter>
    </defs>
    <g transform="translate(${W/2+view.x} ${H/2+view.y}) scale(${view.zoom}) translate(${-W/2} ${-H/2})">`;
  // Paint a faint recess footprint beneath the original walls. Do not
  // extend the room contour, its dimensions, or the tiled floor.
  if(!iso)for(const s of recesses){
    const points=s.recessPolygon.map(p=>project(p));
    const color=serviceStyle[s.type][1], id=/^R\d+$/.test(s.recessId)?s.recessId:s.type;
    svg+=polygon(points,color,color,1.2,`data-recess="${id}" pointer-events="none" fill-opacity=".06" stroke-opacity=".5" stroke-dasharray="4 3"`);
    avoid.push(extent(points));
  }
  svg+=polygon(floor,'#fff','#394744',wall*2,view.moving?'':'filter="url(#shadow)" stroke-linejoin="miter"');
  svg+=polygon(floor,'#fefefd');
  svg+=iso?isoFloor(floor,bodies,project,view.moving):polygon(floor,'url(#tile)');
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
    avoid.push(box(add(project([cx,dimZ]),[0,topDoor?1:-1],margin*.8),room.width*scale+16,font+3),
               box(add(project([dimX,cz]),[rightDoor?-1:1,0],margin*.8),font+3,room.height*scale+16));
  }
  for(const opening of [...room.windows,...room.doors]){
    const [a,b]=opening.line.map(p=>project(p));
    const mid=midpoint(a,b);
    const dir=unit(vector(a,b));
    const [u,v]=unit(vector(...opening.line));
    const probe=add(midpoint(...opening.line),[-v,u],10);
    const inward=inside(room.outline,probe)?1:-1;
    const normal=add([0,0],[dir[1],-dir[0]],inward);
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
        avoid.push(box(p,34,50));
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
  if(iso){
    svg+=`<g data-iso-scale="${scale}" data-iso-origin="${project([0,0]).join(',')}">`;
    svg+=isoScene(bodies,project,labels,!items.length,W,H,small,avoid,camera)+'</g>';
  }else for(const b of bands){
    const p=b.polygon.map(v=>project(v));
    svg+=`<g data-band="${b.id}">${polygon(p,items.length?'#deeee3':'#bce6d0','#2c9472',1.6)}${items.length?'':polygon(p,'url(#stripe)')}</g>`;
  }
  if(!iso)for(const c of corners){
    svg+=`<g data-corner="${c.id}">${cornerTop(c,project,0)}</g>`;
    avoid.push(extent(c.polygon.map(q=>project(q))));
  }
  const badgeSize=small?22:27;
  if(labels&&!iso&&room.outline.length===4&&scale*Math.min(room.height,room.width)>200) {
    const mid=project([cx,cz]);
    avoid.push(box(mid,78,50));
    svg+=txt(add(mid,[0,-11]),'厨房',font+3,'#495954',650);
    svg+=txt(add(mid,[0,13]),room.area.toFixed(2)+' m²',font,'#7e8c86');
  }
  if(labels&&!items.length){
    for(const b of [...offered,...bands]){
      const on=chosen.has(b.id);
      const c=center(b.polygon.map(p=>project(p,on?h:0)));
      const showLen=dims&&b.length*scale>100&&b.depth*scale>56&&!iso;
      const pos=add(c,[0,showLen?-8:0]);
      avoid.push(box(c,showLen?45:badgeSize,showLen?50:badgeSize));
      svg+=`<g data-band="${b.id}">${chip(pos,badgeSize,badgeSize,on?'#117358':'white',7,on?'#117358':'#b5c3bc')}
        ${txt(pos,b.id,font+1,on?'white':'#72837b',650)}${showLen?txt(add(c,[0,17]),mm(b.length),font-1,on?'#165f49':'#72837b',550):''}</g>`;
    }
  }
  if(!iso)for(const i of [...items].sort((a,b)=>center(b.polygon)[1]-center(a.polygon)[1])){
    const points=i.polygon.map(p=>project(p));
    svg+=`<g data-item="${i.type}">`;
    svg+=appliance(i,points,corners.some(c=>c.mergedWith===i.type));
    avoid.push(extent(points));
    if(labels) {
      const c=center(points);
      const pos=add(c,[i.normal[0],-i.normal[1]],i.depth*scale/2+14);
      avoid.push(box(pos,font*2+14,font+9));
      svg+=chip(pos,font*2+14,font+9,'#25483f',5)+txt(pos,i.name,font-1,'#fff',500);
    }
    svg+='</g>';
  }
  if(labels) for(const cabinet of room.applianceCabinets||[]){
    const pos=center(cabinet.map(p=>project(p)));
    avoid.push(box(pos,font*3+10,font+9));
    svg+=chip(pos,font*3+10,font+9,'#605e58',5)+txt(pos,'电器柜',font-1,'#fff',550);
  }
  const annotate=annotations(W,H,avoid,small);
  if(view.services!==false){
    for(const u of room.utilities||[]){
      if(!u.point||services.some(s=>length(vector(s.point,u.point))<2))continue;
      svg+=chip(project(u.point,h),10,10,'#eeaa4c',5,'#765119');
    }
    if(!iso)svg+=serviceLayer(services,project,labels,scale,avoid,small,annotate);
  }
  if(!iso&&labels)for(const c of corners){
    const panel=cornerFootprint(c,c.panelLine).map(q=>project(q));
    const note=annotate(center(panel),cornerLabel(c),PANEL,0,false,false,panel);
    svg+=`<g data-corner="${c.id}">${note}</g>`;
  }
  return svg+'</g></svg>';
}
