// tileUV is local to the authored tile, with y=0 at the top.
vec3 seasonalColor(vec3 rgb, int tile, vec2 tileUV, vec3 foliage, float winter) {
    bool turf = tile == 0 || (tile == 1 && tileUV.y < 0.25 && rgb.g > rgb.r);
    bool meadow = turf || tile == 27 || tile == 32 ||
                  ((tile == 28 || tile == 29) && rgb.g > rgb.r);
    bool deciduous = tile == 7 || tile == 20 || tile == 24;
    if (!meadow && !deciduous) return rgb;

    // Use the original green-channel relief rather than multiplying away
    // the reds: even the darkest leaf clusters can turn amber in autumn.
    float relief = clamp(rgb.g / (turf ? 0.64 : 0.54), 0.25, 1.35);
    vec3 dyed = foliage * relief;
    vec3 base = mix(rgb, dyed, deciduous ? 0.93 : 0.58);
    vec3 frost = vec3(0.80, 0.87, 0.90) * (0.72 + 0.25 * relief);
    return mix(base, frost, clamp(winter, 0.0, 1.0) * (turf ? 0.84 : 0.42));
}
