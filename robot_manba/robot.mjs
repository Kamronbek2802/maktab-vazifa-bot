// Yuksalish robotlari (foydalanuvchi tanlovi 2026-12-25): maktab — «Do'ppili» (olovrang), oila — «Nihol» (yashil, boshida ikki barg, ko'ksida yurak).
// webapp/robot/robot3d.js shundan yig'iladi: node robot_manba/yig.mjs. Boshqaruvi webapp/robot/robot.js da. Holatlar: bosh, salom, erka, oyla, gap, uyqu, xursand
import {WebGLRenderer,Scene,PerspectiveCamera,Group,Mesh,SphereGeometry,CylinderGeometry,TorusGeometry,LatheGeometry,TubeGeometry,CatmullRomCurve3,Vector3,SplineCurve,ExtrudeGeometry,Shape,Vector2,MeshStandardMaterial,MeshBasicMaterial,CanvasTexture,RepeatWrapping,SRGBColorSpace,DirectionalLight,HemisphereLight,NeutralToneMapping,MathUtils}from'three';
import{muhit,nafas}from'./muhit.mjs';
import{kiyintir,hilpira}from'./qish.mjs';
import{oshxona,ushla}from'./taom.mjs';
import{stulYarat,yeHol,DAVRA}from'./stul.mjs';

const OQ='#FFFBF5',ZAR='#FB8204',YASH='#0F8B7A',BARG='#3CC78F',QORA='#1B1A22',KUL='#3B3A44';
const mat=(color,o={})=>new MeshStandardMaterial({color,roughness:.34,metalness:.04,...o});
const tuval=(w,h,f)=>{const c=document.createElement('canvas');c.width=w;c.height=h;const x=c.getContext('2d');f?.(x);const t=new CanvasTexture(c);t.colorSpace=SRGBColorSpace;t.anisotropy=8;return{c,x,t}};
const qosh=(ota,g,m,p=[0,0,0],s=[1,1,1],r=[0,0,0])=>{const q=new Mesh(g,m);q.position.set(...p);q.scale.set(...s);q.rotation.set(...r);ota.add(q);return q};
const guruh=(ota,...p)=>{const g=new Group;g.position.set(...p);ota.add(g);return g};
const shar=(r=1)=>new SphereGeometry(r,48,36);

// maktab logotipi «Y» (index.html .logo rasmidan chizilgan, 256x156)
const belgi=(k,q=.22)=>{const s=new Shape,X=x=>(x-128)/128*k,Y=y=>(78-y)/128*k,B=(...a)=>s.bezierCurveTo(...a.map((v,i)=>i%2?Y(v):X(v)));
 s.moveTo(X(2),Y(3));s.lineTo(X(12),Y(1));B(70,1,115,35,128,86);B(141,35,186,1,244,1);s.lineTo(X(254),Y(3));s.lineTo(X(254),Y(69));B(210,72,168,108,166,154);s.lineTo(X(90),Y(154));B(88,108,46,72,2,69);s.closePath();
 const g=new ExtrudeGeometry(s,{depth:k*q,bevelEnabled:true,bevelSize:k*.05,bevelThickness:k*.05,bevelSegments:3,curveSegments:20});g.center();return g};
// Oila roboti: yurak va barg
const yurak=k=>{const s=new Shape;s.moveTo(0,-.9*k);s.bezierCurveTo(-1.5*k,.1*k,-.95*k,1.15*k,0,.45*k);s.bezierCurveTo(.95*k,1.15*k,1.5*k,.1*k,0,-.9*k);const g=new ExtrudeGeometry(s,{depth:k*.3,bevelEnabled:true,bevelSize:k*.12,bevelThickness:k*.12,bevelSegments:4,curveSegments:20});g.center();return g};
const bargcha=k=>{const s=new Shape;s.moveTo(0,0);s.bezierCurveTo(.1*k,.75*k,.65*k,.95*k,1.25*k,.8*k);s.bezierCurveTo(1.2*k,.2*k,.7*k,-.15*k,0,0);return new ExtrudeGeometry(s,{depth:k*.08,bevelEnabled:true,bevelSize:k*.05,bevelThickness:k*.05,bevelSegments:4,curveSegments:20})};

// ---- qora do'ppi, logotipdagi oq qalampir naqshi bilan
const qalampir=(x,cx,cy,k,o)=>{x.save();x.translate(cx,cy);x.scale(o?-k:k,k);x.rotate(.2);x.fill(new Path2D('M-13,9 C-17,-1 -9,-11 3,-14 C9,-15 13,-13 12,-9 C10,-12 6,-11 3,-10 C-5,-6 -7,1 -6,8 C-6,12 -11,13 -13,9Z'));x.restore()};
function doppi(ota,p,olcham=1,r=[-.05,Math.PI/4,0]){
 const yon=tuval(1024,192,x=>{x.fillStyle=QORA;x.fillRect(0,0,1024,192);x.fillStyle=x.strokeStyle='#fff';
  for(let i=0;i<4;i++){const c=i*256+128;x.fillStyle='#fff';qalampir(x,c-46,74,3);qalampir(x,c+46,74,3,true);x.lineWidth=6;for(let j=0;j<4;j++){x.beginPath();x.arc(c-96+j*64,150,24,1.15*Math.PI,1.85*Math.PI);x.stroke()}x.fillStyle='#45434F';x.fillRect(i*256-2,0,4,192)}
  x.setLineDash([13,11]);x.lineWidth=7;x.beginPath();x.moveTo(0,172);x.lineTo(1024,172);x.stroke()});
 const tepa=tuval(256,256,x=>{x.fillStyle=QORA;x.fillRect(0,0,256,256);x.fillStyle='#fff';for(let i=0;i<4;i++){x.save();x.translate(128,128);x.rotate(i*Math.PI/2+Math.PI/4);qalampir(x,0,-46,1.7);x.restore()}x.strokeStyle='#45434F';x.lineWidth=3;x.beginPath();x.moveTo(37,37);x.lineTo(219,219);x.moveTo(219,37);x.lineTo(37,219);x.stroke()});
 const M=o=>mat('#FFFFFF',{map:o.t,roughness:.8});
 // yon devori kvadratga yaqin, tepasi o'rtadan ko'tarilgan. Naqsh har tomonga bittadan tushsin deb aylantirib qo'yiladi
 const g=new CylinderGeometry(.53,.62,.56,96,1),a=g.attributes.position;
 for(let i=0;i<a.count;i++){const x=a.getX(i),z=a.getZ(i),l=Math.hypot(x,z);if(l<.01){a.setY(i,a.getY(i)>0?.4:0);continue}const f=1/((Math.abs(x)/l)**4+(Math.abs(z)/l)**4)**.25;a.setX(i,x*f);a.setZ(i,z*f)}
 g.rotateY(0);g.computeVertexNormals();yon.t.wrapS=RepeatWrapping;yon.t.offset.x=.125;
 const d=qosh(ota,g,[M(yon),M(tepa),M(tepa)],p,[olcham,olcham,olcham],[r[0],r[1]-Math.PI/4,r[2]]);return d}

// ---- yuz: shaffof qavat, chizmasi holatga qarab almashadi
function yuzYarat(o){
 const y=tuval(512,384);y.m=new MeshBasicMaterial({map:y.t,transparent:true,toneMapped:false,depthWrite:false,polygonOffset:true,polygonOffsetFactor:-2});let kalit='';
 const{rang='#fff',nur=null,oraliq=104,ko=[36,60],yonoq='rgba(255,120,150,.8)',ogizY=250,qalin=20,kvadrat=false,ogizsiz=false,yaltir='#fff'}=o;
 y.chiz=(koz,ogiz,pir)=>{const k=[koz,ogiz.toFixed(1),pir].join();if(k==kalit)return;kalit=k;const x=y.x;x.clearRect(0,0,512,384);x.lineCap=x.lineJoin='round';x.strokeStyle=x.fillStyle=rang;x.shadowColor=nur||'transparent';x.shadowBlur=nur?22:0;x.lineWidth=qalin;
  for(const s of[-1,1]){const cx=256+s*oraliq,cy=168,[w,h0]=ko;x.beginPath();
   if(koz=='uyqu'){x.arc(cx,cy-18,w*1.25,.16*Math.PI,.84*Math.PI);x.stroke()}
   else if(koz=='erka'){x.arc(cx,cy+26,w*1.3,1.16*Math.PI,1.84*Math.PI);x.stroke()}
   else if(pir){x.moveTo(cx-w*.8,cy+6);x.lineTo(cx+w*.8,cy+6);x.stroke()}
   else{const h=koz=='oyla'?h0*.75:h0,dx=koz=='oyla'?-10:0,dy=koz=='oyla'?-14:0;kvadrat?x.roundRect(cx-w+dx,cy+dy-h,w*2,h*2,18):x.ellipse(cx+dx,cy+dy,w,h,0,0,7);x.fill();
    if(yaltir){x.save();x.shadowBlur=0;x.fillStyle=yaltir;x.beginPath();x.arc(cx+dx+w*.3,cy+dy-h*.42,w*.32,0,7);x.fill();x.restore()}}}
  x.save();x.shadowBlur=0;x.fillStyle=yonoq;x.globalAlpha=koz=='erka'?1:.55;for(const s of[-1,1]){x.beginPath();x.ellipse(256+s*(oraliq+ko[0]+26),ogizY-16,25,15,0,0,7);x.fill()}x.restore();
  if(!ogizsiz){x.lineWidth=qalin*.75;x.beginPath();
   if(ogiz>.05){x.ellipse(256,ogizY+6,20+8*ogiz,4+22*ogiz,0,0,7);x.fill()}
   else if(koz=='uyqu'){x.ellipse(256,ogizY,9,9,0,0,7);x.fill()}
   else if(koz=='oyla'){x.moveTo(240,ogizY+4);x.lineTo(272,ogizY+4);x.stroke()}
   else{x.arc(256,ogizY-20,koz=='erka'?46:37,.2*Math.PI,.8*Math.PI);x.stroke()}}
  y.t.needsUpdate=true};
 return y}
const sharYuz=r=>new SphereGeometry(r,40,30,Math.PI/2-.95,1.9,Math.PI/2-.8,1.6);

// umumiy bo'laklar
const LL=p=>new LatheGeometry(new SplineCurve(p.map(q=>new Vector2(...q))).getPoints(48),64);
const halqa=(ota,rang,p,k=1)=>{const h=guruh(ota,...p);for(let i=0;i<3;i++)qosh(h,new TorusGeometry((.3-i*.075)*k,.028,10,48),new MeshBasicMaterial({color:rang,transparent:true,opacity:.85-i*.27,toneMapped:false}),[0,-i*.13,0],[1,1,1],[Math.PI/2,0,0]);return h};
const qollar=(g,m,bilak,x=.74,y=.3)=>[-1,1].map(k=>{const e=guruh(g,x*k,y,.04);qosh(e,shar(.19),m,[.1*k,-.46,.05],[.95,1.25,.95]);qosh(e,new TorusGeometry(.15,.04,12,36),bilak,[.1*k,-.27,.05],[1,1,1],[Math.PI/2,0,0]);return e});
const ekran=(k,rang,o,p=[0,-.05,.22])=>{qosh(k,new SphereGeometry(.8,56,40,0,Math.PI,0,Math.PI),mat(rang,{roughness:.14,metalness:.1}),p,[1.18,.68,.94]);const y=yuzYarat(o);qosh(k,sharYuz(.806),y.m,[p[0],p[1],p[2]+.005],[1.18,.72,.945]);return y};
const quloq=(k,m,m2)=>{for(const s of[-1,1]){qosh(k,new CylinderGeometry(.27,.3,.16,40),m,[1.1*s,-.02,0],[1,1,1],[0,0,Math.PI/2]);qosh(k,new CylinderGeometry(.15,.15,.2,32),m2,[1.13*s,-.02,0],[1,1,1],[0,0,Math.PI/2])}};
const TANA=[[0,-.78],[.1,-.76],[.24,-.6],[.4,-.32],[.52,0],[.54,.2],[.46,.4],[.28,.52],[0,.56]];

const SHAKL={
 maktab(t){const zar=mat(ZAR,{roughness:.26}),oq=mat(OQ,{roughness:.25}),qora=mat(KUL),g=guruh(t,0,-.62,0);
  qosh(g,LL(TANA),oq,[0,0,0],[1.12,1,.95]);const n=guruh(g,0,.12,.53);qosh(n,belgi(.23),zar);
  const hal=halqa(g,ZAR,[0,-.82,0]),[qL,qR]=qollar(g,zar,qora),oL=guruh(g,0,0,0),oR=guruh(g,0,0,0),b=guruh(t,0,.02,0),k=guruh(b,0,.68,0);
  qosh(k,shar(.92),zar,[0,0,0],[1.2,.86,.95]);
  const y=ekran(k,'#FFF6EA',{rang:'#2A211B',yaltir:'#fff',ko:[33,47],oraliq:98,yonoq:'rgba(251,130,4,.6)',ogizY:244});
  return{g,b,k,qL,qR,oL,oR,y,n,hal,d:doppi(k,[0,.8,-.05],1.02)}},
 oila(t){const oq=mat(OQ,{roughness:.22,metalness:.06}),yash=mat(YASH,{roughness:.28}),barg=mat(BARG,{roughness:.35}),g=guruh(t,0,-.62,0);
  qosh(g,LL(TANA),yash,[0,0,0],[1.12,1,.95]);const n=guruh(g,0,.12,.55);qosh(n,yurak(.13),mat('#FF8FA8',{emissive:'#FF6F91',emissiveIntensity:.25}));
  const hal=halqa(g,BARG,[0,-.82,0]),[qL,qR]=qollar(g,oq,barg),oL=guruh(g,0,0,0),oR=guruh(g,0,0,0),b=guruh(t,0,.02,0),k=guruh(b,0,.62,0);
  qosh(k,shar(.92),oq,[0,0,0],[1.2,.86,.95]);quloq(k,yash,oq);
  const y=ekran(k,'#0E2A27',{rang:'#D9FFF0',nur:'#2FD6A6',yaltir:null,ko:[31,46],oraliq:96,yonoq:'rgba(255,130,160,.8)',ogizY:244});
  const d=guruh(k,0,.76,0);qosh(d,new CylinderGeometry(.045,.07,.3,24),yash,[0,.12,0]);const bg=bargcha(.5);qosh(d,bg,barg,[.0,.24,-.02]);qosh(d,bg,barg,[-.0,.24,.02],[.8,.8,1],[0,Math.PI,0]);
  return{g,b,k,qL,qR,oL,oR,y,n,hal,barg:d}},
 english(t){const kok=mat('#2F7DF6',{roughness:.24}),oq=mat('#FFFFFF',{roughness:.24}),toq=mat('#1D3B8B',{roughness:.3}),qiz=mat('#FF6B4A',{roughness:.35}),g=guruh(t,0,-.62,0);
  qosh(g,LL(TANA),oq,[0,0,0],[1.12,1,.95]);
  const nt=tuval(256,256,x=>{x.fillStyle='#1D3B8B';x.font='800 150px "Segoe UI",Roboto,sans-serif';x.textAlign='center';x.textBaseline='middle';x.fillText('Aa',128,138)}),n=guruh(g,0,.1,.545);
  qosh(n,new CylinderGeometry(.235,.235,.05,48),mat('#FFD23F',{roughness:.4}),[0,0,0],[1,1,1],[Math.PI/2,0,0]);qosh(n,new CylinderGeometry(.19,.19,.002,48),[mat('#FFF7D6'),new MeshBasicMaterial({map:nt.t,color:'#fff',transparent:true}),mat('#FFF7D6')],[0,0,.03],[1,1,1],[Math.PI/2,Math.PI/2,0]);
  const hal=halqa(g,'#4FA0FF',[0,-.82,0]),[qL,qR]=qollar(g,kok,qiz),oL=guruh(g,0,0,0),oR=guruh(g,0,0,0),b=guruh(t,0,.02,0),k=guruh(b,0,.66,0);
  qosh(k,shar(.92),kok,[0,0,0],[1.2,.86,.95]);
  // tinglash mashqi uchun quloqlik va mikrofon
  if(!qishmi)qosh(k,new TorusGeometry(1.02,.075,16,80,Math.PI),toq,[0,-.02,-.02],[1.08,.92,1]);for(const s of[-1,1]){qosh(k,new CylinderGeometry(.29,.31,.17,44),toq,[1.12*s,-.03,0],[1,1,1],[0,0,Math.PI/2]);qosh(k,new CylinderGeometry(.2,.2,.21,40),qiz,[1.14*s,-.03,0],[1,1,1],[0,0,Math.PI/2])}
  qosh(k,new TubeGeometry(new CatmullRomCurve3([[1.17,-.2,.05],[1.13,-.42,.4],[.86,-.55,.78],[.56,-.56,.98]].map(p=>new Vector3(...p))),40,.032,10),toq);qosh(k,shar(.085),qiz,[.5,-.56,1],[1.35,.95,.95]);
  const y=ekran(k,'#10204F',{rang:'#fff',nur:'#7CC4FF',yaltir:null,ko:[31,46],oraliq:96,yonoq:'rgba(255,140,120,.85)',ogizY:244});
  return{g,b,k,qL,qR,oL,oR,y,n,hal}}};
let qishmi=false;
function yostiqYarat(sahna,rang){const yostiq=new Group;sahna.add(yostiq);const g=new SphereGeometry(1,48,32),a=g.attributes.position;
 for(let i=0;i<a.count;i++){const x=a.getX(i),y=a.getY(i),z=a.getZ(i),m=Math.max(Math.abs(x),Math.abs(z),.001),l=Math.hypot(x,z)||.001,c=1+(l/m-1)*.62;a.setXYZ(i,x*c*1.02,Math.sign(y)*Math.abs(y)**1.05*.44,z*c*.8)}g.computeVertexNormals();
 qosh(yostiq,g,mat(rang,{roughness:.85}));for(const p of[-1,1])for(const q of[-1,1])qosh(yostiq,shar(.09),mat('#fff'),[p*1.0,-.02,q*.78]);return yostiq}


export const DAVR=3.8;
export async function yarat(canvas,tur='maktab',qish=false){qishmi=qish;
 const r=new WebGLRenderer({canvas,alpha:true,antialias:true,powerPreference:'low-power'});r.toneMapping=NeutralToneMapping;
 const sahna=new Scene,kam=new PerspectiveCamera(24,1,.1,50);kam.position.set(0,1.25,10.9);kam.lookAt(0,.1,0);
 sahna.environment=await muhit(r);sahna.environmentIntensity=.5;
 const ch=new DirectionalLight('#FFF6EA',1.7);ch.position.set(-3,5,6);const orq=new DirectionalLight('#FFC48A',1.5);orq.position.set(4,2,-4);sahna.add(ch,orq,new HemisphereLight('#FFFFFF','#B8957A',.6));
 const tana=new Group;sahna.add(tana);const A=SHAKL[tur](tana),uchlar=qish?kiyintir(A,tur):[],yos=yostiqYarat(sahna,{oila:'#A9E3CF',english:'#BFD9FF'}[tur]||'#FFD9A8');yos.position.set(-.72,-1.22,0);yos.rotation.set(.1,0,.03);
 const R1={oila:YASH,english:'#2F7DF6'}[tur]||ZAR,stul=stulYarat(sahna,R1,.6),osh=oshxona(tana,R1);stul.position.y=-1.24;stul.visible=false;
 // vx, vy: uchish tezligi (-1..1), robot shu tomonga engashadi va buriladi
 const J={z:0,x:0,y:0,bz:0,by:0,bx:0,ty:0,tx:0,aL:.18,aR:.18,fL:0,fR:0,yo:0,sq:1,kuch:1,st:0,e:0,og:0},H={stul:0,nom:'bosh',t0:0,qx:0,qy:0,vx:0,vy:0};let t=0,pir=2,pirT=0,yeT=0,ye=null,davra=-1,taomNom;
 const asos=()=>{const h=H.nom,v=t-H.t0,U=Math.min(1,Math.hypot(H.vx,H.vy)),M={z:-H.vx*.3,x:0,y:Math.sin(t*1.9)*.09,bz:Math.sin(t*.9)*.035,by:H.qx*.45,bx:-H.qy*.25,ty:H.vx*.55,tx:Math.abs(H.vx)*.12-H.vy*.12,aL:.2+Math.sin(t*1.9)*.05+U*.35,aR:.2+Math.sin(t*1.9)*.05+U*.35,fL:U*.7,fR:U*.7,yo:0,sq:1,kuch:1+U*.7,st:0,e:0,og:0};
  if(h=='uyqu'){const n=Math.sin(v*2*Math.PI/DAVR-Math.PI/2);return{...M,z:1.36,x:.3,y:-.22,bz:.1,by:.12,bx:.06,ty:0,tx:0,aL:.5,aR:.1,fL:-.9,fR:-1.1,yo:1,sq:1+n*.03,kuch:0}}
  if(h=='erka')return{...M,z:Math.sin(v*5)*.07,bz:H.qx*-.28+Math.sin(v*5)*.07,by:H.qx*.3,bx:.1,y:Math.abs(Math.sin(v*5))*.07,aL:.75+Math.sin(v*10)*.12,aR:.75-Math.sin(v*10)*.12};
  if(h=='xursand')return{...M,z:Math.sin(v*6)*.1,y:Math.abs(Math.sin(v*6))*.28,ty:v<1.1?v/1.1*2*Math.PI:2*Math.PI,aL:2.2+Math.sin(v*12)*.25,aR:2.2-Math.sin(v*12)*.25,kuch:1.6};
  if(h=='salom')return{...M,bz:-.1,aR:1.95+Math.sin(v*9)*.35,fR:-.4,y:.03};
  if(h=='sovuq'){const n=Math.sin(v*17);return{...M,z:n*.022,bz:n*.03,bx:.12,y:-.03,aL:-.16+Math.sin(v*11)*.09,aR:-.16-Math.sin(v*11)*.09,fL:-.95,fR:-.95}}
  if(h=='oyla')return{...M,bz:.14,by:-.25,bx:-.12,aR:.35,fR:-1.9};
  if(h=='gap')return{...M,aL:.45+Math.sin(v*4)*.2,aR:.5+Math.sin(v*4+2)*.25,fL:-.35,fR:-.35,bz:Math.sin(v*3)*.05};
  return M};
 // stulda: 1 faqat o'tiradi, 2 taom yeydi
 const maqsad=()=>{const M=asos(),h=H.nom;if(!H.stul||h=='uyqu'||h=='xursand')return M;Object.assign(M,{st:1,ty:0,tx:0,z:M.z*.4,kuch:0,y:.13+(h=='erka'?M.y:0)});
  if(ye){M.e=ye.bor;M.og=ye.og;M.bx=ye.og?.13:ye.ogiz?.05+ye.ogiz*.12:0;M.by=ye.og?.05:M.by;if(ye.toq){M.fL=M.fR=-.75;M.aL=M.aR=-.12+Math.sin(t*5)*.08}}return M};
 const qoy=()=>{tana.rotation.set(J.tx,J.ty,J.z);tana.position.set(J.x,J.y,0);A.g.scale.set(2-J.sq,J.sq,2-J.sq);A.b.rotation.set(J.bx,J.by,J.bz);A.qL.rotation.set(J.fL,0,-J.aL);A.qR.rotation.set(J.fR,0,J.aR);A.qR.position.set(.74,.3,.04);ushla(osh.h,A.qR,J.e,J.og,t);stul.visible=J.st>.02;stul.scale.setScalar(Math.max(.001,J.st));A.hal.visible=J.kuch>.03;
  yos.scale.setScalar(Math.max(.001,J.yo));yos.visible=J.yo>.02;A.n.rotation.z=Math.sin(t*1.3)*.22;A.hal.children.forEach((q,i)=>q.scale.setScalar(Math.max(.001,(1+.12*Math.sin(t*5-i*1.2))*J.kuch)));
  hilpira(uchlar,t,H.vx,H.vy);A.oL.rotation.x=J.fL*.9;A.oR.rotation.x=J.fR*.9;if(A.barg)A.barg.rotation.z=Math.sin(t*2.1)*.07-J.z*.25;};
 await nafas();await r.compileAsync(sahna,kam);await nafas();
 const chiz=()=>{const h=H.nom,v=t-H.t0;qoy();A.y.chiz(h=='xursand'||ye?.toq?'erka':h=='uyqu'||h=='erka'||h=='oyla'?h:h=='sovuq'?'erka':'bosh',h=='gap'?Math.max(0,.55+.45*Math.sin(v*13)*Math.sin(v*3.7)):ye?ye.ogiz:0,pirT>0);r.render(sahna,kam)};
 return{
  olcham(w,d){r.setPixelRatio(d);r.setSize(w,w,false);chiz()},
  qoy(nom){if(H.nom!=nom){if(H.nom=='xursand')J.ty%=2*Math.PI,J.ty>Math.PI&&(J.ty-=2*Math.PI);H.nom=nom;H.t0=t}},
  qara(x,y){H.qx=x;H.qy=y},uch(x,y){H.vx=x;H.vy=y},stul(n){if(n==2&&H.stul!=2&&!ye){yeT=-.8;davra=-1}H.stul=n},taom(nom){taomNom=nom;davra=-1},
  qadam(dt){t+=dt;if((pir-=dt)<0){pirT=.13;pir=2.2+Math.random()*3.4}pirT-=dt;if(H.stul==2&&H.nom=='bosh'){yeT+=dt;ye=yeHol(Math.max(0,yeT));const d=Math.floor(Math.max(0,yeT)/DAVRA);if(d!=davra){davra=d;osh.tanla(taomNom)}if(osh.h.ich&&!ye.og)ye.ogiz=0;osh.h.qoy(ye.n)}else ye=null;const M=maqsad(),k=H.nom=='uyqu'?3.2:H.nom=='bosh'||H.nom=='gap'||H.nom=='oyla'?6:11;for(const n in M)J[n]=MathUtils.damp(J[n],M[n],k,dt);chiz()},
  birdan(){ye=null;Object.assign(J,maqsad());pirT=0;chiz()},
  nafas:()=>H.nom=='uyqu'?((t-H.t0)%DAVR)/DAVR:0}}
