// Coordinates are x,z millimetres. This side run covers only 450 mm of a 600 mm panel.
import assert from 'node:assert/strict';
import test from 'node:test';
import {draw} from '../public/drawing.js';

const rect=(x,z,w,d)=>[[x,z],[x+w,z],[x+w,z+d],[x,z+d]];
const bands=[
  {id:'A',side:'上',normal:[0,-1],polygon:rect(0,3000,3000,-600),length:3000,depth:600},
  {id:'B',side:'左',normal:[1,0],polygon:[[0,3000],[0,0],[450,0],[450,3000]],length:3000,depth:450}
];
const room={width:3000,height:3000,area:9,outline:rect(0,0,3000,3000),bands,
  windows:[],doors:[],obstacles:[],utilities:[],applianceCabinets:[],fixedServices:[]};
const corner={id:'C1',bandIds:['A','B'],band:'A',name:'左封板转角矮柜',panel:'left',
  polygon:rect(0,3000,1400,-600),junction:rect(0,3000,450,-600),
  panelLine:[[0,2400],[600,2400]],doorLine:[[600,2400],[1400,2400]],mergedWith:'sink',
  width:1400,depth:600,openingWidth:800,panelWidth:600,bimcode:'sample',normal:[0,-1]};
const items=[
  {type:'sink',name:'水槽',band:'A',polygon:rect(600,3000,800,-600)},
  {type:'fridge',name:'冰箱',band:'A',polygon:rect(1400,3000,800,-600)}
].map(i=>({...i,normal:[0,-1],width:800,depth:600}));
const flue={type:'flue',point:[350,2550],polygon:rect(250,2650,200,-200),width:200,depth:200};
const plan={bands,items,services:[flue],cornerCabinets:[corner]};
const view={iso:false,labels:true,dims:false,candidates:false,clearance:false,services:true,zoom:1,x:0,y:0};

test('the hatch follows the non-square junction independently of the full cabinet and panel',()=>{
  const svg=draw(room,plan,view,1000,1000);
  const hatch=svg.match(/<polygon points="([^"]+)" fill="url\(#junction\)"/);
  assert.ok(hatch);
  const points=hatch[1].split(' ').map(pair=>pair.split(',').map(Number));
  const scale=838/3000;
  const expected=corner.junction.map(([x,z])=>[500+(x-1500)*scale,500+(1500-z)*scale]);
  assert.equal(points.length,expected.length);
  points.forEach((p,i)=>assert.ok(Math.hypot(p[0]-expected[i][0],p[1]-expected[i][1])<.01));
  assert.match(svg,/data-corner="C1"/);
  assert.match(svg,/>左封板<\/text>/);
  assert.ok(svg.indexOf('data-corner="C1"')<svg.indexOf('data-item="sink"'));
  assert.ok(svg.indexOf('data-corner="C1"')<svg.indexOf('data-service="flue"'));
});

test('both cabinet types, merged appliances, narrow previews and export size',()=>{
  const right={...corner,id:'C2',panel:'right',name:'右封板转角矮柜',mergedWith:'cooktop',
    polygon:rect(1600,3000,1400,-600),junction:rect(2400,3000,600,-600),
    panelLine:[[2400,2400],[3000,2400]],doorLine:[[1600,2400],[2400,2400]]};
  const cooktop={...items[0],name:'灶台',type:'cooktop',polygon:rect(1600,3000,800,-600)};
  const third={...bands[1],id:'C',side:'右',normal:[-1,0],depth:600,
    polygon:[[3000,3000],[3000,0],[2400,0],[2400,3000]]};
  const layout={...plan,bands:[...bands,third],items:[items[0],cooktop],cornerCabinets:[corner,right]};
  for(const iso of [false,true])for(const [w,h] of [[360,390],[1300,1050]]){
    const svg=draw(room,layout,{...view,iso},w,h);
    assert.doesNotMatch(svg,/NaN|Infinity|undefined/);
    assert.match(svg,/data-corner="C1"/);
    assert.match(svg,/data-corner="C2"/);
    assert.match(svg,/>左封板<\/text>/);
    assert.match(svg,/>右封板<\/text>/);
    assert.match(svg,/>烟道<\/text>/);
    for(const kind of ['sink','cooktop']){
      assert.match(svg,new RegExp('data-item="'+kind+'"><g transform="matrix'));
    }
    const off=draw(room,layout,{...view,iso,corners:false},w,h);
    assert.doesNotMatch(off,/data-corner=|封板|fill="url\(#junction\)"/);
    assert.match(off,/data-service="flue"/);
    assert.match(off,/data-item="cooktop"/);
    const hidden=draw(room,layout,{...view,iso,labels:false,services:false},w,h);
    assert.doesNotMatch(hidden,/封板|data-service=/);
    assert.match(hidden,/data-corner="C2"/);
  }
});

// Identify the last opaque polygon at a projected point, including nested
// corner fronts inside the band. Inspection follows the SVG painter order.
function inspect(svg){
  const scale=Number(svg.match(/data-iso-scale="([^"]+)"/)[1]);
  const [ox,oy]=svg.match(/data-iso-origin="([^"]+)"/)[1].split(',').map(Number);
  const stack=[],faces=[];
  for(const [tag] of svg.matchAll(/<g\b[^>]*>|<\/g>|<polygon\b[^>]*>/g)){
    if(tag.startsWith('<g'))stack.push(tag.match(/data-(?:band|corner|item|service)="([^"]+)"/)?.[1]??stack.at(-1));
    else if(tag==='</g>')stack.pop();
    else if(stack.at(-1)&&!tag.includes('fill="none"')){
      const poly=tag.match(/points="([^"]+)"/)[1].split(' ').map(pair=>pair.split(',').map(Number));
      faces.push({poly,owner:stack.at(-1)});
    }
  }
  return (x,z,h)=>{
    const a=ox+.866*(x+z)*scale,b=oy+((x-z)/2-h)*scale;
    return faces.findLast(({poly})=>{
      let inside=false;
      for(let i=0,j=poly.length-1;i<poly.length;j=i++){
        const [u,v]=poly[i],[r,s]=poly[j];
        if((v>b)!==(s>b)&&a<u+(r-u)*(b-v)/(s-v))inside=!inside;
      }
      return inside;
    })?.owner;
  };
}

test('axonometric exposed fronts are selectable and preserve depth against fixtures and fridge',()=>{
  for(const layout of [plan,{...plan,bands:[...bands].reverse(),items:[...items].reverse()}]){
    const svg=draw(room,layout,{...view,iso:true,labels:false},1200,900);
    const at=inspect(svg);
    assert.equal(at(525,2400,500),'C1','exposed 150 mm of the panel');
    assert.equal(at(850,2400,500),'C1','door beneath the sink');
    assert.equal(at(200,2400,500),'B','neighbouring counter covers the rest of the panel');
    assert.equal(at(50,2850,850),'flue','the flue is in front of the junction');
    assert.equal(at(1200,2850,850),'fridge','fridge hides part of the merged countertop');
  }
});

test('a standalone cabinet has visible opening handles and can be shown without any services',()=>{
  const standalone={...plan,items:[],services:[],cornerCabinets:[{...corner,mergedWith:null}]};
  for(const iso of [false,true]){
    const svg=draw(room,standalone,{...view,iso,services:false},1000,800);
    assert.match(svg,/>左封板<\/text>/);
    assert.match(svg,/stroke="#216b60" stroke-width="2" stroke-linecap="round"/);
    assert.doesNotMatch(svg,/data-service=/);
  }
});
