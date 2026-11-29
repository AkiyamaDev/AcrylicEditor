/* MobileSim(assets, view, seed): p is mutable (x/y/z at feet, radians).
 * Per frame: look(pixelDx,pixelDy,degPerPixel), step(seconds,input), stream(rd).
 * camera(fovDeg,rd), target(), get(x,y,z), biome(), sheltered() are queries.
 * act(kind,id) returns block ID or 0. toggleFly(), respawn(); audio may read
 * prevOnGround, p.onGround and speed (actual horizontal blocks/sec).
 * snapshot() is JSON-safe; restore(s) returns false for invalid data.
 */
(() => {
'use strict';
const {floor, sin, cos, PI} = Math, RAD = PI/180, LIMIT = 89*RAD;
const W=.3, H=1.8, EYE=1.62, WATER=10, TORCH=11, REED=27;
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v)), key=(x,z)=>`${x},${z}`;
const index=(x,y,z)=>(x&15)*1024+y*16+(z&15), plant=id=>id>=24 && id<=29;
const finite=Number.isFinite, integer=Number.isSafeInteger;

globalThis.MobileSim = class MobileSim {
    constructor(assets,view,seed=1337) {
        this.assets=assets; this.view=view; this.seed=seed>>>0;
        this.chunks=new Map(); this.mods=new Map(); this.region=''; this.pending=[];
        this.p={}; this.respawn();
    }
    _drop(k,c) { this.view.dropChunk(c.x,c.z); this.chunks.delete(k); }
    _chunk(x,z) {
        const k=key(x,z); let c=this.chunks.get(k);
        if (!c) {
            // Also bound ad-hoc get() calls between streaming ticks.
            if (this.chunks.size>=842) {
                const [old,v]=this.chunks.entries().next().value;
                this._drop(old,v); this.region='';
            }
            const data=generateWorldChunk(x,z,this.seed);
            for (const [i,id] of this.mods.get(k)||[]) data[i]=id;
            c={x,z,data}; this.view.setChunk(x,z,data);
        } else this.chunks.delete(k);
        this.chunks.set(k,c); return c;
    }
    stream(rd=6) {
        const x=floor(this.p.x/16), z=floor(this.p.z/16), r=clamp(floor(rd)||1,1,14);
        const region=`${x},${z},${r}`;
        if (this.region!==region) {
            this.region=region; this.pending=[];
            for (const [k,c] of this.chunks) if (Math.max(Math.abs(c.x-x),Math.abs(c.z-z))>r) this._drop(k,c);
            for (let i=-r;i<=r;i++) for (let j=-r;j<=r;j++)
                if (!this.chunks.has(key(x+i,z+j))) this.pending.push([x+i,z+j,i*i+j*j]);
            this.pending.sort((a,b)=>b[2]-a[2]);
        }
        for (let n=0;n<2 && this.pending.length;) {
            const [i,j]=this.pending.pop();
            if (!this.chunks.has(key(i,j))) { this._chunk(i,j); n++; }
        }
    }
    get(x,y,z) {
        x=floor(x); y=floor(y); z=floor(z);
        if (y<0||y>=64||!integer(y)||!integer(x)||!integer(z)) return 0;
        const k=key(floor(x/16),floor(z/16));
        const c=this.chunks.get(k)||this._chunk(floor(x/16),floor(z/16));
        return c.data[index(x,y,z)];
    }
    _set(x,y,z,id) {
        const cx=floor(x/16), cz=floor(z/16), k=key(cx,cz), i=index(x,y,z);
        if (!this.mods.has(k)) this.mods.set(k,new Map());
        this.mods.get(k).set(i,id); this._chunk(cx,cz).data[i]=id;
    }
    respawn() {
        let y=64;
        while (y>1 && !this.get(8,y-1,8)) y--;
        Object.assign(this.p,{x:8.5,y,z:8.5,yaw:-35*RAD,pitch:-12*RAD,fly:false,
            onGround:!!this.assets.solid[this.get(8,y-1,8)]});
        this._resetMotion();
    }
    _resetMotion() { this.v={x:0,y:0,z:0}; this.speed=0; this.prevOnGround=this.p.onGround; }
    camera(fov,rd) {
        const {x,y,z,yaw,pitch}=this.p; return {x,y:y+EYE,z,yaw,pitch,fov,rd};
    }
    look(dx,dy,sensitivityDeg=.12) {
        if (![dx,dy,sensitivityDeg].every(finite)) return;
        const s=sensitivityDeg*RAD, p=this.p;
        p.yaw=(p.yaw+clamp(dx,-300,300)*s)%(2*PI);
        p.pitch=clamp(p.pitch-clamp(dy,-300,300)*s,-LIMIT,LIMIT);
    }
    biome() { return biomeAt(this.p.x,this.p.z,this.seed); }
    sheltered() {
        const {x,y,z}=this.p;
        for (let h=Math.max(0,floor(y+EYE));h<64;h++) {
            const b=this.get(x,h,z); if (b===WATER||this.assets.solid[b]) return true;
        }
        return false;
    }
    toggleFly() { this.p.fly=!this.p.fly; this.v.y=0; return this.p.fly; }
    _collides() {
        const {x,y,z}=this.p;
        for (let i=floor(x-W);i<Math.ceil(x+W);i++)
            for (let j=floor(z-W);j<Math.ceil(z+W);j++)
                for (let h=floor(y);h<Math.ceil(y+H);h++)
                    if (this.assets.solid[this.get(i,h,j)]) return true;
        return false;
    }
    _move(axis,d) {
        if (!d) return false;
        const p=this.p; p[axis]+=d;
        if (!this._collides()) return false;
        const vertical=axis==='y', lo=vertical?0:W, hi=vertical?H:W;
        p[axis]=d>0 ? Math.ceil(p[axis]+hi)-1-hi-1e-8 : floor(p[axis]-lo)+1+lo+1e-8;
        this.v[axis]=0; return true;
    }
    step(dt,input={}) {
        const p=this.p,v=this.v,x=p.x,z=p.z;
        this.prevOnGround=p.onGround; this.speed=0;
        if (!finite(dt)||dt<=0) return;
        dt=Math.min(dt,.1);
        const n=Math.ceil(dt*120), h=dt/n;
        const f=clamp(+input.fwd||0,-1,1), s=clamp(+input.strafe||0,-1,1), len=Math.max(1,Math.hypot(f,s));
        const dx=(sin(p.yaw)*f+cos(p.yaw)*s)/len, dz=(-cos(p.yaw)*f+sin(p.yaw)*s)/len;
        for (let i=0;i<n;i++) {
            const water=this.get(p.x,p.y+.5,p.z)===WATER;
            const speed=p.fly ? (input.sprint?27.5:11) : 4.4*(input.sneak?.45:input.sprint?1.55:1)*(water?.5:1);
            const a=h*(p.fly?9:p.onGround?14:water?6:5);
            v.x+=(dx*speed-v.x)*a; v.z+=(dz*speed-v.z)*a;
            if (p.fly) v.y+=(((+!!input.jump)-(+!!input.sneak))*speed*.8-v.y)*a;
            else if (water) v.y=Math.min(3.2,(v.y-7*h)*(1-3*h)+(input.jump?22*h:0));
            else v.y=input.jump&&p.onGround ? 8.6 : Math.max(-50,v.y-28*h);
            const down=v.y<0; p.onGround=this._move('y',v.y*h)&&down;
            this._move('x',v.x*h); this._move('z',v.z*h);
        }
        this.speed=Math.hypot(p.x-x,p.z-z)/dt;
        if (p.y < -8) this.respawn();
    }
    target() {
        const p=this.p,o=[p.x,p.y+EYE,p.z], cell=o.map(floor), cp=cos(p.pitch);
        const d=[sin(p.yaw)*cp,sin(p.pitch),-cos(p.yaw)*cp], sign=d.map(Math.sign);
        const delta=d.map(v=>Math.abs(1/v));
        const t=d.map((v,i)=>v ? (cell[i]+(v>0?1:0)-o[i])/v : Infinity);
        let prev=null;
        for (;;) {
            const b=this.get(...cell);
            if (b && b!==WATER) return {hit:cell,prev};
            const i=t[0]<=t[1] && t[0]<=t[2]?0:t[1]<=t[2]?1:2;
            if (t[i]>6) return {hit:null,prev:null};
            prev=cell.slice(); cell[i]+=sign[i]; t[i]+=delta[i];
        }
    }
    act(kind,id) {
        const {hit,prev}=this.target(); if (!hit) return 0;
        const b=this.get(...hit), solid=this.assets.solid;
        if (kind==='pick') return b;
        if (kind==='break') {
            let [x,y,z]=hit; if (y===0) return 0;
            this._set(x,y,z,0);
            while (++y<64) {
                const above=this.get(x,y,z); if (!plant(above)&&above!==TORCH) break;
                this._set(x,y,z,0);
            }
            this.view.dirty(floor(x/16),floor(z/16)); return b;
        }
        if (kind!=='place'||!prev||!integer(id)||id<=0||id>=solid.length||id===WATER) return 0;
        const [x,y,z]=prev, cur=this.get(x,y,z), below=this.get(x,y-1,z), p=this.p;
        if (y<=0||y>=64||(cur!==0&&cur!==WATER)) return 0;
        if ((id===TORCH||plant(id)) && (cur!==0||(!solid[below]&&!(id===REED&&below===REED)))) return 0;
        if (solid[id] && p.x+W>x && p.x-W<x+1 && p.y+H>y && p.y<y+1 && p.z+W>z && p.z-W<z+1) return 0;
        this._set(x,y,z,id); this.view.dirty(floor(x/16),floor(z/16)); return id;
    }
    snapshot() {
        return {v:2,seed:this.seed,player:{...this.p},mods:Object.fromEntries(
            Array.from(this.mods,([k,m])=>[k,Array.from(m)]))};
    }
    restore(s) {
        if (!s||s.v!==2||!integer(s.seed)||s.seed<0||s.seed>0xffffffff) return false;
        const p=s.player;
        if (!p||![p.x,p.y,p.z,p.yaw,p.pitch].every(finite)||Math.max(Math.abs(p.x),Math.abs(p.y),Math.abs(p.z))>2**40||
            typeof p.fly!=='boolean'||typeof p.onGround!=='boolean') return false;
        if (!s.mods||typeof s.mods!=='object'||Array.isArray(s.mods)) return false;
        const mods=new Map();
        for (const [k,entries] of Object.entries(s.mods)) {
            const [x,z]=k.split(',').map(Number);
            if (!integer(x)||!integer(z)||key(x,z)!==k||!Array.isArray(entries)) return false;
            const m=new Map();
            for (const pair of entries) {
                if (!Array.isArray(pair)||pair.length!==2) return false;
                const [i,id]=pair;
                if (!integer(i)||i<0||i>=16384||!(i&1008)||!integer(id)||id<0||id>=this.assets.solid.length||m.has(i)) return false;
                m.set(i,id);
            }
            mods.set(k,m);
        }
        for (const [k,c] of this.chunks) this._drop(k,c);
        this.region=''; this.pending=[]; this.mods=mods; this.seed=s.seed;
        const {x,y,z,yaw,pitch,fly,onGround}=p;
        Object.assign(this.p,{x,y,z,yaw:yaw%(2*PI),pitch:clamp(pitch,-LIMIT,LIMIT),fly,onGround});
        if (this._collides()||y<0) this.respawn(); else this._resetMotion();
        return true;
    }
};
})();
