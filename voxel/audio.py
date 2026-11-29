"""Offline soundscape. Pyglet and the audio device are acquired on demand."""
from math import exp
from pathlib import Path
import random

from .config import RES

_BANK = Path(RES) / 'resources' / 'sound'
_GROUPS = {'soil': (1, 2, 16), 'sand': (4,), 'snow': (15,), 'splash': (10,),
           'stone': (3, 7, 9, 12, 13, 14, 30), 'wood': (5, 8, 11, 17, 19, 21),
           'foliage': (6, 18, 20, 22, 23, 24, 25, 26, 27, 28, 29)}
_SURFACE = {i: s for s, ids in _GROUPS.items() for i in ids}
_LEVEL = {'step': .19, 'land': .26, 'place': .21, 'break': .25}


def _discard(player):
    try:
        player.delete()
    except Exception:
        pass


class Soundscape:
    def __init__(self, volume=0.7):
        self.volume = min(1., max(0., volume))
        self.active = True
        self._off = False
        self._media = None
        self._cache = {}
        self._shots = {}
        self._beds = {}
        self._rng = random.Random()
        self._wait = self._rng.uniform(5, 12)

    def _stop(self):
        for p in self._shots:
            _discard(p)
        for p, _ in self._beds.values():
            _discard(p)
        self._shots.clear()
        self._beds.clear()

    def _play(self, stem, gain, pitch=1., loop=False):
        if not loop and len(self._shots) >= 4:
            return
        p = None
        try:
            if self._media is None:
                from pyglet import media
                self._media = media
            if stem not in self._cache:
                try:
                    self._cache[stem] = self._media.load(str(_BANK/(stem+'.wav')), streaming=False)
                except (FileNotFoundError, OSError):
                    self._cache[stem] = None
            src = self._cache[stem]
            if src is None:
                return
            p = self._media.Player()
            p.queue(src)
            p.loop = loop
            p.volume = gain*self.volume
            p.pitch = pitch
            p.play()
            if loop:
                self._beds[stem] = (p, gain)
            else:
                self._shots[p] = gain
        except Exception:  # Optional backend, including headless pyglet stubs.
            _discard(p)
            self.close()

    def event(self, action, blockid):
        surface = _SURFACE.get(blockid)
        if self._off or not self.active or not self.volume or not surface or action not in _LEVEL:
            return
        land = action == 'land'
        stem = f"{surface}_{'step' if land else action}{self._rng.randrange(2)}"
        self._play(stem, _LEVEL[action], self._rng.uniform(.91, 1.09)*(.79 if land else 1))

    def update(self, dt, biome, climate, sheltered, active=True):
        if self.active and not active:
            self._stop()
        self.active = active
        if self._off or not active or not self.volume:
            return
        dt = max(0., min(.25, dt))
        if isinstance(biome, (tuple, list)):
            weights = tuple(max(0.0, float(v)) for v in biome[:4])
            total = sum(weights)
            weights = tuple(v / total for v in weights) if total > 0 else (1.0, 0.0, 0.0, 0.0)
        else:
            weights = tuple(1.0 if i == int(biome) else 0.0 for i in range(4))
        damp = .15 if sheltered else 1.
        wind = (.05+.025*(weights[1] + weights[3])+.035*climate.snow)*damp
        try:
            for p in list(self._shots):
                if not p.playing or p.source is None:
                    _discard(p)
                    del self._shots[p]
            for stem, target in (('wind', wind), ('rain', .10*climate.rain*damp)):
                p, old = self._beds.get(stem, (None, 0.))
                gain = target+(old-target)*exp(-2.4*dt)
                if p is None:
                    if gain > .0002 and not self._off and self._cache.get(stem, True) is not None:
                        self._play(stem, gain, loop=True)
                elif gain < .00015:
                    _discard(p)
                    del self._beds[stem]
                elif gain != old:
                    p.volume = self.volume*gain
                    self._beds[stem] = (p, gain)
        except Exception:
            self.close()
        self._wait -= dt
        if self._wait <= 0 and not self._off:
            self._wait = self._rng.uniform(8, 23)
            natural_weight = weights[0] + weights[2]
            if not sheltered and climate.rain < .55 and natural_weight > .15 and self._rng.random() < natural_weight:
                swamp_share = weights[2] / max(.0001, natural_weight)
                stem = 'frog' if self._rng.random() < swamp_share else 'bird' if climate.daylight > .5 else 'cricket'
                self._play(stem, .085 * min(1.0, natural_weight), self._rng.uniform(.9, 1.1))

    def set_volume(self, v):
        self.volume = min(1., max(0., v))
        if not self.volume:
            self._stop()
        else:
            try:
                for p, gain in (*self._shots.items(), *self._beds.values()):
                    p.volume = gain*self.volume
            except Exception:
                self.close()

    def close(self):
        self._off = True
        self._stop()
        self._cache.clear()
