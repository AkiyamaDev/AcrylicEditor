/* One TouchDeck per viewport. Stack the absolute deck above the canvas and below
 * the separate hotbar, toolbar and dialogs. Use mode('off') before opening menus.
 * Poll movement() per frame; act receives 'break' or 'place'. Save layout() as
 * JSON; loadLayout(snapshot) cancels edits. changed() signals a committed edit. */
(() => {
  'use strict';
  const keys = {
    stick: [12, 'Движение (до края — бег)'], fly: [1, 'Полёт'],
    inventory: [2, 'Инвентарь'], pause: [5, 'Пауза'],
    break: [7, 'Разрушить блок'], place: [6, 'Поставить блок'],
    jump: [9, 'Прыжок / подъём'], sneak: [10, 'Присесть / спуститься']
  };
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(v, hi));
  const tile = i => `${i % 4 * 100 / 3}% ${Math.floor(i / 4) * 100 / 6}%`;
  const HOLD = 360, REPEAT = 175, SLOP = 9;

  window.TouchDeck = class TouchDeck {
    constructor(root, callbacks = {}, savedLayout) {
      this.root = root;
      this.cb = callbacks;
      this.nodes = {};
      this.contacts = new Map();
      this.state = 'off';
      root.classList.add('td-root');
      const create = (tag, cls, role) => {
        const el = document.createElement(tag);
        el.className = cls;
        root.appendChild(el);
        el.addEventListener('pointerdown', e => this.down(e, role, el));
        el.addEventListener('pointermove', e => this.move(e));
        el.addEventListener('pointerup', e => this.up(e));
        for (const type of ['lostpointercapture', 'pointercancel'])
          el.addEventListener(type, e => this.finish(e.pointerId));
        el.addEventListener('contextmenu', e => e.preventDefault());
        return el;
      };
      create('div', 'td-plane', 'look');
      for (const [key, [i, label]] of Object.entries(keys)) {
        const el = this.nodes[key] = create('button', `td-key td-${key}`, key);
        el.type = 'button';
        el.title = label;
        el.setAttribute('aria-label', label);
        el.style.setProperty('--normal', tile(i));
        // Highlighted sequence starts at tile 14; the blank stick cap has no pair.
        el.style.setProperty('--pressed', tile(key === 'stick' ? i : i + 13));
      }
      this.setFly(false);
      this.mode('off');
      this.loadLayout(savedLayout);
      const resize = () => { this.clear(); this.arrange(); };
      window.addEventListener('resize', resize);
      window.addEventListener('blur', () => this.clear());
      document.addEventListener('visibilitychange', () => { if (document.hidden) this.clear(); });
      if (window.ResizeObserver) new ResizeObserver(resize).observe(root);
    }
    mode(value) {
      this.clear();
      this.state = ['play', 'edit'].includes(value) ? value : 'off';
      this.root.dataset.tdMode = this.state;
      if (this.state !== 'off') this.arrange();
    }
    setFly(value) {
      this.nodes.fly.setAttribute('aria-pressed', String(!!value));
      this.nodes.sneak.title = value ? 'Спуститься' : 'Присесть';
      this.nodes.sneak.setAttribute('aria-label', this.nodes.sneak.title);
    }
    loadLayout(layout) {
      this.clear();
      this.saved = {};
      for (const k of Object.keys(keys)) {
        const p = layout?.[k];
        if (p && [p.x,p.y].every(n => Number.isFinite(n) && n >= 0 && n <= 1))
          this.saved[k] = {x:p.x, y:p.y};
      }
      this.arrange();
    }
    resetLayout() { this.loadLayout(null); this.cb.changed?.(); }
    layout() {
      const result = {};
      for (const [k,p] of Object.entries(this.positions || {}))
        result[k] = {x:p.x / this.w, y:p.y / this.h};
      return result;
    }
    arrange() {
      const {width:w, height:h} = this.root.getBoundingClientRect();
      if (!w || !h) return;
      this.w = w; this.h = h;
      const css = getComputedStyle(this.root);
      const inset = side => parseFloat(css.getPropertyValue('--td-' + side)) || 0;
      this.bounds = [6 + inset('left'), w-6-inset('right'), 62+inset('top'), h-60-inset('bottom')];
      const [left,right,top,bottom] = this.bounds;
      const size = this.size = clamp(Math.min(right-left,bottom-top)*.15,44,64);
      const pad = this.pad = Math.round(size*2.1);
      const step = size + 6, x = right-size/2, y = bottom-size/2, t = top+size/2;
      const defaults = {stick:[left+pad/2,bottom-pad/2], pause:[x,t], inventory:[x-step,t],
        fly:[x-2*step,t], jump:[x,y], sneak:[x-step,y], break:[x,y-step], place:[x-step,y-step]};
      const base = {}, proposed = {};
      for (const [k,[cx,cy]] of Object.entries(defaults)) {
        const s = k === 'stick' ? pad : size;
        this.nodes[k].style.setProperty('--size', s+'px');
        base[k] = {x:cx,y:cy};
        const p = this.saved?.[k];
        proposed[k] = p ? this.bound(k,p.x*w,p.y*h) : base[k];
      }
      // Accept a complete valid snapshot (including swapped controls). After a
      // rotation keep as many preferences as fit without displacing essentials.
      this.positions = Object.keys(keys).every(k => this.fits(k,proposed[k],proposed)) ? proposed : base;
      for (const k of Object.keys(keys)) {
        if (this.fits(k,proposed[k],this.positions)) this.positions[k] = proposed[k];
        this.draw(k,this.positions[k]);
      }
    }
    bound(k,x,y) {
      const r = (k==='stick'?this.pad:this.size)/2, [l,b,t,d] = this.bounds;
      return {x:clamp(x,l+r,b-r), y:clamp(y,t+r,d-r)};
    }
    fits(k,p,others) {
      return Object.entries(others).every(([id,q]) => {
        const gap = (k==='stick'||id==='stick' ? (this.pad+this.size)/2 : this.size) + 3;
        return id===k || Math.abs(p.x-q.x)>=gap || Math.abs(p.y-q.y)>=gap;
      });
    }
    draw(k,p) { Object.assign(this.nodes[k].style,{left:p.x+'px',top:p.y+'px'}); }
    movement() {
      let jump = false, sneak = false;
      if (this.state === 'play') for (const p of this.contacts.values()) {
        if (p.key === 'jump') jump = true;
        if (p.key === 'sneak') sneak = true;
      }
      return {fwd:this.forward, strafe:this.side, jump, sprint:this.running, sneak};
    }
    neutral() {
      this.forward = this.side = 0; this.running = false;
      this.nodes.stick.style.removeProperty('--dx'); this.nodes.stick.style.removeProperty('--dy');
    }
    stick(x,y) {
      const r = this.nodes.stick.getBoundingClientRect();
      const dx = (x-r.left-r.width/2)/(r.width*.42), dy = (y-r.top-r.height/2)/(r.height*.42);
      const len = Math.hypot(dx,dy), scale = len<.1 ? 0 : 1/Math.max(1,len);
      this.forward = -dy*scale; this.side = dx*scale; this.running = len>=.94;
      this.nodes.stick.style.setProperty('--dx', this.side*this.pad*.29+'px');
      this.nodes.stick.style.setProperty('--dy', -this.forward*this.pad*.29+'px');
    }
    down(e,key,el) {
      if (this.state==='off' || e.button!==0 || this.contacts.has(e.pointerId)) return;
      if (this.state==='edit' && (key==='look' || this.contacts.size)) return;
      if ([...this.contacts.values()].some(p => p.key===key)) return;
      e.preventDefault();
      const id=e.pointerId, p={id,key,el,x:e.clientX,y:e.clientY,sx:e.clientX,sy:e.clientY,start:performance.now()};
      el.setPointerCapture(id);
      this.contacts.set(id,p);
      el.classList.add('td-active');
      if (this.state==='edit') return;
      this.cb.gesture?.();
      if (this.contacts.get(id)!==p) return;
      if (key==='stick') this.stick(p.x,p.y);
      if (key==='look' || key==='break') {
        const mine = () => {
          if (this.contacts.get(id)!==p || p.drag) return;
          p.mined = true;
          p.timer = setTimeout(mine,REPEAT);
          this.cb.act?.('break');
        };
        if (key==='break') mine(); else p.timer = setTimeout(mine,HOLD);
      }
    }
    move(e) {
      const p = this.contacts.get(e.pointerId);
      if (!p) return;
      const x=e.clientX, y=e.clientY, dx=x-p.sx, dy=y-p.sy;
      if (this.state==='edit') {
        const old=this.positions[p.key], q=this.bound(p.key,old.x+dx,old.y+dy);
        if (this.fits(p.key,q,this.positions)) { p.preview=q; this.draw(p.key,q); }
        else { p.preview=null; this.draw(p.key,old); }
      } else if (p.key==='stick') this.stick(x,y);
      else {
        const was=p.drag;
        if (Math.hypot(dx,dy)>SLOP) { p.drag=true; clearTimeout(p.timer); }
        if (p.key==='look' && p.drag && (x!==p.x || y!==p.y)) this.cb.look?.(was?x-p.x:dx,was?y-p.y:dy);
      }
      p.x=x; p.y=y;
    }
    up(e) {
      const p=this.contacts.get(e.pointerId);
      if (!p) return;
      this.move(e); // A final coordinate may arrive without a preceding move.
      if (this.contacts.get(p.id)!==p) return;
      const edit=this.state==='edit';
      this.finish(p.id);
      if (edit) {
        if (p.preview && (p.preview.x!==this.positions[p.key].x || p.preview.y!==this.positions[p.key].y)) {
          this.positions[p.key]=p.preview; this.draw(p.key,p.preview);
          this.saved=this.layout(); this.cb.changed?.();
        }
      } else if (!p.drag) {
        if (p.key==='look') {
          if (!p.mined && performance.now()-p.start<HOLD) this.cb.act?.('place');
        } else if (p.key==='place') this.cb.act?.('place');
        else if (['inventory','pause','fly'].includes(p.key)) this.cb[p.key]?.();
      }
    }
    finish(id) {
      const p=this.contacts.get(id);
      if (!p) return;
      this.contacts.delete(id); clearTimeout(p.timer);
      if (p.el.hasPointerCapture(id)) p.el.releasePointerCapture(id);
      p.el.classList.remove('td-active');
      if (this.state==='edit') this.draw(p.key,this.positions[p.key]);
      if (p.key==='stick') this.neutral();
    }
    clear() { for (const id of this.contacts.keys()) this.finish(id); this.neutral(); }
  };
})();
