/* The phone runs a local world. No server, CDN, permission prompt or install. */
(async () => {
  'use strict';
  const A = ACRYLIC_ASSETS, el = id => document.getElementById(id);
  const STORE = 'acrylic.mobile.', biomes = ['Луг', 'Снежная тайга', 'Болото', 'Пустыня'];
  function bounded(n, lo, hi, fallback) {
    return typeof n === 'number' && Number.isFinite(n) ? Math.min(hi, Math.max(lo, n)) : fallback;
  }
  let noticeTimer, storageWarning = false;
  function notice(text) {
    el('status').textContent = text; el('status').hidden = false;
    clearTimeout(noticeTimer); noticeTimer = setTimeout(() => { el('status').hidden = true; }, 4500);
  }
  function read(key) { try { return JSON.parse(localStorage.getItem(STORE + key)); } catch (_) { return null; } }
  function write(key, data) {
    try { localStorage.setItem(STORE + key, JSON.stringify(data)); return true; }
    catch (_) {
      if (!storageWarning) notice('Браузер не сохранил данные. В этом сеансе можно играть дальше.');
      storageWarning = true; return false;
    }
  }
  const old = read('settings') || {};
  const cfg = { volume:bounded(old.volume,0,1,.7), sensitivity:bounded(old.sensitivity,.06,.45,.19),
    rd:Math.round(bounded(old.rd,2,6,4)), layout:old.layout || {} };
  const validID = id => A.items.includes(id);
  let view, sim, audio, deck, state = 'boot', started = false, canSave = true;
  let fromSettings = 'home', oldLayout, age = .035, hotbar = [...A.hotbar], selected = 0;
  let selectorAge = 0, accumulation = 0, hudClock = 0, saveClock = 0, panoYaw = 1.23;
  const held = new Set(); let climate, sheltered = false;
  const slotPanel = el('slots'), invPanel = el('inv-slots'), listPanel = el('items');
  const settingsSave = () => write('settings',cfg);
  function saveWorld() {
    if (!started || !canSave) return;
    write('world.v2', {world:sim.snapshot(),age,hotbar,selected});
    saveClock = 0;
  }
  function fatal(err) {
    deck?.mode('off'); held.clear(); state = 'error'; document.body.dataset.state = state;
    el('boot').hidden = el('hud').hidden = el('scene-menu').hidden = el('editbar').hidden = el('edit-hint').hidden = true;
    el('error').hidden = false; el('failure').textContent = 'Открой файл в браузере с WebGL 2. ' + (err?.message || err);
    console.error(err); audio?.close(); view?.dispose();
  }
  el('reload').onclick = () => location.reload();

  function sample() {
    return sampleClimate(sim.seed, Math.floor(age), age % 1, sim.biome());
  }
  function caption(s) {
    const t = Math.floor(((s.tod * 24 + 6) % 24) * 60);
    return [`${biomes[s.biome]} · ${s.season_name}`, `День ${s.day+1} · ${Math.floor(t/60)}:${String(t%60).padStart(2,'0')} · ${s.weather_name}`];
  }
  function selectSlot(index) {
    selected = (index + 9) % 9; selectorAge = 2.2;
    el('selection').textContent = A.names[hotbar[selected]];
    el('selection').style.visibility = 'visible';
    drawSlots(); if (state === 'inv') drawItems();
  }
  function icon(style, id) {
    const tile = A.tiles[id][[5,17,19,21,23].includes(id) ? 0 : 2];
    style.backgroundPosition = `${(tile%8)*100/7}% ${Math.floor(tile/8)*100/7}%`;
  }
  function drawSlots() {
    for (const group of [slotPanel,invPanel]) {
      group.replaceChildren();
      hotbar.forEach((id,i) => {
        const b = document.createElement('button'); b.className = 'slot'; b.type = 'button';
        b.setAttribute('aria-label', `Слот ${i+1}: ${A.names[id]}`); b.setAttribute('aria-pressed', String(i === selected));
        const picture = document.createElement('span'); picture.className = 'slot-icon'; icon(picture.style,id);
        const number = document.createElement('span'); number.className = 'slot-num'; number.textContent = i+1;
        b.append(picture,number); b.onclick = () => selectSlot(i); group.append(b);
      });
    }
  }
  function drawItems() {
    listPanel.replaceChildren(); const cat = Number(el('category').value);
    for (const id of cat < 0 ? A.items : A.categories[cat][1]) {
      const button = document.createElement('button'); button.type = 'button'; button.className = 'item';
      const picture = document.createElement('span'); picture.className = 'item-icon'; icon(picture.style,id);
      button.setAttribute('aria-pressed', String(hotbar[selected] === id));
      button.append(picture,document.createTextNode(A.names[id]));
      button.onclick = () => { hotbar[selected] = id; selectSlot(selected); };
      listPanel.append(button);
    }
  }
  function act(kind) {
    if (state !== 'play') return;
    const id = sim.act(kind,hotbar[selected]);
    if (id) audio.event(kind,id);
  }
  function fly() {
    if (state === 'play') { deck.setFly(sim.toggleFly()); notice(sim.p.fly ? 'Полёт: стрелки вверх и вниз меняют высоту' : 'Ходьба'); }
  }
  function mode(next) {
    if (state === 'play' && next !== 'play') saveWorld();
    const prev = state; state = next; document.body.dataset.state = next;
    deck.mode(next === 'play' || next === 'edit' ? next : 'off'); held.clear(); accumulation = 0;
    const pages = ['home','pause','inv','settings'];
    for (const id of pages) el(id).hidden = id !== next;
    el('scene-menu').hidden = !pages.includes(next);
    el('hud').hidden = next !== 'play'; el('editbar').hidden = el('edit-hint').hidden = next !== 'edit';
    climate = sample(); audio.update(0,climate.biome,climate,sim.sheltered(),next === 'play');
    if (next === 'settings' && (prev === 'home' || prev === 'pause')) fromSettings = prev;
    if (next === 'edit') oldLayout = cfg.layout;
    if (next === 'play') { started = true; selectSlot(selected); deck.setFly(sim.p.fly); }
    if (next === 'inv') { drawItems(); drawSlots(); }
    if (next === 'pause') el('pause-caption').textContent = caption(climate).join(' · ');
    if (next === 'home') {
      el('home-caption').textContent = caption(climate).join(' · ');
      el('start').textContent = started ? 'Продолжить' : 'Играть';
    }
  }
  function action(name) {
    switch (name) {
      case 'play': void audio.unlock(); mode('play'); break;
      case 'settings': case 'inv': case 'home': case 'edit': case 'pause': mode(name); break;
      case 'back': mode(fromSettings); break;
      case 'reset': deck.resetLayout(); break;
      case 'cancel': deck.loadLayout(oldLayout); mode('settings'); break;
      case 'save': cfg.layout = deck.layout(); settingsSave(); mode('settings'); break;
    }
  }
  function range(id, key, factor, format) {
    const input = el(id), output = el(id+'-out');
    input.value = Math.round(cfg[key]*factor); output.textContent = format(cfg[key]);
    input.oninput = () => {
      cfg[key] = Number(input.value)/factor; output.textContent = format(cfg[key]);
      if (key === 'volume') { void audio.unlock(); audio.setVolume(cfg.volume); }
    };
    input.onchange = settingsSave;
  }
  function back() {
    if (state === 'edit') action('cancel');
    else if (state === 'settings') action('back');
    else if (state === 'pause' || state === 'inv') action('play');
    else if (state === 'play') mode('pause');
  }
  try {
    view = new MobileView(el('world'), A); await view.ready;
    sim = new MobileSim(A,view); audio = new MobileAudio(A.sounds,cfg.volume);
    const world = read('world.v2');
    if (world && sim.restore(world.world)) {
      age = bounded(world.age,0,1e7,age);
      if (Array.isArray(world.hotbar) && world.hotbar.length === 9 && world.hotbar.every(validID)) hotbar = world.hotbar;
      selected = Math.round(bounded(world.selected,0,8,0)); started = true;
    } else if (world) {
      canSave = false; notice('Не удалось прочитать прежний мир. Он не будет перезаписан.');
    }
    deck = new TouchDeck(el('deck'), {look:(dx,dy) => sim.look(dx,dy,cfg.sensitivity), act,
      inventory:()=>mode('inv'),pause:()=>mode('pause'),fly,gesture:()=>void audio.unlock()},cfg.layout);
    el('start').onclick = () => action('play');
    for (const b of document.querySelectorAll('[data-action]')) b.onclick = () => action(b.dataset.action);
    el('category').add(new Option('Все блоки', '-1'));
    A.categories.forEach(([name], i) => el('category').add(new Option(name, i))); el('category').onchange = drawItems;
    range('volume','volume',100,v=>`${Math.round(v*100)}%`);
    range('sens','sensitivity',100,v=>`${Math.round(v*100)} / 45`);
    range('distance','rd',1,v=>`${v} ч.`);
    el('time-select').onchange = e => { if (e.target.value !== '') age = Math.floor(age) + Number(e.target.value); e.target.value = ''; saveWorld(); };
    el('season-select').onchange = e => { if (e.target.value !== '') age = Math.floor(age/8)*8 + Number(e.target.value)*2 + age%1; e.target.value = ''; saveWorld(); };
    document.addEventListener('keydown', e => {
      if (e.code === 'Escape') { e.preventDefault(); if (!e.repeat) back(); return; }
      if (state !== 'play') return;
      if (['Space','KeyW','KeyA','KeyS','KeyD','ShiftLeft','ControlLeft'].includes(e.code)) { e.preventDefault(); held.add(e.code); }
      if (e.repeat) return;
      if (e.code === 'KeyE') mode('inv'); else if (e.code === 'KeyF') fly();
      else if (/^Digit[1-9]$/.test(e.code)) selectSlot(Number(e.code.slice(-1))-1);
    });
    document.addEventListener('keyup', e => held.delete(e.code));
    const suspend = () => { if (state === 'play') mode('pause'); else saveWorld(); deck.clear(); held.clear(); };
    window.addEventListener('blur',suspend);
    document.addEventListener('visibilitychange',()=>{ if (document.hidden) suspend(); });
    window.addEventListener('pagehide',suspend);
    el('world').addEventListener('webglcontextlost',e=>{ e.preventDefault(); suspend(); fatal(new Error('Графический контекст был отключён. Нажми «Повторить».')); });
    el('boot').hidden = true; mode('home');
    let last = performance.now();
    function frame(now) {
      if (state === 'error') return;
      try {
        const dt = Math.min(.065,Math.max(0,(now-last)/1000)); last = now;
        if (state === 'play') {
          const input = deck.movement(); input.fwd += Number(held.has('KeyW'))-Number(held.has('KeyS'));
          input.strafe += Number(held.has('KeyD'))-Number(held.has('KeyA')); input.jump ||= held.has('Space');
          input.sprint ||= held.has('ControlLeft'); input.sneak ||= held.has('ShiftLeft');
          const fall = sim.v.y; sim.step(dt,input); age += dt/240;
          const p = sim.p, wet = sim.get(p.x,p.y+.35,p.z) === 10;
          const surface = wet ? 10 : sim.get(p.x,p.y-.04,p.z);
          if (!p.fly && (p.onGround || wet)) {
            if (!sim.prevOnGround && p.onGround && fall < -3) { audio.event('land',surface); accumulation = 0; }
            accumulation += sim.speed*dt;
            if (accumulation >= (wet?2.1:1.85)) { audio.event('step',surface); accumulation = 0; }
          }
          saveClock += dt; if (saveClock > 10) saveWorld();
          selectorAge -= dt; if (selectorAge <= 0 && el('selection').style.visibility !== 'hidden') el('selection').style.visibility = 'hidden';
        }
        sim.stream(cfg.rd);
        climate = sample(); sheltered = sim.sheltered();
        const foliage = climate.biome === 0 ? climate : sampleClimate(sim.seed,climate.day,climate.tod,0);
        const camera = sim.camera(74,cfg.rd);
        if (state === 'home' || (state === 'settings' && fromSettings === 'home')) {
          panoYaw += dt*.028; camera.y += 6; camera.yaw = panoYaw; camera.pitch = -.12;
        }
        const target = state === 'play' ? sim.target().hit : null;
        view.render(camera,climate,target,sheltered,foliage);
        audio.update(dt,climate.biome,climate,sheltered,state === 'play');
        if (state === 'play') {
          el('reticle').classList.toggle('targeted', !!target);
          hudClock -= dt; if (hudClock <= 0) { hudClock = .3; el('weather').textContent = caption(climate).join('\n'); }
        }
        requestAnimationFrame(frame);
      } catch (err) { fatal(err); }
    }
    requestAnimationFrame(frame);
  } catch (err) { fatal(err); }
})();
