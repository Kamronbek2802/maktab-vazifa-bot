// robot.mjs + three.js -> webapp/robot/robot3d.js (window.ROBOT3D). three va esbuild D:/3d_vosita/sahna dan olinadi (VOSITA bilan boshqasi).
// Fayllar brauzerda bir yil keshda turadi: robot3d.js xeshi robot.js dagi V3 ga, robot.js xeshi ikkala HTML dagi ?v= ga yoziladi.
// robot.js yoki qor.js ni o'zgartirgandan keyin ham shuni yurgiz.
import{createRequire}from'module';import{fileURLToPath}from'url';import{createHash}from'crypto';import path from'path';import fs from'fs';
const V=process.env.VOSITA||'D:/3d_vosita/sahna',J=path.dirname(fileURLToPath(import.meta.url)),W=path.join(J,'../webapp'),{build}=createRequire(V+'/package.json')('esbuild'),chiq=path.join(W,'robot/robot3d.js');
const xesh=f=>createHash('sha256').update(fs.readFileSync(f)).digest('hex').slice(0,10),yama=(f,a,b)=>{const t=fs.readFileSync(f,'utf8');fs.writeFileSync(f,t.replace(a,b))};
await build({entryPoints:[path.join(J,'robot.mjs')],outfile:chiq,bundle:true,minify:true,format:'iife',globalName:'ROBOT3D',target:'chrome90',nodePaths:[V+'/node_modules'],legalComments:'inline'});
const rj=path.join(W,'robot/robot.js');
if(fs.existsSync(rj)){yama(rj,/V3 = "[^"]*"/,`V3 = "${xesh(chiq)}"`);for(const h of['index.html','oila.html'])yama(path.join(W,h),/robot\/robot\.js\?v=\w*/,'robot/robot.js?v='+xesh(rj));for(const h of['index.html','oila.html'])yama(path.join(W,h),/robot\/qor\.js\?v=\w*/,'robot/qor.js?v='+xesh(path.join(W,'robot/qor.js')))}
console.log(Math.round(fs.statSync(chiq).size/1024)+' KB');
