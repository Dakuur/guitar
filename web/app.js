import { SCALES, TUNINGS, keyName, nameChord, pretty, scaleChords, scaleNotes, scalesFor } from './theory.js';
import { formatTime, nextPoll, progressAt } from './clock.js';
import { drawNeck } from './fretboard.js';
import { phoneGap, phoneLayout, screenScale, shapePosition, stringGap } from './layout.js';
import { drawShape, shapeFor } from './shapes.js';
import { predict } from './predict.js';
import { chordAt, settle, suggestKey, unsaved } from './timeline.js';

const $ = id => document.getElementById(id);
const saved = JSON.parse(localStorage.getItem('guitar') || '{}');
const prefs = {
  label: 'degree', tuning: 'standard', listen: false, follow: true,
  scale: { minor: 'minor', major: 'major' },
  free: { tonic: 9, mode: 'minor' }, ...saved,
};
const save = () => localStorage.setItem('guitar', JSON.stringify(prefs));

let song = null;          // last known playback, with receivedAt
let key = prefs.free;     // { tonic, mode, tempo, source }
let keyNote = '';
let chord = null;         // index of the highlighted chord
let live = { status: 'off', chord: 24, version: 0 };
let segments = [];       // chords already heard in this song: [start, end, chord]
let fresh = [];          // heard live, not saved yet
let queue = [];          // likely chords ahead: [start, end, chord, confidence]
let queueState = 'learning';
let misses = 0;
let suggestion = null;
let sounding = null;     // detected chord under the playhead
let stream;
let timer;
let pollId = 0;
let canListen = true;     // whether the server can hear Spotify
let notice = '';          // why the last sign-in did not work

const listening = () => prefs.listen && canListen;
const toneOf = label => ({ R: 'root', 1: 'root', 3: 'third', 5: 'fifth', 7: 'seventh' }[label.replace(/[b#]/g, '')] ?? 'other');
const el = (tag, text, props = {}) => Object.assign(document.createElement(tag), { textContent: text }, props);

const scaleName = () => `${pretty(keyName(key.tonic, key.mode))} ${SCALES[prefs.scale[key.mode]].label.toLowerCase()}`;

function renderSong(status) {
  const track = song?.track;
  if (track) $('title').textContent = track.title;
  else $('title').textContent = scaleName();
  $('artist').textContent = track ? `${track.artists} · ${track.album}` : notice || 'Pick a key and see it on the neck';
  $('cover').hidden = !track?.image;
  $('backdrop').hidden = !track?.image;
  if (track?.image && $('cover').src !== track.image) $('cover').src = $('backdrop-cover').src = track.image;
  $('progress').hidden = !track;
  $('connect').hidden = status !== 'disconnected';
  document.title = track ? `${track.title} · Guitar` : 'Guitar';
  if (!track) return;
  $('total').textContent = formatTime(track.duration_ms);
  $('minutes').replaceChildren(...Array.from({ length: Math.ceil(track.duration_ms / 60_000) - 1 }, (_, i) => {
    const dot = document.createElement('i');
    dot.style.left = `${(i + 1) * 60_000 / track.duration_ms * 100}%`;
    return dot;
  }));
  tick();
}

function tick() {
  if (!song) return;
  const at = progressAt(song, Date.now());
  $('elapsed').textContent = formatTime(at);
  $('played').style.transform = `scaleX(${at / song.track.duration_ms})`;
}

function renderKey() {
  const { tonic, mode } = key;
  $('tonic').replaceChildren(
    ...(tonic === null ? [new Option('?', '')] : []),
    ...Array.from({ length: 12 }, (_, pc) => new Option(pretty(keyName(pc, mode)), pc)));
  $('tonic').value = tonic ?? '';
  $('mode').value = mode;
  $('key-meta').textContent = [
    keyNote || { manual: 'Corrected by you', reccobeats: 'From ReccoBeats' }[key.source],
    key.tempo && `${Math.round(key.tempo)} BPM`,
  ].filter(Boolean).join(' · ');
  $('auto').hidden = key.source !== 'manual';
  sounding = null; // spelled again with the new key
  renderBlocks();
  renderScale();
}

function renderScale() {
  const { tonic, mode } = key;
  const scaleId = prefs.scale[mode];
  $('scales').replaceChildren(...scalesFor(mode).map(id => {
    const b = el('button', SCALES[id].label, { onclick: () => { prefs.scale[mode] = id; chord = null; save(); renderScale(); } });
    b.setAttribute('aria-pressed', id === scaleId);
    return b;
  }));
  for (const b of $('labels').children) b.setAttribute('aria-pressed', b.dataset.label === prefs.label);
  $('tuning').value = prefs.tuning;
  if (!song) $('title').textContent = scaleName();

  const chords = tonic !== null ? scaleChords(tonic, scaleId) : [];
  document.querySelector('.chords-section').hidden = !chords.length;
  $('chords').replaceChildren(...chords.map((c, i) => {
    const b = el('button', '', { onclick: () => {
      chord = chord === i ? null : i;
      renderScale();
      const card = $('chords').children[i];
      card.focus();
      if (chord !== null) showShape(c, card.getBoundingClientRect());
    } });
    b.setAttribute('aria-pressed', chord === i);
    b.append(el('span', pretty(c.roman)), el('b', pretty(c.name)), el('span', pretty(c.tones.map(t => t.name).join(' '))));
    return b;
  }));
  renderNeck();
}

/** Show how to play a chord, next to the place that was clicked. */
function showShape({ name, quality, tones }, near) {
  const tuning = TUNINGS[prefs.tuning];
  $('shape-name').textContent = pretty(name);
  $('shape-box').innerHTML = drawShape(shapeFor(tones[0].pc, quality, prefs.tuning), [...tuning.notes].reverse(), tones, toneOf);
  $('shape-tuning').textContent = prefs.tuning === 'standard' ? '' : `Tuning: ${tuning.label}`;
  const box = $('shape');
  if (!box.matches(':popover-open')) box.showPopover();
  const size = { width: box.offsetWidth, height: box.offsetHeight }; // unlike its rectangle, not affected by the entrance
  const { left, top } = shapePosition(near, size, $('neck').getBoundingClientRect(), { width: innerWidth, height: innerHeight });
  box.style.left = `${left}px`;
  box.style.top = `${top}px`;
}

// Found by position: the blocks move and are redrawn all the time.
function showLaneChord(event) {
  if (!song) return;
  const now = $('lane').querySelector('.playhead').getBoundingClientRect().left;
  const ms = progressAt(song, Date.now()) + (event.clientX - now) / scale / PX_PER_MS;
  const found = chordAt(segments, ms) ?? chordAt(fresh, ms) ?? chordAt(queue, ms);
  const named = found === null ? null : nameChord(found, key.tonic, key.mode);
  if (named) showShape(named, new DOMRect(event.clientX, $('lane').getBoundingClientRect().top, 0, 64));
}

const FULLSCREEN_ICONS = {
  enter: 'M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M3 16v3a2 2 0 0 0 2 2h3M16 21h3a2 2 0 0 0 2-2v-3',
  exit: 'M8 3v3a2 2 0 0 1-2 2H3M21 8h-3a2 2 0 0 1-2-2V3M3 16h3a2 2 0 0 1 2 2v3M16 21v-3a2 2 0 0 1 2-2h3',
};
let scale = 1;
let fullInPage = false; // iPhones do not let a page take the whole screen

async function toggleFullscreen() {
  if (document.fullscreenElement) return document.exitFullscreen();
  if (!fullInPage && document.fullscreenEnabled) {
    try { return await document.documentElement.requestFullscreen(); } catch { /* the page can still do it on its own */ }
  }
  fullInPage = !fullInPage;
  renderLayout();
}

function renderLayout() {
  const full = Boolean(document.fullscreenElement) || fullInPage;
  const fit = full ? screenScale(innerWidth, innerHeight) : null;
  scale = fit ?? 1;
  document.body.classList.toggle('full', full);
  document.body.classList.toggle('fit', fit !== null);
  const phone = full ? phoneLayout(innerWidth, innerHeight) : null;
  document.body.classList.toggle('phone', phone !== null);
  document.body.classList.toggle('portrait', phone === 'portrait');
  document.body.classList.toggle('landscape', phone === 'landscape');
  if (phone) scrollTo(0, 0);
  document.body.style.setProperty('--scale', scale);
  $('fullscreen-label').textContent = full ? 'Exit full screen' : 'Full screen';
  $('fullscreen').setAttribute('aria-label', $('fullscreen-label').textContent);
  $('fullscreen-icon').setAttribute('d', FULLSCREEN_ICONS[full ? 'exit' : 'enter']);
  if ($('shape').matches(':popover-open')) $('shape').hidePopover();
  renderNeck();
}

function renderNeck() {
  const { tonic, mode } = key;
  const scaleId = prefs.scale[mode];
  const known = tonic !== null;
  const scale = known ? scaleNotes(tonic, scaleId).map(n => ({ ...n, label: n.degree === '1' ? 'R' : n.degree })) : [];
  const followed = prefs.follow && (listening() || !canListen) && sounding !== null ? nameChord(sounding, tonic, mode) : null;
  const active = chord !== null ? scaleChords(tonic, scaleId)[chord] : followed;
  const shown = active ? active.tones : scale;
  const tones = new Set(shown.map(n => n.pc));
  const text = n => pretty(prefs.label === 'name' ? n.name : n.label);
  const notes = [
    ...(active ? scale.filter(n => !tones.has(n.pc)).map(n => ({ pc: n.pc, text: text(n), tone: 'other', dim: true })) : []),
    ...shown.map(n => ({ pc: n.pc, text: text(n), tone: toneOf(n.label) })),
  ];
  const title = !known && !active ? 'Pick the key of the song to see its scale'
    : active ? pretty(active.name) : scaleName();
  const neck = $('neck');
  const { classList } = document.body;
  const gap = classList.contains('fit') ? stringGap(neck.clientWidth, neck.clientHeight)
    : classList.contains('phone') ? phoneGap(neck.clientHeight) : undefined;
  drawNeck(neck, TUNINGS[prefs.tuning].notes, notes, title, gap);
  $('legend-title').textContent = title;
  $('legend').replaceChildren(...shown.map(n => {
    const li = el('li', pretty(n.name), { className: `t-${toneOf(n.label)}` });
    li.append(el('span', pretty(n.label)));
    return li;
  }));
}

const PX_PER_MS = 0.07;
const LIVE_STATUS = {
  off: 'Off', starting: 'Connecting to the audio', listening: 'Listening to Spotify only',
  silent: 'No audio: is Spotify playing on this PC?', not_running: 'Open the Spotify app on this PC',
  unsupported: 'Only works on Windows', failed: 'Could not capture the audio, retrying',
};

function renderLive() {
  $('live').hidden = !song;
  $('live-status').textContent = canListen ? LIVE_STATUS[prefs.listen ? live.status : 'off']
    : segments.length ? 'From earlier listens' : 'This song has not been heard yet';
  $('listen').hidden = !canListen;
  $('listen').textContent = prefs.listen ? 'Stop' : 'Listen';
  $('listen').classList.toggle('strong', !prefs.listen);
  $('follow').hidden = canListen && !prefs.listen;
  $('follow').setAttribute('aria-pressed', prefs.follow);
}

function block([start, end, c]) {
  const b = el('div', pretty(nameChord(c, key.tonic, key.mode).name));
  b.style.left = `${start * PX_PER_MS}px`;
  b.style.width = `${(end - start) * PX_PER_MS - 2}px`;
  Object.assign(b.dataset, { start, end });
  return b;
}

const SETTLE_MS = 600; // an unexpected chord must last this long to cancel the queue

function renderQueue(at) {
  if (!listening() || song.status !== 'playing') {
    queue = [];
  } else {
    const heard = [...segments, ...fresh].sort((a, b) => a[0] - b[0]);
    const now = heard.findLast(([start]) => start <= at);
    const expected = queue.some(([, , c]) => c % 12 === now?.[2] % 12);
    if (queue.length && now && at - now[0] < SETTLE_MS && !expected) return;
    const next = predict(heard, at);
    // A save can blur the last moment, so one empty answer is not enough to cancel.
    misses = next.length ? 0 : misses + 1;
    if (queue.length && misses === 1) return;
    if (next.length) queueState = 'likely';
    else if (queue.length) queueState = 'cancelled';
    queue = next;
  }
  $('queue').replaceChildren(...queue.map(q => {
    const b = block(q);
    b.className = 'likely';
    b.style.opacity = 0.45 + 0.55 * q[3];
    return b;
  }));
  const ahead = segments.some(([start]) => start > at + 5_000);
  $('lane-hint').textContent = !listening() || ahead ? ''
    : { likely: 'Dashed chords are likely, from what has repeated', cancelled: 'New turn: learning it for next time', learning: 'Learning the progression' }[queueState];
}

function renderBlocks() {
  fresh = unsaved(fresh, segments);
  $('blocks').replaceChildren(...[...segments, ...fresh].filter(s => s[2] !== 24).map(block));
  suggestion = song && key.source !== 'manual' ? suggestKey(segments, key) : null;
  $('suggestion').hidden = !suggestion;
  if (suggestion) $('use-key').textContent = `${pretty(keyName(suggestion.tonic, suggestion.mode))} ${suggestion.mode}`;
  if (song) renderQueue(progressAt(song, Date.now()));
}

async function loadChords() {
  const id = song?.track.id;
  if (!id) return;
  try {
    const r = await fetch(`/api/chords/${id}`);
    if (!r.ok) return;
    const next = await r.json();
    if (song?.track.id !== id) return;
    segments = next;
    renderBlocks();
    renderLive();
  } catch { /* the next version brings them */ }
}

async function setListening(on) {
  prefs.listen = on;
  save();
  if (on && !stream) {
    stream = new EventSource('/api/live');
    stream.onmessage = e => {
      const before = live.version;
      live = JSON.parse(e.data);
      renderLive();
      if (live.version !== before) loadChords();
    };
  } else if (!on) {
    stream?.close();
    stream = null;
  }
  renderLive();
  renderBlocks();
  renderNeck();
  try {
    const r = await fetch('/api/listen', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ on }) });
    if (r.ok) live = await r.json();
  } catch { /* poll() already reports that the server is down */ }
  renderLive();
}

let queuedAt = 0;
function frame() {
  requestAnimationFrame(frame);
  if (!song) return;
  const at = progressAt(song, Date.now());
  $('blocks').style.transform = $('queue').style.transform = `translateX(${-at * PX_PER_MS}px)`;
  if (Date.now() - queuedAt > 400) { queuedAt = Date.now(); renderQueue(at); }
  for (const b of $('blocks').children) b.classList.toggle('on', at >= b.dataset.start && at < b.dataset.end);
  // Saved chords are smoothed and on time; the live one fills in what is new.
  let now = chordAt(segments, at);
  if (now === null && listening() && live.status === 'listening' && song.status === 'playing') {
    now = live.chord;
    const last = fresh.at(-1);
    if (last?.[2] === now && at >= last[1] && at - last[1] < 500) {
      last[1] = at;
      const block = $('blocks').lastElementChild;
      if (now !== 24 && block) {
        block.dataset.end = at + 100;
        block.style.width = `${(at - last[0]) * PX_PER_MS - 2}px`;
      }
    } else {
      // Continue from the last known chord, so that a save leaves no hole behind.
      const known = [...segments, ...fresh].reduce((end, s) => (s[1] <= at ? Math.max(end, s[1]) : end), 0);
      fresh.push([at - known < 1_500 ? known : at, at + 1, now]);
      renderBlocks();
    }
  }
  if (now !== sounding) {
    sounding = now;
    const named = now === null ? null : nameChord(now, key.tonic, key.mode);
    $('now-chord').textContent = named ? pretty(named.name) : '–';
    $('now-chord').disabled = !named;
    $('now-tones').textContent = named ? pretty(named.tones.map(t => t.name).join(' ')) : '';
    if (chord === null) renderNeck();
  }
}

async function keyRequest(id, options) {
  const requested = id;
  let next, note = '';
  try {
    const r = await fetch(`/api/key/${id}`, options);
    if (!r.ok) throw new Error(r.status);
    next = await r.json();
    if (next.tonic === null) note = 'Key not found, pick it yourself';
  } catch {
    next = { tonic: null, mode: null, tempo: null };
    note = 'Could not look up the key, pick it yourself';
  }
  if (song?.track.id !== requested) return; // the song changed meanwhile
  key = { ...next, mode: next.mode ?? 'minor' };
  keyNote = note;
  chord = null;
  renderKey();
}

const readKey = () => ({ tonic: $('tonic').value === '' ? null : Number($('tonic').value), mode: $('mode').value });

function changeKey({ tonic, mode }) {
  chord = null;
  if (!song) {
    key = prefs.free = { tonic, mode };
    save();
    renderKey();
  } else if (tonic === null) {
    key = { ...key, mode };
    renderKey();
  } else {
    keyRequest(song.track.id, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tonic, mode }) });
  }
}

const STATUS = {
  playing: 'Playing on Spotify', paused: 'Paused', idle: 'Nothing playing on Spotify',
  disconnected: 'Not signed in', limited: 'Spotify asked to wait a moment',
};

async function poll() {
  clearTimeout(timer);
  const id = ++pollId;
  let state;
  try {
    const r = await fetch('/api/now');
    if (!r.ok) throw new Error(r.status);
    state = await r.json();
  } catch {
    state = { status: 'offline' };
  }
  if (id !== pollId) return;
  canListen = state.listen ?? canListen;
  if (state.status !== 'offline') $('sign-out').hidden = state.status === 'disconnected';
  $('status').textContent = STATUS[state.status] ?? (
    state.status === 'offline' ? 'The server is not responding'
      : state.detail === 'forbidden' ? 'Spotify denied access: check your app and Premium' : 'Cannot reach Spotify');

  if (state.track) {
    const changed = song?.track.id !== state.track.id;
    song = settle(song, { ...state, receivedAt: Date.now() });
    if (changed) { segments = []; fresh = []; queue = []; queueState = 'learning'; }
    renderSong(state.status);
    if (changed) {
      key = { tonic: null, mode: key.mode, tempo: null };
      keyNote = 'Looking up the key';
      chord = null;
      renderKey();
      keyRequest(state.track.id);
      loadChords();
    }
    if (listening() && live.status === 'off' && !document.hidden) setListening(true);
    renderLive();
  } else if (state.status === 'idle' || state.status === 'disconnected') {
    const had = song;
    song = null;
    renderSong(state.status);
    renderLive();
    if (had) { key = prefs.free; keyNote = ''; chord = null; renderKey(); }
  }
  const pace = state.track ? song : state;
  timer = setTimeout(poll, nextPoll(pace, Date.now(), document.hidden));
}

$('tuning').replaceChildren(...Object.entries(TUNINGS).map(([id, t]) => new Option(t.label, id)));
$('tuning').onchange = e => { prefs.tuning = e.target.value; save(); renderScale(); };
$('labels').onclick = e => { if (e.target.dataset.label) { prefs.label = e.target.dataset.label; save(); renderScale(); } };
$('tonic').onchange = $('mode').onchange = () => changeKey(readKey());
$('use-key').onclick = () => changeKey(suggestion);
$('auto').onclick = () => keyRequest(song.track.id, { method: 'DELETE' });
document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });
$('fullscreen').onclick = toggleFullscreen;
document.addEventListener('fullscreenchange', renderLayout);
addEventListener('resize', renderLayout);
// The neck takes the space the other sections leave, which changes with their content.
new ResizeObserver(() => { if (document.body.matches('.fit, .phone')) renderNeck(); }).observe($('neck'));
$('sign-out').onclick = async () => {
  try {
    const r = await fetch('/logout', { method: 'POST' });
    if (!r.ok) throw new Error(r.status);
  } catch { $('status').textContent = 'Could not sign out, try again'; return; }
  stream?.close();
  stream = null;
  poll();
};
$('lane').onclick = showLaneChord;
$('now-chord').onclick = () => {
  const named = sounding === null ? null : nameChord(sounding, key.tonic, key.mode);
  if (named) showShape(named, $('now-chord').getBoundingClientRect());
};
$('listen').onclick = () => setListening(!prefs.listen);
$('follow').onclick = () => { prefs.follow = !prefs.follow; save(); renderLive(); renderNeck(); };
setInterval(tick, 250);
requestAnimationFrame(frame);

notice = {
  failed: 'Could not sign in with Spotify, try again',
  'not-invited': 'This Spotify account has not been invited yet. Ask the owner to add it',
}[new URLSearchParams(location.search).get('login')] ?? '';
if (notice) history.replaceState(null, '', '/');
renderLayout();
renderKey();
poll();
