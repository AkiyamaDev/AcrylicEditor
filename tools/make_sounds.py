"""Bake Acrylic's original foley bank. Run with Python + NumPy; no inputs."""
from pathlib import Path
import wave
import numpy as np

OUT = Path(__file__).resolve().parents[1] / 'resources' / 'sound'
RATE = 22050
TAU = 2 * np.pi
SURFACES = ('soil', 'sand', 'snow', 'wood', 'stone', 'foliage', 'splash')


def band(rng, n, center, width):
    # Circular band-limited noise: also useful as a truly periodic air bed.
    f = np.fft.rfftfreq(n, 1 / RATE)
    spectrum = np.fft.rfft(rng.normal(size=n)) * np.exp(-.5*((f-center)/width)**2)
    spectrum[0] = 0
    x = np.fft.irfft(spectrum, n)
    return x / np.std(x)


def strike(rng, t, surface):
    i = SURFACES.index(surface)
    center = (740, 3100, 1700, 830, 2600, 4600, 2100)[i]
    grain = band(rng, len(t), center, center*.56)
    # Irregular handfuls of grit, crystals, or leaves under pressure.
    density = (350, 900, 160, 80, 120, 85, 180)[i]
    grains = rng.uniform(.03, 1, int(t[-1]*density)+2)**2
    grain *= np.interp(t*density, np.arange(len(grains)), grains)
    if surface in ('wood', 'stone'):
        modes = (189, 432, 987) if surface == 'wood' else (470, 1593, 2779)
        ring = sum(a*np.sin(TAU*h*rng.uniform(.92, 1.08)*t)*np.exp(-t*d)
                   for h, a, d in zip(modes, (.9, .52, .21), (45, 72, 96)))
        return ring + grain*np.exp(-105*t)
    if surface == 'splash':
        bubbles = np.zeros_like(t)
        for delay in rng.uniform(0, .062, 7):
            u = np.maximum(0, t-delay)
            bubbles += .34*np.sin(TAU*(rng.uniform(380, 1020)*u+4800*u*u))*np.exp(-65*u)
        return grain*np.exp(-26*t) + bubbles
    thud = (.77, .18, .41, 0, 0, .055)[i]
    return grain*np.exp(-t*(24 if surface == 'foliage' else 37)) + thud*np.sin(TAU*(69*t+.65*(1-np.exp(-42*t))))*np.exp(-40*t)


def foley(rng, surface, action):
    # Heel then roll; single seated contact; fracture followed by settling debris.
    hits = {'step': [(0, .87), (.067, .56)], 'place': [(0, 1), (.029, .22)],
            'break': [(0, .93), (.034, .7), (.081, .52), (.134, .31), (.184, .13)]}[action]
    x = np.zeros(int(RATE*(hits[-1][0]+.132)))
    for delay, amp in hits:
        start = int(RATE*delay*rng.uniform(.87, 1.12))
        t = np.arange(len(x)-start)/RATE
        x[start:] += amp*strike(rng, t, surface)*np.minimum(t/.0028, 1)**2
    return x


def ambience(rng, name):
    n = RATE*6
    phase = TAU*np.arange(n)/n
    if name == 'wind':
        return ((.67+.19*np.sin(phase)+.09*np.cos(3*phase))*band(rng,n,220,155)
                + (.15+.09*np.sin(2*phase))*band(rng,n,860,430))
    return .5*band(rng,n,3400,2100)+.22*band(rng,n,780,430)*(1+.24*np.sin(3*phase))


def wildlife(name):
    t = np.arange(int(.63*RATE))/RATE
    x = np.zeros_like(t)
    calls = {'bird': [(0,.12,1900),(.19,.21,2340)], 'frog': [(0,.19,108),(.31,.23,96)],
             'cricket': [(d,.034,3940) for d in (0,.051,.102,.38,.431,.482)]}
    for delay, length, hz in calls[name]:
        u = np.clip((t-delay)/length, 0, 1)
        phase = TAU*length*(hz*u + (860 if name=='bird' else -hz*.06)*u*u)
        if name == 'bird': phase += 2*np.sin(TAU*u)
        tone = np.sin(phase)
        if name == 'frog': tone = (.4*tone+np.sin(4*phase)+.6*np.sin(7*phase))*(.64+.36*np.cos(phase*.42))
        x += tone*np.sin(np.pi*u)**2
    return x


def bake(name, x, loop=False):
    if not loop:
        fade = np.linspace(0, 1, int(.006*RATE))**2
        x[:len(fade)] *= fade
        x[-len(fade):] *= fade[::-1]
    pcm = np.rint(x*(.72*32767/np.max(abs(x)))).astype('<i2')
    with wave.open(str(OUT/(name+'.wav')), 'wb') as w:
        w.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        w.writeframes(pcm.tobytes())


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(190722)
    for surface in SURFACES:
        for action in ('step', 'place', 'break'):
            for v in range(2):
                bake(f'{surface}_{action}{v}', foley(rng, surface, action))
    for name in ('wind','rain'): bake(name, ambience(rng,name), loop=True)
    for name in ('bird','frog','cricket'): bake(name, wildlife(name))


if __name__ == '__main__':
    main()
