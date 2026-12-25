// Robotlarning qishki kiyimi (foydalanuvchi talabi 2026-12-25): to'qilgan sharf, qo'lqop, qalpoq, quloqchin. Dekabr-fevralda robot.js yoqadi.
// Bir xil nusxasi: maktab-vazifa-bot/robot_manba, English_kurs_bot/robot_manba, referat-bot/deploy/robot_manba. G = gavda guruhi (bo'yin y=.56), K = kalla guruhi.
import{Group,Mesh,SphereGeometry,CylinderGeometry,TorusGeometry,CapsuleGeometry,MeshStandardMaterial,CanvasTexture,RepeatWrapping,SRGBColorSpace}from'three';
const qosh=(ota,g,m,p=[0,0,0],s=[1,1,1],r=[0,0,0])=>{const q=new Mesh(g,m);q.position.set(...p);q.scale.set(...s);q.rotation.set(...r);ota.add(q);return q};
const guruh=(ota,...p)=>{const g=new Group;g.position.set(...p);ota.add(g);return g};
// to'qima: «V» halqalar, ustiga yo'l-yo'l rang. yollar: [rang, ulush]...
function toqima(yollar,rx,ry,tik=false){const c=document.createElement('canvas');c.width=c.height=256;const x=c.getContext('2d');let y=0;const jami=yollar.reduce((a,b)=>a+b[1],0);
 for(const[r,u]of yollar){const h=u/jami*256;x.fillStyle=r;tik?x.fillRect(y,0,h+1,256):x.fillRect(0,y,256,h+1);y+=h}
 x.lineCap='round';for(let i=0;i<8;i++)for(let j=-1;j<9;j++){const a=i*32,b=j*32;x.lineWidth=5;x.strokeStyle='rgba(0,0,0,.17)';x.beginPath();x.moveTo(a+2,b);x.lineTo(a+16,b+20);x.lineTo(a+30,b);x.stroke();x.lineWidth=4;x.strokeStyle='rgba(255,255,255,.2)';x.beginPath();x.moveTo(a+2,b+7);x.lineTo(a+16,b+27);x.lineTo(a+30,b+7);x.stroke()}
 const t=new CanvasTexture(c);t.colorSpace=SRGBColorSpace;t.anisotropy=8;t.wrapS=t.wrapT=RepeatWrapping;t.repeat.set(rx,ry);return t}
const jun=(yollar,rx,ry,tik)=>new MeshStandardMaterial({map:toqima(yollar,rx,ry,tik),roughness:.95,metalness:0});
const momiq=rang=>new MeshStandardMaterial({color:rang,roughness:1,metalness:0});
// momiq shar: yuzasi g'adir-budir
const momiqShar=(r,seg=40)=>{const g=new SphereGeometry(r,seg,seg*.7|0),a=g.attributes.position;for(let i=0;i<a.count;i++){const x=a.getX(i)/r,y=a.getY(i)/r,z=a.getZ(i)/r,k=1+.045*Math.sin(x*19+y*7)*Math.sin(y*17+z*9)+.035*Math.sin(z*23+x*11);a.setXYZ(i,a.getX(i)*k,a.getY(i)*k,a.getZ(i)*k)}g.computeVertexNormals();return g};

// yollar: sharf ranglari; popuk: uchidagi shokila rangi
export function sharf(G,yollar,popuk){
 const uzun=jun(yollar.concat(yollar),5,1.5,true),uch=jun(yollar.concat(yollar),1.4,1.1);
 qosh(G,new TorusGeometry(.43,.155,18,72),uzun,[0,.56,.02],[1.08,1.02,.92],[Math.PI/2-.06,0,0]);
 qosh(G,new SphereGeometry(.17,24,18),jun([[yollar[0][0],1]],2,2),[.2,.44,.5],[1.05,.95,.7],[0,.3,0]);
 return[[.16,.4,.53,.12,.42],[.3,.4,.47,.42,.3]].map(([x,y,z,r,L],i)=>{const u=guruh(G,x,y,z);u.rotation.z=r;const q=guruh(u,0,0,0);
  qosh(q,new CapsuleGeometry(.105,L,8,20),uch,[0,-L/2-.04,0],[1,1,.42]);const p=momiq(popuk);for(let k=-2;k<=2;k++)qosh(q,new CapsuleGeometry(.02,.09,4,8),p,[k*.04,-L-.17+Math.abs(k)*.012,0],[1,1,1],[0,0,k*.1]);q.userData={i,r};return q})}
// qo'lqop: panja sharini yopadi, bosh barmog'i ichkariga qaraydi. qL, qR - qo'l guruhlari
export function qolqop(qL,qR,rang,par='#FFFFFF'){const m=jun([[rang,1]],3,2),p=momiq(par);[[qL,-1],[qR,1]].forEach(([e,k])=>{
 qosh(e,new SphereGeometry(.215,30,24),m,[.1*k,-.48,.05],[.98,1.2,.95]);qosh(e,new SphereGeometry(.085,18,14),m,[.1*k-k*.17,-.44,.13],[.85,1.35,.9],[0,0,k*.55]);
 const h=new TorusGeometry(.15,.07,14,40);qosh(e,h,p,[.1*k,-.27,.05],[1,1,.95],[Math.PI/2,0,0])})}
// boshga kiyiladigan to'qilgan qalpoq (kalla: 1.2/.86/.95 * .92 shar). teshik: tepasidan nihol chiqadi, pompon qo'yilmaydi
export function qalpoq(K,yollar,hoshiya,pompon){const b=guruh(K,0,.02,-.06);b.rotation.x=-.2;const th=.93,R=.975;
 qosh(b,new SphereGeometry(R,64,36,0,Math.PI*2,0,th+.05),jun(yollar,9,1.2),[0,R*Math.cos(th)*(.95-1.42),0],[1.2,1.42,.98]);
 const y=R*.95*Math.cos(th),r=R*Math.sin(th);qosh(b,new TorusGeometry(r,.105,18,90),jun([[hoshiya,1]],16,1),[0,y,0],[1.2,.98,1.35],[Math.PI/2,0,0]);
 if(pompon)qosh(b,momiqShar(.24),momiq(pompon),[0,R*(1.42-.47*Math.cos(th))+.13,0]);return b}
// momiq quloqchin: tasmasi boshdan oshib o'tadi
export function quloqchin(K,rang,tasma){const m=momiq(rang),t=new MeshStandardMaterial({color:tasma,roughness:.45});
 qosh(K,new TorusGeometry(1.02,.06,14,70,Math.PI),t,[0,-.02,-.02],[1.09,.9,1]);
 for(const s of[-1,1]){qosh(K,new CylinderGeometry(.2,.2,.1,32),t,[1.2*s,-.04,-.02],[1,1,1],[0,0,Math.PI/2]);qosh(K,momiqShar(.31),m,[1.1*s,-.04,-.0],[.62,1,1])}}
// sharf uchlari shamolda hilpiraydi. t - vaqt, vx/vy - uchish tezligi
export const hilpira=(uchlar,t,vx=0,vy=0)=>uchlar.forEach((q,i)=>{const k=Math.min(1,Math.hypot(vx,vy));q.rotation.z=Math.sin(t*(1.7+k*6)+i*1.1)*(.05+k*.16)-vx*.5;q.rotation.x=-(.05+k*.35)-Math.sin(t*(1.4+k*5)+i)*(.04+k*.1)});
// kiyintirish: tur bo'yicha
export function kiyintir(A,tur){let u;A.n.position.x-=.15;A.n.position.y-=.06;A.n.rotation.y=-.28;
 if(tur=='maktab'){u=sharf(A.g,[['#E4572E',3],['#FFF3DF',1.2]],'#FFF3DF');qolqop(A.qL,A.qR,'#E4572E')}
 else if(tur=='oila'){u=sharf(A.g,[['#F4F0E6',2],['#F2A93B',1]],'#F2A93B');qolqop(A.qL,A.qR,'#F2A93B');qalpoq(A.k,[['#2FB58C',3],['#F4F0E6',.7],['#2FB58C',.7],['#F4F0E6',.7]],'#F4F0E6');A.barg.position.y+=.16;A.barg.scale.setScalar(.8)}
 else if(tur=='english'){u=sharf(A.g,[['#FFC93C',2.2],['#1D3B8B',1.1]],'#1D3B8B');qolqop(A.qL,A.qR,'#FFC93C');qalpoq(A.k,[['#FFC93C',2.6],['#1D3B8B',.9],['#FFC93C',.7],['#1D3B8B',.9]],'#1D3B8B','#FFC93C')}
 else{u=sharf(A.g,[['#F0508C',2.4],['#FFF1F7',1]],'#FFF1F7');qolqop(A.qL,A.qR,'#F0508C')}
 return u}
