/* Plain script; global sampleClimate returns the same fields as atmosphere.sample.
   Integer seed (low 32 bits), day = integer, tod = fraction from sunrise.
   GLSL: prepend #version 300 es + highp float/int declarations to both stages.
   Sky: draw 3 TRIANGLES vertices (no attributes), use SKY_VERTEX from sky.py;
   u_forward/right/up = unit world axes of camera, u_lens = tan(fovy/2)*(aspect,1).
   u_sun/fog/zenith/cloud/daylight/time/pattern map to state fields. No depth writes.
   Weather: drawArraysInstanced(TRIANGLES,0,6,ceil(640*(rain+snow))); no attributes.
   u_mvp column-major projection*orientation (no translation), u_cam world eye,
   u_snow = snow/(rain+snow), u_daylight/time/pattern as above. Depth test ON,
   mask false, no cull or blend. Skip when sheltered, underwater or dry; before UI.
*/
function sampleClimate(seed, day, tod, biome) {
    const smooth = (a,b,x) => {const u=Math.max(0, Math.min(1,(x-a)/(b-a))); return u*u*(3-2*u);};
    const mix = (a,b,u) => a.map((x,i)=>x+(b[i]-x)*u);
    function noise(i) {
        let x=(seed+Math.imul(i,0x9e3779b9))|0;
        x=Math.imul(x^(x>>>16),0x85ebca6b); x=Math.imul(x^(x>>>13),0xc2b2ae35);
        return ((x^(x>>>16))>>>0)/4294967296;
    }
    const t=day+tod; day=Math.floor(t); tod=t-day;
    const season=Math.floor(day/2)&3, nxt=(season+1)%4, phase=smooth(.65,1,((day&1)+tod)/2);
    const cold=(season===3)*(1-phase)+(nxt===3)*phase, winter_cover=biome===1?1:cold*(biome!==3);
    const slot=3*t,i=Math.floor(slot),a=noise(i),front=a+(noise(i+1)-a)*smooth(0,1,slot-i);
    const wet=smooth(.48,.88,front+(biome===2?.09:0)), haze=biome===3?wet:0;
    const snow=wet*winter_cover,rain=wet*(1-winter_cover)*(biome!==3),cloud=(.12+.84*front)*(biome===3?.52:1);
    const elev=Math.sin(2*Math.PI*tod),sun_dir=[Math.cos(2*Math.PI*tod),.96*elev,.28*elev],daylight=smooth(-.18,.31,sun_dir[1]);
    const fog_color=mix(mix([.095,.12,.23],[.73,.85,.94],daylight),[.84,.68,.46],haze*(.18+.6*daylight));
    const zenith_color=mix(mix([.014,.021,.075],[.16,.46,.79],daylight),fog_color,.37*cloud+.2*haze);
    const leaves=[[.48,.78,.32],[.28,.63,.23],[.87,.49,.19],[.58,.62,.53]];
    return {day,tod,biome,time:t*240,season,season_name:['Весна','Лето','Осень','Зима'][season],
        weather_name:haze>.12?'Пыльная дымка':snow>.12&&snow>=rain?'Снег':rain>.12?'Дождь':cloud>.52?'Облачно':'Ясно',
        daylight,sun_dir,moon_dir:sun_dir.map(v=>-v),cloud,rain,snow,haze,fog_color,zenith_color,
        foliage_color:mix(mix(leaves[season],leaves[nxt],phase),[.82,.87,.85],winter_cover*.78),winter_cover,pattern:noise(-19)*256};
}
