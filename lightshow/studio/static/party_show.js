/* the party in the studio.
 *
 * Spotify plays on this PC, the speakers play it back late, and the server works
 * out what the room is hearing and how each track should be shown. This file
 * follows along: it swaps the timeline to whatever track the room is on, builds
 * a show for it (or loads the one you made), keeps the playhead where the room
 * is, and rebuilds the part of a first listen that has not been reached yet
 * each time the analysis learns more.
 *
 * A party never saves: tracks it builds have no project name, and app.js refuses
 * to save while a party is live, so a saved show cannot be overwritten from here.
 */
(() => {
  const St = window.Studio; if (!St) return;
  const { S, $, toast } = St;
  const J = S.relay = { live: false, state: null, key: null, version: -1, anchor: null, built: [], fetching: false,
    pos() { const a = this.anchor; if (!a) return 0; return a.playing ? a.position + (performance.now() - a.at) / 1000 : a.position; } };

  const api = async (path, body) => {
    const r = await fetch('/api/' + path, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (j && j.error) throw new Error(j.error);
    return j;
  };
  // ------------------------------------------------------------------ colors
  // Every party song is shown in two colors: the ones picked for that track (kept for next time), else
  // the party's own pair, else (the party set to "album cover") its cover's. A show you made keeps its own.
  // The party's colors can be switched off for every song, or for one: then its cover's colors.
  const themeOn = () => ((J.state || {}).color_settings || {}).on !== false;
  function colorsFor(track) {
    const st = J.state || {}, own = track && (st.track_colors || {})[track.id], jc = st.color_settings || {};
    if (!themeOn() || (own && own.off)) return null;
    if (own) return [own.primary, own.secondary];
    if (jc.wild) return null;                                       // No Limits: the show picks its colors section by section
    if (jc.mode === 'pick') return [jc.primary, jc.secondary];
    if (jc.mode === 'mix') return (st.assigned_colors || {})[track.id] || (jc.pairs || [])[0] || null;
    return null;
  }
  /** The extras (a few small accents in two more colors), picked from the track's own two colors: the
   *  hues farthest from both, either side of the middle of the wider gap between them on the color
   *  wheel (purple and green get red and orange). */
  const onlyTwo = track => !!(track && ((J.state || {}).track_colors || {})[track.id] || {}).only;
  function extrasFor(pair, track) {
    const jc = (J.state || {}).color_settings || {};
    if (!jc.extras || !themeOn() || !pair || pair.length < 2 || onlyTwo(track)) return null;
    const hue = hx => { const r = parseInt(hx.slice(1, 3), 16) / 255, g = parseInt(hx.slice(3, 5), 16) / 255, b = parseInt(hx.slice(5, 7), 16) / 255;
      const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn; if (!mx || d / mx < 0.2 || mx < 0.2) return null;
      let h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; return ((h * 60) + 360) % 360; };
    const h0 = hue(pair[0]), h1 = hue(pair[1]);
    if (h0 === null || h1 === null) return ['#ff6000', '#ff0000'];
    const a = ((h1 - h0) % 360 + 360) % 360, [start, span] = a >= 180 ? [h0, a] : [h1, 360 - a];
    const hex = h => { const f = n => { const k = (n + h / 60) % 6; return Math.round(255 * (1 - Math.max(0, Math.min(k, 4 - k, 1)))); };
      return '#' + [f(5), f(3), f(1)].map(x => x.toString(16).padStart(2, '0')).join(''); };
    return [hex((start + span * 0.38) % 360), hex((start + span * 0.62) % 360)];
  }
  /** The party's pairs, for the rest of a song: its own pair is its drops' colors, and the other parts now and then
   *  take another of these (app.js buildSection; the user). None for a song kept to just its two colors. */
  const pairsFor = track => { const jc = (J.state || {}).color_settings || {};
    return themeOn() && !onlyTwo(track) && Array.isArray(jc.pairs) && jc.pairs.length > 1 ? jc.pairs : null; };
  /** No Limits Colors: every section in the stage colors that suit it (app.js wildPlan), for every song
   *  but one given its own colors (or its cover's) by hand */
  const wildOn = track => { const jc = (J.state || {}).color_settings || {}, own = track && ((J.state || {}).track_colors || {})[track.id];
    return themeOn() && !!jc.wild && !own; };
  /** rainbow drops for the songs that go all out, in "a different pair each song" */
  const rainbowOn = track => { const jc = (J.state || {}).color_settings || {}; return themeOn() && jc.mode === 'mix' && !!jc.rainbow && !onlyTwo(track); };
  /** The song in the room got new colors (here, or on the phone remote): build its show again in them. */
  // A vibe or a genre picked by hand for a song the analysis gets wrong. The genre gives the show the words
  // the genre effects listen for, and (the vibe left to the analysis) the vibe that goes with it.
  const trackGenre = t => { const k = t && ((J.state || {}).track_genres || {})[t.id]; return k && ((J.state || {}).genre_choices || []).find(g => g.key === k) || null; };
  const levelStyle = lv => lv < 0.7 ? 'chill' : lv < 1.6 ? 'groove' : lv < 2.4 ? 'dance' : 'rave';
  const trackStyle = t => (t && ((J.state || {}).track_styles || {})[t.id]) || (trackGenre(t) ? levelStyle(trackGenre(t).level) : null);
  const colorSig = () => { const t = J.doc && J.doc.track; return JSON.stringify([colorsFor(t), extrasFor(colorsFor(t), t), rainbowOn(t), wildOn(t), trackStyle(t), (trackGenre(t) || {}).key]); };
  function applyStyle(t) {
    const p = St.P(); if (!p) return;
    p.settings = { ...(p.settings || {}) };
    if (trackStyle(t)) p.settings.style = trackStyle(t); else delete p.settings.style;
    applyGenre(t);
  }
  function applyGenre(t) {
    const g = trackGenre(t), a = S.analysis; if (!a) return;
    if (!a._heardGenre) a._heardGenre = a.genre || null;             // what the analysis heard, to go back to
    a.genre = g ? { ...(a._heardGenre || {}), genres: [g.words], spotify: [], picked: g.key } : a._heardGenre;
    a._swells = undefined;
  }
  function recolor() {
    if (!J.live || !J.doc || J.doc.kind === 'custom' || J.doc.locked || J.custom || !St.partyEdit()) return;   // (a locked show, or one made yours, keeps its colors)
    // not while the song's show is still being loaded (a cover can arrive half way): the load uses it itself
    if (!St.P() || J.key !== J.doc.key) return;
    if (J.doc.light) { S.partyColors = colorsFor(J.doc.track); J.colorSig = colorSig(); buildLight(); return; }
    S.partyColors = colorsFor(J.doc.track); S.partyPairs = pairsFor(J.doc.track); S.partyExtras = extrasFor(S.partyColors, J.doc.track); S.partyRainbow = rainbowOn(J.doc.track); S.noLimits = wildOn(J.doc.track); J.colorSig = colorSig();
    const restyle = (St.P().settings || {}).style !== (trackStyle(J.doc.track) || undefined);
    applyStyle(J.doc.track);
    if (restyle) { St.pickLook(); J.style = St.showStyle(); }
    try { St.autoBuild(true); J.built = sectionKeys(); } catch (e) { console.error(e); }
    J.clips = St.clipSig();                                        // (rebuilt by the party, not by hand)
    St.draw();
  }

  // ------------------------------------------------------------------ following the room
  async function tick() {
    if (J.fetching) return; J.fetching = true;
    try {
      const st = await api('relay/state'); const was = J.state && J.state.running;
      J.state = st;
      if (typeof st.party_energy === 'number' && st.party_energy !== S.partyEnergy) { S.partyEnergy = st.party_energy; S.forceSend = true; }
      for (const m of st.color_moments || []) St.setCover(m.id, m);                         // (the phone remote's color moments)
      if (st.color_moments) for (const id of Object.keys(S.cover))                          // (one deleted while it was on kept the room in its color)
        if (S.cover[id].on && !st.color_moments.some(m => m.id === id)) St.setCover(id, { ...S.cover[id], on: false, fade: 1, age: 0 });
      if (J.live && J.doc && J.doc.kind !== 'custom' && J.colorSig !== undefined && colorSig() !== J.colorSig) recolor();   // changed on the phone: at once
      if (st.running && !was && st.auto_started) toast('Music started on Light Show Studio: the party started by itself');
      await showMomentTick(st.show_moment);
      if (C.run) { /* a moment has the room: the party waits */ }
      else if (st.running && st.streaming) await follow(st); else if (J.live && !(st.running)) leave();
      if (st.running) partySpeaker(st);
    } catch (e) { /* server away */ } finally { J.fetching = false; }
  }

  /** The editor's Plays on, during a party: where the party plays (it said This computer while the party was on Everywhere). */
  function partySpeaker(st) {
    const sel = $('#castDevice'); if (!sel || document.activeElement === sel) return;
    const name = st.output_kind === 'cast' ? (st.speaker || st.cast_device || '') : '';
    if (name && ![...sel.options].some(o => o.value === name)) sel.add(new Option(name, name));
    if (sel.value !== name) sel.value = name;
  }

  // ------------------------------------------------------------------ moments
  // A phone remote moment (the doorbell, shot o'clock) stops the party for one of your saved shows. In a party
  // the server plays the show's song inside the room's own stream (otherwise on the speakers, or leaves
  // it to this page on this PC); this page plays the show's lights, following the speaker, then hands
  // the room back to the party. Every moment's show is kept loaded here, and the running moment is asked for
  // five times a second, so its lights start with its song instead of a second or two after.
  const C = { run: null, shows: {} };
  function showData(name) {
    if (!C.shows[name]) C.shows[name] = fetch('/api/projects/' + encodeURIComponent(name)).then(r => r.json())
      .then(d => { if (d.error) delete C.shows[name]; return d; }).catch(e => { delete C.shows[name]; return { error: String(e) }; });
    return C.shows[name];
  }
  async function preloadShowMoments() {
    try {
      const d = await (await fetch('/api/show_moments')).json(), want = new Set((d.show_moments || []).flatMap(c => c.shows || [c.show]).filter(Boolean));   // (every show a moment may pick)
      for (const n of Object.keys(C.shows)) if (!want.has(n)) delete C.shows[n];
      for (const n of want) showData(n);
    } catch (e) { /* the studio is away: next time */ }
  }
  preloadShowMoments(); setInterval(preloadShowMoments, 60000);
  async function showMomentTick(show_moment) {
    // As the music comes back (fade_in) the lights cross-fade from the moment's show into the party's over that very
    // fade: what is left of it as this page sees it begin, so both end together (the user: the same cross-fade as
    // that doorbell's). A doorbell with no fade back: the lights change over at once, as the music does.
    const active = !!(show_moment && show_moment.phase && show_moment.phase !== 'done' && show_moment.show), showing = active && show_moment.phase === 'show';
    if (active) showData(show_moment.show);
    if (showing && C.run !== show_moment.run && C.ended !== show_moment.run) await showMomentStart(show_moment);   // (a slower answer may still say it shows)
    else if (!showing && C.run) {
      const left = show_moment && show_moment.phase === 'fade_in' ? (show_moment.dur || 0) * (1 - (show_moment.progress || 0)) : 0;
      if (left > 0.05) St.crossfadeLights(left);
      showMomentEnd();
    }
  }
  setInterval(async () => {
    if (C.asking || !J.state || !J.state.running) return;
    C.asking = true;
    try { await showMomentTick(await (await fetch('/api/show_moments/now')).json()); } catch (e) { } finally { C.asking = false; }
  }, 200);
  async function showMomentStart(show_moment) {
    if (C.run) showMomentEnd();
    C.run = show_moment.run;
    // the party's show is kept as it is, to take up again the moment the moment is over (not loaded again)
    C.prev = { analysis: S.analysis, project: S.project, name: S.name, buffer: S.audio.buffer, relay: J.live, playing: S.audio.playing,
               key: J.key, doc: J.doc, version: J.version, built: J.built, style: J.style, drums: J.drums,
               palette: S.albumPalette, colors: S.partyColors, pairs: S.partyPairs, extras: S.partyExtras, rainbow: S.partyRainbow, wild: S.noLimits, glow: S.glowAt };
    S.glowAt = null;                                                // (a moment's show has no songs either side)
    J.live = false; J.key = null;                                   // the party steps aside; the room is held
    // how far into the show the server already is (the page looks once a second), kept up to date below
    const asked = performance.now(), into = (show_moment.progress || 0) * (show_moment.dur || 0);
    const data = await showData(show_moment.show);
    if (C.run !== show_moment.run) return;
    if (data.error) { toast(`${show_moment.name}: ${data.error}`, true); return; }
    // the show itself, without touching playback (opening a song the usual way would pause the speaker)
    adopt(data.analysis, show_moment.show, data.saved || null, data); S.name = '';  // never saved over while it plays
    if (!data.saved) try { St.autoBuild(true); } catch (e) { console.error(e); }
    const started = asked - into * 1000;                             // when the show began, on this page's clock
    if (show_moment.via === 'cast') {
      // the lights follow the speaker's own position, less its measured delay
      const off = ((S.defaults.castOffsets || {})[show_moment.device] ?? S.defaults.castOffset ?? 0) / 1000;
      C.cast = { pos: 0, at: performance.now(), state: 'BUFFERING' };
      C.poll = setInterval(async () => { try { const s = await (await fetch('/api/cast/status')).json(); C.cast = { pos: s.position || 0, at: performance.now(), state: s.state }; } catch (e) { } }, 400);
      C.pos = () => Math.max(0, (C.cast.state === 'PLAYING' ? C.cast.pos + (performance.now() - C.cast.at) / 1000 : C.cast.pos) - off);
    } else if (show_moment.via === 'pc' && show_moment.stream) {
      C.pos = () => (performance.now() - started) / 1000;          // in the party's stream on this PC: lights only
    } else if (show_moment.via === 'pc') {
      // this PC plays the song itself
      try {
        const a = S.audio; if (!a.ctx) a.ctx = new (window.AudioContext || window.webkitAudioContext)();
        const buf = await a.ctx.decodeAudioData(await (await fetch(data.audio_url)).arrayBuffer());
        if (C.run !== show_moment.run) return;
        if (a.ctx.state === 'suspended') await a.ctx.resume();
        C.src = a.ctx.createBufferSource(); C.src.buffer = buf; C.src.connect(a.ctx.destination);
        const lag = (performance.now() - started) / 1000;            // the server's clock started when it asked
        C.src.start(0, Math.min(lag, Math.max(0, buf.duration - 0.1))); C.t0 = a.ctx.currentTime - lag;
        C.pos = () => Math.max(0, S.audio.ctx.currentTime - C.t0);
      } catch (e) { toast(`${show_moment.name}: could not play the song here`, true); C.pos = () => (performance.now() - started) / 1000; }
    } else C.pos = () => (performance.now() - started) / 1000;      // a silent preview: the lights only
    S.show_moment = { live: true, pos: () => C.pos() };
    S.audio.playing = true; St.updateTransport();
    St.startPartyLights();
    S.forceSend = true; St.zoomFit(); St.draw();
  }
  function showMomentEnd() {
    clearInterval(C.poll); C.poll = null;
    if (C.src) { try { C.src.stop(); } catch (e) { } C.src = null; }
    S.show_moment = null;
    const p = C.prev || {}; C.ended = C.run; C.run = null; C.prev = null;
    S.analysis = p.analysis; S.project = p.project; S.name = p.name || ''; S.audio.buffer = p.buffer;
    if (p.relay) {
      // the party's show again, as it was: the next tick anchors it to the room, nothing is loaded
      J.live = true; J.key = p.key; J.doc = p.doc; J.version = p.version; J.built = p.built; J.style = p.style; J.drums = p.drums;
      S.albumPalette = p.palette; S.partyColors = p.colors; S.partyPairs = p.pairs || null; S.partyExtras = p.extras; S.partyRainbow = p.rainbow; S.noLimits = p.wild; S.glowAt = p.glow || null;
      S.forceSend = true;
      setTimeout(tick, 0);                                           // where the room is now, not a second from now
    }
    else { S.audio.playing = false; S.audio.pos = 0; St.updateTransport(); }
    if (S.project) { St.zoomFit(); St.draw(); }
  }

  function anchorTo(room) {
    // keep a smooth local clock; only re-seat it when the server disagrees by more than a frame or two
    const mine = J.pos();
    if (!J.anchor || J.anchor.key !== room.key || J.anchor.playing !== room.playing || Math.abs(mine - room.position) > 0.08)
      J.anchor = { key: room.key, position: room.position, playing: room.playing, at: performance.now() };
  }

  async function follow(st) {
    const room = st.room;
    if (!room) { if (J.anchor) J.anchor.playing = false; S.audio.playing = false; return; }
    // A show that fails to build or update must not stop the clock: the lights would sit at 0:00.
    try {
      if (room.key !== J.key || (J.doc && room.kind !== J.doc.kind)) { await load(room); if (room.key !== J.key) return; }
      else if (room.kind === 'live' && room.version !== J.version) await refresh(room);
      else if (room.kind === 'live' && performance.now() - (J.lastFeat || 0) > 5000) await refresh(room, true);
    } catch (e) { buildFailed(room, e); }
    anchorTo(room);
    S.audio.playing = !!room.playing; St.updateTransport();
    St.startPartyLights();
    prefetch(st.ahead && st.ahead.key !== room.key ? st.ahead : null);
    // The room's state is asked for once a second, so a new song was noticed up to a second late (the
    // lights sat dark meanwhile). With the song nearly over, it is asked again right as it ends, and every
    // 150 ms after that until the next song is there.
    const left = (room.duration || 0) - (room.position || 0);
    if (room.playing && left < 1.2 && left > -3 && !J.edgeTimer)
      J.edgeTimer = setTimeout(() => { J.edgeTimer = null; tick(); }, left > 0 ? left * 1000 + 40 : 150);
  }

  function buildFailed(room, e) {
    console.error('Party show build failed', e);
    if (J.failedKey !== room.key) toast(`${room.label}: the show could not be built (${e.message}). The lights keep time with what there is.`, true);
    J.failedKey = room.key;
  }

  function adopt(analysis, name, saved, data) {
    S.analysis = J.analysis = analysis; S.name = saved ? name : '';
    S.project = saved || St.newProject(analysis, name);
    St.migrateProject(S.project);
    if (saved && data) St.freshenSaved(data);                     // built by older show logic: built again (in memory)
    $('#projectName').value = name; $('#bpm').value = S.project.bpm.toFixed(2);
    $('#emptyState').hidden = true;
    S.undo.length = 0; S.redo.length = 0; S.view.sel = null; S.view.multi = [];
  }

  /** The album cover's dominant bright color, and a second from the cover (or a neighbor of the
   *  first), as a palette. Colors are pushed to full brightness: the lights want solid color.
   *  A song's show waits at most 3 s for its cover; a cover that comes later still colors the list,
   *  and the show in the room if it is that song's. */
  async function albumPalette(track) {
    const url = track && track.image; if (!url) return null;
    J.art = J.art || {}; if (J.art[url] !== undefined) return J.art[url];
    return Promise.race([coverJob(url), new Promise(r => setTimeout(() => r(null), 3000))]);
  }
  // One read of each cover, however many ask. A cover that could not be fetched is not remembered as
  // colorless (that left a song gray for the whole night when the studio was busy): it is tried again.
  function coverJob(url) {
    J.art = J.art || {}; J.artJobs = J.artJobs || {};
    if (J.art[url] !== undefined) return Promise.resolve(J.art[url]);
    if (!J.artJobs[url]) J.artJobs[url] = readCover(url).then(pal => {
      if (pal !== undefined) {
        J.art[url] = pal;
        const t = J.doc && J.doc.track;
        if (pal && J.live && t && t.image === url && !S.albumPalette) { S.albumPalette = pal; recolor(); }   // came late: the show takes it now
      } else setTimeout(() => { delete J.artJobs[url]; }, 15000);
      return pal || null;
    });
    return J.artJobs[url];
  }
  /** A cover's palette; null when it has no bright color; undefined when it could not be fetched. */
  async function readCover(url) {
    let pal = null;
    try {
      // decoded from the bytes (an <img> waits while the window is hidden)
      const r = await fetch('/api/relay/art?url=' + encodeURIComponent(url));
      if (!r.ok) return undefined;
      const img = await createImageBitmap(await r.blob());
      const cv = document.createElement('canvas'); cv.width = cv.height = 48;
      const g = cv.getContext('2d', { willReadFrequently: true }); g.drawImage(img, 0, 0, 48, 48);
      const px = g.getImageData(0, 0, 48, 48).data, bins = new Array(24).fill(0), sx = new Array(24).fill(0), sy = new Array(24).fill(0);
      for (let i = 0; i < px.length; i += 4) {
        const r = px[i] / 255, gg = px[i + 1] / 255, b = px[i + 2] / 255, mx = Math.max(r, gg, b), mn = Math.min(r, gg, b), d = mx - mn;
        const s = mx ? d / mx : 0; if (s < 0.3 || mx < 0.3) continue;              // greys and shadows do not count
        let h = d === 0 ? 0 : mx === r ? ((gg - b) / d) % 6 : mx === gg ? (b - r) / d + 2 : (r - gg) / d + 4; h = ((h * 60) + 360) % 360;
        const w = s * s * mx, k = Math.floor(h / 15) % 24; bins[k] += w; sx[k] += w * Math.cos(h * Math.PI / 180); sy[k] += w * Math.sin(h * Math.PI / 180);
      }
      const order = bins.map((w, k) => [w, k]).sort((a, b) => b[0] - a[0]);
      if (order[0][0] > 0) {
        const hueOf = k => (Math.atan2(sy[k], sx[k]) * 180 / Math.PI + 360) % 360;
        const h1 = hueOf(order[0][1]);
        const other = order.find(([w, k]) => w >= 0.25 * order[0][0] && Math.min(Math.abs(k - order[0][1]), 24 - Math.abs(k - order[0][1])) >= 3);
        const h2 = other ? hueOf(other[1]) : (h1 + 35) % 360;
        const hex = (h, s, v) => { const f = n => { const k = (n + h / 60) % 6; return Math.round(255 * (v - v * s * Math.max(0, Math.min(k, 4 - k, 1)))); };
          return '#' + [f(5), f(3), f(1)].map(x => x.toString(16).padStart(2, '0')).join(''); };
        pal = [hex(h1, 1, 1), hex(h2, 1, 1), hex((h1 + 330) % 360, 1, 1)];               // solid colors only
      }
    } catch (e) { return undefined; }
    return pal;
  }

  J.albumPalette = albumPalette;                         // for checking a cover's colors by hand

  // The next song, readied while the room still plays this one (Spotify runs a few seconds ahead of the
  // room): its analysis, its cover's colors and a saved show of yours, fetched now, so the change of song
  // costs only the build (25-60 ms). A first listen is not readied: it changes as it is heard.
  function prefetch(t) {
    if (!t || !t.key || t.key === J.key || t.kind === 'live' || (J.pre && J.pre.key === t.key)) return;
    const doc = api('relay/analysis?key=' + encodeURIComponent(t.key));
    const pal = doc.then(d => albumPalette(d.track));
    const proj = doc.then(d => (d.kind === 'custom' && d.project ? fetch('/api/projects/' + encodeURIComponent(d.project)).then(r => r.json()) : null));
    J.pre = { key: t.key, doc, pal, proj };
    doc.catch(() => { if (J.pre && J.pre.key === t.key) J.pre = null; });
    pal.catch(() => {}); proj.catch(() => {});
    Promise.all([doc, pal]).then(([d, pl]) => { if (J.pre && J.pre.key === t.key) J.pre.hex = Effects.solid(mainOf(d.track, pl)); }).catch(() => {});
  }

  // Between songs the room is never fully dark (people walk about the party): as a song rings out, a glow
  // of the next song's main color fades in to 10% and holds through any gap; when the next song starts it
  // stays until its sound begins, then fades away as its lights come up.
  const GLOW = 0.10;
  const mainOf = (track, pal) => (colorsFor(track) || [])[0] || (pal || [])[0] || '#ffffff';
  function soundSpan(a) {
    const e = (a && a.energy) || [], fps = (a && a.feature_fps) || 30;
    let top = 0; for (const v of e) top = Math.max(top, v);
    const th = 0.05 * top; let i0 = e.findIndex(v => v > th), i1 = e.length - 1;
    while (i1 > 0 && e[i1] <= th) i1--;
    return [Math.max(0, i0) / fps, (i1 + 1) / fps];
  }
  function setGlow() {
    // (a first listen has heard only so much: it rings out at the track's end, not where the hearing stops)
    const span = soundSpan(S.analysis), t0 = span[0], inHex = J.glowIn;
    const t1 = J.doc && J.doc.kind === 'live' ? ((J.doc.track || {}).duration || 1e9) : span[1];
    S.glowAt = t => {
      if (inHex && t < t0 + 0.6) return { rgb: Effects.hex2rgb(inHex), level: GLOW * (t <= t0 ? 1 : 1 - (t - t0) / 0.6) };
      const nx = J.pre && J.pre.hex;
      if (nx && t > t1 - 0.5) return { rgb: Effects.hex2rgb(nx), level: GLOW * Math.min(1, (t - (t1 - 0.5)) / 1.5) };
      return null;
    };
  }

  async function load(room) {
    let pre = J.pre && J.pre.key === room.key ? J.pre : null;
    St.flushSave(); if (J.saveT) saveCustom();                      // (the song before: what waited to be saved goes now, while it is still here)
    J.glowIn = pre && pre.hex || null;                              // the glow this song's start takes over from
    let doc = pre ? await pre.doc.catch(() => null) : null;
    if (!doc || doc.kind !== room.kind) { pre = null; doc = await api('relay/analysis?key=' + encodeURIComponent(room.key)); }
    J.live = true; J.doc = doc;
    S.albumPalette = pre ? await pre.pal.catch(() => albumPalette(doc.track)) : await albumPalette(doc.track);
    S.partyColors = doc.kind === 'custom' ? null : colorsFor(doc.track); S.partyPairs = doc.kind === 'custom' ? null : pairsFor(doc.track);
    S.partyExtras = extrasFor(S.partyColors, doc.track); S.partyRainbow = rainbowOn(doc.track); S.noLimits = doc.kind !== 'custom' && wildOn(doc.track); J.colorSig = colorSig();
    clearTimeout(J.saveT); J.saveT = null; J.auto = J.custom = J.secsByHand = false; J.savedAs = null;   // (see J.onEdit)
    if (doc.kind === 'custom' && doc.project) {
      const data = (pre && await pre.proj.catch(() => null)) || await (await fetch('/api/projects/' + encodeURIComponent(doc.project))).json();
      if (data.error) return toast(data.error, true);
      adopt(data.analysis, data.project, data.saved || null, data);
      if (!data.saved) try { St.autoBuild(true); } catch (e) { buildFailed(room, e); }
      if (J.failedKey !== room.key) toast(`${room.label}: playing your show`);
    } else if (doc.locked) {
      // locked by the user (party.py PartyLibrary.lock): the show exactly as it was kept, on the analysis it was
      // built on; nothing is built, restyled or recolored (it is not saved anywhere either: S.name stays empty)
      adopt(doc.analysis, room.label, null);
      S.project = JSON.parse(JSON.stringify(doc.locked)); St.migrateProject(S.project);
      J.built = sectionKeys();
      if (J.failedKey !== room.key) toast(`${room.label}: its locked show`);
    } else if (doc.light) {
      adopt(doc.analysis, room.label, null);
      buildLight();                                                   // a stopgap until its copy is learned
      if (J.failedKey !== room.key) toast(`${room.label}: following the beat until its full show is ready`);
    } else {
      adopt(doc.analysis, room.label, null);
      applyStyle(doc.track);                                          // a vibe picked for it by hand
      try { St.autoBuild(true); } catch (e) { buildFailed(room, e); }
      J.built = sectionKeys(); J.auto = true;                         // the party's own show: it follows the sections
      if (J.failedKey !== room.key) toast(doc.kind === 'learned' ? `${room.label}: heard before, full show` : `${room.label}: first listen, building as it plays`);
    }
    setGlow();
    St.fullBrightness();                                            // between songs: every light back to 100%
    J.key = room.key; J.version = doc.version; J.lastFeat = performance.now(); J.style = St.showStyle();
    J.secsSeen = { key: room.key, sig: St.sectionsSig() };          // (section changes from here on are kept: app.js partySave)
    J.clips = St.clipSig();                                         // (the lights as built: a change to them is a hand edit)
    J.drums = !!(S.analysis && S.analysis.events && S.analysis.events.kick && S.analysis.events.kick.length);
    St.zoomFit(); St.inspector(); St.draw();
  }

  /** A section moved in a party (as under review): the party's own show follows it, rebuilt the way it is when the song
   *  is heard better (reconcile: what changed, the part playing now from the next beat on), its layers dimmed to
   *  say so. Lights changed by hand (a clip added, moved, recolored...) make it your own show: saved as you go
   *  (review.py make_custom), played by the party from then on, and no longer rebuilt; undone back to the lights as
   *  built, it is the party's own again. Your own saved shows are never rebuilt. (app.js changed() calls this.) */
  J.onEdit = () => {
    if (!J.live || !J.auto || !J.doc || !St.partyEdit()) return;
    const label = (J.doc.track && J.doc.track.name) || 'This song';
    const mine = St.clipSig() !== J.clips;
    if (mine !== J.custom) {
      J.custom = mine; St.draw();
      toast(mine ? `${label}: your own show now. It is saved as you go, and the party plays it.` : `${label}: back to the show the app made`);
    }
    if (J.custom || J.savedAs) { clearTimeout(J.saveT); J.saveT = setTimeout(saveCustom, 1200); }
    if (J.custom) return;
    const keys = sectionKeys();
    if (JSON.stringify(keys) === JSON.stringify(J.built)) return;
    J.secsByHand = true;                                            // (a first listen heard better keeps them: refresh)
    J.built = reconcile(J.built, Math.ceil(St.timeToBeat(J.pos()) + 0.1), false);
    J.clips = St.clipSig(); S.forceSend = true; St.draw();
  };
  async function saveCustom() {
    clearTimeout(J.saveT); J.saveT = null;
    const id = J.doc && J.doc.track && J.doc.track.id, doc = J.doc; if (!id || !St.partyEdit()) return;
    const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then(r => r.json());
    try {
      if (J.custom) {
        const d = await post('/api/review/custom', { track_id: id, project: { ...St.P(), handEdited: true } }); if (d.error) throw new Error(d.error);
        if (J.doc === doc) J.savedAs = d.name;                      // (else the next song has begun)
      } else if (J.savedAs) {
        const d = await post('/api/review/uncustom', { track_id: id, name: J.savedAs }); if (d.error) throw new Error(d.error);
        if (J.doc === doc) J.savedAs = null;
      }
    } catch (e) { toast('Your show was not saved: ' + e.message, true); }
  }

  /** Learning ahead, a song playing before it is learned (the party just started, a skip to a song not yet
   *  learned) is a stopgap until its copy is: the song's main color glowing slowly up and down (a 4 s swell,
   *  never dark), no beat followed and nothing else worked out, so the PC's effort goes to learning it (its
   *  analysis runs at above-normal priority meanwhile, fetch_ahead.submit). */
  function buildLight() {
    const p = St.P(); if (!p || !S.analysis) return;
    const col = (S.partyColors && S.partyColors[0]) || (S.albumPalette && S.albumPalette[0]) || '#ffffff';
    p.bpm = S.analysis.bpm || 120; p.phase = S.analysis.downbeat_phase || 0; p.beats = (S.analysis.beats || []).slice();
    for (const lane of p.lanes) lane.clips = [];
    p.paletteClips = [];
    p.settings = { ...(p.settings || {}), followLoudness: false };   // full brightness: not dimmed with the music
    const len = Math.max(4, Math.ceil(St.timeToBeat(S.analysis.duration || 240)) + 4);
    const swell = Math.max(2, Math.round(4 * (p.bpm || 120) / 60));      // ~4 s up and down, on the plain grid
    p.lanes[0].clips.push({ id: 'light' + Date.now().toString(36), effect: 'breathe', start: 0, len, opacity: 1, blend: 'normal', fadeIn: 0, fadeOut: 0,
      params: { ...Effects.defaults('breathe'), speed: swell, floor: 0.2, intensity: 1 }, palette: Effects.solidPalette([col]) });
    St.draw();
  }

  const sectionKeys = () => St.P().sections.map(s => `${s.type}@${s.start.toFixed(2)}-${s.end.toFixed(2)}`);

  /** A first listen has learned more: take the new grid and rebuild only what the room has not reached. */
  async function refresh(room, featuresOnly = false) {
    if (!St.partyEdit()) return;                                    // (another song is open: the party's is loaded again when it is looked at)
    const doc = await api('relay/analysis?key=' + encodeURIComponent(room.key));
    if (!doc.analysis || room.key !== J.key || !St.partyEdit()) return;
    const a = doc.analysis, p = St.P();
    S.analysis = J.analysis = a; J.lastFeat = performance.now(); applyGenre(J.doc && J.doc.track);
    if (doc.light) { J.version = doc.version; buildLight(); return; }   // the beat, a little further along
    // your own lights, or sections you set by hand: kept as they are (the song's features above still update)
    if (J.custom || J.secsByHand) { J.version = doc.version; return; }
    if (featuresOnly && doc.version === J.version) { const nb = Math.ceil(St.timeToBeat(J.pos()) + 0.1); St.addMoments(nb); St.addFlavor(nb); J.clips = St.clipSig(); St.draw(); return; }
    p.bpm = a.bpm; p.phase = a.downbeat_phase; p.beats = a.beats.slice();
    p.sections = St.withBuildups(St.tidySections(a.sections));      // a drop with none still gets its buildup
    p.drops = St.dropsOf(p);
    J.secsSeen = { key: room.key, sig: St.sectionsSig() };
    $('#bpm').value = p.bpm.toFixed(2);
    // the genre arrived, or the drums did (the beat pulse goes only where there are drums): rebuild
    const drumsNow = !!(a.events && a.events.kick && a.events.kick.length);
    const style = St.showStyle(), restyled = style !== J.style || drumsNow !== !!J.drums;
    if (style !== J.style) toast(`${(doc.track || {}).name || 'This track'}: ${style} style from here on`);
    if (restyled) St.pickLook();                                   // the look follows the style it now has
    const nowBeat = Math.ceil(St.timeToBeat(J.pos()) + 0.1);
    const keys = reconcile(J.built, nowBeat, restyled);
    St.addMoments(nowBeat);                                        // cuts and entrances this pass heard, still ahead of the room
    St.addFlavor(nowBeat);                                         // and the song's own flavor: spotlights, wobbles, the finale once it is all heard
    J.built = keys; J.version = doc.version; J.style = style; J.drums = drumsNow;
    J.clips = St.clipSig();                                        // (the party's own rebuild, not a hand edit)
    St.draw();
  }

  /** Bring the timeline in line with the latest sections, given the keys it was built for.
   *
   *  A section whose kind or start changed is rebuilt wherever it is: ahead of the room, behind it
   *  (so the timeline tells the truth), and the one playing now from the next beat on. A section
   *  that only grew keeps its clips: a little growth (under a bar) stretches them, more gets the
   *  new stretch built, so its effects do not restart on every pass. Last, a safety net: from the
   *  playhead on, any stretch of a section with no base layer is built, so no change in the
   *  sections can leave the lights dark (a drop that grew from 2 s to a minute once did).
   *  Returns the new keys. */
  function reconcile(built, nowBeat, restyled) {
    const p = St.P(), keys = sectionKeys(), counts = {};
    const head = k => (k || '').split('-')[0];                        // "type@start", without the end
    const endOf = k => { const m = /-(\d+(?:\.\d+)?)$/.exec(k || ''); return m ? parseFloat(m[1]) : null; };
    const build = (s, i, n, b0, b1) => {                               // [b0, b1) of section s, afresh
      if (b1 - b0 < 1) return;
      makeRoom(b0, b1);
      St.buildSection({ ...s, start: St.beatToTime(b0), end: St.beatToTime(b1) }, i, false, n - 1);
    };
    p.sections.forEach((s, i) => {
      const n = counts[s.type] = (counts[s.type] || 0) + 1;
      const startBeat = Math.round(St.timeToBeat(s.start)), endBeat = Math.round(St.timeToBeat(s.end));
      if (keys[i] === (built || [])[i] && !restyled) return;
      if (head(keys[i]) === head((built || [])[i]) && !restyled) {
        const oldEnd = endOf(built[i]), oldEndBeat = oldEnd === null ? endBeat : Math.round(St.timeToBeat(oldEnd));
        if (endBeat - oldEndBeat >= 4) build(s, i, n, Math.max(oldEndBeat, nowBeat), endBeat);    // grew a lot: build the new part
        else for (const lane of p.lanes) for (const c of lane.clips)                                  // a little: stretch what ran to the old end
          if (c.start >= startBeat - 0.5 && c.start < endBeat && c.len > 8 && c.start + c.len < endBeat && !lane.clips.some(k => k !== c && k.start >= c.start + c.len && k.start < endBeat)) c.len = endBeat - c.start;
        return;
      }
      build(s, i, n, startBeat < nowBeat && endBeat > nowBeat ? nowBeat : startBeat, endBeat);
    });
    joinClips(nowBeat);
    // the safety net: no part of what is still to come goes without a base layer
    const counts2 = {};
    p.sections.forEach((s, i) => {
      const n = counts2[s.type] = (counts2[s.type] || 0) + 1;
      const b0 = Math.max(Math.round(St.timeToBeat(s.start)), nowBeat), b1 = Math.round(St.timeToBeat(s.end));
      const base = (p.lanes[0] && p.lanes[0].clips) || [];
      let run = null;
      for (let b = b0; b <= b1; b++) {
        const covered = b < b1 && base.some(c => b >= c.start - 0.01 && b < c.start + c.len - 0.01);
        if (!covered && b < b1) { if (run === null) run = b; }
        else if (run !== null) { if (b - run >= 2) build(s, i, n, run, b); run = null; }
      }
    });
    joinClips(nowBeat);
    return keys;
  }

  /** Rebuilds cut clips at the playhead and start them again; on the same layer, the same effect with
   *  the same settings and colors, end to end, is one clip, so it runs on without restarting. Clips
   *  that are already over are left as they are. */
  function joinClips(nowBeat) {
    const same = (x, y) => x.effect === y.effect && (x.opacity ?? 1) === (y.opacity ?? 1) && x.blend === y.blend
      && JSON.stringify(x.params) === JSON.stringify(y.params) && JSON.stringify(x.palette) === JSON.stringify(y.palette);
    for (const lane of St.P().lanes) {
      lane.clips.sort((x, y) => x.start - y.start);
      const kept = [];
      for (const c of lane.clips) {
        const prev = kept[kept.length - 1];
        if (prev && prev.start + prev.len > nowBeat - 1 && Math.abs(prev.start + prev.len - c.start) < 0.01 && same(prev, c)) {
          prev.len = c.start + c.len - prev.start; prev.fadeOut = c.fadeOut;
        } else kept.push(c);
      }
      lane.clips = kept;
    }
  }

  /** Clear [b0, b1) for a rebuild. A clip that began earlier is cut back to b0, not deleted: it is
   *  what the room is looking at right now, and removing it would black the lights out mid-verse. */
  function makeRoom(b0, b1) {
    for (const lane of St.P().lanes) {
      lane.clips = lane.clips.filter(c => !(c.start >= b0 && c.start < b1));
      for (const c of lane.clips) if (c.start < b0 && c.start + c.len > b0) c.len = b0 - c.start;
    }
  }

  function leave() {
    S.glowAt = null;
    S.albumPalette = null; S.partyColors = null; S.partyPairs = null; S.partyExtras = null; S.partyRainbow = false; S.noLimits = false; J.doc = null;
    if (!J.live) return;
    J.live = false; J.key = null; J.version = -1; J.anchor = null; S.audio.playing = false; S.audio.pos = 0;
    St.updateTransport(); St.stopOutput(); St.draw();
    toast('The party stopped.');
  }

  /** Shows during a party opens the song the room is playing. A song opened from the list meanwhile is put
   *  away, and the party's song is loaded again on the next tick (a moment keeps the room until it ends). */
  St.watchParty = () => {
    if (!J.live) return false;
    if (!C.run && S.analysis !== J.analysis) { J.key = null; tick(); }
    return true;
  };
  St.partySong = () => (J.live && J.state && J.state.room && J.state.room.label) || '';

  window.addEventListener('focus', () => tick());       // back from the Spotify sign-in window
  setInterval(tick, 1000);
  tick();
})();
