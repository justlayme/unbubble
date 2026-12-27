"""The score for "Free Your Texts". Every sound is made here from arithmetic: no samples, no licences to clear.
Reads events.json (from film.js) so voices, pops and hits land on the frame that made them."""
import json,sys,numpy as np
from scipy.signal import butter,sosfilt,fftconvolve
from scipy.io import wavfile
SR=48000;D=96;N=SR*D;rng=np.random.default_rng(7)
dry=np.zeros((N+SR*4,2));wet=np.zeros((N+SR*4,2));duck=np.zeros((N+SR*4,2))   # duck: ducked by the kick
f=lambda m:440*2**((m-69)/12)
T=lambda d:np.arange(int(SR*d))/SR
def lp(x,c,o=2):return sosfilt(butter(o,c,'low',fs=SR,output='sos'),x)
def hp(x,c,o=2):return sosfilt(butter(o,c,'high',fs=SR,output='sos'),x)
def bp(x,a,b):return sosfilt(butter(2,[a,b],'band',fs=SR,output='sos'),x)
def fade(x,a=.002,r=.01):
    n,m=int(a*SR),int(r*SR);x=x.copy();x[:n]*=np.linspace(0,1,n);x[-m:]*=np.linspace(1,0,m);return x
def put(x,t,g=1,pan=0,rev=0,bus=dry):
    i=int(t*SR)
    if i<0 or i>=N:return
    x=x[:len(bus)-i]*g;L,R=np.cos((pan+1)*np.pi/4)*1.414,np.sin((pan+1)*np.pi/4)*1.414
    bus[i:i+len(x),0]+=x*L;bus[i:i+len(x),1]+=x*R
    if rev:wet[i:i+len(x),0]+=x*L*rev;wet[i:i+len(x),1]+=x*R*rev
noise=lambda d:rng.uniform(-1,1,int(SR*d))
# ---- voices
def blip(m,c=0):
    t=T(.062);fr=f(m+[0,2,-1,3,1][c])*(1+.05*np.exp(-t*60));p=2*np.pi*np.cumsum(fr)/SR
    x=np.sin(p)+.45*np.sin(2*p)+.32*np.sin(3*p)+.12*np.sin(5*p);return fade(x*np.exp(-t*22),.003,.02)
def pop(m=60):
    t=T(.09);p=2*np.pi*np.cumsum(f(m)*(.7+2.6*np.exp(-t*70)))/SR;return fade(np.sin(p)*np.exp(-t*42),.001)
def pluck(m,d=.5,br=1.):
    t=T(d);w=f(m);x=sum(np.sin(2*np.pi*w*k*t*(1+.0002*k*k))*np.exp(-t*(3.5+2.6*k/br))/k for k in range(1,9));return fade(x,.002,.03)
def box(m,d=2.2):
    t=T(d);w=f(m);return fade(np.sin(2*np.pi*w*t)*np.exp(-t*2.1)+.35*np.sin(2*np.pi*w*3.0*t)*np.exp(-t*6)+.16*np.sin(2*np.pi*w*5.4*t)*np.exp(-t*14),.002,.1)
def mar(m,d=.4):
    t=T(d);w=f(m);return fade(np.sin(2*np.pi*w*t)*np.exp(-t*9)+.5*np.sin(2*np.pi*w*2*t)*np.exp(-t*13)+.3*np.sin(2*np.pi*w*4*t)*np.exp(-t*30),.001,.03)
def pad(ms,d,c=1400,a=.5,r=.8):
    t=T(d);x=np.zeros((len(t),2))
    for m in ms:
        for j,dt in enumerate([-.09,-.04,.03,.08]):
            w=f(m+dt);p=rng.uniform(0,6.28);s=sum(np.sin(2*np.pi*w*k*t+p*k)/k for k in range(1,10));x[:,j%2]+=s
    x=np.stack([lp(x[:,0],c),lp(x[:,1],c)],1);e=np.minimum(1,t/a)*np.minimum(1,(d-t)/r);return x*e[:,None]/len(ms)/2
def putst(x,t,g,rev=0,bus=duck):
    i=int(t*SR);x=x[:len(bus)-i]*g;bus[i:i+len(x)]+=x;wet[i:i+len(x)]+=x*rev
def bass(m,d=.22):
    t=T(d);w=f(m);x=sum(np.sin(2*np.pi*w*k*t)/k*np.exp(-t*k*1.6) for k in range(1,8));return fade(np.tanh(1.4*x)*np.exp(-t*3),.003,.03)
def kick():
    t=T(.32);p=2*np.pi*np.cumsum(46+130*np.exp(-t*38))/SR;return fade(np.tanh(1.6*np.sin(p)*np.exp(-t*9))+.12*np.exp(-t*400)*rng.uniform(-1,1,len(t)),.0005,.03)
def clap():
    t=T(.2);n=bp(noise(.2),900,4200);e=np.exp(-t*24)+.7*np.exp(-np.maximum(0,t-.012)*60)*(t>.012)+.5*np.exp(-np.maximum(0,t-.024)*40)*(t>.024);return fade(n*e)
def hat(o=0):
    d=.16 if o else .05;t=T(d);return fade(hp(noise(d),7000)*np.exp(-t*(18 if o else 70)))
def snap():
    t=T(.12);return fade(bp(noise(.12),1500,3800)*np.exp(-t*55)+.3*np.sin(2*np.pi*2100*t)*np.exp(-t*90))
def boom(g=1):
    t=T(1.1);p=2*np.pi*np.cumsum(38+90*np.exp(-t*16))/SR;return fade(np.tanh(2*np.sin(p)*np.exp(-t*4.2))+.35*lp(noise(1.1),2200)*np.exp(-t*16),.001,.1)*g
def slam():
    t=T(.45);return fade(np.tanh(2.2*np.sin(2*np.pi*np.cumsum(62+110*np.exp(-t*45))/SR)*np.exp(-t*11))+.6*bp(noise(.45),300,2600)*np.exp(-t*28)+.25*np.sin(2*np.pi*317*t)*np.exp(-t*20)+.18*np.sin(2*np.pi*911*t)*np.exp(-t*26),.0008,.05)
def riser(d):
    t=T(d);k=t/d;n=noise(d);out=np.zeros(len(t));c=2048
    for i in range(0,len(t),c):out[i:i+c]=n[i:i+c]
    p=2*np.pi*np.cumsum(110*2**(k*3))/SR;return fade((hp(out,1500)*.35*k**2+.25*np.sin(p)*k**1.5+.12*np.sign(np.sin(p*2))*k**2),.05,.004)
# ---- sound effects from the picture's own cues
for e in json.load(open('events.json')):
    t,k,g=e['t'],e['k'],e.get('g',1)
    if k=='blip':put(blip(e['v'],e['c']),t,.17*g,rng.uniform(-.12,.12),.10)
    elif k=='pop':put(pop(e['v']+6),t,.42,0,.12)
    elif k=='eye':put(pop(64+[0,3,7,10,12][e['v']%5]),t,.13,rng.uniform(-.8,.8),.35)
    elif k=='pull':x=riser(2.0);put(x[::-1]*.7,t,.35,0,.4)
    elif k=='hit':put(boom(),t,.62*g,0,.14)
    elif k=='roll':
        for i in range(22):put(mar(84+i%3),t+1.1*(1-(1-i/22)**.45),.07,(-1)**i*.3)
    elif k=='lamp':put(slam()[:SR//8]*np.linspace(1,0,SR//8),t,.4*g,0,.35);n=T(1.8);put(fade(np.sin(2*np.pi*120*n)*.3+np.sin(2*np.pi*240*n)*.15,.02,.5),t,.05)
    elif k=='tick2':put(snap(),t,.3,0,.2)
    elif k=='slam':put(slam(),t,.62*g,rng.uniform(-.15,.15),.2)
    elif k=='crack':n=T(1.6);put(fade(np.sin(2*np.pi*np.cumsum(220*2**(n*1.2))/SR)*.3+bp(noise(1.6),2500,6000)*.12*n,.3,.2),t,.3,0,.7);put(slam()[:9000],t,.25,0,.5)
    elif k=='door':put(riser(1.5),t,.42,0,.35)
    elif k=='coin':
        for i,m in enumerate([83,88]):put(box(m,.9),t+i*.09,.2,0,.3)
    elif k=='stamp':put(slam()[:11000],t,.46,0,.1);put(snap(),t,.3)
    elif k=='cricket':
        for i in range(3):
            n=T(.055);put(fade(np.sin(2*np.pi*4300*n)*(.5+.5*np.sin(2*np.pi*70*n)),.004,.02),t+i*.085,.05,.6,.3)
    elif k=='sprout':
        for i in range(2):n=T(.16);put(fade(np.sin(2*np.pi*np.cumsum(260+1500*n)/SR)*np.exp(-n*8)),t+i*.12,.3,(-.4,.4)[i],.1)
    elif k=='riser':put(riser(e['d']),t,.5,0,.2)
    elif k=='drop':put(boom(),t,.9,0,.25)
    elif k=='land':put(pop(60+[0,2,4,7,9,12,14,16,19][e['v']]),t,.34,(e['v']%2-.5)*.7,.12);n=T(.06);put(fade(bp(noise(.06),1200,5000)*np.exp(-n*60)),t,.22)
    elif k=='cell':put(mar(72+[0,4,7,12,16,19,24,28][e['v']],.15),t,.14)
    elif k=='toss':put(pop(50+e['v']*2),t,.3,(e['v']%2-.5),.1)
    elif k=='zip':n=T(.5);put(fade(bp(noise(.5),1500,6000)*(np.sin(2*np.pi*44*n)>0)*n*2,.01,.02),t,.2)
    elif k=='lock':put(slam()[:7000],t,.35);put(snap(),t+.07,.4)
    elif k=='gun':put(clap(),t,.5,0,.5);put(slam()[:5000],t,.4)
    elif k=='ding':
        for m in(84,88,91):put(box(m,1.8),t,.13,0,.4)
    elif k=='buzz':n=T(.22);put(fade(lp(np.sign(np.sin(2*np.pi*98*n)),900),.004,.02),t,.10,-.5)
    elif k=='step':put(lp(slam()[:6000],900),t,.16,0,.15)
    elif k=='settle':
        for m,d in((72,0),(76,.05),(79,.1),(84,.17)):put(box(m,3),t+d,.17,0,.7)
    elif k=='fly':
        for i in range(34):put(mar(72+[0,2,4,7,9][i%5]+12*(i%3==0),.2),84.1+i*.042,.055,np.sin(i*2.1)*.8,.4)
# ---- music, 120 bpm: a beat is half a second
B=.5
# before we know them: a low held note and a clock
putst(pad([33,45],10.2,500,2.5,1.),0,.5,.2)
for i in range(8,20):put(hat(),i*B,.05,.3*(-1)**i,.1)
# the heist: tiptoe bass, finger snaps
walk=[45,None,48,45,None,52,51,50, 45,None,48,45,43,None,44,None]
def heist(a,b,g=1,hats=True):
    n=int((b-a)/(B/2))
    for i in range(n):
        m=walk[i%16];t=a+i*B/2+(.03 if i%2 else 0)
        if m:put(pluck(m,.5,.8),t,.36*g,0,.08);put(pluck(m+24,.18,.6),t,.05*g,.3,.2)
        if i%4==2:put(snap(),t,.34*g,.25,.28)
        if hats and i%2:put(hat(),t,.05*g,-.3)
heist(10,16.75);heist(22,31,1.1)
# her theme, on a music box
MOM=[(0,69,1),(1,72,1),(2,77,1),(3,76,2),(5,74,1),(6,71,2),(8,72,1),(9,76,1),(10,81,1),(11,79,2),(13,76,1),(14,79,2)]
def theme(t0,step,g,last=99,rev=.6,tr=0):
    for b,m,_ in MOM:
        if b<last:put(box(m+tr,2.6),t0+b*step,g,.12*np.sin(b),rev)
theme(17.6,.42,.13,10,.8)
# the door
for i,c in enumerate([[53,60,69,72],[55,62,71,74],[57,64,72,76],[60,67,76,79]]):putst(pad(c+[c[0]-12],2.4,700+650*i,.4,.6),31.9+i*1.55,.34+.07*i,.45)
putst(pad([48,60,64,67,72,76],1.6,3200,.05,1.),37.9,.3,.4)
# the catch: the same bass, in a better mood
CH=[(41,[57,60,65]),(43,[59,62,67]),(45,[60,64,69]),(48,[60,64,67])]
for i in range(20):
    r,c=CH[(i//4)%4];t=39+i*B/2
    if i%4 in(0,3):put(pluck(r,.4),t,.36)
    if i%4==2:
        for m in c:put(mar(m+12,.25),t,.1,0,.1)
        put(snap(),t,.3,.2,.2)
# "nope": two chords and a held breath
for t,c in((48,[45,57,60,64]),(49,[48,60,64,67,72])):
    for m in c:put(pluck(m,1.2,1.4),t,.17,0,.3)
# ---- the escape
def groove(a,b,full=1.,lead=True):
    n=int(round((b-a)/(B/2)))
    for i in range(n):
        t=a+i*B/2;q=i%4;r,c=CH[(i//4)%4]
        if i%2==0:put(kick(),t,.72*full)
        if q==2:put(clap(),t,.42*full,0,.12)
        put(hat(i%2),t+(.008 if i%2 else 0),.13*full if i%2 else .07*full,.25)
        put(bass(r-12+(12 if i%2 else 0),.2),t,.46*full,0,0,duck)
        if i%2:
            for j,m in enumerate(c):put(mar(m+12,.22),t,.10*full,(-.5,0,.5)[j],.12,duck)
        for h in(0,1):put(mar(c[(i*2+h)%3]+24,.14),t+h*B/4,.05*full,.6*(-1)**(i+h),.15,duck)
    for i in range(0,n,4):putst(pad([m+0 for m in CH[(i//4)%4][1]],1.05,2400,.02,.1),a+i*B/2,.34*full,.1)
    if lead:
        phrase=[(0,69),(.5,72),(1,77),(1.5,76),(2.5,74),(3,71),(4,72),(4.5,76),(5,81),(5.5,79),(6.5,76),(7,79)]
        phr2=[(0,81),(.5,79),(1,77),(2,79),(2.5,77),(3,74),(4,76),(4.5,79),(5,84),(6,79),(6.5,81),(7,83),(7.5,84)]
        k=0;t=a
        while t<b:
            for bt,m in(phrase if k%2==0 else phr2):
                tt=t+bt*B
                if tt<b-.05:put(box(m+12,.7)[:int(SR*.6)]*np.linspace(1,0,int(SR*.6)),tt,.12*full,-.1,.25);put(pluck(m,.4,1.6),tt,.11*full,.15,.15)
            t+=8*B;k+=1
groove(52,71);groove(71,73,.55,False);groove(73,75,.95,False)
for i in range(8):put(clap(),74.5+i*.0625,.12+.03*i)
put(riser(1.)[::-1]*.7,75,.3,0,.6)
# ---- the spot they saved
for i,(r,c) in enumerate(CH):putst(pad([r]+c,2.6,900+150*i,.5,.7),75.6+i*2.08,.17,.4,dry)
theme(76,.5,.17,16,.75)
# ---- home
for i,(r,c) in enumerate(CH):
    t=85.5+[0,1.5,2.5,3.5][i];putst(pad([r-12,r]+c+[c[0]+12],[1.7,1.2,1.2,3.4][i],2600,.03,[.3,.2,.2,2.6][i]),t,.62,.3)
    put(bass(r-12,.8),t,.45);put(kick(),t,.7)
for i in range(2,8):put(kick(),86+i*B-.0,.45) if i%2==0 else put(clap(),86+i*B,.25,0,.3)
for t,m in((85.5,81),(86,84),(86.5,83),(87,83),(87.5,79),(88,84),(88.5,88),(89,91),(89.75,96)):put(box(m,2.6),t,.17,0,.5);put(pluck(m-12,.6,1.5),t,.12)
# ---- mix
env=np.ones(len(duck))
for t in np.r_[np.arange(52,75,B)]:
    i=int(t*SR);n=int(.24*SR);env[i:i+n]=np.minimum(env[i:i+n],.45+.55*np.linspace(0,1,n)**.7)
L=int(1.9*SR);ir=np.stack([lp(rng.normal(size=L),5200)*np.exp(-np.arange(L)/SR*3.6) for _ in(0,1)],1);ir/=np.sqrt((ir**2).sum(0))
rev=np.stack([fftconvolve(hp(wet[:,c],180),ir[:,c])[:len(wet)] for c in(0,1)],1)
mix=(dry+duck*env[:,None]+rev*.55)[:N]
# silences that are meant: the beat before the door, the one before "nope"
def hush(a,b,g=.0):
    i,j=int(a*SR),int(b*SR);r=int(.12*SR);m=np.ones(N);m[i:j]=g;m[i-r:i]=np.linspace(1,g,r);m[j:j+r//4]=np.linspace(g,1,r//4);mix[:]*=m[:,None]
hush(31.05,31.85,.12);hush(51.9,51.985,0);hush(74.97,75.02,.3)
mix*=np.minimum(1,(D-np.arange(N)/SR)/.6)[:,None]
mix=np.tanh(mix*1.05)/1.02;print('peak',abs(mix).max())
wavfile.write(sys.argv[1] if len(sys.argv)>1 else 'score.wav',SR,(mix/max(1,abs(mix).max())*.97*32767).astype(np.int16))
