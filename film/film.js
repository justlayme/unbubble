// "Free Your Texts": the Unbubble film. One canvas, one clock, no random numbers that change.
// Everything on screen is drawn from the same squares as Unbubble's logo.
const q=new URLSearchParams(location.search);
const W=+(q.get('w')||1080),H=+(q.get('h')||1920),TALL=H>W,CX=W/2,CY=H/2;
const cv=document.getElementById('c');cv.width=W;cv.height=H;
const g=cv.getContext('2d');g.imageSmoothingEnabled=false;
const GROUND='#050607',INK='#e4dfd2',SOFT='#b9b5ab',DIM='#7d7a72',SIG='#22d3ee',DARK='#1a1b1c',MID='#33332f';
const DUR=96;
// ---------- small maths
const cl=(x,a=0,b=1)=>Math.min(b,Math.max(a,x)),P=(a,b,t)=>cl((t-a)/(b-a)),mix=(a,b,k)=>a+(b-a)*k;
const io=x=>x*x*(3-2*x),out=x=>1-(1-x)**3,inn=x=>x**3,expo=x=>x>=1?1:1-2**(-10*x);
const spring=x=>x<=0?0:x>=1?1:1-Math.exp(-6.5*x)*Math.cos(x*11);
const rnd=n=>{let h=Math.imul(n^0x9e3779b9,0x85ebca6b);h^=h>>>13;h=Math.imul(h,0xc2b2ae35);h^=h>>>16;return(h>>>0)/4294967296};
const beatPulse=t=>Math.exp(-((t%.5)*7));
// ---------- sound cues, read by score.py
const EV=[];const cue=(t,k,o={})=>EV.push({t:+t.toFixed(4),k,...o});
// ---------- pixel capitals, the app's own letters and the rest of the set
const F={'0':'01110 10001 10011 10101 11001 10001 01110','1':'00100 01100 00100 00100 00100 00100 01110','2':'01110 10001 00001 00110 01000 10000 11111','3':'11110 00001 00001 01110 00001 00001 11110','4':'00010 00110 01010 10010 11111 00010 00010','5':'11111 10000 11110 00001 00001 10001 01110','6':'00110 01000 10000 11110 10001 10001 01110','7':'11111 00001 00010 00100 01000 01000 01000','8':'01110 10001 10001 01110 10001 10001 01110','9':'01110 10001 10001 01111 00001 00010 01100',
A:'01110 10001 10001 11111 10001 10001 10001',B:'11110 10001 10001 11110 10001 10001 11110',C:'01110 10001 10000 10000 10000 10001 01110',D:'11110 10001 10001 10001 10001 10001 11110',E:'11111 10000 10000 11110 10000 10000 11111',F:'11111 10000 10000 11110 10000 10000 10000',G:'01110 10001 10000 10111 10001 10001 01110',H:'10001 10001 10001 11111 10001 10001 10001',I:'111 010 010 010 010 010 111',J:'00111 00010 00010 00010 00010 10010 01100',K:'10001 10010 10100 11000 10100 10010 10001',L:'10000 10000 10000 10000 10000 10000 11111',M:'10001 11011 10101 10101 10001 10001 10001',N:'10001 11001 10101 10011 10001 10001 10001',O:'01110 10001 10001 10001 10001 10001 01110',P:'11110 10001 10001 11110 10000 10000 10000',Q:'01110 10001 10001 10001 10101 10010 01101',R:'11110 10001 10001 11110 10100 10010 10001',S:'01111 10000 10000 01110 00001 00001 11110',T:'11111 00100 00100 00100 00100 00100 00100',U:'10001 10001 10001 10001 10001 10001 01110',V:'10001 10001 10001 10001 10001 01010 00100',W:'10001 10001 10001 10101 10101 11011 10001',X:'10001 10001 01010 00100 01010 10001 10001',Y:'10001 10001 01010 00100 00100 00100 00100',Z:'11111 00001 00010 00100 01000 10000 11111',
'.':'0 0 0 0 0 0 1',',':'00 00 00 00 00 01 10',"'":'1 1 0 0 0 0 0','!':'1 1 1 1 1 0 1','?':'01110 10001 00001 00110 00100 00000 00100','$':'00100 01111 10100 01110 00101 11110 00100','+':'00000 00100 00100 11111 00100 00100 00000',':':'0 1 0 0 0 1 0',' ':'000 000 000 000 000 000 000','-':'000 000 000 111 000 000 000','#':'01010 01010 11111 01010 11111 01010 01010'};
for(const k in F)F[k]=F[k].split(' ');
const cols=s=>[...s].reduce((a,c)=>a+F[c][0].length+1,-1);
// Pixel title. k: 0..1 squares settle in from the left; o.out: 0..1 fly apart
function px(s,x,y,pitch,color=INK,k=1,o={}){
  const m=o.margin??(TALL?70:120),n=cols(s);pitch=Math.min(pitch,(W-2*m)/n);
  let l=x-(o.left?0:n*pitch/2);const sz=pitch*(o.fill??.9),t0=y;let i=0;
  for(const c of s){const gl=F[c];for(let r=0;r<7;r++)for(let a=0;a<gl[0].length;a++)if(gl[r][a]=='1'){
      const j=i*31+r*7+a,kk=cl(k*1.7-(l-x+n*pitch/2)/(n*pitch)*.7);if(kk<=0)continue;
      const e=expo(kk);let X=l+a*pitch,Y=t0+r*pitch+(1-e)*(-60-90*rnd(j)),S=sz*mix(.2,1,e);
      if(o.out){const v=inn(o.out);X+=(rnd(j)-.5)*900*v;Y+=(rnd(j+9)-.5)*900*v;S*=1-v}
      g.fillStyle=color;g.fillRect(X+(sz-S)/2,Y+(sz-S)/2,S,S)}
    l+=(gl[0].length+1)*pitch;i++}
  return pitch}
function title(lines,y,pitch,t,t0,o={}){ // stacked title, each line o.step later
  const m=o.margin??(TALL?70:120);const p=Math.min(pitch,...lines.map(s=>(W-2*m)/cols(s)));
  const lh=p*(o.lh??10);const top=y-(lines.length*lh-p*3)/2;
  lines.forEach((s,i)=>{const k=P(t0+i*(o.step??.25),t0+i*(o.step??.25)+.45,t);if(k>0)px(s,o.x??CX,top+i*lh,p,(o.colors&&o.colors[i])||o.color||INK,k,{margin:m,out:o.out})});return p}
function txt(s,x,y,size,color=SOFT,align='center',a=1){const ga=g.globalAlpha;g.globalAlpha=ga*a;g.font=size+'px VT';g.textAlign=align;g.textBaseline='alphabetic';g.fillStyle=color;g.fillText(s,x,y);g.globalAlpha=ga}
const R=(x,y,w,h,c)=>{g.fillStyle=c;g.fillRect(x,y,w,h)};
// ---------- the cast. x,y = where it stands
function bub(x,y,o){
  const fs=o.fs||96,b=fs/8,lines=(o.text??'').split('\n'),full=(o.full??o.text??'').split('\n');
  g.font=fs+'px VT';let tw=0;for(const s of full)tw=Math.max(tw,g.measureText(s).width);
  tw=Math.max(tw,o.minw??fs*.9);
  const w=Math.round((tw+fs*.9)/b)*b,h=Math.round((full.length*fs*.86+fs*.42)/b)*b,L=(o.legs||0)*fs*.62;
  const s=o.pop??1;if(s<=0.01)return{w,h};
  g.save();g.translate(x,y);g.rotate(o.rot||0);const sq=o.sq??1;g.scale(s*(1+(1-sq)*.55),s*sq);
  g.globalAlpha=o.a??1;
  const fill=o.fill||INK,ink=o.ink||GROUND,ph=o.phase||0;
  const bobY=L?-Math.abs(Math.sin(ph))*fs*.12:0;
  if(L>0)for(const d of[-1,1]){const lift=Math.max(0,Math.sin(ph+(d>0?Math.PI:0)))*fs*.26*(o.run??1),fx=d*w*.22+Math.cos(ph+(d>0?Math.PI:0))*fs*.24*(o.run??1);
    R(fx-b*.6,-L-b,b*1.2,L-lift+b,fill);R(fx-b*.6,-b-lift,b*2.4,b,fill)}
  g.translate(0,-L+bobY);
  // body with stepped corners, like the logo
  g.fillStyle=fill;g.fillRect(-w/2,-h+2*b,w,h-4*b);g.fillRect(-w/2+b,-h+b,w-2*b,h-2*b);g.fillRect(-w/2+2*b,-h,w-4*b,h);
  if(!L){const d=o.side=='r'?1:-1,tx=d*(w/2-3*b);R(tx-(d<0?b:b),0,2*b,b,fill);R(tx+(d<0?-2*b:b),b,b,b,fill)}
  // eyes sit on top
  if(o.eyes!==false){const e=fs*.56,gap=e*.62,ey=-h-e*.52,lx=(o.look?.[0]||0)*e*.22,ly=(o.look?.[1]||0)*e*.22,ex=(o.ex||0)*w;
    for(const d of[-1,1]){const X=ex+d*gap-e/2;g.fillStyle=fill;g.fillRect(X+b*.5,ey-b*.0,e-b,e*1.1);g.fillRect(X,ey+b*.5,e,e);
      const lid=cl(typeof o.lid=='object'?o.lid[d<0?0:1]:(o.lid||0)),pp=e*.42*(o.pupil||1);
      const pyy=ey+e*.56-pp/2+ly;if(lid<.92){g.fillStyle=ink;g.fillRect(X+e/2-pp/2+lx,pyy,pp,pp);
        g.fillStyle=o.lidc||SOFT;if(lid>0)g.fillRect(X+b*.4,ey+b*.3,e-b*.8,(e*.86)*lid)}
      else{g.fillStyle=ink;g.fillRect(X+e*.2,ey+e*.58,e*.6,e*.13)}}}
  g.fillStyle=ink;g.font=fs+'px VT';g.textAlign='left';g.textBaseline='alphabetic';
  lines.forEach((s,i)=>g.fillText(s,-w/2+(w-(g.measureText(full[i]||s).width))/2,-h+fs*.21+fs*.86*(i+1)-fs*.17));
  if(o.shades){const e=fs*.56;R(-e*1.35+ (o.ex||0)*w,-h-e*.3,e*2.7,e*.16,ink);R(-e*1.2,-h-e*.2,e*1.05,e*.55,ink);R(e*.15,-h-e*.2,e*1.05,e*.55,ink)}
  g.restore();return{w,h}}
const blink=(t,s=0)=>{const c=(t+s*1.7)%2.7;return c<.12?1:0};
// a line somebody says: types itself, with a voice blip on every letter
const SAY={};
function say(id,t0,text,o={}){const cps=o.cps||26;SAY[id]={t0,text,cps,end:t0+text.length/cps};
  [...text].forEach((c,i)=>{if(/[a-z0-9?!']/i.test(c)&&i%2==0)cue(t0+i/cps,'blip',{v:o.v??60,g:o.g??1,c:c.charCodeAt(0)%5})});cue(t0-.06,'pop',{v:o.v??60})}
const typed=(id,t)=>{const s=SAY[id];return s.text.slice(0,Math.max(0,Math.floor((t-s.t0)*s.cps)+1))};
function speaker(id,t,x,y,o){const s=SAY[id],k=P(s.t0-.06,s.t0+.4,t);if(k<=0)return;const T=typed(id,t),talking=t<s.end;const mw=Math.max(...s.text.split('\n').map(l=>l.length));o={...o,fs:Math.min(o.fs||96,(W-(TALL?90:200))/(mw*.4+.95))};
  return bub(x,y,{text:T,full:s.text,pop:spring(k),sq:1+(talking?.035*Math.sin(t*38):0),lid:blink(t,s.t0),...o})}
function glow(x,y,r,c,a){const G=g.createRadialGradient(x,y,0,x,y,r);G.addColorStop(0,c);G.addColorStop(1,'rgba(0,0,0,0)');g.globalAlpha=a;g.fillStyle=G;g.fillRect(x-r,y-r,2*r,2*r);g.globalAlpha=1}
// the logo, square for square
const LOGO=["..ppppppp.........",".p........ggggggg.","p.s.s.s.s.gggggggg","p.........ggggcggg","p.s.s.s.s.gggggggg","p.........gggggggg","p.s.s.s.s.gggggggg","p.........gggggggg","p.s.s.s.s.gggggggg","p.........gggggggg","p.s.s.s.s.gggggggg",".p........ggggggg.","..ppppppp.........","...pp.............","...p..............","..p..............."];
const TEXTS=['k.','ok','lol','on my way!','haha','wyd','love you','no way','call me','happy bday!!','home safe','u up?','sure','who is this','miss you','???','sounds good','so sorry','hahaha','good luck!!','thx','running late','yes!!!','did you eat','5 min','goodnight','omg','fine.','new phone','which door','ily','stop','proud of you','lmk','wrong chat','brb','seen','nvm','hey','it\'s a girl!!'];

// ==================================================================== SCENES
const S=[];const scene=(a,b,draw)=>S.push({a,b,draw});
const TOTAL='41,306';
// ---- 1. the hook, and 2. the wall
say('h1',0,"don't scroll.",{v:67,cps:26});say('h2',2.3,"that's how\nwe got buried.",{v:67,cps:24});
cue(4.5,'pull');for(let i=0;i<26;i++)cue(5+i*.13,'eye',{v:i});cue(6.5,'hit',{g:.6});cue(8,'hit',{g:.8});cue(8,'roll',{d:1.1});
scene(0,10,t=>{
  const z=t<4.4?mix(1.06,1,out(P(0,4.4,t))):Math.exp(mix(0,Math.log(.185),io(P(4.4,8.6,t))))*mix(1,.94,P(8,10,t));
  const oy=CY+(TALL?70:90);
  g.save();g.translate(CX,oy);g.scale(z,z);g.translate(-CX,-oy);
  if(t>4.4){const cw=760,rh=300,vw=W/z/2,vh=H/z/2,c0=Math.floor((-vw)/cw)-1,c1=-c0,r0=Math.floor(-vh/rh)-1,r1=-r0;
    for(let c=c0;c<=c1;c++)for(let r=r0;r<=r1;r++){if(!c&&(r==0||r==-1&&0))continue;const id=c*911+r*37+5000,a=rnd(id),d=Math.hypot(c*cw,r*rh)/ (cw*7);
      const x=CX+c*cw+(a-.5)*190,y=oy+r*rh+((c&1)?rh/2:0);const woke=t>4.7+d*1.9+a*.5;
      const vis=P(4.4,5.2,t);if(vis<=0)continue;
      const s=TEXTS[Math.floor(rnd(id+3)*TEXTS.length)],fill=woke?(a>.62?SOFT:a>.3?DIM:'#5a5850'):'#1d1e1f';
      if(z>.2)bub(x,y,{text:s,fs:96,fill,a:vis,eyes:woke,side:a>.5?'r':'l',lid:blink(t,id%13),lidc:DIM,look:[Math.sign(-c)*.8,Math.sign(-r)*.8]});
      else{const w=250+s.length*32,h=130;g.globalAlpha=vis;R(x-w/2,y-h,w,h,fill);if(woke&&!blink(t,id%13)){R(x-52,y-h-38,44,60,fill);R(x+8,y-h-38,44,60,fill);R(x-38,y-h-14,20,20,GROUND);R(x+22,y-h-14,20,20,GROUND)}g.globalAlpha=1}}}
  const line=t<2.24?'h1':'h2';
  if(line=='h1')speaker('h1',t,CX,oy,{fs:TALL?168:176,look:[0,.2],pupil:1.15,pop:t<.4?mix(.82,1,spring(P(0,.4,t))):1-inn(P(2.1,2.24,t))});
  else speaker('h2',t,CX,oy,{fs:TALL?152:168,look:t>3.5?[Math.sin(t*2.4),-.8]:[0,.2],a:1});
  g.restore();
  if(t>6.4){const y=TALL?CY-60:CY;const a=P(6.4,6.8,t);g.globalAlpha=a*.82;const hh=TALL?460:400;const G=g.createLinearGradient(0,y-hh,0,y+hh);G.addColorStop(0,'rgba(5,6,7,0)');G.addColorStop(.25,GROUND);G.addColorStop(.75,GROUND);G.addColorStop(1,'rgba(5,6,7,0)');g.fillStyle=G;g.fillRect(0,y-hh,W,2*hh);g.globalAlpha=1;
    title(["WE'RE","YOUR TEXTS."],y-(TALL?130:120),TALL?16:17,t,6.5,{step:.2});
    if(t>8){const n=Math.floor(41306*out(P(8,9.1,t)));px('ALL '+n.toLocaleString('en-US')+' OF US.',CX,y+(TALL?110:120),TALL?16:15,SIG,1)}}
});
// ---- 3. roll call
const roll=[[10,12.6,'k.','2019','ENDED A 4-YEAR RELATIONSHIP',{lid:.5},50],[12.6,15,'on my way!','2022','WAS NOT ON THE WAY',{look:[1,0]},69],[15,17,'we should\nhang out soon!','2017','THEY DID NOT',{look:[-1,.3]},64]];
roll.forEach((r,i)=>{say('r'+i,r[0]+.25,r[2],{v:r[6],cps:20});cue(r[0],'lamp');cue(r[0]+1.15,'tick2')});
say('mom',17.9,'call me when\nyou land.\nlove, mom',{v:72,cps:13,g:.8});cue(17.1,'lamp',{g:.5});cue(17,'hush');
function lamp(x,y,a,r=1){g.globalAlpha=a;const top=-40,G=g.createLinearGradient(0,top,0,y);G.addColorStop(0,'rgba(228,223,210,.20)');G.addColorStop(1,'rgba(228,223,210,.05)');g.fillStyle=G;g.beginPath();g.moveTo(x-50*r,top);g.lineTo(x+50*r,top);g.lineTo(x+430*r,y);g.lineTo(x-430*r,y);g.fill();
  for(let i=-10;i<=10;i++){const w=1-Math.abs(i)/11;R(x+i*41*r,y+4,33*r,12*(.4+w),`rgba(228,223,210,${.22*w})`)}g.globalAlpha=1}
scene(10,22,t=>{
  const fy=CY+(TALL?90:110);
  for(let i=0;i<3;i++){const r=roll[i];if(t<r[0]||t>=r[1])continue;const flick=t<r[0]+.2&&Math.floor(t*30)%2?.3:1;lamp(CX,fy+6,flick);
    speaker('r'+i,t,CX,fy,{fs:i?150:210,...r[5],lid:Math.max(blink(t,i),r[5].lid||0)});
    const k=P(r[0]+1.15,r[0]+1.5,t);if(k>0){txt(r[3],CX,fy+(TALL?150:130),72,DIM,'center',k);title(TALL?r[4].split(/ (?=RELATIONSHIP|ON THE|NOT$)/):[r[4]],fy+(TALL?290:225),TALL?9.5:9,t,r[0]+1.15,{step:.12,color:SOFT})}}
  if(t>=17){const f=P(17.1,18.2,t);lamp(CX,fy+6,f*.9);speaker('mom',t,CX,fy,{fs:TALL?132:128,look:[0,.1],lid:Math.max(blink(t,2),.12)});
    const k=P(19.9,20.7,t);if(k>0){txt('THE LAST ONE SHE SENT',CX,fy+(TALL?190:150),TALL?88:84,SOFT,'center',k)}
    const e=P(21.4,22,t);R(0,0,W,H,`rgba(5,6,7,${e})`)}
});
// ---- 4. they have tried before
say('p1',22.2,"ok. we're\ngetting out.",{v:50,cps:22});
say('g1',25,'there are\n41,306 of us.',{v:67,cps:24});cue(24,'slam');cue(24.02,'hit',{g:1});
const bricks=[['FIND A COMPUTER',27],['FIND THE CABLE',27.5],['INSTALL A THING',28],['BACK UP THE WHOLE PHONE',28.5],['WAIT',29],['NOW SUBSCRIBE',29.5]];bricks.forEach((b,i)=>cue(b[1],'slam',{g:.7+i*.09}));
say('ow',30.15,'ow.',{v:55});
scene(22,31,t=>{
  let sh=0;const hits=[24,...bricks.map(b=>b[1])];for(const h of hits)if(t>=h)sh=Math.max(sh,Math.exp(-(t-h)*11));
  g.save();g.translate(Math.sin(t*90)*14*sh,Math.cos(t*77)*18*sh);
  const fy=CY+(TALL?160:190);
  if(t<24){const crew=[['ok',-.9,.1],['lol',.86,.2],['wyd',-.62,.32],['yes!!!',.66,.4]];
    crew.forEach((c,i)=>bub(CX+c[1]*(TALL?380:620),fy+(i<2?-(TALL?420:330):(TALL?300:200)),{text:c[0],fs:92,fill:DIM,pop:spring(P(22.2+c[2],22.7+c[2],t)),look:[-Math.sign(c[1]),i<2?.9:-.8],lid:blink(t,i),lidc:MID}));
    speaker('p1',t,CX,fy+30,{fs:TALL?146:150,lid:t>23.4?.0:.45,look:[t>23.4?Math.sin(t*9):0,0]})}
  else if(t<27){const k=1-(1-P(23.86,24,t))**2,gy=mix(-900,0,k);const n=TALL?9:15,bw=W/n;
    for(let i=0;i<=n;i++)R(i*bw-9,gy,18,fy-(TALL?430:380),MID);
    const by=fy-(TALL?620:560);R(0,gy+by-150,W,TALL?400:330,DARK);R(0,gy+by-150,W,12,DIM);R(0,gy+by+(TALL?238:168),W,12,DIM);
    title(TALL?['FIRST 25','MESSAGES FREE!']:['FIRST 25 MESSAGES FREE!'],gy+by+(TALL?50:16),TALL?13:14,t,23.9,{step:0,color:INK});
    const others=[-1,1];others.forEach((d,i)=>bub(CX+d*(TALL?300:680),fy+(TALL?420:190),{text:i?'wait':'huh',fs:88,fill:DIM,look:[0,-1],lid:blink(t,i),lidc:MID,pop:spring(P(24.2,24.6,t))}));
    speaker('g1',t,CX,fy+190,{fs:TALL?140:140,look:[0,t<26.2?-1:.1]})}
  else{const bh=TALL?150:112,base=fy+(TALL?330:230);const sqk=bricks.filter(b=>t>=b[1]).length;
    const hh=[1,.92,.82,.68,.52,.42,.24][sqk]??.24;
    bub(CX,base,{text:t>30.1?'ow.':(sqk<2?'no no no':'...'),full:'no no no',fs:128,sq:hh+(sqk?.12*Math.exp(-((t-bricks[Math.max(0,sqk-1)][1])*9))*Math.cos((t-bricks[Math.max(0,sqk-1)][1])*40):0),look:[0,sqk<6?-1:0],lid:t>30.1?0:sqk>4?1:0,pupil:1+sqk*.05});
    const top=base-190*hh-54*hh;
    bricks.forEach((b,i)=>{if(t<b[1]-.16)return;const k=inn(P(b[1]-.16,b[1],t)),y=mix(-bh-50,top-(i+1)*(bh+8),k),wob=Math.sin(i*3.1)*26;const p=Math.min(TALL?8.4:8.5,(W-260)/cols(b[0])),w=cols(b[0])*p+90;
      R(CX-w/2+wob,y,w,bh,i==5?INK:MID);px(b[0],CX+wob,y+bh/2-p*3.5,p,i==5?GROUND:INK,1,{margin:0})})}
  g.restore();
});
// ---- 5. somebody left the door open
cue(31.0,'hush');cue(32,'crack');cue(33.5,'door');
say('d1',32.6,'...who left the\ndoor open?',{v:50,cps:20});say('d2',37.1,'we read all of it.\nwe had time.',{v:50,cps:24});cue(35,'hit',{g:1.1});
function code(t,x0,w,sz,a,sp=90){g.save();g.beginPath();g.rect(x0,0,w,H);g.clip();const lh=sz*1.12,off=t*sp;const n=Math.ceil(H/lh)+2,s0=Math.floor(off/lh);g.font=sz+'px VT';g.textAlign='left';g.fillStyle=SIG;const colw=TALL?W:W/2;
  for(let c=0;c<(TALL?1:2);c++)for(let i=0;i<n;i++){const l=CODE[(s0+i+c*400)%CODE.length];g.globalAlpha=a*(.45+.55*rnd(s0+i));g.fillText(l,CX-W/2+40+c*colw,i*lh-(off%lh))}g.restore();g.globalAlpha=1}
function door(t,k,a=1){const w=mix(6,W*1.02,k);glow(CX,CY,mix(300,W*.9,k),'rgba(34,211,238,.55)',a*mix(.6,.35,k));R(CX-w/2,0,w,H,'#06191d');code(t,CX-w/2,w,TALL?38:36,.5*k**.5);const e=mix(6,14,k);R(CX-w/2-e/2,0,e,H,SIG);R(CX+w/2-e/2,0,e,H,SIG)}
scene(31,39,t=>{
  const fy=CY+(TALL?420:330);
  if(t>32){const k=.005+.16*io(P(32,33.4,t))+.835*io(P(34.3,35,t));door(t,t<32.15?0:k)}
  if(t<34.9)speaker('d1',t,CX,fy,{fs:TALL?140:132,look:[0,-.7],pupil:1.2,a:1-P(34.6,34.9,t)});
  if(t>=34.9){const y=CY-(TALL?230:190);const hh=TALL?330:210;g.globalAlpha=P(34.9,35.1,t)*.9;R(0,y-hh,W,hh*2,GROUND);g.globalAlpha=1;R(0,y-hh,W,8,SIG);R(0,y+hh-8,W,8,SIG);
    title(TALL?['OPEN','SOURCE']:['OPEN SOURCE'],y-(TALL?50:45),TALL?26:22,t,35,{step:.15});
    const k=P(35.9,36.3,t);txt(TALL?'every line of the app is public.':'every line of the app is public. go look.',CX,y+hh-(TALL?70:44),TALL?78:78,SIG,'center',k);
    speaker('d2',t,CX,fy+(TALL?110:80),{fs:TALL?124:116,lid:Math.max(blink(t,1),.4),look:[0,0]})}
});
// ---- 6. free
cue(39,'hit',{g:1.2});cue(39,'coin');say('c1',40.4,"what's the catch?",{v:67,cps:24});
const NOS=[['NO PAYWALL',42],['NO SUBSCRIPTION',42.5],['NO ACCOUNT',43],['NO TRACKING',43.5]];NOS.forEach(n=>cue(n[1],'stamp'));
say('c2',44.4,'ok. here it comes.',{v:67,cps:24});cue(44.3,'hush');cue(45.4,'cricket');cue(46.1,'cricket');say('c3',46.7,'...is it coming?',{v:69,cps:18});cue(48,'hit',{g:1.2});cue(48,'stamp');cue(49,'stamp');
scene(39,50,t=>{
  const fy=CY+(TALL?470:380);
  if(t<42){const s=1+.05*Math.exp(-(t-39)*6);const p=(TALL?66:52)*s;px('$0',CX,CY-(TALL?430:p*7*.5+130),p,INK,P(38.95,39.35,t));speaker('c1',t,CX,fy,{fs:TALL?132:128,look:[t>41.2?Math.sin(t*7):0,-.6],lid:[Math.max(blink(t,3),.45),blink(t,3)]})}
  else if(t<44.3){const p=TALL?11.2:12,lh=TALL?210:158,y0=CY-(NOS.length*lh)/2;NOS.forEach((n,i)=>{if(t<n[1])return;const k=P(n[1],n[1]+.12,t),pp=p*mix(1.6,1,out(k));px(n[0],CX,y0+i*lh+(lh-7*pp)/2,pp,i==3?INK:INK,1,{margin:TALL?80:200});const w=cols(n[0])*p;R(CX-w/2-30,y0+i*lh+lh/2-6,(w+60)*0,12,SIG)});
    }
  else if(t<48){const y=CY+(TALL?90:130);const c3=t>46.6;const shiver=t>45&&t<46.6?Math.sin(t*60)*4:0;lamp(CX,y+6,.6);
    speaker(c3?'c3':'c2',t,CX+shiver,y,{fs:TALL?136:140,lid:c3?[1,.35]:(t>44.95?1:0),look:c3?[0,-.8]:[0,0],sq:t>45&&!c3?.86:1})}
  else{title(['NOPE.'],CY-(TALL?330:260),TALL?30:30,t,48,{});title(TALL?['FREE','FOREVER.']:['FREE FOREVER.'],CY+(TALL?80:60),TALL?20:18,t,49-.05,{color:SIG,step:.1});const k=P(49.3,49.5,t);txt(TALL?"it's in the license.":"it's in the license.   GPL-3.0",CX,CY+(TALL?410:270),84,SOFT,'center',k)}
});
// ---- 7. legs
say('l1',50.1,'wait.',{v:50});say('l2',51,'we have LEGS?',{v:62,cps:26});cue(50.6,'sprout');cue(50,'riser',{d:2});
scene(50,52,t=>{const fy=CY+(TALL?150:170),L=spring(P(50.6,51,t));
  speaker(t<50.95?'l1':'l2',t,CX,fy,{fs:TALL?148:160,legs:L,phase:t>51.2?t*16:0,run:P(51.2,51.5,t),look:[0,t<51.3?1:0],pupil:t>50.9?1.25:1});
  R(0,fy+6,W,8,MID)});
// a runner in a crowd
const runner=(id,x,y,fs,t,o={})=>bub(x,y,{text:TEXTS[id%TEXTS.length],fs,legs:1,phase:t*17+id*1.3,look:[1,0],lid:blink(t,id),fill:[INK,SOFT,INK,DIM][id%4],lidc:MID,rot:.05*Math.sin(t*17+id),...o});
cue(52,'drop');
scene(52,54,t=>{const T=t-52;const rows=TALL?9:6;
  const dx=W*1.0;R(W-70,0,70,H,'#06303a');glow(W,CY,W*.9,'rgba(34,211,238,.6)',.7);R(W-78,0,10,H,SIG);
  g.save();g.translate(0,Math.sin(t*34)*7);
  for(let r=0;r<rows;r++){const d=r/(rows-1),fs=mix(58,TALL?130:122,d),y=mix(H*.17,H*1.02,d),sp=mix(700,1500,d);
    for(let i=0;i<14;i++){const x=-260-i*fs*4.7-rnd(r*40+i)*fs+T*sp+W*(.55)*1;if(x>-fs*5&&x<W+fs*3)runner(r*17+i*5+3,x,y,fs,t)}}
  g.restore();
  const k=1;const y=CY-(TALL?110:80);R(0,y-(TALL?200:170),W,TALL?410:362,'rgba(5,6,7,.86)');title(['RUN!'],y+5,TALL?38:34,t,52-.02,{});
  txt('Dramatization. Your texts do not have legs.',CX,y+(TALL?176:166),TALL?46:40,SOFT,'center',P(52.3,52.5,t));
});
// feature chapter heading, always the same place
function head(lines,sub,t,t0,o={}){const y=TALL?330:190;title(TALL?lines:[lines.join(' ')],y,TALL?15:14,t,t0-.03,{step:.1,...o});if(sub)txt(sub,CX,TALL?y+(lines.length>1?205:135):y+118,TALL?74:62,SIG,'center',P(t0+.25,t0+.45,t))}
const ROWS=[['Mom','did you eat'],['You','yes'],['Mom','what did you eat'],['You','cereal'],['Mom','that is not dinner'],['You','it was a big bowl'],['Mom','come over sunday'],['You','ok. love you'],['Mom','love you more']];
function page(x,y,w,h,o={}){R(x+14,y+14,w,h,'#000');R(x,y,w,h,INK);R(x+w-46,y,46,46,GROUND);R(x+w-46,y+46-4,46,4,DIM);R(x+w-46,y,4,46,DIM);if(o.head!==false){R(x+44,y+44,30,30,GROUND);txt(o.title||'Conversation with Mom',x+92,y+74,54,GROUND,'left');R(x+44,y+100,w-88,5,GROUND)}}
// PDF
[...ROWS.keys()].forEach(i=>cue(54.25+i*.25,'land',{v:i}));cue(54,'hit',{g:.8});
scene(54,57,t=>{head(['SAVE IT','AS A PDF'],'every message numbered and dated',t,54);
  const w=TALL?900:1180,h=TALL?1010:700,x=CX-w/2,y=(TALL?640:350)+(1-out(P(54,54.3,t)))*900,lh=TALL?94:60,fs=TALL?52:44;page(x,y,w,h);
  ROWS.forEach((r,i)=>{const t0=54.25+i*.25,yy=y+(TALL?180:156)+i*lh;if(yy>H+40)return;
    if(t>=t0){const f=Math.exp(-(t-t0)*8);R(x+30,yy-fs*.78,w-60,lh*.86,`rgba(34,211,238,${.55*f})`);txt('#'+(i+1),x+44,yy,fs,DIM,'left');txt(TALL?'9:4'+i:'Sep 14, 2021  9:4'+i+' PM',x+(TALL?130:130),yy,fs,DIM,'left');txt(r[0],x+(TALL?262:520),yy,fs,r[0]=='You'?DIM:GROUND,'left');txt(r[1],x+(TALL?380:640),yy,fs,GROUND,'left')}
    else if(t>t0-.5){const k=P(t0-.5,t0,t),bx=mix(i%2?W+200:-200,x+w/2,k),by=mix(yy-100,yy+20,k)-Math.sin(k*Math.PI)*330;bub(bx,by,{text:r[1],fs:mix(96,fs,k),legs:1-k*.6,phase:t*20,look:[i%2?-1:1,.6],rot:(i%2?-1:1)*k*6.28*.5*(i%3==1?2:0),fill:i%2?SOFT:INK,sq:1})}});
});
// CSV
cue(57,'hit',{g:.8});for(let i=0;i<8;i++)cue(57.1+i*.09,'cell',{v:i});
scene(57,59,t=>{head(['OR A','SPREADSHEET'],'one row per message. sort away.',t,57);
  const w=TALL?940:1300,x=CX-w/2,y=TALL?740:420,lh=TALL?104:68,cw=TALL?[.13,.2,.2,.47]:[.1,.22,.18,.5],fs=TALL?54:48;const hd=['#','date','sender','text'];
  for(let r=0;r<9;r++){let cx=x;for(let c=0;c<4;c++){const k=out(P(57+r*.05+c*.07,57.35+r*.05+c*.07,t)),ww=cw[c]*w;const yy=y+r*lh+(1-k)*(200+r*30),hdr=!r;if(k>0&&yy<H+lh){g.globalAlpha=k;R(cx+3,yy+3,ww-6,lh-6,hdr?SIG:(r==1+Math.floor((t-57)*8)%8?INK:DARK));const on=r==1+Math.floor((t-57)*8)%8;const row=ROWS[r-1]||[];const s=hdr?hd[c]:[r,'9/1'+(r%9)+'/21',row[0],row[1]][c];txt(''+s,cx+18,yy+lh*.68,fs,hdr||on?GROUND:c==3?INK:SOFT,'left')}cx+=ww}g.globalAlpha=1}
  bub(x+w*.84,y+4,{text:'neat',fs:TALL?72:84,look:[-.6,1],lid:blink(t,2),pop:spring(P(57.6,58,t)),legs:.7,run:0})});
// files
cue(59,'hit',{g:.8});for(let i=0;i<8;i++)cue(59.35+i*.18,'toss',{v:i});
const GL={photo:["#########","#.......#","#.##....#","#.##....#","#.....#.#","#....####","#.#.#####","#.#######","#########"],page:["#######..","#.....##.","#.###..##","#.......#","#.#####.#","#.......#","#.#####.#","#.......#","#########"],film:["#########","#.#.#.#.#","#########","#...#...#","#...##..#","#...#...#","#########","#.#.#.#.#","#########"]};
function glyph(n,x,y,s,c,bg){const p=s/9;if(bg)R(x-s/2,y-s/2,s,s,bg);GL[n].forEach((l,r)=>[...l].forEach((v,a)=>{if(v=='#')R(x-s/2+a*p,y-s/2+r*p,p*.86,p*.86,c)}))}
scene(59,61,t=>{head(['PHOTOS. VIDEOS.','FILES.'],'all in one zip',t,59);
  const fw=TALL?640:560,fh=TALL?440:340,x=CX-fw/2,y=TALL?1080:640;const lid=Math.sin(P(59,59.3,t)*Math.PI/2);
  R(x,y-60,fw*.42,70,DIM);R(x,y,fw,fh,DIM);R(x+30,y-26,fw-60,60,GROUND);
  for(let i=0;i<9;i++){const t0=59.05+i*.18,k=P(t0,t0+.6,t);if(k<=0||k>=1)continue;const d=i%2?1:-1,bx=mix(CX+d*(W*.62),CX+d*60,k),by=mix(y-100,y+60,k)-Math.sin(k*Math.PI)*(TALL?420:300);g.save();g.translate(bx,by);g.rotate(k*5*d);glyph(['photo','film','page'][i%3],0,0,TALL?210:170,i%3==0?SIG:INK,GROUND);g.restore()}
  const by=1+.05*Math.exp(-((t-59)%.18)*20);R(x,y+26,fw*1,fh*by-26,SOFT);for(const d of[-1,1]){R(CX+d*70-34,y+fh*.2,68,68,INK);R(CX+d*70-14,y+fh*.2+(((t-59)%.36)<.18?6:26),30,30,GROUND)}txt('conversation.zip',CX,y+fh*.68,TALL?84:74,GROUND);
});
// dates
cue(61,'hit',{g:.8});cue(61.6,'zip');
scene(61,63,t=>{head(['ONLY THE DATES','YOU NEED'],'or the whole history',t,61);
  const n=26,yr=TALL?9:7,w=TALL?900:1240,p=w/(n+3),x=CX-w/2,y=TALL?760:400,ph=TALL?82:76;const a=io(P(61.5,62.1,t)),c0=Math.round(mix(0,7,a)),c1=Math.round(mix(25,18,a)),r0=Math.round(mix(0,3,a)),r1=Math.round(mix(yr-1,TALL?5:4,a));
  for(let r=0;r<yr;r++){g.globalAlpha=1;txt(''+(2018+r),x-(TALL?30:20),y+r*ph+p*.95,TALL?52:50,r>=r0&&r<=r1?INK:DIM,'left');for(let c=0;c<n;c++){const k=P(61+(r+c)*.012,61.2+(r+c)*.012,t),v=.25+.75*rnd(r*50+c);const inS=(r>r0||r==r0&&c>=c0)&&(r<r1||r==r1&&c<=c1);g.globalAlpha=k*(inS?v:.16);const X=x+(c+3)*p;R(X,y+r*ph,p*.8,ph*.62,inS&&a>0?SIG:INK)}}g.globalAlpha=1;
});
// notes
cue(63,'hit',{g:.8});say('n1',63.45,'room for us?',{v:74,cps:26});
scene(63,65,t=>{head(['APPLE NOTES','TOO'],'every note. markdown, pdf or csv.',t,63);
  const fy=TALL?1330:900;R(0,fy+6,W,8,MID);
  const N=(x,s,id)=>{const ph=t*13+id;const b=s/9;g.save();g.translate(x,fy-Math.abs(Math.sin(ph))*18);R(-b*1.8,-b*2,b,b*2,SOFT);R(b*.9,-b*2,b,b*2,SOFT);R(-s*.42,-s*1.2-b*1.6,s*.84,s*1.2,INK);R(s*.42-b*2,-s*1.2-b*1.6,b*2,b*2,GROUND);R(s*.42-b*2,-s*1.2+b*.4,b*2,b*.4,DIM);for(let i=0;i<4;i++)R(-s*.3,-s*.62-b*1.6+i*b*1.3,s*(.6-rnd(id*9+i)*.25),b*.5,DIM);const e=b*1.7;for(const d of[-1,1])R(d*b*1.3-e/2+b*.3,-s*.95-b*1.4,e*.75,blink(t,id)?b*.3:e*.8,GROUND);g.restore()};
  for(let i=0;i<8;i++){const x=mix(-200-i*(TALL?250:280),W*.9-i*(TALL?250:280),out(P(63,64.7,t)));N(x,i==0?(TALL?330:300):(TALL?240:220),i)}
  speaker('n1',t,TALL?CX:CX+200,fy-(TALL?460:420),{fs:TALL?120:104,eyes:false})});
// private
cue(65,'hit',{g:.8});say('v1',65.5,"we're telling\nNO ONE.",{v:50,cps:26});cue(66.5,'lock');
scene(65,67,t=>{head(['NOTHING LEAVES','YOUR IPHONE'],'unless you share it. no server.',t,65);
  const w=TALL?660:820,h=TALL?1000:560,x=CX-w/2,y=TALL?720:410,b=20;g.fillStyle=SOFT;R(x+b*2,y,w-4*b,b,SOFT);R(x+b*2,y+h-b,w-4*b,b,SOFT);R(x,y+2*b,b,h-4*b,SOFT);R(x+w-b,y+2*b,b,h-4*b,SOFT);R(x+b,y+b,b,b,SOFT);R(x+w-2*b,y+b,b,b,SOFT);R(x+b,y+h-2*b,b,b,SOFT);R(x+w-2*b,y+h-2*b,b,b,SOFT);R(CX-70,y+50,140,16,DIM);
  speaker('v1',t,CX,y+h*.62,{fs:TALL?86:100,lid:Math.max(blink(t,5),.3),look:[Math.sin(t*5),0]});
  [['ok',-.27],['lol',.0],['ily',.27]].forEach((c,i)=>bub(CX+c[1]*w,y+h-60,{text:c[0],fs:TALL?72:62,fill:DIM,lidc:MID,look:[Math.sin(t*5+i),0],lid:blink(t,i+1),pop:spring(P(65.1+i*.08,65.5+i*.08,t))}))});
// ---- 8. the race
cue(67,'hit',{g:1});cue(68,'gun');cue(70.5,'ding');say('z1',71,"we've been here\na while.",{v:50,cps:24});
const SLOW=[['finding a computer...',68],['finding the cable...',69],['not that cable...',70],['installing...',71],['backing up the entire phone...',72]];SLOW.forEach(s=>cue(s[1]+.02,'buzz'));
scene(67,75,t=>{
  const o=0;title(TALL?['FASTER.',"HERE'S WHY."]:["FASTER. HERE'S WHY."],TALL?300:140,TALL?13:12,t,66.97,{step:.1});
  const L1=TALL?800:470,L2=TALL?1390:900,x0=TALL?70:160,x1=W-(TALL?70:160);
  const lane=(y,n,c)=>{R(x0,y+6,x1-x0,8,c);for(let i=0;i<6;i++)for(let j=0;j<2;j++)R(x1-44+j*22,y-124+i*22,20,20,(i+j)%2?INK:MID);txt('first text out',x1,y-150,TALL?44:40,DIM,'right');txt(n,x0,y-(TALL?290:215),TALL?68:60,c==SIG?SIG:SOFT,'left')};
  lane(L1,'THE COMPUTER WAY',DIM);lane(L2,'UNBUBBLE',SIG);
  const cur=SLOW.filter(s=>t>=s[1]).pop();
  const sx=x0+(TALL?150:170)+ (cur?(SLOW.indexOf(cur))*8:0);
  bub(sx,L1,{text:'uhh',fs:TALL?96:84,legs:1,run:t>68&&t<68.3?1:0,phase:t*14,fill:SOFT,look:[Math.sin(t*3),t>70?-.5:0],lid:t>72?.55:blink(t,1),lidc:DIM});
  if(cur){const y=L1+(TALL?96:78);txt(cur[0],x0,y,TALL?66:58,INK,'left');if(cur[1]==72){const bw=(TALL?W-140:900);R(x0,y+26,bw,26,DARK);R(x0,y+26,bw*.03*P(72,75,t)+8,26,SOFT)}}
  const k=io(P(68,70.5,t)),bx=mix(x0+150,x1-(TALL?250:260),k),run=k>0&&k<1;
  if(t<71)bub(bx,L2,{text:'k.',fs:TALL?110:96,legs:1,run:run?1:0,phase:t*18,look:[1,0],lid:run?0:blink(t)});
  else speaker('z1',t,x1-(TALL?400:420),L2,{fs:TALL?92:84,legs:.55,run:0,shades:t>71.9,side:'r'});
  const steps=[['pick the chat',68.3],['tap start',69.3],['done waiting to begin',70.5]];const st=steps.filter(s=>t>=s[1]).pop();
  if(t<72.9){}
  if(t>=73){const y=TALL?L2+150:L2+0;const a=[['NO COMPUTER.',73],['NO CABLE.',73.5],['NO BACKUP.',74]];if(TALL)a.forEach((s,i)=>{if(t>=s[1])px(s[0],x0,L2+56+i*82,8.6,SIG,P(s[1]-.02,s[1]+.2,t),{left:1})});else a.forEach((s,i)=>{if(t>=s[1])px(s[0],x0+i*550,L2+50,7,SIG,P(s[1]-.02,s[1]+.2,t),{left:1})})}
  const fn=["A first computer backup can take 30 minutes or more,","per a leading desktop exporter's own guide."];if(TALL)fn.forEach((s,i)=>txt(s,CX,H-120+i*44,42,DIM,'center',P(72,72.4,t)));else txt(fn.join(' '),CX,H-22,34,DIM,'center',P(72,72.4,t));
});
[73,73.5,74].forEach(x=>cue(x,'stamp'));
// ---- 9. the spot they saved
cue(75,'hush');for(let i=0;i<7;i++)cue(76.1+i*.42,'step');say('s1',79.3,'we saved\nyou a spot.',{v:50,cps:17,g:.8});cue(81.4,'settle');
const PG=[[18201,'You','boarding now'],[18202,'You','back tuesday'],[18203,'Mom','safe flight!'],[18204,'Mom','call me when you land. love, mom'],[18205,'You','landed!!'],[18206,'You','calling now']];
const PX=()=>{const w=TALL?980:1360;return{w,x:CX-w/2,y:TALL?690:430,lh:TALL?142:80,fs:TALL?56:54}};
function lastPage(t,o={}){const p=PX(),h=p.lh*6+(TALL?180:140);page(p.x,p.y-(TALL?170:140),p.w,h+(TALL?30:5),{title:'Conversation with Mom'});
  PG.forEach((r,i)=>{const y=p.y+i*p.lh+(TALL?70:44);const mom=i==3;if(mom){const f=P(81.4,81.7,t);if(!f){g.setLineDash([16,12]);g.strokeStyle=DIM;g.lineWidth=5;g.strokeRect(p.x+36,y-p.lh*.62,p.w-72,p.lh*.86);g.setLineDash([])}else{R(p.x+30,y-p.lh*.66,p.w-60,p.lh*.94,`rgba(34,211,238,${.95-.45*P(81.4,83,t)})`)}}
    txt('#'+r[0].toLocaleString('en-US'),p.x+48,y,p.fs*.82,mom&&t>81.4?GROUND:DIM,'left');if(!mom||t>=81.4){if(TALL){txt(r[1],p.x+212,y,p.fs,mom?GROUND:DIM,'left');if(mom){txt('call me when you land.',p.x+330,y-22,p.fs,GROUND,'left');txt('love, mom',p.x+330,y+26,p.fs,GROUND,'left')}else txt(r[2],p.x+330,y,p.fs,GROUND,'left')}
      else{txt(r[1],p.x+260,y,p.fs,mom?GROUND:DIM,'left');txt(r[2],p.x+400,y,p.fs,GROUND,'left')}}})}
scene(75,84,t=>{
  const p=PX();g.save();const z=mix(1,1.05,io(P(75,84,t)));g.translate(CX,CY);g.scale(z,z);g.translate(-CX,-CY);
  g.globalAlpha=1;lastPage(t);const top=p.y-(TALL?170:140);
  // k. waits on the page's top edge
  const kx=p.x+p.w*(TALL?.755:.72);
  if(t<79.2)bub(kx,top,{text:'k.',fs:TALL?110:92,legs:.5,run:0,look:[t>76?-1:0,0],lid:Math.max(blink(t,1),.3)});
  else speaker('s1',t,kx,top,{fs:TALL?90:84,legs:.5,run:0,look:[-1,.2],lid:Math.max(blink(t,1),.15),a:1});
  // she walks in along the top of the page
  if(t<81.4){const wk=P(76,79,t),mx=mix(-260,p.x+(TALL?222:250),wk),j=P(80.75,81.4,t),row=p.y+3*p.lh+(TALL?90:60);const x=mix(mx,p.x+p.w*.5,io(j)),y=mix(top,row,inn(j))-Math.sin(j*Math.PI)*150;
    bub(x,y,{text:'call me when\nyou land.\nlove, mom',fs:mix(TALL?76:64,TALL?44:38,j),legs:1-j,phase:wk<1?t*7.5:0,run:wk<1&&wk>0?.8:0,look:[j?0:1,j?1:0],lid:Math.max(blink(t,2),.1)})}
  g.restore();
  txt('KEEP WHAT THEY SAID.',CX,TALL?H-190:H-42,TALL?104:88,INK,'center',P(82.1,82.6,t));
});
// ---- 10. the mark: the page becomes the logo, and the one lit square is hers
cue(84,'fly');cue(85.5,'hit',{g:1.1});cue(86,'ding');cue(87,'hit',{g:.9});cue(88,'stamp');cue(88.5,'stamp');cue(89,'stamp');
scene(84,92,t=>{
  const p=PX(),pitch=TALL?34:23,lw=17.56*pitch,ox=CX-lw/2,oy=TALL?330:90;const k0=t-84;
  if(k0<.5){g.globalAlpha=1-P(84,84.4,t);g.save();g.translate(CX,CY);g.scale(1.05,1.05);g.translate(-CX,-CY);lastPage(84);g.restore();g.globalAlpha=1}
  const sk=out(P(85.2,85.7,t));R(ox+9.23*pitch,oy+18.8*pitch*(1-sk)/2,Math.max(3,pitch*.11),18.8*pitch*sk,'rgba(228,223,210,.5)');
  LOGO.forEach((l,r)=>[...l].forEach((c,a)=>{if(c=='.')return;const id=r*18+a,cy=c=='c';const d=cy?.55:rnd(id)*.55,k=io(P(84.05+d,84.95+d*.9,t));
    const sx=cy?CX:p.x+rnd(id+7)*p.w,sy=cy?p.y+3*p.lh+40:p.y-150+rnd(id+17)*p.lh*7,X=ox+a*pitch,Y=oy+(r+1.62)*pitch;const arc=Math.sin(k*Math.PI)*(rnd(id+3)-.5)*600;
    let col={p:INK,s:SOFT,g:DIM,c:SIG}[c];const s=pitch*.56*(cy?mix(3,1,k)*(1+.35*Math.max(0,Math.sin((t-86)*Math.PI*1))*P(86,86.2,t)):mix(.8,1,k));
    if(t<84.05+d*.3)return;const cxp=mix(sx,X,k)+arc+pitch*.28,cyp=mix(sy,Y,k)+pitch*.28;if(cy)glow(cxp,cyp,pitch*6,'rgba(34,211,238,.7)',.35+.25*Math.sin(t*3));
    if(c=='g')g.globalAlpha=.82+.18*Math.sin(t*1.3+(a+r)*.55);R(cxp-s/2,cyp-s/2,s,s,col);g.globalAlpha=1}));
  const y=oy+19.4*pitch;
  px('UNBUBBLE',CX,y+(TALL?60:20),TALL?18:15,INK,P(85.45,85.9,t));
  px('FREE YOUR TEXTS.',CX,y+(TALL?270:165),TALL?10.4:9.5,SIG,P(87,87.45,t));
  const a=[['FREE.',88],['OPEN SOURCE.',88.5],['FOREVER.',89]],pp=TALL?6.4:6.4;const tot=a.reduce((s,q)=>s+cols(q[0]),0)*pp+pp*14;let x=CX-tot/2;a.forEach(q=>{if(t>=q[1])px(q[0],x,y+(TALL?410:270),pp,INK,P(q[1]-.02,q[1]+.2,t),{left:1});x+=cols(q[0])*pp+pp*7});
  const e=P(89.2,89.5,t);txt('Get it on the App Store   ·   unbubble.my',CX,y+(TALL?560:378),TALL?60:58,SOFT,'center',e);txt('github.com/justlayme/unbubble',CX,y+(TALL?625:432),TALL?56:52,DIM,'center',e);
  txt('One-to-one chats. iPhone and iPad, iOS 26 or later.',CX,TALL?H-110:H-22,TALL?40:32,DIM,'center',e);
  const f=P(91.8,92,t);R(0,0,W,H,`rgba(5,6,7,${f})`);
});
// ---- 11. the one who missed it
cue(92,'hush');say('u1',92.7,'u up?',{v:76,cps:18});cue(94,'cricket');say('u2',94.6,'guys?',{v:77,cps:16});
scene(92,96.01,t=>{const y=CY+60;lamp(CX,y+4,.35*P(92.2,92.6,t),.6);speaker(t<94.5?'u1':'u2',t,CX,y,{fs:TALL?84:80,look:t>93.4&&t<94.5?[t<93.9?-1:1,0]:[0,0]})});

// ==================================================================== RUN
function draw(t){g.setTransform(1,0,0,1,0,0);g.globalAlpha=1;R(0,0,W,H,GROUND);const s=S.find(s=>t>=s.a&&t<s.b);if(s)s.draw(t);g.setTransform(1,0,0,1,0,0);g.globalAlpha=1}
window.ready=document.fonts.load('100px VT').then(()=>true);window.EVENTS=EV.sort((a,b)=>a.t-b.t);window.DUR=DUR;window.draw=draw;
if(!q.has('render'))ready.then(()=>{const t0=performance.now()-1000*(+q.get('t')||0);(function f(){draw(((performance.now()-t0)/1000)%DUR);requestAnimationFrame(f)})()});
