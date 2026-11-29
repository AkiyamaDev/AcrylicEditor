// No VBO. One camera-facing quad per instance in a repeating world-space box.
uniform mat4 u_mvp;
uniform vec3 u_cam;
uniform float u_time, u_wave, u_pattern, u_snow, u_daylight;
flat out vec3 tint;
const vec2 corners[6]=vec2[6](vec2(-1,-1),vec2(1,-1),vec2(1,1),vec2(-1,-1),vec2(1,1),vec2(-1,1));
vec3 random3(float id) {
    vec3 p=fract((id+u_pattern)*vec3(.1031,.1030,.0973));
    p+=dot(p,p.yxz+33.33);
    return fract((p.xxy+p.yzz)*p.zyx);
}
void main() {
    vec3 r=random3(float(gl_InstanceID)+1.);
    bool snow=r.z<u_snow;
    vec3 box=vec3(30.,18.,30.);
    vec3 drift=snow?vec3(.6,-1.6,.23):vec3(1.5,-12.,.35);
    vec3 pos=r*box+drift*u_time;
    if(snow) pos.x+=.46*sin(u_wave+r.x*58.);
    vec3 rel=mod(pos-u_cam+box*.5,box)-box*.5;
    vec2 q=corners[gl_VertexID];
    vec3 right=normalize(vec3(u_mvp[0][0],u_mvp[1][0],u_mvp[2][0]));
    vec3 up=normalize(vec3(u_mvp[0][1],u_mvp[1][1],u_mvp[2][1]));
    float fade=1.-smoothstep(.78,1.,max(max(abs(rel.x)/15.,abs(rel.z)/15.),abs(rel.y)/9.));
    vec3 offset=snow?.047*(right*(q.x+q.y)+up*(q.y-q.x)):
                     q.x*.017*right+q.y*.018*drift;
    gl_Position=u_mvp*vec4(rel+offset*fade,1.);
    tint=(snow?vec3(.92,.95,1.):vec3(.57,.72,.82))*(.34+.66*u_daylight)*(.8+.2*r.y);
}
