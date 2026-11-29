"""ModernGL atmosphere passes. Use after clear / after depth-writing world,
respectively, on the currently bound framebuffer. Both go before the HUD.
"""
from math import ceil, pi, radians, tan
from pathlib import Path

import moderngl as gl

_RES = Path(__file__).resolve().parents[1] / 'resources'
_HEADER = '#version 330\n'
SKY_VERTEX = '''
uniform vec3 u_forward, u_right, u_up;
uniform vec2 u_lens;
out vec3 v_ray;
void main() {
    vec2 corner = vec2(gl_VertexID == 1 ? 3. : -1., gl_VertexID == 2 ? 3. : -1.);
    v_ray = u_forward + corner.x*u_lens.x*u_right + corner.y*u_lens.y*u_up;
    gl_Position = vec4(corner, 1., 1.);
}
'''


class Sky:
    def __init__(self, ctx):
        self.ctx = ctx
        def body(name):
            return (_RES / name).read_text(encoding='utf-8')
        self.sky = ctx.program(vertex_shader=_HEADER+SKY_VERTEX,
                               fragment_shader=_HEADER+body('sky.frag'))
        self.weather = ctx.program(vertex_shader=_HEADER+body('weather.vert'),
                                   fragment_shader=_HEADER+body('weather.frag'))
        self.triangle = ctx.vertex_array(self.sky, [])
        self.drops = ctx.vertex_array(self.weather, [])
        self._passes = {}

    def _render(self, vao, flags, vertices, instances=1):
        fb = self.ctx.fbo or self.ctx.screen
        key = (fb, flags)
        if key not in self._passes:
            self._passes[key] = self.ctx.scope(framebuffer=fb, enable_only=flags)
        with self._passes[key]:
            mask = fb.depth_mask
            try:
                fb.depth_mask = False
                vao.render(mode=gl.TRIANGLES, vertices=vertices, instances=instances)
            finally:
                fb.depth_mask = mask

    def draw(self, p, aspect, fov, cam, state):
        """Vertical FOV in degrees. Infinite sky ignores camera translation."""
        s = self.sky
        right, up = p.right_up()
        s['u_forward'].value = tuple(p.forward_vec())
        s['u_right'].value, s['u_up'].value = tuple(right), tuple(up)
        scale = tan(radians(fov)*.5)
        s['u_lens'].value = (scale*aspect, scale)
        s['u_sun'].value = state.sun_dir
        s['u_fog'].value = state.fog_color
        s['u_zenith'].value = state.zenith_color
        s['u_cloud'].value = state.cloud
        self._clock(s, state)
        self._render(self.triangle, 0, 3)

    @staticmethod
    def _clock(prog, state):
        prog['u_pattern'].value = state.pattern
        prog['u_time'].value = state.time
        prog['u_daylight'].value = state.daylight

    def precip(self, mvp_bytes, cam, state, sheltered, weather_time=None):
        """sheltered: eye under a roof, in a cave or submerged. MVP omits translation."""
        amount = state.rain + state.snow
        # Do not disable the whole weather pass just because the camera is under a roof.
        # Depth testing naturally hides drops behind solid canopy blocks, while gaps and
        # the edges of the shelter remain visibly rainy/snowy.
        if amount <= 0:
            return
        w = self.weather
        w['u_mvp'].write(mvp_bytes)
        w['u_cam'].value = tuple(cam)
        w['u_snow'].value = state.snow / amount
        self._clock(w, state)
        # Climate sampling is cached at 4 Hz; particles need a smooth render-time clock.
        # Keep the linear drift phase bounded to avoid float32 precision loss on systems
        # with a large monotonic uptime. 18,000 s is an exact repeat period for the
        # rain/snow travel box, so wrapping it does not teleport particles.
        if weather_time is not None:
            t = float(weather_time)
            w["u_time"].value = t % 18000.0
            w["u_wave"].value = (t * 1.2) % (2.0 * pi)
        self._render(self.drops, gl.DEPTH_TEST, 6, ceil(1200*amount))

    def release(self):
        for scope in self._passes.values():
            scope.release()
        self._passes.clear()
        for obj in (self.drops, self.triangle, self.weather, self.sky):
            obj.release()
