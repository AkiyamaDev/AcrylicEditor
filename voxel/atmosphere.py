"""Pure frame sampler. RGB values are display-space triples, amounts are 0..1.
Time is simulation seconds; day zero starts at spring sunrise. Integer seeds
use their low 32 bits. A biome transition is supplied by the caller, not stored.
"""
from collections import namedtuple
from math import cos, floor, sin, tau
from .config import DAY_LENGTH

MEADOW, WINTER, SWAMP, DESERT = range(4)
WEATHER_STEP_SECONDS = 80.0
State = namedtuple('State', 'day tod biome time season season_name weather_name '
                   'daylight sun_dir moon_dir cloud rain snow haze fog_color '
                   'zenith_color foliage_color winter_cover pattern')
_NAMES = ('Весна', 'Лето', 'Осень', 'Зима')
_LEAVES = ((.48, .78, .32), (.28, .63, .23), (.87, .49, .19), (.58, .62, .53))


def _noise(seed, i):
    x = (seed + i * 0x9e3779b9) & 0xffffffff
    x = ((x ^ (x >> 16)) * 0x85ebca6b) & 0xffffffff
    x = ((x ^ (x >> 13)) * 0xc2b2ae35) & 0xffffffff
    return (x ^ (x >> 16)) / 4294967296


def _smooth(a, b, x):
    u = min(1., max(0., (x-a)/(b-a)))
    return u*u*(3-2*u)


def _mix(a, b, u):
    return tuple(x+(y-x)*u for x, y in zip(a, b))


def sample(seed, day, tod, biome, weather_time=None):
    """Сэмплирует атмосферу для одного биома или смешанных весов биомов.

    weather_time измеряется в реальных секундах и не зависит от скорости суток.
    """
    t = day + tod
    day = floor(t)
    tod = t-day
    if isinstance(biome, (tuple, list)):
        weights = tuple(max(0.0, float(v)) for v in biome[:4])
        if len(weights) < 4:
            weights += (0.0,) * (4 - len(weights))
        total = sum(weights)
        weights = tuple(v / total for v in weights) if total > 0 else (1.0, 0.0, 0.0, 0.0)
        biome_id = max(range(4), key=weights.__getitem__)
    else:
        biome_id = int(biome)
        weights = tuple(1.0 if i == biome_id else 0.0 for i in range(4))
    season = day//2 % 4
    phase = _smooth(.65, 1., (day%2+tod)/2)
    nxt = (season+1)%4
    cold = (season == 3)*(1-phase) + (nxt == 3)*phase
    cover = sum(weight * (1.0 if b == WINTER else cold * (b != DESERT))
                for b, weight in enumerate(weights))
    if weather_time is None:
        # Совместимость для вызовов без отдельного погодного таймера.
        weather_time = t * WEATHER_STEP_SECONDS
    slot = max(0.0, float(weather_time)) / WEATHER_STEP_SECONDS
    i = floor(slot)
    a = _noise(seed, i)
    front = a + (_noise(seed, i+1)-a)*_smooth(0, 1, slot-i)
    rain = snow = haze = cloud = 0.0
    for b, weight in enumerate(weights):
        if weight <= 0.0:
            continue
        biome_cover = 1.0 if b == WINTER else cold * (b != DESERT)
        wet = _smooth(.48, .88, front + (.09 if b == SWAMP else 0.0))
        haze += weight * (wet if b == DESERT else 0.0)
        snow += weight * wet * biome_cover
        rain += weight * wet * (1.0 - biome_cover) * (b != DESERT)
        cloud += weight * (.12 + .84 * front) * (.52 if b == DESERT else 1.0)
    elev = sin(tau*tod)
    sun = (cos(tau*tod), .96*elev, .28*elev)
    light = _smooth(-.18, .31, sun[1])
    fog = _mix((.095,.12,.23), (.73,.85,.94), light)
    fog = _mix(fog, (.84,.68,.46), haze*(.18+.6*light))
    zen = _mix((.014,.021,.075), (.16,.46,.79), light)
    zen = _mix(zen, fog, .37*cloud+.2*haze)
    leaves = _mix(_LEAVES[season], _LEAVES[nxt], phase)
    label = ('Пыльная дымка' if haze>.12 else 'Снег' if snow>.12 and snow>=rain
             else 'Дождь' if rain>.12 else 'Облачно' if cloud>.52 else 'Ясно')
    return State(day,tod,biome_id,float(weather_time) if weather_time is not None else t*DAY_LENGTH,season,_NAMES[season],label,light,sun,
                 tuple(-v for v in sun),cloud,rain,snow,haze,fog,zen,
                 _mix(leaves,(.82,.87,.85),cover*.78),cover,_noise(seed,-19)*256)
