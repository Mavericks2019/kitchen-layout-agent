import assert from 'node:assert/strict';
import test from 'node:test';
import {draw} from '../public/drawing.js';

const view={x:0,y:0,zoom:1,labels:true,dims:true,services:true};
const rect=(x,z,w,d)=>[[x,z],[x+w,z],[x+w,z+d],[x,z+d]];
const readPoints=str=>str.split(' ').map(pair=>pair.split(',').map(Number));
const center=pts=>pts.reduce(([x,z],[a,b])=>[x+a/pts.length,z+b/pts.length],[0,0]);
const near=(a,b)=>assert.ok(Math.hypot(a[0]-b[0],a[1]-b[1])<.02,JSON.stringify([a,b]));
const roomFor=outline=>({
  outline,width:Math.max(...outline.map(p=>p[0])),height:Math.max(...outline.map(p=>p[1])),
  doors:[],windows:[],obstacles:[],bands:[],utilities:[]
});
function shaft(type,id,recessPolygon){
  const point=center(recessPolygon), width=type==='flue'?300:200;
  return {type,point,width,depth:width,height:2800,zone:'recess',recessId:id,recessPolygon,
    polygon:rect(point[0]-width/2,point[1]-width/2,width,width)};
}

// Local x,z coordinates of the two source outlines. No .runtime files are
// required for the test. The shallow 57.5 mm step in 570 is not a shaft.
const cases=[
  [570,roomFor([[1925.48,2767.76],[514.96,2767.76],[514.96,2354.21],[0,2354.21],
    [0,57.5],[870.66,57.5],[870.66,0],[1925.48,0]]),rect(0,2354.21,514.96,413.55)],
  [620,roomFor([[531.004,0],[531.004,489.198],[0,489.198],[0,3673.993],
    [1980.924,3673.993],[1980.924,0]]),rect(0,0,531.004,489.198)]
];

function projection(svg){
  const scale=Number(svg.match(/data-iso-scale="([^"]+)"/)[1]);
  const [x,y]=svg.match(/data-iso-origin="([^"]+)"/)[1].split(',').map(Number);
  return ([u,v],h)=>[x+.866*(u+v)*scale,y+((u-v)/2-h)*scale];
}
function cap(svg,type){
  const groups=[...svg.matchAll(/<g data-service="([^"]+)"><polygon points="([^"]+)"/g)];
  return center(readPoints(groups.findLast(m=>m[1]===type)[2]));
}

for(const [id,room,recess] of cases)test('outside flue in '+id+' stays centered at preview and export size',()=>{
  const flue=shaft('flue','R1',recess);
  const plan={services:[flue]};
  for(const [w,h] of [[360,390],[1300,1050]]){
    const svg=draw(room,plan,view,w,h);
    const pocket=readPoints(svg.match(/<polygon points="([^"]+)"[^>]*data-recess="R1"/)[1]);
    const mark=readPoints(svg.match(/data-service="flue"[^>]*><title>烟道<\/title><polygon points="([^"]+)"/)[1]);
    near(center(pocket),center(mark));
    assert.ok(pocket.every(([x,y])=>x>0&&x<w&&y>0&&y<h));
    assert.ok(svg.indexOf('data-recess="R1"')<svg.indexOf('url(#shadow)'));
    assert.ok(svg.indexOf('data-service="flue"')>svg.indexOf('url(#shadow)'));
    const iso=draw(room,plan,{...view,iso:true},w,h);
    near(cap(iso,'flue'),projection(iso)(flue.point,1150));
    assert.doesNotMatch(svg+iso,/NaN|Infinity|undefined/);
    assert.doesNotMatch(draw(room,plan,{...view,services:false},w,h),/data-(?:service|recess)=/);
  }
});

test('a second external shaft receives the drain endpoint and fits the projected ground',()=>{
  const room=roomFor([[2000,3000],[500,3000],[500,2500],[0,2500],[0,0],[1500,0],[1500,500],[2000,500]]);
  const flue=shaft('flue','R1',rect(0,2500,500,500));
  const waste=shaft('waste','R2',rect(1500,0,500,500));
  waste.route=[[700,300],[700,150],[1400,150],waste.point];
  const plan={services:[flue,waste]};
  const svg=draw(room,plan,view,1300,1050);
  assert.equal([...svg.matchAll(/data-recess=/g)].length,2);
  const route=readPoints(svg.match(/<polyline points="([^"]+)"/)[1]);
  const circle=svg.match(/data-service="waste"[^>]*><title>废水立管<\/title><circle cx="([^"]+)" cy="([^"]+)"/);
  near(route.at(-1),[Number(circle[1]),Number(circle[2])]);
  const iso=draw(room,plan,{...view,iso:true},1300,1050);
  const project=projection(iso);
  near(cap(iso,'waste'),project(waste.point,1150));
  assert.ok(project([2000,0],0)[1]<=1050-80,'front rim must stay above the bottom controls');
});

test('only a full-height recess shaft behind the fridge gets a taller section',()=>{
  const [,room,recess]=cases[0];
  const flue=shaft('flue','R1',recess);
  const fridge={type:'fridge',name:'冰箱',polygon:rect(0,2354.21,630,-600)};
  for(const zone of ['recess','wall']){
    const svg=draw(room,{items:[fridge],services:[{...flue,zone}]},{...view,iso:true},900,780);
    const height=zone==='recess'?1900:1150;
    near(cap(svg,'flue'),projection(svg)(flue.point,height));
  }
});
