// Unit world ray interpolated from the corners of an oversized triangle.
in vec3 v_ray;
out vec4 color;
uniform vec3 u_sun, u_fog, u_zenith;
uniform float u_daylight, u_time, u_cloud, u_pattern;

float hash(vec2 p) {
    vec3 h = fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));
    h += dot(h,h.yzx+33.33);
    return fract((h.x+h.y)*h.z);
}
float noise2(vec2 p) {
    vec2 i=floor(p), f=fract(p); f=f*f*(3.-2.*f);
    return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),
               mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y);
}
void main() {
    vec3 d=normalize(v_ray);
    float h=max(d.y,0.), facing=dot(d,u_sun);
    float dusk=1.-smoothstep(.04,.46,abs(u_sun.y));
    float glow=dusk*pow(max(facing,0.),4.);
    vec3 sky=mix(u_fog,u_zenith,sqrt(h));
    sky=mix(sky,vec3(1.,.55,.32),glow*(1.-.5*h)*.83);
    // Octahedral upper hemisphere: no longitude seam or singularity at zenith.
    if (u_daylight < .55) {
        vec2 star=d.xz/(abs(d.x)+abs(d.z)+abs(d.y))*104.+u_pattern;
        float k=hash(floor(star));
        vec2 s=abs(fract(star)-.5);
        sky+=vec3(.78,.84,1.)*(1.-u_daylight)*smoothstep(.01,.18,h)*step(.961,k)
            *(1.-smoothstep(.065,.16,max(s.x,s.y)))*(.4+.6*fract(k*143.));
    }
    // Fixed orbital normal provides a tangent basis even at noon.
    vec3 n=vec3(0.,-.28,.96), tangent=cross(n,u_sun);
    vec2 disc=vec2(dot(d,tangent),dot(d,n));
    float radius=facing>0.?.045:.037;
    vec2 uv=floor(disc/radius*12.+.5)/12.;
    float limb=length(uv);
    if (abs(facing)>.98 && d.y>-.025) {
        sky+=exp(-length(disc)*31.)*(facing>0.?vec3(1.,.57,.22):vec3(.24,.31,.51));
        vec3 surface;
        if (facing>0.) {
            surface=mix(vec3(1.,.66,.26),vec3(1.,.98,.74),1.-.54*limb+.09*uv.y);
            surface-=.07*step(.85,noise2(uv*5.));
        } else {
            float mare=smoothstep(.52,.67,noise2(uv*3.+12.));
            surface=mix(vec3(.85,.90,.97),vec3(.50,.61,.76),mare*.82);
            surface*=1.-.49*smoothstep(.24,.98,uv.x+.20*limb);
        }
        sky=mix(sky,surface,1.-smoothstep(.96,1.04,limb));
    }
    if (d.y>.01) {
        vec2 plane=d.xz/(h+.16);
        vec2 p=plane*vec2(2.7,3.9)+u_pattern+vec2(.022,.008)*u_time;
        p=floor(p*18.)/18.;
        float mass=noise2(p);
        float threshold=.85-.53*u_cloud;
        float edge=smoothstep(threshold-.04,threshold+.025,mass);
        float high=mass;
        float fade=smoothstep(.01,.16,h);
        vec3 pearl=mix(vec3(.15,.18,.29),vec3(.94,.96,.98),u_daylight);
        pearl=mix(pearl,vec3(1.,.75,.55),glow);
        sky=mix(sky,pearl,smoothstep(.68,.83,high)*fade*(.16+.31*u_cloud));
        vec3 shade=mix(pearl*.62,pearl,smoothstep(threshold+.04,threshold+.21,mass));
        sky=mix(sky,shade,edge*fade*.94);
    }
    color=vec4(sky,1.);
}
