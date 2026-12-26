// Run with node --test tests/test_drawing.mjs. All geometry is in x,z millimetres.
import assert from 'node:assert/strict';
import test from 'node:test';
import { draw } from '../public/drawing.js';

const rect = (x,z,w,d) => [[x,z],[x+w,z],[x+w,z+d],[x,z+d]];
const right = (start,end) => [[3000,start],[3000,end],[2400,end],[2400,start]];
const bands = [
  {id:'A', side:'上', normal:[0,-1], polygon:rect(0,3000,3000,-600)},
  {id:'B', side:'右', normal:[-1,0], polygon:right(3000,0)}
].map(b => ({...b,start:0,end:3000,length:3000,depth:600}));
const room = {
  width:3000, height:3000, area:9, outline:rect(0,0,3000,3000), bands,
  windows:[], doors:[], obstacles:[], utilities:[], applianceCabinets:[], fixedServices:[]
};
const items = [
  {type:'fridge', name:'冰箱', band:'A', offset:1500, polygon:rect(1500,3000,800,-600)},
  {type:'sink', name:'水槽', band:'B', offset:1700, polygon:right(1300,500)},
  {type:'cooktop', name:'灶台', band:'A', offset:0, polygon:rect(0,3000,800,-600)}
].map(i => ({...i,width:800,depth:600,normal:bands.find(b=>b.id===i.band).normal}));
const swapped = items.map(i => i.band==='B' ? i :
  {...i,offset:1500-i.offset,polygon:rect(1500-i.offset,3000,800,-600)});
const services = [
  {type:'flue', name:'烟道', point:[1350,2850], polygon:rect(1200,3000,300,-300), width:300, depth:300, height:2800},
  {type:'waste', name:'废水立管', point:[100,100], polygon:rect(0,0,200,200), width:200, depth:200, height:2800}
];
const view = {iso:true, labels:false, dims:false, candidates:false, clearance:false, services:true, zoom:1, x:0, y:0};

function projection(svg) {
  const scale = Number(svg.match(/data-iso-scale="([^"]+)"/)?.[1]);
  const [ox,oy] = (svg.match(/data-iso-origin="([^"]+)"/)?.[1] ?? '').split(',').map(Number);
  assert.ok(scale > 0 && Number.isFinite(ox+oy), 'missing axonometric projection metadata');
  return (x,z,h) => [ox+(x+z)*.866*scale, oy+((x-z)*.5-h)*scale];
}

function contains(points, [x,y]) {
  let inside = false;
  for (let i=0, j=points.length-1; i<points.length; j=i++) {
    const [u,v]=points[i], [a,b]=points[j];
    if ((v>y)!==(b>y) && x < u+(a-u)*(y-v)/(b-v)) inside=!inside;
  }
  return inside;
}

// Follow SVG paint order and the enclosing click targets. Only the solid faces
// use absolute polygon points. Icons and dimension paths do not cover the probes.
function inspect(svg) {
  const stack=[], faces=[], labels=[];
  const visible=svg.replace(/<defs\b[\s\S]*?<\/defs>/g,'');
  for (const [tag] of visible.matchAll(/<g\b[^>]*>|<\/g>|<polygon\b[^>]*>|<text\b[^>]*>[^<]*<\/text>/g)) {
    if (tag==='</g>') { stack.pop(); continue; }
    const owner=tag.match(/data-(?:band|item|service)="([^"]+)"/)?.[1] ?? stack.at(-1);
    if (tag.startsWith('<g')) stack.push(owner);
    else if (tag.startsWith('<text')) labels.push({owner,tag});
    else if (owner && !tag.includes('fill="none"')) {
      const points=tag.match(/\bpoints="([^"]+)"/)[1].trim().split(/\s+/).map(p=>p.split(',').map(Number));
      faces.push({owner,points});
    }
  }
  return {labels, at:p=>faces.findLast(f=>contains(f.points,p))?.owner};
}

test('the foreground counter hides the fridge base, and the fridge hides the flue', () => {
  const reverse = arr => [...arr].reverse();
  for (const plan of [{bands,items,services}, {bands:reverse(bands),items:reverse(items),services:reverse(services)}]) {
    const svg=draw(room,plan,view,1200,900);
    const project=projection(svg), {at}=inspect(svg);
    // Every point (x+t, z-t, h+t) projects to the same pixel.
    assert.equal(at(project(2130,2400,260)), 'B', 'B countertop at (2720,1810,850)');
    assert.equal(at(project(1350,2850,1150)), 'fridge', 'fridge face at (1800,2400,1600)');
  }
  const clear=draw(room,{bands,items:swapped,services},view,1200,900);
  assert.equal(inspect(clear).at(projection(clear)(1350,2850,1150)), 'flue', 'visible after moving the fridge');
});

test('a hidden flue still has a selectable annotation', () => {
  const svg=draw(room,{bands,items,services},{...view,labels:true},1200,900);
  assert.ok(inspect(svg).labels.some(({owner,tag})=>owner==='flue' && tag.includes('烟道')));
});

test('the meter hides a rear pipe but a foreground pipe stays visible', () => {
  const pipe=(x,z)=>({type:'gasPipe', point:[x,z], width:100, depth:100, polygon:rect(x-50,z-50,100,100)});
  const meter=z=>({type:'gasMeter', point:[175,z-175], polygon:rect(0,z,350,-350)});
  const sample=(pair,p)=>{
    const svg=draw(room,{bands,items:[],services:pair},view,900,700);
    return inspect(svg).at(projection(svg)(...p));
  };
  for(const reverse of [false,true]){
    const rear=[pipe(50,2950),meter(2900)], front=[pipe(300,2600),meter(3000)];
    if(reverse){rear.reverse();front.reverse()}
    assert.equal(sample(rear,[85,2915,1040]),'gasMeter');
    assert.equal(sample(front,[335,2565,1000]),'gasPipe');
  }
});

test('narrow view and SVG export fit the tallest corner without invalid coordinates', () => {
  for (const [w,h] of [[360,430],[1300,1050]]) {
    const svg=draw(room,{bands,items:swapped,services},{...view,labels:true},w,h);
    assert.doesNotMatch(svg,/NaN|Infinity|undefined/);
    const [x,y]=projection(svg)(0,3000,1900);
    assert.ok(x>=0 && x<=w && y>=0 && y<=h, 'fridge corner should fit the viewport');
  }
});
