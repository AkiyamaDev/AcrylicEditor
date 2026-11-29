/* World format v2; paired with voxel/worldgen.py. Column coordinates are
   floored; seed is an integer modulo 2^32 (use BigInt/string beyond 2^53). */
(() => {
    'use strict';
    const {floor, abs, imul} = Math;
    const SEA = 24;
    const [AIR,GRASS,DIRT,STONE,SAND,WOOD,LEAVES] = [0,1,2,3,4,5,6];
    const WATER=10, SNOW=15, MUD=16, BIRCH=17, BIRCH_LEAVES=18, SPRUCE=19,
        NEEDLES=20, WILLOW=21, WILLOW_LEAVES=22, CACTUS=23, TUFT=24,
        POPPY=25, DAISY=26, REED=27, DRY_GRASS=28, FERN=29, ICE=30;
    const seed32 = seed => typeof seed==='number' ? seed>>>0 : Number(BigInt.asUintN(32,BigInt(seed)));
    function bits(x,z,s) {
        let h = (imul(x,374761393)+imul(z,668265263)+s)|0;
        h = imul(h^(h>>>16),0x85ebca6b);
        h = imul(h^(h>>>13),0xc2b2ae35);
        return (h^(h>>>16))>>>0;
    }
    function lattice(x,z,s) { return (bits(x,z,s)>>>8)/16777216; }
    function noise(x,z,scale,s) {
        const i=floor(x/scale), j=floor(z/scale);
        let u=(x-i*scale)/scale, v=(z-j*scale)/scale;
        u=u*u*(3-2*u); v=v*v*(3-2*v);
        let a=lattice(i,j,s), c=lattice(i,j+1,s);
        a+=(lattice(i+1,j,s)-a)*u; c+=(lattice(i+1,j+1,s)-c)*u;
        return a+(c-a)*v;
    }
    function climate(x,z,s,w) {
        const u=x+16*(noise(x,z,43,s+31)-0.5), v=z+16*(noise(x,z,43,s+32)-0.5);
        const i=floor((u-8)/72+0.5), j=floor((v-8)/72+0.5);
        w.fill(0);
        for(let a=i-1;a<=i+1;a++) for(let c=j-1;c<=j+1;c++) {
            const h=bits(a,c,s+13);
            const b=c===0&&a===0?0:c===0&&a===1?1:c===1&&a===0?2:c===0&&a===-1?3:h>>>30;
            const dx=72*a+(h&15)-u, dz=72*c+((h>>>4)&15)-v;
            const k=4900-dx*dx-dz*dz;
            if(k>0) w[b]+=k*k;
        }
        let b=0;
        for(let a=1;a<4;a++) if(w[a]>w[b]) b=a;
        return b;
    }
    function column(x,z,s,w,col) {
        const b=climate(x,z,s,w), n=noise(x,z,34,s+51), f=noise(x,z,13,s+52);
        let phase=(x+0.35*z+16*n)%30;
        if(phase<0) phase+=30;
        const h=floor((w[0]*(26+5*n+2*f)+w[1]*(21+21*n+4*f)+w[2]*(20+6*n+2*f)+
            w[3]*(25+4*n+0.42*abs(phase-15)))/(w[0]+w[1]+w[2]+w[3]));
        col.b=b; col.h=h; col.path=abs(noise(x,z,32,s+60)-0.5)<0.045;
    }
    const DX=[1,0,-1,0], DZ=[0,1,0,-1];
    const crowns=[[2,3,3,2,1],[3,2,1,2,2,1,1,0],[2,3,3,2,1],[1,2,2,1,1]];
    function stamp(put,x,z,y,b,h) {
        const dx=DX[h&3], dz=DZ[h&3], birch=b===0&&(h>>>4)%3===0;
        const wood=b===0?(birch?BIRCH:WOOD):b===1?SPRUCE:b===2?WILLOW:CACTUS;
        const leaf=b===0?(birch?BIRCH_LEAVES:LEAVES):b===1?NEEDLES:WILLOW_LEAVES;
        const t=y+(b===0?5+birch:b===1?8:b===2?5:4)+(h>>>8)%3;
        for(let yy=y+1;yy<=t;yy++) put(x,yy,z,wood,false);
        if(b===3) {
            for(let side=1;side>=-1;side-=2) {
                const yy=t-2-(side<0);
                put(x+side*dx,yy,z+side*dz,wood,false);
                put(x+side*dx,yy+1,z+side*dz,wood,false);
            }
            return;
        }
        if(b!==1&&!birch) put(x+dx,t-2,z+dz,wood,false);
        const radii=crowns[birch?3:b];
        for(let layer=0;layer<radii.length;layer++) {
            const r=radii[layer], yy=t+2-radii.length+layer;
            const ox=layer>=2&&b!==1?dx:0, oz=layer>=2&&b!==1?dz:0;
            for(let i=-r;i<=r;i++) for(let j=-r;j<=r;j++) {
                const d=i*i+j*j;
                if(d>r*r+1) continue;
                const xx=x+i+ox, zz=z+j+oz;
                put(xx,yy,zz,leaf,true);
                if(b===2&&layer===1&&d>=8) {
                    const length=1+bits(xx,zz,h)%3;
                    for(let drop=1;drop<=length;drop++) put(xx,yy-drop,zz,leaf,true);
                }
            }
        }
    }
    globalThis.biomeAt = function(x,z,seed=1337) {
        return climate(floor(x),floor(z),seed32(seed),[0,0,0,0]);
    };
    globalThis.generateWorldChunk = function(cx,cz,seed=1337) {
        const s=seed32(seed), x0=cx*16, z0=cz*16, out=new Uint8Array(16*64*16);
        const w=[0,0,0,0], col={};
        for(let i=0;i<16;i++) for(let j=0;j<16;j++) {
            const x=x0+i,z=z0+j,base=i*1024+j;
            column(x,z,s,w,col);
            const {b,h,path}=col;
            for(let y=0;y<h-3;y++) out[base+y*16]=STONE;
            for(let y=h-3;y<h;y++) out[base+y*16]=b===3?SAND:DIRT;
            out[base+h*16]=b===0?(path?DIRT:GRASS):b===1?SNOW:b===2?MUD:SAND;
            for(let y=h+1;y<=SEA;y++) out[base+y*16]=(b===1&&y===SEA)?ICE:WATER;
            if((x-8)**2+(z-8)**2<9) continue;
            const n=bits(x,z,s+93)%100, at=base+(h+1)*16;
            if(b===2&&h>=SEA-1&&n<9) {
                for(let k=0;k<=n%3;k++) out[at+k*16]=REED;
            } else if(b===2&&h>=SEA&&n<15) out[at]=FERN;
            else if(b===3&&n<5) out[at]=DRY_GRASS;
            else if(b===0&&!path&&n<18) out[at]=n===0?POPPY:n<3?DAISY:n<6?FERN:TUFT;
        }
        function put(x,y,z,block,leaf) {
            const i=x-x0,j=z-z0;
            if(i<0||j<0||i>=16||j>=16) return;
            const at=(i*64+y)*16+j, old=out[at];
            if(!leaf||old===AIR||(old>=TUFT&&old<=FERN)) out[at]=block;
        }
        // Absolute root-cell order is also the tie breaker when crowns overlap.
        for(let i=floor((x0-4)/7);i<=floor((x0+19)/7);i++) {
            for(let j=floor((z0-4)/7);j<=floor((z0+19)/7);j++) {
                const h=bits(i,j,s+102),x=i*7+(h&7)%5+1,z=j*7+((h>>>3)&7)%5+1;
                if(x<x0-4||x>=x0+20||z<z0-4||z>=z0+20||(x-8)**2+(z-8)**2<144) continue;
                column(x,z,s,w,col);
                const {b,h:y,path}=col;
                const chance=b===0?0.16+0.78*noise(x,z,27,s+111):b===1?0.67:b===2?0.57:0.35;
                if((h>>>16)/65536<chance&&y>=SEA&&!(b===0&&path)) stamp(put,x,z,y,b,bits(i,j,s+104));
            }
        }
        return out;
    };
})();
