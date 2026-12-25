// node render.js W H FPS out.mp4 [workers]   |   node render.js still W H t1,t2,... prefix   |   node render.js events
const {chromium}=require('playwright'),{spawn}=require('child_process'),fs=require('fs'),path=require('path');
const a=process.argv.slice(2),dir=__dirname;
const done=p=>new Promise((ok,no)=>{p.on('error',no);p.on('close',(c,sig)=>c===0?ok():no(Error('ffmpeg stopped: '+(sig||c))))});
const open=async(b,W,H)=>{const p=await b.newPage({viewport:{width:200,height:200}});p.on('pageerror',e=>{console.error(e);process.exit(1)});await p.goto(`file://${dir}/index.html?render=1&w=${W}&h=${H}`);await p.evaluate(()=>ready);return p};
(async()=>{const b=await chromium.launch({args:['--allow-file-access-from-files']});
 if(a[0]=='events'){const p=await open(b,1080,1920);fs.writeFileSync(dir+'/events.json',JSON.stringify(await p.evaluate(()=>EVENTS)));await b.close();return}
 if(a[0]=='still'){const p=await open(b,a[1],a[2]);for(const t of a[3].split(',')){const d=await p.evaluate(t=>{draw(t);return c.toDataURL('image/jpeg',.85)},+t);fs.writeFileSync(`${a[4]}${t}.jpg`,Buffer.from(d.split(',')[1],'base64'))}await b.close();return}
 const [W,H,fps,out,n=4]=a,N=Math.round((+process.env.END||96)*fps),parts=[];
 await Promise.all([...Array(+n).keys()].map(async w=>{const p=await open(b,W,H),f0=Math.floor(N*w/n),f1=Math.floor(N*(w+1)/n),f=`${out}.${w}.mp4`;parts[w]=f;
  const ff=spawn('ffmpeg',['-y','-loglevel','error','-f','image2pipe','-c:v','mjpeg','-r',fps,'-i','-','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p','-c:v','libx264','-preset','medium','-crf','15','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-color_range','tv','-threads','1',f],{stdio:['pipe','inherit','inherit']}),end=done(ff);end.catch(()=>{});ff.stdin.on('error',()=>{});
  for(let i=f0;i<f1;i++){const d=await p.evaluate(t=>{draw(t);return c.toDataURL('image/jpeg',.96)},i/fps);if(!ff.stdin.write(Buffer.from(d.slice(23),'base64')))await Promise.race([new Promise(r=>ff.stdin.once('drain',r)),end])}
  ff.stdin.end();await end}));
 await b.close();fs.writeFileSync(out+'.txt',parts.map(f=>`file '${path.resolve(f).replace(/'/g,"'\\''")}'`).join('\n'));
 await done(spawn('ffmpeg',['-y','-loglevel','error','-f','concat','-safe','0','-i',out+'.txt','-c','copy',out],{stdio:'inherit'}));parts.forEach(f=>fs.unlinkSync(f));fs.unlinkSync(out+'.txt')})().catch(e=>{console.error(e);process.exit(1)});
