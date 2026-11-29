/* Offline companion to voxel/audio.py. No context until a player gesture. */
class MobileAudio {
    constructor(soundURIs={}, volume=0.7) {
        this.uris = soundURIs;
        this.volume = Math.max(0, Math.min(1, volume));
        this.cache = new Map();
        this.voices = new Set(); // includes voices waiting for a decode
        this.beds = new Map();
        this.active = true;
        this.closed = false;
        this.wait = 5+7*Math.random();
    }
    async unlock() {
        if (this.closed) return false;
        try {
            if (!this.ctx) {
                const Context = globalThis.AudioContext || globalThis.webkitAudioContext;
                if (!Context) return false;
                this.ctx = new Context();
                this.master = this.ctx.createGain();
                this.master.gain.value = this.volume;
                this.master.connect(this.ctx.destination);
            }
            if (this.ctx.state !== 'running') await this.ctx.resume();
            return this.ctx.state === 'running';
        } catch (_) { return false; }
    }
    _ready() {
        return !this.closed && this.volume && this.active && this.ctx?.state === 'running';
    }
    _buffer(name) {
        if (!this.cache.has(name)) {
            const decoding = (async () => {
                try {
                    const uri = this.uris[name];
                    const bin = atob(uri.slice(uri.indexOf(',')+1));
                    const bytes = Uint8Array.from(bin, c=>c.charCodeAt(0));
                    return await this.ctx.decodeAudioData(bytes.buffer);
                } catch (_) { return null; }
            })();
            this.cache.set(name, decoding);
        }
        return this.cache.get(name);
    }
    _drop(v) {
        this.voices.delete(v);
        if (this.beds.get(v.name) === v) this.beds.delete(v.name);
        if (v.src) {
            v.src.onended = null;
            try { v.src.stop(); } catch (_) {}
            v.src.disconnect();
            v.gain.disconnect();
        }
    }
    async _play(name, level, pitch, loop=false) {
        if (!this.uris[name] || this.cache.get(name) === null ||
            (!loop && this.voices.size-this.beds.size >= 4)) return;
        const v = {name, level};
        this.voices.add(v);
        if (loop) this.beds.set(name, v);
        const buffer = await this._buffer(name);
        if (!this.voices.has(v)) return; // paused, muted or closed during decode
        if (!buffer) this.cache.set(name, null);
        if (!buffer || !this._ready()) { this._drop(v); return; }
        try {
            v.gain = this.ctx.createGain();
            v.src = this.ctx.createBufferSource();
            v.src.buffer = buffer;
            v.src.loop = loop;
            v.src.playbackRate.value = pitch;
            v.gain.gain.value = loop ? 0 : level;
            if (loop) v.gain.gain.setTargetAtTime(v.level, this.ctx.currentTime, .05);
            v.src.connect(v.gain).connect(this.master);
            v.src.onended = () => this._drop(v);
            v.src.start();
        } catch (_) { this._drop(v); }
    }
    event(action, blockid) {
        if (!this._ready()) return;
        const surface = MobileAudio.surfaces[blockid];
        const gain = {step:.19, land:.26, place:.21, break:.25}[action];
        if (!surface || !gain) return;
        const land = action === 'land';
        this._play(`${surface}_${land?'step':action}${Math.random()<.5?0:1}`, gain,
                   (.91+.18*Math.random())*(land ? .79 : 1));
    }
    _bed(name, target, dt) {
        const v = this.beds.get(name), old = v?.level || 0;
        const level = target+(old-target)*Math.exp(-2.4*dt);
        if (!v) {
            if (level > .0002) this._play(name, level, 1, true);
        } else if (level < .00015) this._drop(v);
        else if (level !== old) {
            v.level = level;
            if (v.gain) v.gain.gain.setTargetAtTime(level, this.ctx.currentTime, .02);
        }
    }
    update(dt, biome, climate, sheltered, active=true) {
        if (this.active && !active) this._stop();
        this.active = active;
        if (!this._ready()) return;
        dt = Math.max(0, Math.min(.25, dt));
        const damp = sheltered ? .15 : 1;
        this._bed('wind', (.05+((biome===1 || biome===3) ? .025 : 0)+.035*climate.snow)*damp, dt);
        this._bed('rain', .10*climate.rain*damp, dt);
        this.wait -= dt;
        if (this.wait <= 0) {
            this.wait = 8+15*Math.random();
            if (!sheltered && climate.rain < .55 && (biome===0 || biome===2))
                this._play(biome===2?'frog':climate.daylight>.5?'bird':'cricket', .085, .9+.2*Math.random());
        }
    }
    _stop() { for (const v of this.voices) this._drop(v); }
    setVolume(v) {
        this.volume = Math.max(0, Math.min(1, v));
        if (!this.volume) this._stop();
        if (this.master) this.master.gain.setTargetAtTime(this.volume, this.ctx.currentTime, .012);
    }
    close() {
        if (this.closed) return;
        this.closed = true;
        this._stop();
        this.cache.clear();
        if (this.ctx) this.ctx.close().catch(()=>{});
        this.master = this.ctx = null;
    }
}
// Order matches voxel/blocks.py; air is silent, including on landing.
MobileAudio.surfaces = [null,'soil','soil','stone','sand','wood','foliage','stone','wood','stone',
    'splash','wood','stone','stone','stone','snow','soil','wood','foliage','wood','foliage','wood',
    'foliage','foliage','foliage','foliage','foliage','foliage','foliage','foliage','stone'];
globalThis.MobileAudio = MobileAudio;
