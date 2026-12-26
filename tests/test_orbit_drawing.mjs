import assert from 'node:assert/strict';
import test from 'node:test';
import {draw} from '../public/drawing.js';

const rect=(x,z,w,d)=>[[x,z],[x+w,z],[x+w,z+d],[x,z+d]];
const bands=[{id:'A',polygon:rect(0,3000,3000,-600),depth:600,normal:[0,-1]}];
const room={width:3000,height:3000,area:9,outline:rect(0,0,3000,3000),bands,
  windows:[],doors:[],obstacles:[],utilities:[]};
const items=[{type:'fridge',name:'冰箱',band:'A',polygon:rect(1500,3000,800,-600)}];
const services=[
  {type:'flue',point:[1350,2850],polygon:rect(1200,3000,300,-300)},
  {type:'gasPipe',point:[50,2950],polygon:rect(0,3000,100,-100),width:100,depth:100},
  {type:'gasMeter',point:[225,2775],polygon:rect(100,2900,250,-250)}
];
const render=(azimuth,elevation,reverse=false,w=1100,h=900)=>draw(room,
  {bands,items,services:reverse?[...services].reverse():services},
  {iso:true,x:0,y:0,zoom:1,azimuth,elevation,labels:w<400},w,h);
const vertices=s=>s.split(' ').map(p=>p.split(',').map(Number));

// Probe the last solid face painted at a world point. This deliberately tests
// SVG paint order, not the order of input objects or their projected centers.
function visible(svg,a,b,[x,z,h]){
  const scale=Number(svg.match(/data-iso-scale="([^"]+)"/)[1]);
  const [ox,oy]=svg.match(/data-iso-origin="([^"]+)"/)[1].split(',').map(Number);
  a*=Math.PI/180; b*=Math.PI/180;
  const u=ox+scale*(Math.cos(a)*x+Math.sin(a)*z)*.866/(Math.sqrt(3)/2)/Math.cos(b);
  const v=oy+scale*((Math.sin(a)*x-Math.cos(a)*z)*Math.tan(b)-h);
  let owner;
  for(const [,id,points] of svg.matchAll(/<g data-(?:band|service|item)="([^"]+)"><polygon points="([^"]+)"/g)){
    const poly=vertices(points);
    let hit=false;
    for(let i=0,j=poly.length-1;i<poly.length;j=i++){
      const [l,t]=poly[i],[r,d]=poly[j];
      if((t>v)!==(d>v)&&u<l+(r-l)*(v-t)/(d-t))hit=!hit;
    }
    if(hit)owner=id;
  }
  return owner;
}

test('orbit reverses occlusion and steep views clear the fridge in either input order',()=>{
  for(const reverse of [false,true]){
    for(const [a,b,expected] of [[57,28,'fridge'],[237,28,'flue'],[57,80,'flue']]){
      assert.equal(visible(render(a,b,reverse),a,b,[1350,2850,1150]),expected);
    }
    for(const [a,expected] of [[45,'gasMeter'],[225,'gasPipe']]){
      assert.equal(visible(render(a,32,reverse),a,32,[50,2950,1040]),expected);
    }
  }
});

test('a full turn restores geometry and elevation is clamped',()=>{
  const geometry=(a,b)=>[...render(a,b).matchAll(/points="([^"]+)"/g)].map(m=>m[1]);
  assert.deepEqual(geometry(),geometry(45,Math.atan(1/Math.SQRT2)*180/Math.PI));
  assert.notDeepEqual(geometry(37,23),geometry(38,23));
  assert.deepEqual(geometry(37,23),geometry(397,23));
  assert.deepEqual(geometry(-30,40),geometry(330,40));
  assert.deepEqual(geometry(5,-20),geometry(5,12));
  assert.deepEqual(geometry(5,95),geometry(5,80));
});

test('cardinal directions and elevation limits remain finite and fit narrow screens',()=>{
  for(const a of [0,90,180,270])for(const b of [12,80]){
    const svg=render(a,b,false,340,390);
    assert.doesNotMatch(svg,/NaN|Infinity|undefined/);
    for(const [,points] of svg.matchAll(/<polygon points="([^"]+)"/g)){
      assert.ok(vertices(points).every(([x,y])=>x>=0&&y>=0&&x<=340&&y<=390));
    }
  }
});
