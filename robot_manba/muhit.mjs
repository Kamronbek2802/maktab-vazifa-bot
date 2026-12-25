// WebGL sahnasini ekranni qotirmasdan tayyorlash: shaderlar fonda (compileAsync) yig'iladi, og'ir qadamlar orasida brauzerga nafas beriladi.
// Yorug'lik muhiti (PMREM) three ning o'zida faqat sinxron: 1 soniya qotirardi. Shuning uchun uning materiallari oldindan yig'iladi.
// _setSize, _blur, _applyPMREM three ning ichki nomlari (0.188): three yangilansa, shu yerni tekshir. Topilmasa, eski sinxron yo'l ishlaydi.
import{PMREMGenerator,Scene,Mesh,BoxGeometry,PerspectiveCamera}from'three';
import{RoomEnvironment}from'three/examples/jsm/environments/RoomEnvironment.js';
export const nafas=()=>new Promise(r=>setTimeout(r,16));
export async function muhit(r){
 r.debug.checkShaderErrors=false;
 const pm=new PMREMGenerator(r),xona=new RoomEnvironment,kam=new PerspectiveCamera(90,1,.1,100);
 try{
  pm._setSize(256);const T=pm._allocateTarget(),M=new Set,G=pm._cubeMapGenerator,asl=G.render;
  try{G.render=(a,b,m)=>M.add(m);pm._getSourceTarget(true);pm._blur(T,.04);pm._applyPMREM(T)}finally{G.render=asl}
  const s=new Scene,g=new BoxGeometry;for(const m of M)s.add(new Mesh(g,m));
  const nishonda=(a,k)=>{const o=r.getRenderTarget();r.setRenderTarget(pm._sourceTarget);try{return r.compileAsync(a,k)}finally{r.setRenderTarget(o)}};
  await nishonda(xona,kam);await nafas();await nishonda(s,kam);await nafas();T.dispose()
 }catch(e){}
 const t=pm.fromScene(xona,.04).texture;pm.dispose();await nafas();return t}
