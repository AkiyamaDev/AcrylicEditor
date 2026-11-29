"""Pack Acrylic's mobile sources into mobile/index.html (requires NumPy)."""
import ast
import base64
import json
import struct
import sys
import tempfile
import types
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MOBILE = ROOT / 'mobile'
RES = ROOT / 'resources'
STYLE = '<!--ACRYLIC_STYLE-->'
GAME = '<!--ACRYLIC_GAME-->'
SCRIPTS = ('terrain.js', 'climate.js', 'view.js', 'sim.js', 'audio.js',
           'controls.js', 'app.js')


def text(path):
    # Universal newlines for identical bundles from CRLF and LF checkouts.
    return path.read_text(encoding='utf-8')


def b64(data):
    return base64.b64encode(data).decode('ascii')


def uri(mime, data):
    return f'data:{mime};base64,{b64(data)}'


def png(rgba):
    height, width, channels = rgba.shape
    if channels != 4 or rgba.dtype != 'uint8':
        raise ValueError('Expected an 8-bit RGBA atlas')

    def chunk(tag, payload):
        return (struct.pack('>I', len(payload)) + tag + payload
                + struct.pack('>I', zlib.crc32(tag + payload)))

    header = struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)
    rows = b''.join(b'\0' + row.tobytes() for row in rgba)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
            + chunk(b'IDAT', zlib.compress(rows, 9)) + chunk(b'IEND', b''))


def sky_vertex():
    path = ROOT / 'voxel' / 'sky.py'
    for node in ast.parse(text(path), filename=str(path)).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and
                t.id == 'SKY_VERTEX' for t in node.targets):
            value = ast.literal_eval(node.value)
            if isinstance(value, str) and value.strip():
                return value
    raise ValueError(f'{path}: expected a literal SKY_VERTEX string')


def sound_bank():
    directory = RES / 'sound'
    paths = sorted(directory.glob('*.wav'), key=lambda p: p.name)
    required = {'bird', 'cricket', 'frog', 'wind', 'rain'} | {
        f'{surface}_{action}{variant}'
        for surface in ('foliage', 'sand', 'snow', 'soil', 'splash', 'stone', 'wood')
        for action in ('break', 'place', 'step') for variant in (0, 1)}
    missing = required.difference(p.stem for p in paths)
    if missing:
        raise FileNotFoundError(f'{directory}: missing WAV stems: {sorted(missing)}')
    return {p.stem: uri('audio/wav', p.read_bytes()) for p in paths}


def assets():
    # Load the real registry and atlas as siblings without executing voxel's
    # desktop package initializer (which imports pyglet).
    package = types.ModuleType('_acrylic_mobile_voxel')
    package.__path__ = [str(ROOT / 'voxel')]
    sys.modules[package.__name__] = package
    from _acrylic_mobile_voxel import blocks
    from _acrylic_mobile_voxel.atlas import make_atlas

    return dict(names=blocks.NAMES, tiles=blocks.TILE_LUT.tolist(),
                solid=blocks.SOLID.tolist(), emit=blocks.EMIT_LVL.tolist(),
                categories=blocks.CATEGORIES, items=blocks.ITEMS,
                hotbar=blocks.DEFAULT_HOTBAR, sounds=sound_bank(),
                atlas=uri('image/png', png(make_atlas())),
                shaders=dict(skyVert=sky_vertex(), skyFrag=text(RES / 'sky.frag'),
                             weatherVert=text(RES / 'weather.vert'),
                             weatherFrag=text(RES / 'weather.frag'),
                             season=text(RES / 'season.glsl')))


def inline(tag, body):
    if f'</{tag}' in body.lower():
        raise ValueError(f'Unexpected closing {tag} tag in inline source')
    return f'<{tag}>\n{body}\n</{tag}>'


def render():
    template = text(MOBILE / 'page.template.html')
    for marker in (STYLE, GAME):
        if template.count(marker) != 1:
            raise ValueError(f'page.template.html must contain exactly one {marker}')
    data = assets()
    font = uri('font/ttf', (RES / 'font.ttf').read_bytes())
    keys = uri('image/png', (MOBILE / 'mobile_input.png').read_bytes())
    css = (f'@font-face{{font-family:Acrylic;src:url("{font}") format("truetype");}}\n'
           f':root{{--keys:url("{keys}");--atlas:url("{data["atlas"]}");}}\n'
           + text(MOBILE / 'app.css') + '\n' + text(MOBILE / 'controls.css'))
    css = css.replace("url('mobile_input.png')", 'none')

    # ASCII JSON round-trips through atob even for Unicode names and prevents
    # shader text or metadata from introducing HTML script delimiters.
    encoded = b64(json.dumps(data, ensure_ascii=True, separators=(',', ':')).encode('ascii'))
    js = f'const ACRYLIC_ASSETS = JSON.parse(atob("{encoded}"));\n'
    js += '\n;\n'.join(text(MOBILE / name) for name in SCRIPTS)
    return template.replace(STYLE, inline('style', css)).replace(GAME, inline('script', js))


def main():
    content = render().encode('utf-8')
    output = MOBILE / 'index.html'
    tmp = tempfile.NamedTemporaryFile(dir=MOBILE, prefix='.index-', delete=False)
    try:
        with tmp:
            tmp.write(content)
        Path(tmp.name).replace(output)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    print(f'Wrote {output} ({len(content)} bytes)')


if __name__ == '__main__':
    main()
