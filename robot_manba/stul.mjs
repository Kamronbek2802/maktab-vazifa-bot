// Stul va tarvuz: robot dam olganda o'tirib yeydi. Referat bot robotida ham shu fayl nusxasi bor
import{Group,Mesh,CylinderGeometry,SphereGeometry,CapsuleGeometry,ExtrudeGeometry,Shape,MeshStandardMaterial}from'three';
const mat=(color,o={})=>new MeshStandardMaterial({color,roughness:.6,metalness:0,...o});
const qosh=(ota,g,m,p=[0,0,0],s=[1,1,1],r=[0,0,0])=>{const q=new Mesh(g,m);q.position.set(...p);q.scale.set(...s);q.rotation.set(...r);ota.add(q);return q};
// yuza y=0 da, oyoqlari pastga b gacha
export function stulYarat(ota,yostiq,b=.66){const g=new Group;ota.add(g);const yo=mat('#C68642'),yt=mat('#A96C30');
 qosh(g,new CylinderGeometry(.8,.74,.1,44),yo,[0,-.13,0],[1,1,.86]);qosh(g,new SphereGeometry(.76,40,20),mat(yostiq,{roughness:.85}),[0,-.05,0],[1,.13,.86]);
 for(const x of[-1,1]){for(const z of[-1,1])qosh(g,new CylinderGeometry(.075,.055,b-.12,14),yt,[x*.6,-.15-(b-.12)/2,z*.42],[1,1,1],[-z*.1,0,x*.12]);qosh(g,new CapsuleGeometry(.07,1.3,6,14),yo,[x*.8,.6,-.5],[1,1,1],[-.06,0,-x*.07])}
 qosh(g,new CapsuleGeometry(.045,1.1,6,12),yt,[0,-.4,.44],[1,1,1],[0,0,Math.PI/2]);
 for(const y of[.35,.75])qosh(g,new CapsuleGeometry(.07,1.5,6,14),yt,[0,y,-.52],[1,1,1],[0,0,Math.PI/2]);
 return g}
// tarvuz tilimi: uchi tepada, har luqmada bittasi ko'rinadi (0 butun, 3 oxirgi bo'lak)
export function tarvuzYarat(ota){const g=new Group;ota.add(g);const Q={depth:.12,bevelEnabled:true,bevelSize:.012,bevelThickness:.012,bevelSegments:2},qiz=mat('#F2384A',{roughness:.45}),oq=mat('#E9F7D0'),ya=mat('#23913F'),qo=mat('#2A1418',{roughness:.3});
 const en=y=>.4*(.5-y)/.68,kes=[.5,.3,.12,-.04],past=x=>-.18-.1*(1-(x/.4)**2),yoy=(a,b)=>{const s=new Shape;for(let i=0;i<=20;i++){const x=-.4+i*.04;s[i?'lineTo':'moveTo'](x*(1+a*.35),past(x)-a)}for(let i=20;i>=0;i--){const x=-.4+i*.04;s.lineTo(x*(1+b*.35),past(x)-b)}s.closePath();return new ExtrudeGeometry(s,Q)};
 const L=kes.map((h,k)=>{const q=new Group;g.add(q);const s=new Shape,w=en(h);for(let i=0;i<=20;i++){const x=-.4+i*.04;s[i?'lineTo':'moveTo'](x,past(x))}
  if(k)for(let i=0;i<=24;i++){const u=1-i/12;s.lineTo(u*w,h-.075*Math.abs(Math.cos(u*Math.PI)))}else s.lineTo(0,h);s.closePath();qosh(q,new ExtrudeGeometry(s,Q),qiz);
  for(const[x,y]of[[0,.24],[-.1,.08],[.1,.06],[-.2,-.1],[0,-.08],[.2,-.1]])if(y<h-.1)qosh(q,new SphereGeometry(.026,10,8),qo,[x,y,.135],[.75,1.25,.5]);return q});
 qosh(g,yoy(.05,0),oq);qosh(g,yoy(.13,.05),ya);g.children.forEach(q=>q.position.z-=.06);
 return{g,qoy(n){L.forEach((q,i)=>q.visible=i==n)}}}
// v: yeyish boshlanganidan beri o'tgan vaqt. bor: tilim qo'lda, og: og'ziga ko'tarilgan, n: nechanchi bo'lak, ogiz: ochilishi
const B=3.8,DAM=7;export const DAVRA=4*B+DAM;
export function yeHol(v){const q=v%(4*B+DAM),k=Math.floor(q/B),p=q-k*B;if(k>3)return{bor:0,og:0,n:3,ogiz:p<1.6&&k==4?chay(q):0,toq:q>4*B+1.6};
 const yedi=p>1.05;return{bor:yedi&&k==3?0:1,og:p>.25&&p<1.25?1:0,n:Math.min(3,k+(yedi?1:0)),ogiz:p>.6&&!yedi?1:p>1.3&&p<3.3?chay(q):0,toq:false}}
const chay=q=>.12+.24*Math.abs(Math.sin(q*7));
