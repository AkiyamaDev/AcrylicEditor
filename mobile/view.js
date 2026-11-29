/* Plain-script WebGL2 view. await new MobileView(canvas, embeddedAssets).ready
 * before drawing. setChunk(cx,cz,bytes) borrows a 16x64x16 X/Y/Z array;
 * dirty(cx,cz) after in-place edits; dropChunk when unloading. render takes
 * (eyeCamera, localClimate, optionalTarget, sheltered, globalFoliageClimate).
 * Size the canvas with CSS. dispose() releases renderer-owned GL resources.
 */
(() => {
'use strict';
const key = (x,z) => `${x},${z}`;
const header = '#version 300 es\nprecision highp float;\nprecision highp int;\n';
// One six-byte instance per exposed face. Positions, UVs and triangle order
// are expanded by the vertex shader, not duplicated in chunk memory.
const vertex = `
layout(location=2) in float cornerID;
layout(location=0) in vec4 cellFace;
layout(location=1) in vec2 tileEmit;
uniform mat4 mvp;
uniform vec3 offset;
out vec2 uv;
out vec3 rel;
out float shade;
flat out int tile;
const vec2 corners[6]=vec2[6](vec2(0,0),vec2(1,0),vec2(1,1),vec2(0,0),vec2(1,1),vec2(0,1));
uniform float day;
void main(){
    int face=int(cellFace.w);
    uv=corners[int(cornerID)];
    float u=uv.x,v=uv.y;
    vec3 q;
    if(face==0) q=vec3(1,v,1.-u);
    else if(face==1) q=vec3(0,v,u);
    else if(face==2) q=vec3(u,1,1.-v);
    else if(face==3) q=vec3(u,0,v);
    else if(face==4) q=vec3(u,v,1);
    else if(face==5) q=vec3(1.-u,v,0);
    else q=vec3(u,v,face==6?u:1.-u);
    tile=int(tileEmit.x);
    float side=face==2?1.:face==3?.54:face<2?.74:.87;
    shade=max(tileEmit.y/15.,side*(.23+.77*day)*mix(.91,1.,q.y));
    rel=cellFace.xyz+offset+q;
    gl_Position=mvp*vec4(rel,1.);
}`;
const fragment = season => `
uniform sampler2D atlas;
uniform vec3 fog,foliage;
uniform float winter,reach,opacity;
in vec2 uv;
in vec3 rel;
in float shade;
flat in int tile;
out vec4 color;
${season}
void main(){
    vec2 local=clamp(uv,0.,.99999);
    ivec2 pixel=ivec2(tile%8,7-tile/8)*16+ivec2(local*16.);
    vec4 tex=texelFetch(atlas,pixel,0);
    if(tex.a<.4) discard;
    vec3 lit=seasonalColor(tex.rgb,tile,vec2(local.x,1.-local.y),foliage,winter)*shade;
    color=vec4(mix(lit,fog,smoothstep(reach*.53,reach,length(rel))),opacity*tex.a);
}`;
function program(g,v,f) {
    const p=g.createProgram(), shaders=[];
    try {
        for(const [type,src] of [[g.VERTEX_SHADER,v],[g.FRAGMENT_SHADER,f]]) {
            const s=g.createShader(type); shaders.push(s);
            g.shaderSource(s,header+src); g.compileShader(s);
            if(!g.getShaderParameter(s,g.COMPILE_STATUS)) throw Error(g.getShaderInfoLog(s));
            g.attachShader(p,s);
        }
        g.linkProgram(p);
        if(!g.getProgramParameter(p,g.LINK_STATUS)) throw Error(g.getProgramInfoLog(p));
        const u={};
        for(let i=0;i<g.getProgramParameter(p,g.ACTIVE_UNIFORMS);i++) {
            const name=g.getActiveUniform(p,i).name; u[name]=g.getUniformLocation(p,name);
        }
        return {p,u};
    } catch(e) { g.deleteProgram(p); throw e; }
    finally { for(const s of shaders) g.deleteShader(s); }
}
class MobileView {
    constructor(canvas,A) {
        const g=canvas.getContext('webgl2',{alpha:false,antialias:false,depth:true});
        if(!g) throw Error('Acrylic requires WebGL2');
        this.g=g; this.canvas=canvas; this.A=A; this.chunks=new Map(); this.queue=new Set();
        try {
            this.world=program(g,vertex,fragment(A.shaders.season));
            // WebGL instanced draws need an active divisor-zero attribute.
            const corners=src=>'layout(location=2) in float cornerID;\n'+src.replace(/\bgl_VertexID\b/g,'int(cornerID)');
            this.sky=program(g,corners(A.shaders.skyVert),A.shaders.skyFrag);
            this.weather=program(g,corners(A.shaders.weatherVert),A.shaders.weatherFrag);
            this.cornerBuf=g.createBuffer(); this.cornerVAO=g.createVertexArray();
            g.bindVertexArray(this.cornerVAO); g.bindBuffer(g.ARRAY_BUFFER,this.cornerBuf);
            g.bufferData(g.ARRAY_BUFFER,new Uint8Array([0,1,2,3,4,5]),g.STATIC_DRAW);
            this._corners(); g.bindVertexArray(null);
            this.tex=g.createTexture();
        } catch(e) { this.dispose(); throw e; }
        this.ready=new Promise((resolve,reject)=>{
            const img=new Image();
            img.onload=()=>{
                try {
                    if(!this.dead){
                        if(img.width!==128||img.height!==128) throw Error('Expected 128x128 atlas');
                        g.bindTexture(g.TEXTURE_2D,this.tex);
                        g.pixelStorei(g.UNPACK_FLIP_Y_WEBGL,true);
                        g.texImage2D(g.TEXTURE_2D,0,g.RGBA,g.RGBA,g.UNSIGNED_BYTE,img);
                        g.texParameteri(g.TEXTURE_2D,g.TEXTURE_MIN_FILTER,g.NEAREST);
                        g.texParameteri(g.TEXTURE_2D,g.TEXTURE_MAG_FILTER,g.NEAREST);
                        this.loaded=true;
                    }
                    resolve();
                } catch(e){reject(e);}
            };
            img.onerror=()=>reject(Error('Could not decode Acrylic atlas')); img.src=A.atlas;
        });
    }
    dirty(cx,cz) {
        for(const [x,z] of [[cx,cz],[cx-1,cz],[cx+1,cz],[cx,cz-1],[cx,cz+1]]) {
            const c=this.chunks.get(key(x,z)); if(c) this.queue.add(c);
        }
    }
    setChunk(cx,cz,data) {
        if(data.length!==16384) throw Error('Expected 16x64x16 chunk');
        const k=key(cx,cz), c=this.chunks.get(k)||{cx,cz,mesh:[]};
        c.data=data; this.chunks.set(k,c); this.dirty(cx,cz);
    }
    _free(c){
        for(const m of c.mesh) if(m){this.g.deleteVertexArray(m.vao); this.g.deleteBuffer(m.buf);}
        c.mesh=[];
    }
    dropChunk(cx,cz){
        const k=key(cx,cz), c=this.chunks.get(k); if(!c) return;
        this._free(c); this.queue.delete(c); this.chunks.delete(k); this.dirty(cx,cz);
    }
    _corners(){
        const g=this.g; g.bindBuffer(g.ARRAY_BUFFER,this.cornerBuf);
        g.enableVertexAttribArray(2); g.vertexAttribPointer(2,1,g.UNSIGNED_BYTE,false,0,0);
    }
    _upload(bytes){
        if(!bytes.length) return null;
        const g=this.g, vao=g.createVertexArray(),buf=g.createBuffer();
        g.bindVertexArray(vao); this._corners(); g.bindBuffer(g.ARRAY_BUFFER,buf);
        g.bufferData(g.ARRAY_BUFFER,new Uint8Array(bytes),g.STATIC_DRAW);
        for(let i=0;i<2;i++){
            g.enableVertexAttribArray(i); g.vertexAttribPointer(i,i?2:4,g.UNSIGNED_BYTE,false,6,i*4);
            g.vertexAttribDivisor(i,1);
        }
        g.bindVertexArray(null); return {vao,buf,n:bytes.length/6};
    }
    _build(c){
        const {cx,cz,data:d}=c,{tiles,emit,solid}=this.A;
        const adj=(x,z)=>this.chunks.get(key(x,z))?.data;
        const xp=adj(cx+1,cz),xm=adj(cx-1,cz),zp=adj(cx,cz+1),zm=adj(cx,cz-1);
        const opaque=[],water=[],cut=[];
        for(let i=0;i<16384;i++){
            const id=d[i]; if(!id) continue;
            const x=i>>10,y=(i>>4)&63,z=i&15,t=tiles[id],e=emit[id];
            if(id===11||(id>=24&&id<=29)){
                cut.push(x,y,z,6,t[0],e,x,y,z,7,t[0],e); continue;
            }
            const wet=id===10,out=wet?water:opaque;
            for(let f=0;f<6;f++){
                let b;
                switch(f){
                case 0:b=x<15?d[i+1024]:xp?.[i-15360];break;
                case 1:b=x?d[i-1024]:xm?.[i+15360];break;
                case 2:b=y<63?d[i+16]:0;break;
                case 3:b=y?d[i-16]:0;break;
                case 4:b=z<15?d[i+1]:zp?.[i-15];break;
                case 5:b=z?d[i-1]:zm?.[i+15];break;
                }
                if(!solid[b]&&!(wet&&b===10)) out.push(x,y,z,f,t[f],Math.max(e,(emit[b]||0)*.7));
            }
        }
        this._free(c); c.mesh=[this._upload(opaque),this._upload(cut),this._upload(water)];
    }
    render(camera,climate,target,sheltered,foliageClimate=climate){
        if(!this.loaded||this.dead) return;
        const g=this.g,canvas=this.canvas,{x,y,z,yaw,pitch,fov,rd}=camera;
        const cw=canvas.clientWidth||1,ch=canvas.clientHeight||1;
        const scale=Math.min(globalThis.devicePixelRatio||1,1.5,Math.sqrt(1600000/(cw*ch)));
        const w=Math.max(1,Math.round(cw*scale)),h=Math.max(1,Math.round(ch*scale));
        if(canvas.width!==w) canvas.width=w; if(canvas.height!==h) canvas.height=h;
        const cx=Math.floor(x/16),cz=Math.floor(z/16);
        const d2=c=>(c.cx*16+8-x)**2+(c.cz*16+8-z)**2;
        const inRange=c=>Math.max(Math.abs(c.cx-cx),Math.abs(c.cz-cz))<=rd;
        let next=null,best=Infinity;
        for(const c of this.queue) if(inRange(c)&&d2(c)<best){next=c;best=d2(c);}
        if(next){this._build(next);this.queue.delete(next);} // at most one full remesh/frame
        const visible=Array.from(this.chunks.values()).filter(inRange).sort((a,b)=>d2(a)-d2(b));
        const eye=this.chunks.get(key(cx,cz)), iy=Math.floor(y);
        const underwater=iy>=0&&iy<64&&eye?.data[(((Math.floor(x)&15)*64+iy)*16)+(Math.floor(z)&15)]===10;
        const fog=underwater?[.045,.16,.32]:climate.fog_color;
        const reach=underwater?14:Math.max(10,rd*16)*(1-.36*climate.haze);
        const s=Math.sin(yaw),c=Math.cos(yaw),sp=Math.sin(pitch),cp=Math.cos(pitch);
        const right=[c,0,s],up=[-s*sp,cp,c*sp],forward=[s*cp,sp,-c*cp];
        const ly=Math.tan(fov*Math.PI/360),lx=ly*w/h, near=.06,far=Math.max(100,rd*24+96);
        const mvp=new Float32Array(16);
        for(let i=0;i<3;i++) mvp.set([right[i]/lx,up[i]/ly,forward[i]*(far+near)/(far-near),forward[i]],4*i);
        mvp[14]=-2*far*near/(far-near);
        g.bindFramebuffer(g.FRAMEBUFFER,null); g.viewport(0,0,w,h);
        g.enable(g.DEPTH_TEST); g.depthFunc(g.LESS); g.depthMask(true); g.disable(g.BLEND);
        g.clearColor(...fog,1); g.clear(g.COLOR_BUFFER_BIT|g.DEPTH_BUFFER_BIT);
        const world=this.world,u=world.u;
        g.useProgram(world.p); g.uniformMatrix4fv(u.mvp,false,mvp); g.uniform3fv(u.fog,fog);
        g.uniform1f(u.reach,reach); g.uniform1f(u.day,climate.daylight);
        g.uniform3fv(u.foliage,foliageClimate.foliage_color); g.uniform1f(u.winter,foliageClimate.winter_cover);
        g.activeTexture(g.TEXTURE0); g.bindTexture(g.TEXTURE_2D,this.tex); g.uniform1i(u.atlas,0);
        const draw=(chunk,pass)=>{
            const mesh=chunk.mesh[pass]; if(!mesh) return;
            g.uniform3f(u.offset,chunk.cx*16-x,-y,chunk.cz*16-z);
            g.bindVertexArray(mesh.vao); g.drawArraysInstanced(g.TRIANGLES,0,6,mesh.n);
        };
        g.uniform1f(u.opacity,1); g.enable(g.CULL_FACE);
        for(const chunk of visible) draw(chunk,0);
        g.disable(g.CULL_FACE);
        for(const chunk of visible) draw(chunk,1);
        const clock=k=>{
            g.uniform1f(k.u_time,climate.time);g.uniform1f(k.u_daylight,climate.daylight);
            g.uniform1f(k.u_pattern,climate.pattern);
        };
        g.depthMask(false); g.bindVertexArray(this.cornerVAO);
        if(!underwater){
            // Sky vertex shader writes z=w. Draw only into unoccupied depth.
            const k=this.sky.u; g.depthFunc(g.LEQUAL); g.useProgram(this.sky.p);
            g.uniform3fv(k.u_forward,forward);g.uniform3fv(k.u_right,right);g.uniform3fv(k.u_up,up);
            g.uniform2f(k.u_lens,lx,ly);g.uniform3fv(k.u_sun,climate.sun_dir);
            g.uniform3fv(k.u_fog,fog);g.uniform3fv(k.u_zenith,climate.zenith_color);
            g.uniform1f(k.u_cloud,climate.cloud);clock(k);g.drawArrays(g.TRIANGLES,0,3);
            g.depthFunc(g.LESS);
        }
        g.useProgram(world.p);g.uniform1f(u.opacity,.63);
        g.enable(g.BLEND);g.blendFunc(g.SRC_ALPHA,g.ONE_MINUS_SRC_ALPHA);
        if(!underwater) g.enable(g.CULL_FACE);
        for(let i=visible.length-1;i>=0;i--) draw(visible[i],2);
        g.disable(g.CULL_FACE);g.bindVertexArray(this.cornerVAO);
        const amount=climate.rain+climate.snow;
        if(!underwater&&!sheltered&&amount>0){
            const k=this.weather.u;g.useProgram(this.weather.p);clock(k);
            g.uniformMatrix4fv(k.u_mvp,false,mvp);g.uniform3f(k.u_cam,x,y,z);
            g.uniform1f(k.u_snow,climate.snow/amount);
            g.drawArraysInstanced(g.TRIANGLES,0,6,Math.ceil(640*amount));
        }
        g.disable(g.BLEND);g.depthMask(true);g.bindVertexArray(null);
    }
    dispose(){
        if(this.dead) return; this.dead=true;
        for(const c of this.chunks.values()) this._free(c);
        this.chunks.clear();this.queue.clear();
        for(const prog of [this.world,this.sky,this.weather]) if(prog) this.g.deleteProgram(prog.p);
        if(this.cornerVAO) this.g.deleteVertexArray(this.cornerVAO);
        if(this.cornerBuf) this.g.deleteBuffer(this.cornerBuf);
        if(this.tex) this.g.deleteTexture(this.tex);
    }
}
globalThis.MobileView=MobileView;
})();
