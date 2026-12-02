/* OpenOrbit panel — Saves and the character editor (saves.py, save_editor.py; /api/saves..., /api/editor...). Uses panel.js's
   helpers and the game's images (ogYukle, sprite, esyaSprite, esyaAdi: the BepInEx dump).
   Library: the active save's scene (ship, company portrait, level progress, wallet), cards of the other saves, deleted ones.
   Editor: works on the save's draft (duzenleme.json). Every action is applied to the draft with the game's rules (hangar, reward path) and the view is
   refreshed; Save takes a safety backup and writes to the save, Discard throws the draft away. Read-only if the save is in game. */
'use strict';

Object.assign(ICONS, {
  user: '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
  drone: '<circle cx="12" cy="12" r="3"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4"/><circle cx="12" cy="12" r="8" stroke-dasharray="2 3"/>',
  paw: '<circle cx="5.5" cy="10" r="2"/><circle cx="9" cy="5.5" r="2"/><circle cx="15" cy="5.5" r="2"/><circle cx="18.5" cy="10" r="2"/><path d="M12 12c-3 0-6 3.5-6 6a3 3 0 0 0 3 3c1.2 0 2-.6 3-.6s1.8.6 3 .6a3 3 0 0 0 3-3c0-2.5-3-6-6-6z"/>',
  ammo: '<path d="M9 2h6v4l1 2v14H8V8l1-2z"/><line x1="8" y1="12" x2="16" y2="12"/>',
  gem: '<polygon points="6 3 18 3 22 9 12 22 2 9 6 3"/><polyline points="2 9 22 9"/><polyline points="12 22 8 9 12 3 16 9 12 22"/>',
  wrench: '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.4-.6-.6-2.4z"/>',
  heart: '<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8z"/>',
  gauge: '<path d="M12 14l4-4"/><path d="M3.3 19a10 10 0 1 1 17.4 0"/>',
  cpu: '<rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v4M15 1v4M9 19v4M15 19v4M1 9h4M1 15h4M19 9h4M19 15h4"/>',
  redo: '<polyline points="23 4 23 10 17 10"/><path d="M20.5 15a9 9 0 1 1-2.1-9.4L23 10"/>',
});

const COMPANY_TAG = { 1: 'MMO', 2: 'EIC', 3: 'VRU' };
const companyLower = f => (typeof f === 'number' ? COMPANY_TAG[f] : f || '').toLowerCase();
const fmtShort = n => { try { return new Intl.NumberFormat(LOC(), { notation: 'compact', maximumFractionDigits: 1 }).format(n || 0); } catch (e) { return fmtN(n); } };
const seEmpty = (size, iconEl) => h('span', { class: 'sprite vacant', style: { width: size + 'px', height: size + 'px' } }, icon(iconEl));
const spr = (name, size, iconEl = 'box') => GI.index?.sprite[name] ? sprite(name, size) : seEmpty(size, iconEl);
// ship: large top-down view (_top), otherwise the shop icon; the design's own look first (ship_sentinel_design_sentinel-carbonite)
function shipSprite(lid, firma) {
  const k = lid.replace(/^ship_/, ''), last = k.split('_').pop(), base = k.split('_')[0];
  for (const c of [last, last + '-' + firma, base, base + '-' + firma]) for (const b of ['_top', '_100x100']) if (GI.index?.sprite[c + b]) return c + b;
  return itemSprite(lid, firma);
}
const shipImage = (lid, size, firma) => {
  const sp = lid && GI.index && shipSprite(lid, firma), el = sp ? sprite(sp, size) : seEmpty(size, 'ship');
  if (lid) el.dataset.loot = lid;              // item tooltip: values, slots, bonus (panel.js itemHint)
  return el;
};
// drone: the look of its level (iris-4: level 5), otherwise a lower one
function droneSprite(lid, lv) {
  const b = lid.replace(/^drone_/, '');
  for (let n = Math.min(5, (lv || 1) - 1); n >= 0; n--) for (const s of ['_100x100', '_top']) if (GI.index?.sprite[b + '-' + n + s]) return b + '-' + n + s;
  return itemSprite(lid);
}
const droneImage = (lid, lv, size) => {
  const sp = GI.index && droneSprite(lid, lv), el = sp ? sprite(sp, size) : seEmpty(size, 'drone');
  el.dataset.loot = lid;
  return el;
};
const petImage = (lv, size) => spr(GI.index?.sprite['pet10-' + (lv || 0) + '_top'] ? 'pet10-' + (lv || 0) + '_top' : 'pet10_100x100', size, 'paw');
const itemIcon = (lid, size, firma) => gameIcon(lid, size, firma || companyLower(SE.v?.pilot.company), 'box');
// the company's character portrait in the game (CommonUI eic_char), otherwise the panel's crest
const portrait = (f, cls = 'se-portrait', size = 112) => GI.index?.sprite[companyLower(f) + '_char'] ? h('span', { class: cls }, sprite(companyLower(f) + '_char', size))
  : h('span', { class: cls + ' emblem' }, art('company_' + (companyLower(f) || 'eic'), 'crest'));
function epBar(ep, base, next_, cls = '') {
  const p = next_ ? Math.max(0, Math.min(1, (ep - base) / Math.max(1, next_ - base))) : 1;
  return h('div', { class: 'se-ep ' + cls, title: next_ ? T('{0} / {1} EP', fmtN(ep), fmtN(next_)) : T('Highest level') }, h('span', { style: { width: (p * 100).toFixed(1) + '%' } }));
}

// ================================================================== LIBRARY
const KL = { trash: false };

async function renderSaves() {
  if (SE.slot) return renderEditor();
  await loadGameImages();
  const r = await act(() => api('/api/saves')); if (!r || S.page !== 'saves' || SE.slot) return;
  const active = r.entries.find(k => k.active), others = r.entries.filter(k => !k.active);
  const tools = h('div', { class: 'row wrap' },
    btn(T('New save'), () => newSaveModal(), 'primary', 'plus'),
    btn(T('Import…'), () => act(() => api('/api/saves/import', {}), x => x.cancelled ? T('Cancelled.') : T('Save imported.')).then(() => renderSaves()), '', 'upload'),
    h('span', { class: 'spacer' }),
    r.entries.length ? h('span', { class: 'small muted' }, T('{0} saves', r.entries.length)) : null,
    btn(T('Saves folder'), () => act(() => api('/api/open_folder', { what: 'saves' })), 'ghost', 'folder'));
  $('#content').replaceChildren(h('div', { class: 'stack ke-kitap' }, tools,
    active ? saveScene(active) : h('div', { class: 'card empty' }, art('empty_save'), h('h3', null, T('No saves yet')),
      h('div', null, T('Create a new save or import a backup.'))),
    others.length ? h('div', { class: 'section-title' }, T('Other saves ({0})', others.length)) : null,
    others.length ? h('div', { class: 'se-cards' }, others.map(saveCard)) : null,
    trash(r.trash)));
}

// the shared "More" menu of the save cards (extra client, name, note, copy, export, folder, delete)
function saveMenu(k, ev) {
  const c = S.state?.multi, extra = c && c.setting && c.save_count > 1 && (c.saves || []).find(x => x.id === k.id);
  const extraWhy = extra ? (extra.extra || k.id === c.main ? T('Save in use') : extraBlock(S.state, extra)) : null;
  popMenu(ev.currentTarget, [
    extra ? { label: extraWhy ? T('Open in extra client ({0})', extraWhy) : T('Open in extra client'), iconEl: 'play', disabled: !!extraWhy,
      fn: () => openExtra(k.id, k.pilot).then(() => S.page === 'saves' && renderSaves()) } : null,
    extra ? '-' : null,
    { label: T('Rename'), ic: 'edit', fn: async () => { const v = await promptBox(T('Rename save'), T('Save name'), k.name); if (v != null) act(() => api('/api/saves/rename', { id: k.id, name: v }), T('Name changed.')).then(renderSaves); } },
    { label: T('Add / edit note'), ic: 'note', fn: async () => { const v = await promptBox(T('Save note'), T('Note'), k.not_, { multiline: true }); if (v != null) act(() => api('/api/saves/note', { id: k.id, note: v })).then(renderSaves); } },
    { label: T('Copy'), ic: 'copy', fn: async () => { const v = await promptBox(T('Copy save'), T('Name of the new save'), T('{0} (copy)', k.name)); if (v != null) act(() => api('/api/saves/copy', { id: k.id, name: v }), T('Copied.')).then(renderSaves); } },
    { label: T('Export (.zip)…'), ic: 'download', fn: () => act(() => api('/api/saves/export', { id: k.id, with_backups: true }), x => x.cancelled ? T('Cancelled.') : T('Exported: {0}', x.route)) },
    { label: T('Open folder'), ic: 'folder', fn: () => act(() => api('/api/open_folder', { what: 'record', id: k.id })) },
    '-',
    { label: T('Delete'), ic: 'trash', danger: true, disabled: k.in_use, fn: async () => {
      if (await confirmBox(T('Delete the save?'), T('"{0}" ({1}) goes to the trash; you can restore it at the bottom of the Saves page.', k.name, k.pilot), { ok: T('Delete'), danger: true }))
        act(() => api('/api/saves/delete', { id: k.id }), T('Moved to the trash.')).then(renderSaves);
    } },
  ].filter(Boolean));
}
const statusBadges = k => [k.in_use ? badge(T('IN GAME'), 'ok') : null, k.draft ? badge(T('UNSAVED CHANGES'), 'warn') : null,
  k.corrupt ? badge(T('CORRUPT'), 'err') : null, k.admin ? badge(T('ADMIN'), 'info') : null];

// active save: wide scene (ship, company portrait, level, wallet, actions)
function saveScene(k) {
  const f = companyLower(k.company);
  const currency = (name, n, tag) => h('div', { class: 'se-currency-card' }, art('source_' + name, 'se-currency-icon'), h('div', null, h('span', null, tag), h('b', null, fmtN(n))));
  const meta = (iconEl, tag, value) => h('div', { class: 'se-meta' }, icon(iconEl), h('span', null, tag), h('b', null, value));
  return h('div', { class: 'card se-scene f-' + f },
    h('div', { class: 'se-scene-ship' }, shipImage(k.ship_appearance, 250, f),
      h('div', { class: 'se-scene-ship-name' }, k.ship_appearance ? itemName(k.ship_appearance) : k.ship)),
    h('div', { class: 'se-scene-body' },
      h('div', { class: 'row wrap', style: { gap: '8px' } }, badge(T('ACTIVE SAVE'), 'info'), ...statusBadges(k)),
      h('div', { class: 'se-scene-head' }, portrait(k.company),
        h('div', { style: { minWidth: 0 } }, h('h2', { class: 'se-scene-name' }, k.name),
          h('div', { class: 'se-pilot' }, h('b', null, k.pilot), k.clan ? h('span', { class: 'se-clan' }, '[' + k.clan + ']') : null,
            badge(k.company || '?', firmaCls(k.company)), k.premium ? badge('Premium', 'orange') : null))),
      h('div', { class: 'se-lv' }, h('div', { class: 'se-lv-num' }, h('small', null, T('Level')), h('b', null, k.level ?? '?')),
        h('div', { class: 'grow' }, h('div', { class: 'row between small muted' }, h('span', null, T('Experience')),
          h('span', { class: 'mono' }, k.next_level ? fmtShort(k.ep) + ' / ' + fmtShort(k.next_level) + ' EP' : fmtShort(k.ep) + ' EP')),
          epBar(k.ep, k.level_base, k.next_level))),
      h('div', { class: 'se-currencies' }, currency('credits', k.credits, T('Credits')), currency('uridium', k.uridium, T('Uridium')), currency('honor', k.honor, T('Honor'))),
      h('div', { class: 'se-metas' }, meta('map', T('Map'), k.map), meta('ship', T('Ship'), T('{0} ships', k.ship_count)),
        meta('drone', T('Drones'), k.drone_count), meta('paw', 'P.E.T.', k.pet || '—'), meta('clock', T('Play time'), fmtDur(k.play_sec)),
        meta('calendar', T('Last played'), fmtWhen(k.last_played || k.last_save))),
      k.not_ ? h('div', { class: 'note' }, k.not_) : null,
      h('div', { class: 'row wrap se-action' },
        btn(T('Play'), () => { go('play'); act(() => api('/api/play', {})); }, 'orange', 'play', { disabled: k.in_use }),
        btn(T('Character editor'), () => seOpen(k), 'primary', 'edit'),
        btn(T('Backups ({0})', k.backup_count), () => backupsModal(k.id), '', 'clock'),
        h('span', { class: 'spacer' }),
        btn('', ev => saveMenu(k, ev), 'ghost icon', 'more', { title: T('More') }))));
}

function saveCard(k) {
  const f = companyLower(k.company);
  return h('div', { class: 'card se-card-save f-' + f },
    h('div', { class: 'se-card-top' },
      h('div', { class: 'se-card-ship' }, shipImage(k.ship_appearance, 96, f)),
      h('div', { class: 'grow', style: { minWidth: 0 } },
        h('div', { class: 'row', style: { gap: '6px', minWidth: 0 } }, h('span', { class: 'se-card-name', title: k.name }, k.name)),
        h('div', { class: 'se-pilot small' }, h('b', null, k.pilot), k.clan ? h('span', { class: 'se-clan' }, '[' + k.clan + ']') : null, badge(k.company || '?', firmaCls(k.company))),
        h('div', { class: 'row', style: { gap: '8px', marginTop: '6px' } }, h('span', { class: 'se-lv-mini' }, T('Lv {0}', k.level ?? '?')),
          h('div', { class: 'grow' }, epBar(k.ep, k.level_base, k.next_level, 'ince')))),
      btn('', ev => saveMenu(k, ev), 'ghost icon sm', 'more', { title: T('More') })),
    h('div', { class: 'row wrap', style: { gap: '6px' } }, ...statusBadges(k)),
    h('div', { class: 'se-card-currencies' },
      h('span', null, art('source_credits', 'se-currency-icon sm'), fmtShort(k.credits)), h('span', null, art('source_uridium', 'se-currency-icon sm'), fmtShort(k.uridium)),
      h('span', null, icon('ship'), k.ship_appearance ? itemName(k.ship_appearance) : k.ship), h('span', null, icon('clock'), fmtWhen(k.last_played || k.last_save))),
    k.not_ ? h('div', { class: 'note' }, k.not_) : null,
    h('div', { class: 'row wrap', style: { gap: '6px', marginTop: 'auto' } },
      btn(T('Make active'), () => act(() => api('/api/saves/active', { id: k.id }), T('Active save: {0}', k.name)).then(() => { renderSaves(); poll(); }), 'primary sm', 'check'),
      btn(T('Editor'), () => seOpen(k), 'sm', 'edit'),
      btn(T('Backups'), () => backupsModal(k.id), 'sm ghost', 'clock')));
}

function trash(entries) {
  if (!entries.length) return null;
  const d = h('details', { class: 'card se-trash', open: KL.trash, ontoggle: e => { KL.trash = e.target.open; } },
    h('summary', null, icon('trash'), T('Deleted ({0})', entries.length), h('span', { class: 'small muted' }, T('Deleted saves wait here; you can restore them or delete them permanently.'))),
    h('table', { class: 'table' }, h('thead', null, h('tr', null, h('th', null, T('Save file')), h('th', null, T('Pilot')), h('th', null, T('Deleted')), h('th'))),
      h('tbody', null, entries.map(x => h('tr', null, h('td', null, x.name), h('td', null, `${x.pilot} · ${lvl(x.level)}`), h('td', { class: 'muted' }, fmtWhen(x.deletion)),
        h('td', { class: 'num' }, h('div', { class: 'actions', style: { justifyContent: 'flex-end' } },
          btn(T('Restore'), () => act(() => api('/api/saves/undo', { file: x.file }), T('Save restored.')).then(renderSaves), 'sm', 'undo'),
          btn(T('Delete permanently'), async () => {
            if (await confirmBox(T('Delete permanently?'), T('The save "{0}" and its backups are deleted from disk. This cannot be undone.', x.name), { ok: T('Delete permanently'), danger: true }))
              act(() => api('/api/saves/empty_trash', { file: x.file }), T('Deleted permanently.')).then(renderSaves);
          }, 'danger sm', 'trash'))))))),
    entries.length > 1 ? h('div', { class: 'row', style: { marginTop: '12px', justifyContent: 'flex-end' } },
      btn(T('Empty the trash'), async () => {
        if (await confirmBox(T('Empty the trash?'), T('{0} saves will be deleted permanently.', entries.length), { ok: T('Empty'), danger: true }))
          act(() => api('/api/saves/empty_trash', {}), T('Trash emptied.')).then(renderSaves);
      }, 'danger sm', 'trash')) : null);
  return d;
}

// ================================================================== CHARACTER EDITOR
const SE = { slot: null, name: '', v: null, tab: 'pilot', ship: null, config: null, busy: false, catalog: null, search: '', ammoFilled: false, invKind: 'all', resourceSearch: '',
  sel: new Set(), selMode: false, invGroup: true, invSort: 'name', invEquipped: false, invFilter: 'all', skSel: new Set(), drag: null };
const SE_TABS = [
  ['pilot', N('Pilot'), 'user', 'pilotSheet_normal'], ['hangar', N('Hangar'), 'hangar', 'hangar_normal'], ['drones', N('Drones'), 'drone', null],
  ['pet', 'P.E.T.', 'paw', 'pet_normal'], ['inventory', N('Inventory'), 'box', 'assembly_normal'], ['ammunition', N('Ammunition'), 'ammo', null],
  ['sources', N('Resources'), 'gem', 'refinement_normal'], ['boosters', N('Boosters'), 'zap', 'booster_normal'], ['skylab', N('Skylab'), 'lab', 'skylab_normal'],
  ['maintenance', N('Maintenance'), 'wrench', 'settings_normal'], ['stats', N('Statistics'), 'star', null],
];
const SE_CATEGORY = { all: N('All'), ship: N('Ships'), design: N('Ship designs'), laser: N('Lasers'), rocket_launcher: N('Rocket launchers'), generator: N('Generators'),
  extras: N('Extras and CPUs'), module: N('Modules and cores'), heavy: N('Heavy weapons'), drone: N('Drones and formations'), pet: 'P.E.T.', ammunition: N('Ammunition'),
  booster: N('Boosters'), source: N('Resources'), package: N('Packages'), other: N('More') };
const SE_CATEGORY_ICON = { all: 'layers', ship: 'ship', design: 'wand', laser: 'zap', rocket_launcher: 'target', generator: 'shield', extras: 'cpu', module: 'layers', heavy: 'crosshair',
  drone: 'drone', pet: 'paw', ammunition: 'ammo', booster: 'zap', source: 'gem', package: 'gift', other: 'box' };
const SE_AMMO = [['laser', N('Laser ammo')], ['rocket', N('Rockets')], ['rocket_launcher', N('Rocket launcher ammo')], ['mine', N('Mines')], ['special', N('Special ammo')], ['other', N('More')]];
const SE_RESET = [['hints', N('Show tips again (closed and already shown ones, event notices)')],
  ['ui', N('Reset menu bars and window positions')], ['game_settings', N("Reset the game's Settings window (graphics, sound, gameplay)")],
  ['active_quests', N('Drop accepted missions (finished ones stay)')], ['history', N('Clear the logbook and account history')]];
const SE_FIELD = { name: N('Pilot name'), company: N('Company'), level: N('Level'), ep: N('Experience (EP)'), credits: N('Credits'), uridium: N('Uridium'), honor: N('Honor'),
  premium: 'Premium', active_ship: N('Active ship'), map: N('Map'), hp: N('Ship hit points'), stats: N('Statistics (parts changed)'),
  skylab: N('Skylab modules (changed)'), loadout: N('Loadouts') };

function seOpen(k) {
  Object.assign(SE, { slot: k.id, name: k.name, v: null, tab: 'pilot', ship: null, config: null, skSel: new Set() });
  $('#content').scrollTop = 0;
  renderEditor();
}
function seClose() { SE.slot = null; SE.v = null; renderSaves(); }

async function renderEditor() {
  await loadGameImages();
  if (!GI.index) return seLock();
  if (!SE.v) {
    const v = await act(() => api('/api/editor?id=' + encodeURIComponent(SE.slot)));
    if (!v) { SE.slot = null; return renderSaves(); }
    if (S.page !== 'saves' || !SE.slot) return;
    SE.v = v;
    if (v.discarded) toast(T('The save changed after it was opened in the editor (the game was played or a backup restored): the old draft was discarded.'), 'info', 7000);
  }
  seRender();
}

// no game images (the game is not installed or was never opened with BepInEx): the editor can only show items clearly with the game's icons and
// names; the library (save cards) works without images too
function seLock() {
  if (S.page !== 'saves' || !SE.slot) return;
  $('#content').replaceChildren(h('div', { class: 'stack ke-editor' },
    h('div', { class: 'card se-bar' }, btn(T('Saves'), seClose, 'ghost', 'arrowL'),
      h('div', { class: 'se-bar-name' }, h('b', null, SE.name || SE.slot), h('div', { class: 'small muted' }, T('Character editor')))),
    h('div', { class: 'card empty se-lock' }, art('drone_lock'), h('h3', null, T("The game's images aren't ready yet")),
      h('p', null, T("The character editor shows items with the game's own icons, names and descriptions. They are made once from the installed game (about a minute, with the game closed); then the editor opens.")),
      h('div', { class: 'row', style: { justifyContent: 'center', gap: '8px' } }, imagesButton('primary'),
        btn(T('Client page'), () => go('client'), 'ghost', 'monitor'), btn(T('Try again'), () => renderEditor(), '', 'refresh')))));
}

// apply the actions to the draft (save_editor.OPS); on success the new view is drawn -> was it successful
async function seApply(...ops) {
  if (!SE.v || SE.v.read_only || SE.busy) return false;
  SE.busy = true; document.body.classList.add('se-busy');
  const v = await act(() => api('/api/editor/apply', { id: SE.slot, ops }));
  SE.busy = false; document.body.classList.remove('se-busy');
  if (v && SE.slot) {
    SE.v = v; seRender();
    seNotes(v.notes);
    if (!v.discarded) return true;
    toast(T('The save changed after it was opened in the editor (the game was played or a backup restored): the old draft was discarded.'), 'info', 7000);
  }
  return false;
}

// what a batch operation did (save_editor.NOTES): copies of an item, identical items, copy of a ship's setup
function seNotes(notes) {
  for (const n of notes || []) {
    if (n.kind === 'duplicate') toast(!n.made ? T('No free slot: no copy was made.') : n.fitted ? T('{0} copies made, {1} equipped.', n.made, n.fitted)
      : T('{0} copies added to the inventory.', n.made), n.made ? 'ok' : 'info');
    else if (n.kind === 'match') toast(T('{0} identical items updated.', n.count), 'ok');
    else if (n.kind === 'copy_config') toast(T('{0} items copied.', n.copied) + (n.skipped ? ' ' + T('{0} left out: no slot for them, or not compatible with this ship.', n.skipped) : ''),
      n.skipped ? 'info' : 'ok', 7000);
    else if (n.kind === 'equip_many') toast(T('{0} items equipped.', n.done) + (n.skipped ? ' ' + T('{0} left in the inventory: no free slot, or equipped on another ship.', n.skipped) : '')
      + (n.adapted ? ' ' + T('{0} modules and {1} cores adapted to the ship.', n.module || 0, n.qfc || 0) : ''),
      n.done ? (n.skipped ? 'info' : 'ok') : 'info', n.skipped ? 7000 : 4200);
    else if (n.kind === 'adapt') toast(T('Adapted to the ship: {0} modules and {1} cores.', n.module, n.qfc), 'info');
    else if (n.kind === 'rng_many') toast(T('{0} items updated.', n.done) + (n.skipped ? ' ' + T('{0} skipped: their kind does not take these values.', n.skipped) : ''),
      n.done ? (n.skipped ? 'info' : 'ok') : 'info', n.skipped ? 7000 : 4200);
    else if (n.kind === 'skylab_fix') toast(n.energy ? T('Station rules fixed.') : T('Base and Xeno modules fixed; some modules were switched off because energy was still short.'),
      n.energy ? 'ok' : 'info');
    else if (n.kind === 'loadout') {
      if (n.action === 'save') toast(T('Preset saved: {0}', n.name), 'ok');
      else if (n.action === 'delete') toast(T('Preset deleted.'), 'ok');
      else if (n.action === 'apply') toast(T('{0}: {1} items placed ({2} new copies, {3} skipped).', n.name, n.placed, n.created, n.skipped),
        n.skipped ? 'info' : 'ok', n.skipped ? 7000 : 4200);
    }
    else if (n.kind === 'unequip_many') toast(T('{0} items unequipped.', n.done), 'ok');
    else if (n.kind === 'remove') toast(T('{0} items deleted.', n.count), n.count ? 'ok' : 'info');
    else if (n.kind === 'replace') toast(T('{0} items replaced.', n.count) + (n.refused ? ' ' + T("{0} couldn't be equipped in their old place: they are in the inventory.", n.refused) : ''),
      n.refused ? 'info' : 'ok', 7000);
    else if (n.kind === 'design_all') toast(T('{0} of {1} drones done.', n.done, n.drones) + (n.made ? ' ' + T('{0} added from the catalog.', n.made) : ''), n.done ? 'ok' : 'info');
    else if (n.kind === 'level_many') toast(T('{0} items changed.', n.count), n.count ? 'ok' : 'info');
    else if (n.kind === 'convert_points') toast(T('{0} pilot points converted.', n.done), 'ok');
  }
}

// Search box: the editor (all tabs and item tiles) is rebuilt when typing pauses, not on every key; the cursor stays in place
function seSearch(e, assign) {
  assign(e.target.value); clearTimeout(SE.searchTimer);
  SE.searchTimer = setTimeout(() => {
    if (!e.target.isConnected) return;          // meanwhile the page or tab changed
    const pos = e.target.selectionStart; seRender();
    const new_ = $('.se-main .game-search'); if (new_) { new_.focus(); new_.setSelectionRange(pos, pos); }
  }, 150);
}
function seRender() {
  if (S.page !== 'saves' || !SE.slot || !SE.v) return;
  const v = SE.v, c = $('#content'), sc = c.scrollTop;
  const tab = SE_TABS.find(s => s[0] === SE.tab) || SE_TABS[0];
  seSelIndex(v);
  c.replaceChildren(h('div', { class: 'stack ke-editor' }, seBar(v),
    v.read_only ? h('div', { class: 'alert warning' }, icon('lock'), h('div', null, h('b', null, T('The save is in the game right now: view only.')), ' ',
      T('Close the game and the server to make changes. While the game is running, use the in-game Hangar and Shop pages for equipment and purchases.'))) : null,
    h('div', { class: 'se-layout' },
      h('aside', { class: 'se-side' }, seIdentity(v), seMenu(v)),
      h('div', { class: 'se-main' }, h('div', { class: 'se-main-head' }, seTabIcon(tab, 30), h('div', null, h('h2', null, T(tab[1])), h('div', { class: 'small muted' }, seTabDescription(tab[0])))),
        SE_RENDER[tab[0]](v))), seSelBar(v)));
  c.scrollTop = sc;
}

// tab icon: the panel's image (images/ke_<tab>.webp, Orders.md OP-013: delivered ones go to SE_IMAGE), otherwise the game's menu sprite, otherwise a line icon
const SE_IMAGE = new Set(['pilot', 'hangar', 'drones', 'pet', 'inventory', 'ammunition', 'sources', 'boosters', 'maintenance']);
const seTabIcon = (s, size) => SE_IMAGE.has(s[0]) ? h('span', { class: 'se-tab-icon image' }, art('ke_' + s[0], 'se-tab-art'))
  : s[3] && GI.index?.sprite[s[3]] ? h('span', { class: 'se-tab-icon game' }, sprite(s[3], size)) : h('span', { class: 'se-tab-icon' }, icon(s[2]));
const seTabDescription = id => T({ pilot: N('Name, company, level, experience, honor and wallet.'), hangar: N('Ships, two configs, designs and slots: click to equip or unequip.'),
  drones: N('Drones, their levels, upgrades and equipment.'), pet: N('P.E.T.: level, fuel, open slots and equipment.'),
  inventory: N('Unequipped items: equip them, change their level or delete them.'), ammunition: N('Laser ammo, rockets, mines and special ammo.'),
  sources: N('Ores in the cargo and collectible resources.'), boosters: N('Timed bonuses and their remaining time.'),
  skylab: N('Station modules: levels, on/off state, storage and production, edited freely on the draft.'),
  maintenance: N('Repair, home station, key bindings and state resets.'),
  stats: N('Rank point breakdown, destroyed aliens and players, deaths, gate times.') }[id]);

function seBar(v) {
  const f = v.diff || { number: 0 }, ro = v.read_only;
  return h('div', { class: 'card se-bar' },
    btn(T('Saves'), seClose, 'ghost', 'arrowL'),
    h('div', { class: 'se-bar-name' }, h('b', null, SE.name || SE.slot), h('div', { class: 'small muted' }, T('Character editor'))),
    h('span', { class: 'spacer' }),
    ro ? badge(T('Read-only'), 'warn')
      : f.number ? h('button', { class: 'se-change exists', type: 'button', onclick: seChanges, title: T('View changes') }, h('span', { class: 'se-pulse' }), T('{0} unsaved changes', f.number), icon('chevR'))
        : h('span', { class: 'se-change' }, icon('check'), T('Same as the save')),
    ro ? null : btn('', seGlobalSearch, 'ghost icon', 'search', { title: T('Search everything (Ctrl+K)') }),
    ro ? null : btn('', seUndo, 'ghost icon', 'undo', { disabled: !v.undo, title: T('Undo (Ctrl+Z)') }),
    ro ? null : btn('', seRedo, 'ghost icon', 'redo', { disabled: !v.redo, title: T('Redo (Ctrl+Y)') }),
    ro ? null : btn(T('Cancel'), seCancel, 'ghost', 'undo', { disabled: !f.number }),
    ro ? null : btn(T('Save'), seSave, 'primary', 'save', { disabled: !f.number }));
}

function seIdentity(v) {
  const p = v.pilot, d = v.state, g = v.ships.find(x => x.active) || v.ships[0], f = companyLower(p.company);
  const sell = (name, n, tag) => h('div', { class: 'se-wallet-row' }, art('source_' + name, 'se-currency-icon'), h('span', null, tag), h('b', null, fmtN(n)));
  const value = (sp, iconEl, n, m) => h('div', { class: 'se-value', title: m != null ? fmtN(n) + ' / ' + fmtN(m) : fmtN(n) }, spr(sp, 20, iconEl), h('b', null, fmtShort(n)));
  return h('div', { class: 'card se-identity f-' + f },
    h('div', { class: 'se-identity-scene' }, h('div', { class: 'se-ring' }), shipImage(g.appearance, 170, f)),
    h('div', { class: 'se-identity-head' }, portrait(p.company, 'se-portrait lowercase', 84),
      h('div', { style: { minWidth: 0 } }, h('div', { class: 'se-identity-name' }, p.name), h('div', { class: 'se-pilot small' }, p.clan ? h('span', { class: 'se-clan' }, '[' + p.clan + ']') : null,
        badge(COMPANY_TAG[p.company] || '?', firmaCls(COMPANY_TAG[p.company])), p.premium ? badge('Premium', 'orange') : null))),
    h('div', { class: 'se-lv sm' }, h('div', { class: 'se-lv-num' }, h('small', null, T('Lv')), h('b', null, p.level)),
      h('div', { class: 'grow' }, h('div', { class: 'row between small muted' }, h('span', null, itemName(g.lootId)), h('span', { class: 'mono' }, fmtShort(p.ep) + ' EP')),
        epBar(p.ep, p.level_base, p.next_level))),
    h('div', { class: 'se-wallet' }, sell('credits', p.credits, T('Credits')), sell('uridium', p.uridium, T('Uridium')), sell('honor', p.honor, T('Honor'))),
    h('div', { class: 'se-values' }, value('hitpoints_100x100', 'heart', d.hp, d.max_hp), value('shield_100x100', 'shield', d.shield, d.shield_max),
      value('speed_100x100', 'gauge', g.value.speed), value('damage_laser_100x100', 'zap', g.value.damage)));
}

function seMenu(v) {
  const n = { hangar: v.ships.length, drones: v.drones.length, inventory: v.inventory.filter(e => !seIsEquipped(e)).length, boosters: v.boosters.length,
    sources: v.sources.length + v.ores.filter(c => c[2]).length, ammunition: v.ammunition.filter(c => c[1]).length };
  return h('nav', { class: 'card se-menu' }, SE_TABS.map(s => h('button', { class: s[0] === SE.tab ? 'on' : '', type: 'button',
    onclick: () => { if (SE.tab !== s[0]) { SE.tab = s[0]; seSelClear(); $('#content').scrollTop = 0; seRender(); } } },
  seTabIcon(s, 20), h('span', null, T(s[1])), n[s[0]] ? h('span', { class: 'se-count' }, fmtN(n[s[0]])) : s[0] === 'pet' && !v.pet ? h('span', { class: 'se-count none' }, '—') : null)));
}

// ---- shared parts
const seCard = (title, iconEl, ...body) => h('div', { class: 'card se-card' }, title ? h('h2', null, icon(iconEl), title) : null, ...body);
function numberBox(value, update, { min = 0, max = null, cls = '' } = {}) {
  return h('input', { class: 'input num ' + cls, type: 'number', min, max, step: 1, value: value, disabled: SE.v.read_only,
    onchange: e => { const n = Math.round(+e.target.value); if (!Number.isFinite(n)) { e.target.value = value; return; }
      const x = Math.max(min, max != null ? Math.min(max, n) : n); if (x !== value) update(x); else e.target.value = value; },
    onkeydown: e => { if (e.key === 'Enter') e.target.blur(); } });
}
// slider: the track fills up to the handle (panel.css input[type=range] --p; min and max must be given before value)
function slider(props, cls = '') {
  const el = h('input', Object.assign({ type: 'range', class: 'se-range ' + cls }, props));
  const filler = () => el.style.setProperty('--p', (el.value - el.min) / Math.max(1e-9, el.max - el.min) * 100 + '%');
  el.addEventListener('input', filler);
  filler();
  return el;
}
// small plus/minus box: [−] n / max [+]
function stepBox(n, maximum, update, { min = 0 } = {}) {
  const ro = SE.v.read_only;
  return h('div', { class: 'se-stepper' }, h('button', { type: 'button', disabled: ro || n <= min, onclick: () => update(n - 1) }, icon('minus')),
    h('span', null, h('b', null, n), maximum != null ? ' / ' + maximum : ''), h('button', { type: 'button', disabled: ro || (maximum != null && n >= maximum), onclick: () => update(n + 1) }, icon('plus')));
}
function seShip(v) {
  let g = v.ships.find(x => x.id === SE.ship);
  if (!g) { g = v.ships.find(x => x.active) || v.ships[0]; SE.ship = g.id; }
  if (!g.configs[SE.config]) SE.config = g.active_config;
  return g;
}
// ship and config selection (Drones and P.E.T. equipment also live in the ship's config)
function shipPicker(v, g) {
  return h('div', { class: 'row wrap se-picker' }, h('span', { class: 'lbl' }, T('Ship')),
    h('select', { class: 'input', onchange: e => { SE.ship = e.target.value; SE.config = null; seRender(); } },
      v.ships.map(x => h('option', { value: x.id, selected: x.id === g.id }, itemName(x.lootId) + (x.active ? ' · ' + T('active') : '')))),
    h('div', { class: 'seg' }, Object.keys(g.configs).map(c => h('button', { class: c === SE.config ? 'on info' : '', onclick: () => { SE.config = c; seRender(); } },
      T('Config {0}', c), c === g.active_config ? ' •' : ''))));
}
const moveOp = (id, direction, tgt, adapt) => ({ operation: 'carry', direction, target: tgt.target, ship: SE.ship, config: +SE.config,
  drone: tgt.drone || 0, set: tgt.set || '', item: id, ...(adapt ? { adapt: true } : {}) });
const equipTarget = (tgt, adapt) => ({ target: tgt.target, ship: SE.ship, config: +SE.config, drone: tgt.drone || 0,
  set: tgt.set || '', ...(adapt ? { adapt: true } : {}) });

// drag and drop: an inventory tile or a fitted item can be dropped on a slot (or an empty slot) and a fitted item on the inventory.
// The drops use the same game operations as the menus, so the rules, adaptation and the draft stay the same.
const sePlaceOf = tgt => ({ ship: SE.ship, config: +SE.config, target: tgt.target, drone: tgt.drone || 0, set: tgt.set || '', slot: tgt.slot || '' });
function seDragStart(ev, id, place) {
  if (SE.v.read_only) return ev.preventDefault();
  SE.drag = { id: +id, place: place || null };
  try { ev.dataTransfer.setData('text/plain', String(id)); ev.dataTransfer.effectAllowed = 'move'; } catch (e) { /* older browsers */ }
}
function seDragEnd() { SE.drag = null; }
const seDragOver = ev => { if (SE.drag) { ev.preventDefault(); ev.currentTarget.classList.add('drop'); } };
const seDragLeave = ev => ev.currentTarget.classList.remove('drop');
async function seDropSlot(ev, tgt, occupied) {
  ev.preventDefault(); ev.stopPropagation(); ev.currentTarget.classList.remove('drop');
  const d = SE.drag; SE.drag = null;
  if (!d || SE.v.read_only || (occupied && +occupied === d.id)) return;
  const e = SE.idx.get(d.id); if (!e) return;
  const slotOK = tgt.target === 'ship' ? !tgt.slot || e.slot === tgt.slot
    : tgt.target === 'drone' ? (SE_DESIGN_SLOTS.includes(tgt.slot) ? e.slot === tgt.slot : !SE_DESIGN_SLOTS.includes(e.slot))
      : tgt.target === 'pet' ? (tgt.slot === 'heat' ? e.heat : e.pet_slot === tgt.slot) : true;
  if (!slotOK) return toast(T('This item goes in another slot.'), 'err');
  const g = seShip(SE.v);
  if (!await seAskAdapt([e], g)) return;
  const ops = [];
  if (occupied) ops.push({ operation: 'carry', direction: 'kick', ...sePlaceOf(tgt), item: occupied });
  if (d.place && !(d.place.ship === SE.ship && +d.place.config === +SE.config && d.place.target === tgt.target
      && (+d.place.drone || 0) === (+tgt.drone || 0) && (d.place.set || '') === (tgt.set || '') && (d.place.slot || '') === (tgt.slot || '')))
    ops.push({ operation: 'carry', direction: 'kick', ...d.place, item: d.id });
  ops.push(moveOp(d.id, 'equip', tgt, !!seAdaptKind(e, g.lootId)));
  seApply(...ops);
}
function seDropInventory(ev) {
  ev.preventDefault(); ev.stopPropagation(); if (ev.currentTarget.classList) ev.currentTarget.classList.remove('drop');
  const d = SE.drag; SE.drag = null;
  if (!d || !d.place || SE.v.read_only) return;
  seApply({ operation: 'carry', direction: 'kick', ...d.place, item: d.id });
}
// equipment and ships: an unstable module lists the ships it works on, a Quantum Fluid Core is bound to one ship. Before equipping on a ship
// that does not accept the item, ask once and let save_editor._adapt add the ship (module) or bind the core to it (and take it off the others).
function seAdaptKind(e, shipLoot) {
  if (!shipLoot || !e.rng) return null;
  if (e.rng.type === 'module') return (e.rng.ships || []).includes(shipLoot) ? null : 'module';
  if (e.rng.type === 'qfc') return e.rng.ship === shipLoot ? null : 'qfc';
  return null;
}
async function seAskAdapt(es, g) {
  if (!g) return true;
  const mods = es.filter(e => seAdaptKind(e, g.lootId) === 'module'), qfcs = es.filter(e => seAdaptKind(e, g.lootId) === 'qfc');
  if (!mods.length && !qfcs.length) return true;
  const parts = [];
  if (mods.length) parts.push(T('{0} module(s) will accept {1}.', mods.length, itemName(g.lootId)));
  if (qfcs.length) parts.push(T('{0} Quantum Fluid Core(s) will be bound to {1}; they are taken off the other ships.', qfcs.length, itemName(g.lootId)));
  return await confirmBox(T('Adapt to {0}?', itemName(g.lootId)), parts.join(' '), { ok: T('Adapt and equip') });
}
const lvlBadge = e => [e.upgrade ? h('span', { class: 'se-badge-lv' }, '+' + e.upgrade) : null, e.level ? h('span', { class: 'se-badge-lv left' }, T('Lv {0}', e.level)) : null];

// button with an item icon: the tooltip reads the example's info (upgrade, random attributes, CPU allowance) from the button's _item
function seItemButton(props, e, ...kids) {
  const b = h('button', props, ...kids);
  b._item = SE.v.rights[e.lootId] ? Object.assign({}, e, { right: SE.v.rights[e.lootId] }) : e;
  return b;
}
const seIsEditable = e => !!(e.maximum || e.level || e.rng || SE.v.rights[e.lootId]);
function seCell(e, tgt) {
  const on = SE.sel.has(e.id);
  return seItemButton({ class: 'se-cell full' + (on ? ' picked' : ''), type: 'button', draggable: !SE.v.read_only,
    ondragstart: ev => seDragStart(ev, e.id, sePlaceOf(tgt)), ondragend: seDragEnd,
    ondragover: seDragOver, ondragleave: seDragLeave, ondrop: ev => seDropSlot(ev, tgt, e.id),
    onclick: ev => { if (SE.v.read_only) return; if (SE.selMode) return seSelToggle([e.id]); seItemMenu(ev.currentTarget, e, tgt); } }, e,
  itemIcon(e.lootId, 44), ...lvlBadge(e), on ? h('span', { class: 'se-tick' }, icon('check')) : null);
}
const seEmptyCell = (tgt, iconEl = 'plus', title = T('Empty slot: equip')) => h('button', { class: 'se-cell vacant', type: 'button', title: title, disabled: SE.v.read_only,
  ondragover: seDragOver, ondragleave: seDragLeave, ondrop: ev => seDropSlot(ev, tgt),
  onclick: () => sePickEquip(tgt) }, icon(iconEl));
function seSlotBox(name, c, tgt, extra) {
  const ids = c.items.map(e => e.id), all = ids.length && ids.every(i => SE.sel.has(i));
  // the slot's own buttons: in selection mode select all its items, otherwise take them all off (this config only)
  const own = SE.v.read_only || !ids.length ? null : SE.selMode
    ? h('button', { class: 'se-slot-tool' + (all ? ' on' : ''), type: 'button', title: all ? T('Deselect this slot') : T('Select this slot'), onclick: () => seSelToggle(ids) }, icon('check'))
    : h('button', { class: 'se-slot-tool', type: 'button', title: T('Unequip everything in this slot'),
      onclick: () => seApply({ operation: 'unequip_many', items: ids, ship: SE.ship, config: +SE.config }) }, icon('download'));
  extra = [extra, own];
  return h('div', { class: 'se-slot' + (c.items.length >= c.capacity && c.capacity ? ' filled' : '') },
    h('div', { class: 'se-slot-head' }, h('b', null, name), h('span', { class: 'row', style: { gap: '6px' } }, extra, h('span', { class: 'mono' }, c.items.length + ' / ' + c.capacity))),
    h('div', { class: 'se-cells' }, c.items.map(e => seCell(e, tgt)), Array.from({ length: Math.max(0, c.capacity - c.items.length) }, () => seEmptyCell(tgt))));
}
function seItemMenu(anchor, e, tgt) {
  popMenu(anchor, [
    { label: T('Unequip (to inventory)'), ic: 'download', fn: () => seApply(moveOp(e.id, 'kick', tgt)) },
    seIsEditable(e) ? { label: T('Edit…'), ic: 'edit', fn: () => seEdit(e) } : null,
    { label: T('Duplicate…'), ic: 'copy', fn: () => seDuplicate(e, tgt) },
    { label: T('Fill the free slots with copies'), ic: 'wand', fn: async () => {
      const g = seShip(SE.v);
      if (await seAskAdapt([e], g)) seApply({ operation: 'duplicate', item: e.id, fill: true, equip: equipTarget(tgt, !!seAdaptKind(e, g.lootId)) });
    } },
    { label: T('Replace…'), ic: 'refresh', fn: () => seReplace([e]) },
    { label: T('Select several…'), ic: 'check', fn: () => { SE.selMode = true; seSelToggle([e.id]); } },
    '-',
    { label: T('Unequip and delete'), ic: 'trash', danger: true, fn: () => seApply(moveOp(e.id, 'kick', tgt), { operation: 'delete', items: [e.id] }) },
  ].filter(Boolean));
}

// copies of an item, identical to it (level, upgrade, random attributes); from a slot they can be equipped next to it (on drones: the next drones too)
function seDuplicate(e, tgt) {
  const count = h('input', { class: 'input num', type: 'number', min: 1, max: 500, value: 1 });
  const equip = tgt ? h('input', { type: 'checkbox', checked: true }) : null;
  const m = modal({ title: T('Duplicate item'), sub: itemName(e.lootId),
    body: [h('div', { class: 'se-edit-head' }, itemIcon(e.lootId, 56), h('div', { class: 'small muted' }, T('The copies are identical: same level, upgrade and attributes.'))),
      field(T('Number of copies'), count),
      equip ? h('label', { class: 'row small', style: { gap: '8px', marginTop: '10px' } }, equip, T('Equip the copies in the free slots (the rest go to the inventory)')) : null],
    foot: [btn(T('Cancel'), () => m.close(), 'ghost'), btn(T('Duplicate'), async () => {
      const n = Math.max(1, Math.min(500, Math.round(+count.value) || 1)), g = seShip(SE.v);
      if (equip && equip.checked && !await seAskAdapt([e], g)) return;
      m.close();
      seApply({ operation: 'duplicate', item: e.id, count: n, equip: equip && equip.checked ? equipTarget(tgt, !!seAdaptKind(e, g.lootId)) : undefined });
    }, 'primary', 'copy')] });
}

// ---- item editing: upgrade level (Assembly), the level of the P.E.T. gear/protocol, the CPU's allowance and random attributes
// (unstable module: attributes fraction, ships, re-roll allowance; particle weapon: attributes percent, allowance, the cannon's star; QFC: linked
// ship, level, attributes percent). The game's range is written as a hint; the value is free. All in a single action list to the draft.
function seEdit(e) {
  const v = SE.v, pool = v.pools[e.lootId], r = e.rng || {}, right = v.rights[e.lootId], fraction = pool?.unit === 'fraction';
  const st = { upgrade: e.upgrade || 0, level: e.level, cpu: right ? right[0] : null, attribute: (r.attribute || []).map(([a, x]) => [a, fraction ? x * 100 : x]),
    ships: [...(r.ships || [])], ship: r.ship || v.ships.find(g => g.active)?.lootId, qlevel: r.level || 1, right: r.right ?? pool?.right, star: r.star || 0 };
  const sections = [], sortedShips = () => [...v.all_ships].sort((a, b) => itemName(a).localeCompare(itemName(b)));
  const title = (t, extra) => h('div', { class: 'row between' }, h('div', { class: 'lbl' }, t), extra ? h('span', { class: 'small dim' }, extra) : null);
  if (e.maximum) {
    const out = h('b', { class: 'se-lv-value' }, '+' + st.upgrade);
    sections.push(h('div', { class: 'se-edit' }, title(T('Upgrade level')), h('div', { class: 'se-lv-pick' }, out,
      h('div', { class: 'grow' }, slider({ min: 0, max: e.maximum, value: st.upgrade, oninput: x => { st.upgrade = +x.target.value; out.textContent = '+' + st.upgrade; } }),
        h('div', { class: 'row between small dim' }, h('span', null, '0'), h('span', null, '+' + e.maximum))))));
  }
  if (e.level) {
    const seg = h('div', { class: 'seg' });
    const render = () => seg.replaceChildren(...[1, 2, 3, 4].map(n => h('button', { class: n === st.level ? 'on info' : '', onclick: () => { st.level = n; render(); } }, T('Lv {0}', n))));
    render();
    sections.push(h('div', { class: 'se-edit' }, title(T('P.E.T. level')), seg));
  }
  if (right) sections.push(h('div', { class: 'se-edit' }, title(T('Charges left'), T('One refill gives {0} charges; charges are shared by every copy of this item.', fmtN(right[1]))),
    h('input', { class: 'input num', type: 'number', min: 0, value: st.cpu, oninput: x => { st.cpu = Math.max(0, Math.round(+x.target.value) || 0); } })));
  if (pool) {
    const lines = h('div', { class: 'se-attr' });
    const renderAttributes = () => lines.replaceChildren(...[...st.attribute.map((n, i) => h('div', { class: 'se-attr-row' },
      h('select', { class: 'input', onchange: x => { n[0] = x.target.value; renderAttributes(); } }, pool.attribute.map(a => h('option', { value: a, selected: a === n[0],
        disabled: a !== n[0] && st.attribute.some(m => m[0] === a) }, attributeName(a)))),
      h('label', { class: 'se-percent' }, h('input', { class: 'input num', type: 'number', min: 0, step: 0.1, value: Math.round(n[1] * 100) / 100,
        oninput: x => { n[1] = Math.max(0, +x.target.value || 0); } }), '%'),
      btn('', () => { st.attribute.splice(i, 1); renderAttributes(); }, 'ghost sm icon', 'x', { title: T('Remove') }))),
    st.attribute.length < pool.max_attributes ? btn(T('Add attribute'), () => {
      const a = pool.attribute.find(x => !st.attribute.some(m => m[0] === x)); if (a) { st.attribute.push([a, pool.interval[0]]); renderAttributes(); }
    }, 'sm ghost', 'plus') : null].filter(Boolean));
    renderAttributes();
    sections.push(h('div', { class: 'se-edit' }, title(T('Attributes'), T('In the game {0}–{1}%, up to {2} attributes', fmtN(pool.interval[0]), fmtN(pool.interval[1]), pool.max_attributes)),
      !e.rng?.attribute ? h('div', { class: 'small muted' }, T("The attributes haven't been rolled yet: Apply rolls them as the game does, then writes your values.")) : null, lines));
    if (pool.preference) {
      const chips = h('div', { class: 'se-ship-chips' });
      const add = h('select', { class: 'input', onchange: x => { if (x.target.value && !st.ships.includes(x.target.value)) st.ships.push(x.target.value); renderShip(); } });
      const renderShip = () => {
        chips.replaceChildren(...st.ships.map((g, i) => h('span', { class: 'chip' }, gameIcon(g, 22, companyLower(v.pilot.company), 'ship'), itemName(g),
          h('button', { class: 'btn ghost sm icon', type: 'button', onclick: () => { st.ships.splice(i, 1); renderShip(); } }, icon('x')))));
        add.replaceChildren(h('option', { value: '' }, T('Add ship…')), ...sortedShips().filter(g => !st.ships.includes(g))
          .map(g => h('option', { value: g }, (pool.preference.includes(g) ? '★ ' : '') + itemName(g))));
      };
      renderShip();
      sections.push(h('div', { class: 'se-edit' }, title(T('Ships it works on'), T('★ rolled more often in the game')), chips, add));
    }
    if (pool.max_level) {
      sections.push(h('div', { class: 'grid g2' },
        field(T('Bound ship'), h('select', { class: 'input', onchange: x => { st.ship = x.target.value; } },
          sortedShips().map(g => h('option', { value: g, selected: g === st.ship }, itemName(g))))),
        field(T('Level'), h('input', { class: 'input num', type: 'number', min: 1, max: pool.max_level, value: st.qlevel,
          oninput: x => { st.qlevel = Math.max(1, Math.min(pool.max_level, Math.round(+x.target.value) || 1)); } }))));
    }
    if (pool.right) {
      const k = h('span');
      const c = () => k.replaceChildren(stepBox(st.right, pool.right, n => { st.right = n; c(); }));
      c();
      sections.push(h('div', { class: 'se-edit line' }, h('div', { class: 'lbl' }, T('Rerolls left')), k));
    }
    if (pool.star) {
      const stars = h('div', { class: 'se-stars' });
      const c = () => stars.replaceChildren(...Array.from({ length: pool.star + 1 }, (_, n) => h('button', { type: 'button', class: n && n <= st.star ? 'on' : '',
        title: n ? '★'.repeat(n) : T('No stars'), onclick: () => { st.star = n; c(); } }, icon(n ? 'star' : 'x'))));
      c();
      sections.push(h('div', { class: 'se-edit line' }, h('div', { class: 'lbl' }, T('Stars')), stars));
    }
  }
  const twins = v.inventory.filter(x => x.lootId === e.lootId && x.id !== e.id).length;
  const all = twins ? h('input', { type: 'checkbox' }) : null;
  if (all) sections.push(h('label', { class: 'row small se-edit line', style: { gap: '8px' } }, all,
    T('Apply to all identical items ({0} more): same level, upgrade and attributes', twins)));
  const m = modal({ title: T('Edit item'), sub: itemName(e.lootId), wide: !!pool,
    body: [h('div', { class: 'se-edit-head' }, itemIcon(e.lootId, 56), h('div', { class: 'small muted' }, T('Changes go to the draft; pressing Save writes them to the save.'))), ...sections],
    foot: [btn(T('Cancel'), () => m.close(), 'ghost'), btn(T('Apply'), async () => {
      const ops = [];
      if (e.maximum && st.upgrade !== (e.upgrade || 0)) ops.push({ operation: 'item_level', item: e.id, upgrade: st.upgrade });
      if (e.level && st.level !== e.level) ops.push({ operation: 'item_level', item: e.id, level: st.level });
      if (right && st.cpu !== right[0]) ops.push({ operation: 'cpu_charges', lootId: e.lootId, right: st.cpu });
      if (pool) {
        if (!st.attribute.length && e.rng?.attribute) return toast(T('At least one attribute is needed.'), 'err');
        const o = { operation: 'rng', item: e.id };
        if (st.attribute.length) o.attribute = st.attribute.map(([a, x]) => [a, fraction ? x / 100 : x]);
        if (pool.preference) { if (!st.ships.length) return toast(T('Pick at least one ship.'), 'err'); o.ships = st.ships; }
        if (pool.max_level) { o.ship = st.ship; o.level = st.qlevel; }
        if (pool.right) o.right = st.right;
        if (pool.star) o.star = st.star;
        ops.push(o);
      }
      if (all && all.checked) ops.push({ operation: 'match', item: e.id });
      if (!ops.length) return m.close();
      if (await seApply(...ops)) { m.close(); toast(T('Item updated (in the draft).'), 'ok'); }
    }, 'primary', 'check')] });
}

// groups the inventory: those with the same lootId and level in one box (count); those with random attributes (module, cannon, QFC) one by one
// item equipped somewhere (its ship and configs); the game lets another config of the same ship use it too
const seIsEquipped = e => !!(e.configs && e.configs.length);
const seIsUsable = e => !seIsEquipped(e) || (e.ship === SE.ship && !e.configs.includes(String(SE.config)));
function groupItems(entries) {
  const gr = {};
  for (const e of entries) { const k = [e.lootId, e.upgrade || 0, e.level || 0, e.rng ? e.id : ''].join('|'); (gr[k] = gr[k] || []).push(e); }
  return Object.values(gr).sort((a, b) => itemName(a[0].lootId).localeCompare(itemName(b[0].lootId)));
}
// put in an empty slot: those in the inventory that fit, or give from the catalog and put in
const SE_DESIGN_SLOTS = ['design', 'visual'];          // a drone's two design slots: with bonuses, look only
function sePickEquip(tgt) {
  const v = SE.v, g = seShip(v);
  const eligible = v.inventory.filter(e => seIsUsable(e) && (tgt.target === 'ship' ? e.targets.includes('ship') && e.slot === tgt.slot
    : tgt.target === 'drone' ? e.targets.includes('drone') && (SE_DESIGN_SLOTS.includes(tgt.slot) ? e.slot === tgt.slot : !SE_DESIGN_SLOTS.includes(e.slot))
      : e.targets.includes('pet') && (tgt.slot === 'heat' ? e.heat : e.pet_slot === tgt.slot)))
    .sort((a, b) => seIsEquipped(b) - seIsEquipped(a) || (seAdaptKind(a, g.lootId) ? 1 : 0) - (seAdaptKind(b, g.lootId) ? 1 : 0));
  const title = tgt.target === 'drone' ? (tgt.slot === 'design' ? T('Drone design') : tgt.slot === 'visual' ? T('Drone look') : T('Drone equipment')) : slotName(tgt.slot);
  const m = modal({ title: T('{0}: equip an item', title), wide: true, body: [
    eligible.length ? h('div', { class: 'se-selection' }, groupItems(eligible).map(gr => { const ak = seAdaptKind(gr[0], g.lootId);
      return seItemButton({ class: 'se-selection-item' + (ak ? ' incompat' : ''), type: 'button',
        title: ak === 'module' ? T('Not one of this module’s ships yet: {0} is added when it is equipped.', itemName(g.lootId))
          : ak === 'qfc' ? T('Bound to another ship: it is re-bound to {0} when it is equipped.', itemName(g.lootId)) : undefined,
        onclick: async () => { m.close(); if (!await seAskAdapt([gr[0]], g)) return; seApply(moveOp(gr[0].id, 'equip', tgt, !!ak)); } },
      gr[0], itemIcon(gr[0].lootId, 56), ...lvlBadge(gr[0]), h('span', { class: 'name' }, itemName(gr[0].lootId)),
      ak ? h('span', { class: 'se-compat' }, icon('wand'), T('adapt')) : null, gr.length > 1 ? h('span', { class: 'se-qty' }, '×' + gr.length) : null); }))
      : h('div', { class: 'empty' }, icon('box'), h('div', null, T('No item in the inventory fits here.'))),
    h('div', { class: 'se-selection-bottom' }, h('span', { class: 'small muted' }, T("If it isn't in the inventory, you can add it from the catalog and equip it here directly.")),
      btn(T('Add from catalog and equip'), () => { m.close(); seCatalog({ equip: tgt, title }); }, 'primary sm', 'plus'))],
  foot: [btn(T('Close'), () => m.close(), 'ghost')] });
}

// ---- catalog: everything that can be added, categories, search, count (the game's reward path)
async function seCatalog(o = {}) {
  if (!SE.catalog) { const r = await act(() => api('/api/editor/catalog')); if (!r) return; SE.catalog = r; }
  let entries = SE.catalog.items;
  if (o.equip) entries = entries.filter(([, , gy, py, dr, ds]) => o.equip.target === 'ship' ? gy === o.equip.slot
    : o.equip.target === 'pet' ? (o.equip.slot === 'heat' ? py === 'lasers' || py === 'generators' : py === o.equip.slot)
      : dr && (SE_DESIGN_SLOTS.includes(o.equip.slot) ? ds === o.equip.slot : !ds));
  if (o.on) entries = entries.filter(([l]) => l.startsWith(o.on));
  if (o.pick) entries = entries.filter(([l, , gy, py, , ds]) => (ds || !/^(ammunition|resource|ship|drone|booster|package|deal)_/.test(l))
    && (!o.slot || gy === o.slot || py === o.slot || ds === o.slot));
  const tally = {}; for (const [, k] of entries) tally[k] = (tally[k] || 0) + 1;
  const categories = ['all', ...SE.catalog.categories.filter(k => tally[k])];
  const st = { multiplier: o.multiplier && tally[o.multiplier] ? o.multiplier : categories.length === 2 ? categories[1] : 'all', search: '', sec: null };
  const grid = h('div', { class: 'se-cat-grid' }), left = h('div', { class: 'se-cat-list' }), sub = h('div', { class: 'se-cat-bottom' });
  const search = h('input', { class: 'input', placeholder: T('Search: name or lootId…'), oninput: e => { st.search = e.target.value.trim().toLowerCase(); render(); } });
  const render = () => {
    left.replaceChildren(...categories.map(k => h('button', { class: k === st.multiplier ? 'on' : '', type: 'button', onclick: () => { st.multiplier = k; render(); } },
      icon(SE_CATEGORY_ICON[k] || 'box'), h('span', null, T(SE_CATEGORY[k] || k)), h('small', null, fmtN(k === 'all' ? entries.length : tally[k])))));
    const its = entries.filter(([l, k]) => (st.multiplier === 'all' || k === st.multiplier) && (!st.search || l.includes(st.search) || itemName(l).toLowerCase().includes(st.search)));
    const visible = its.slice(0, 300);
    // the selection only changes the class (if the grid were redrawn the scroll would go back to the top)
    const sec = (l, el) => { st.sec = l; grid.querySelectorAll('.se-cat-item.on').forEach(x => x.classList.remove('on')); el.classList.add('on'); renderSub(); };
    grid.replaceChildren(...[...visible.map(([l]) => h('button', { class: 'se-cat-item' + (st.sec === l ? ' on' : ''), type: 'button', title: l,
      onclick: e => sec(l, e.currentTarget), ondblclick: e => { sec(l, e.currentTarget); add(); } }, itemIcon(l, 52), h('span', null, itemName(l)))),
    its.length > visible.length ? h('div', { class: 'se-cat-more small muted' }, T('Showing the first {1} of {0} items: narrow the search.', fmtN(its.length), visible.length)) : null,
    !its.length ? h('div', { class: 'empty' }, T('No items.')) : null].filter(Boolean));
    grid.scrollTop = 0;
    renderSub();
  };
  const count = h('input', { class: 'input num', type: 'number', min: 1, value: 1 });
  const single = l => l.startsWith('ship_') || l.startsWith('drone_formation_');
  const renderSub = () => {
    if (!st.sec) return sub.replaceChildren(h('span', { class: 'small muted' }, o.pick ? T('Pick the item that replaces the selection.') : o.equip ? T('Pick an item: it is granted and equipped straight into the slot.') : T('Pick an item (double-click adds it right away).')));
    sub.replaceChildren(...[itemIcon(st.sec, 48), h('div', { class: 'grow', style: { minWidth: 0 } }, h('b', null, itemName(st.sec)), h('div', { class: 'mono small dim' }, st.sec)),
      single(st.sec) || o.pick ? null : h('label', { class: 'row small' }, T('Quantity'), count),
      btn(o.pick ? T('Choose') : o.equip ? T('Grant and equip') : T('Add'), add, 'primary', o.pick ? 'check' : 'plus')].filter(Boolean));
  };
  async function add() {
    if (!st.sec) return;
    if (o.pick) { m.close(); return o.pick(st.sec); }
    const n = single(st.sec) ? 1 : Math.max(1, Math.round(+count.value) || 1), lid = st.sec;
    const ok = await seApply({ operation: 'give', items: [[lid, n]], equip: o.equip ? equipTarget(o.equip, true) : undefined });
    if (ok) { toast(T('Added: {0}', (n > 1 ? fmtN(n) + ' × ' : '') + itemName(lid)), 'ok'); if (o.equip) m.close(); }
  }
  const m = modal({ title: o.title ? T('Catalog: {0}', o.title) : T('Add item'), wide: true,
    sub: o.pick ? T('The new items go where the old ones were equipped, in every config.') : T("Items are granted through the game's reward path: ships to the hangar, equipment to the inventory, ammo and resources to their counters."),
    body: [h('div', { class: 'se-catalog' }, left, h('div', { class: 'se-cat-right' }, search, grid)), sub], foot: [btn(T('Close'), () => m.close(), 'ghost')] });
  m.box.classList.add('se-catalog-modal');
  render();
}

// find anything in the editor: tabs, ships, drones, fitted and inventory items, ammunition, ores, resources, boosters, station modules
// and loadouts; a result opens the right tab and selects the item, ship, module or filter.
function seGlobalSearch() {
  const v = SE.v;
  if (!v) return;
  const inp = h('input', { class: 'input game-search', placeholder: T('Search items, ships, modules, tabs…') });
  const out = h('div', { class: 'se-search-results' });
  const goTab = (tab, fn) => { SE.tab = tab; if (fn) fn(); $('#content').scrollTop = 0; m.close(); seRender(); };
  const goItem = e => {
    if (e.ship && e.configs?.length) goTab('hangar', () => { SE.ship = e.ship; SE.config = e.configs[0]; SE.sel = new Set([e.id]); SE.selMode = true; });
    else goTab('inventory', () => { SE.search = e.lootId; SE.invEquipped = true; SE.invKind = 'all'; SE.invFilter = 'all'; SE.sel = new Set([e.id]); SE.selMode = true; });
  };
  const nameOf = l => (typeof itemName === 'function' ? itemName(l) : l) || l;
  const hit = (l, q) => String(l).includes(q) || nameOf(l).toLowerCase().includes(q);
  const results = q => {
    q = q.trim().toLowerCase();
    if (!q) return [];
    const R = [];
    for (const s of SE_TABS) if (T(s[1]).toLowerCase().includes(q) || String(seTabDescription(s[0])).toLowerCase().includes(q))
      R.push({ label: T(s[1]), sub: T('Tab'), ic: s[2], fn: () => goTab(s[0]) });
    for (const sh of v.ships) if (hit(sh.lootId, q)) R.push({ label: nameOf(sh.lootId), sub: T('Ship'), ic: 'ship',
      fn: () => goTab('hangar', () => { SE.ship = sh.id; SE.config = null; }) });
    for (const d of v.drones) if (hit(d.lootId, q)) R.push({ label: nameOf(d.lootId), sub: T('Drone'), ic: 'drone', fn: () => goTab('drones') });
    for (const e of SE.idx.values()) if (hit(e.lootId, q)) R.push({ label: nameOf(e.lootId), sub: seIsEquipped(e) ? T('Equipped') : T('Inventory'),
      ic: 'box', fn: () => goItem(e) });
    for (const [l, n, kind] of v.ammunition) if (hit(l, q)) R.push({ label: nameOf(l), sub: T('Ammunition'), ic: 'ammo', fn: () => goTab('ammunition') });
    for (const [, l] of v.ores) if (hit(l, q)) R.push({ label: nameOf(l), sub: T('Ore'), ic: 'gem', fn: () => goTab('sources') });
    for (const [l] of v.sources) if (hit(l, q)) R.push({ label: nameOf(l), sub: T('Resource'), ic: 'gift', fn: () => goTab('sources', () => { SE.resourceSearch = l; }) });
    for (const [l] of v.boosters) if (hit(l, q)) R.push({ label: nameOf(l), sub: T('Booster'), ic: 'zap', fn: () => goTab('boosters') });
    for (const m of (v.skylab?.modules || [])) if (hit(m.id, q) || String(skModuleName(m.id)).toLowerCase().includes(q))
      R.push({ label: skModuleName(m.id), sub: T('Station module'), ic: 'lab', fn: () => goTab('skylab', () => { SE.skSel = new Set([m.id]); }) });
    for (const lo of (v.loadouts || [])) if (String(lo.name).toLowerCase().includes(q)) R.push({ label: lo.name, sub: T('Loadout'), ic: 'layers',
      fn: () => goTab('hangar') });
    const seen = new Set(), uniq = [];
    for (const r of R) { const k = r.sub + '|' + r.label; if (!seen.has(k)) { seen.add(k); uniq.push(r); } }
    return uniq.slice(0, 80);
  };
  const render = () => {
    const R = results(inp.value);
    out.replaceChildren(...R.map(r => h('button', { class: 'se-result', type: 'button', onclick: r.fn }, icon(r.ic || 'box'),
      h('span', { class: 'grow' }, r.label), h('span', { class: 'small muted' }, r.sub))));
    if (!R.length) out.replaceChildren(h('div', { class: 'empty' }, icon('search'), h('div', null, inp.value.trim() ? T('Nothing found.') : T('Type to search everything.'))));
  };
  const m = modal({ title: T('Search everything'), wide: true, body: [inp, out], foot: [btn(T('Close'), () => m.close(), 'ghost')] });
  inp.addEventListener('input', render);
  setTimeout(() => inp.focus(), 30);
  render();
}

// ================================================================== SEKMELER
function sePilot(v) {
  const p = v.pilot, ro = v.read_only;
  const op = x => seApply(Object.assign({ operation: 'pilot' }, x));
  const name = h('input', { class: 'input', value: p.name, maxlength: 20, disabled: ro, onchange: e => e.target.value.trim() !== p.name && op({ name: e.target.value }).then(ok => { if (!ok) e.target.value = p.name; }) });   // rejected name: back to the save's
  const companies = h('div', { class: 'radio-cards' }, FIRMS.map(([id, k, n, c, m]) => h('div', { class: 'radio-card' + (id === p.company ? ' on' : ''), style: { '--c': c },
    onclick: async () => { if (ro || id === p.company) return;
      if (await confirmBox(T('Change company?'), T('{0} becomes a {1} pilot; the ship moves to the {2} home station.', p.name, k, m), { ok: T('Switch') })) op({ company: id }); } },
  art('company_' + k.toLowerCase(), 'crest'), h('b', null, k), h('span', null, n))));
  const prem = h('input', { type: 'checkbox', checked: p.premium, disabled: ro, onchange: e => op({ premium: e.target.checked }) });
  const lvlLabel = h('b', null, p.level);
  const lv = h('div', { class: 'se-lv-edit' },
    h('div', { class: 'se-lv-large' }, h('button', { class: 'btn icon', type: 'button', disabled: ro || p.level <= 1, onclick: () => op({ level: p.level - 1 }) }, icon('minus')),
      h('div', null, h('small', null, T('Level')), lvlLabel),
      h('button', { class: 'btn icon', type: 'button', disabled: ro || p.level >= p.max_level, onclick: () => op({ level: p.level + 1 }) }, icon('plus'))),
    h('div', { class: 'grow' }, slider({ min: 1, max: p.max_level, value: p.level, disabled: ro,
      oninput: e => { lvlLabel.textContent = e.target.value; }, onchange: e => +e.target.value !== p.level && op({ level: +e.target.value }) }),
    h('div', { class: 'row between small dim' }, h('span', null, '1'), h('span', null, p.max_level))));
  const currency = (key, tag, n, fast) => h('div', { class: 'se-currency' }, art('source_' + key, 'se-currency-icon lg'),
    h('div', { class: 'grow' }, h('label', { class: 'lbl' }, tag), numberBox(n, x => op({ [key]: x }), { max: 1e12, cls: 'wide' })),
    h('div', { class: 'se-quick' }, fast.map(x => h('button', { class: 'chip', type: 'button', disabled: ro, onclick: () => op({ [key]: Math.min(1e12, n + x) }) }, '+' + fmtShort(x)))));
  return h('div', { class: 'stack' },
    h('div', { class: 'grid g2' },
      seCard(T('Identity'), 'user', field(T('Pilot name (shown in the game)'), name),
        h('label', { class: 'row small', style: { marginTop: '12px' } }, h('span', { class: 'switch' }, prem, h('span')), T('Premium membership'))),
      seCard(T('Level and honor'), 'star', lv,
        h('div', { class: 'grid g2', style: { marginTop: '12px' } },
          field(T('Experience (EP)'), numberBox(p.ep, x => op({ ep: x }), { max: 2 ** 62, cls: 'wide' })),
          field(T('Honor'), numberBox(p.honor, x => op({ honor: x }), { min: -1e12, max: 1e12, cls: 'wide' }))),
        h('div', { class: 'small dim', style: { marginTop: '8px' } }, p.next_level ? T('Next level at {0} EP.', fmtN(p.next_level)) : T('Highest level')))),
    sePilotPoints(v),
    seCard(T('Company'), 'globe', h('p', { class: 'desc' }, T("When the company changes, the ship moves to the new company's home station.")), companies),
    seCard(T('Wallet'), 'star', h('div', { class: 'grid g2' }, currency('credits', T('Credits'), p.credits, [1e6, 1e7, 1e8]), currency('uridium', T('Uridium'), p.uridium, [1e4, 1e5, 1e6]))),
    seCard(T('Account'), 'info', h('div', { class: 'kv' },
      h('div', null, T('Clan'), h('b', null, p.clan ? '[' + p.clan + ']' : '—')), h('div', null, T('Rank'), h('b', null, p.rank ?? '—')),
      h('div', null, T('Play time'), h('b', null, fmtDur(p.play_sec))), h('div', null, T('Created'), h('b', null, fmtWhen(p.created))),
      h('div', null, T('Uridium bank'), h('b', null, fmtN(p.bank))), h('div', null, T('Quests'), h('b', null, T('{0} taken · {1} completed', v.quests.active, v.quests.done))))),
    seAdminCard());
}

// pilot points from log disks (save_editor.op_convert_points): the game's Exchange button stops at 50 points, the panel follows the
// save's skill_points_max setting
function sePilotPoints(v) {
  const pp = v.pilot_points || {}, ro = v.read_only, full = pp.required < 0;
  const go = n => seApply({ operation: 'convert_points', count: n });
  return seCard(T('Pilot points'), 'star', h('div', { class: 'kv' },
      h('div', null, T('Pilot points to spend'), h('b', null, fmtN(pp.points || 0))),
      h('div', null, T('Converted'), h('b', null, fmtN(pp.converted || 0) + ' / ' + fmtN(pp.cap || 50))),
      h('div', null, T('Log disks'), h('b', null, fmtN(pp.log_disks || 0))),
      h('div', null, T('Next point'), h('b', null, full ? T('Limit reached') : T('{0} log disks', fmtN(pp.required))))),
    h('div', { class: 'row', style: { gap: '8px', marginTop: '10px' } },
      btn(T('Convert 1 point'), () => go(1), 'primary', 'plus', { disabled: ro || full || (pp.log_disks || 0) < pp.required }),
      btn(T('Convert as many as possible'), () => go(1000), 'ghost', 'plus', { disabled: ro || full || (pp.log_disks || 0) < pp.required })),
    h('div', { class: 'small muted', style: { marginTop: '6px' } },
      T('Same price as in the game; the limit is the "Pilot points (most)" setting of this save. Press Save to write it.')));
}

// the save's admin settings (settings.py 'manager' group, kept in the save's settings.json): saved at once, not part of the editor's draft
function seAdminCard() {
  const slot = SE.slot, box = h('div', { class: 'se-admin' }, h('div', { class: 'small muted' }, T('Loading…')));
  const draw = r => {
    if (!r || SE.slot !== slot) return;
    const on = !!r.values.admin_mode;
    const set = (key, x) => act(() => api('/api/saves/admin', { id: slot, values: { [key]: x } })).then(n => { if (n) { draw(n); toast(T('Saved.'), 'ok'); } });
    box.replaceChildren(...r.schema.map(s => {
      const v = r.values[s.key];
      const ctl = s.type === 'bool' ? h('label', { class: 'switch' }, h('input', { type: 'checkbox', checked: !!v, onchange: e => set(s.key, e.target.checked) }), h('span'))
        : h('div', { class: 'seg' }, (s.options || []).map((name, i) => h('button', { class: i === v ? 'on info' : '', type: 'button', onclick: () => i !== v && set(s.key, i) }, name)));
      return h('div', { class: 'se-admin-row' + (s.key !== 'admin_mode' && !on ? ' off' : '') + (s.key === 'admin_mode' ? ' lead' : '') },
        h('div', { class: 'grow' }, h('b', null, s.name), h('div', { class: 'small muted' }, s.description)), ctl);
    }), h('div', { class: 'small dim' }, r.in_use ? T('The game is running with this save: most of these apply at the next login.')
      : T("Saved right away (not part of the editor's changes); they apply when you play this save.")));
  };
  api('/api/saves/admin?id=' + encodeURIComponent(slot)).then(draw).catch(e => box.replaceChildren(h('div', { class: 'small muted' }, String(e.message || e))));
  return seCard(T('Admin'), 'shield', h('p', { class: 'desc' }, T('Whether this save plays as an administrator in the game. Each save has its own setting.')), box);
}

function seHangar(v) {
  const g = seShip(v), ro = v.read_only, f = companyLower(v.pilot.company), cfg = g.configs[SE.config];
  const strip = h('div', { class: 'se-ships' }, v.ships.map(x => h('button', { class: 'se-ship' + (x.id === g.id ? ' on' : ''), type: 'button', title: itemName(x.lootId),
    onclick: () => { SE.ship = x.id; SE.config = null; seRender(); } }, shipImage(x.appearance, 62, f), h('span', { class: 'se-ship-name' }, itemName(x.lootId)),
  x.active ? h('span', { class: 'se-active' }, T('Active')) : null, x.favorite ? h('span', { class: 'se-star' }, icon('star')) : null)),
  ro ? null : h('button', { class: 'se-ship add', type: 'button', onclick: () => seCatalog({ multiplier: 'ship', title: T('Ships') }) },
    h('span', { class: 'se-add-icon' }, icon('plus')), h('span', { class: 'se-ship-name' }, T('Add ship'))));
  const value = (sp, iconEl, name, n) => h('div', { class: 'se-gauge' }, spr(sp, 26, iconEl), h('span', null, name), h('b', null, n == null ? '—' : fmtN(n)));
  const base = g.lootId.replace(/^ship_/, '');
  const designs = h('div', { class: 'se-designs' }, g.designs.map(t => h('button', { class: 'se-design' + (t === g.appearance ? ' on' : ''), type: 'button',
    title: itemName(t), disabled: ro, onclick: () => t !== g.appearance && seApply({ operation: 'design', ship: g.id, lootId: t }) }, shipImage(t, 46, f))),
  ro ? null : h('button', { class: 'se-design add', type: 'button', title: T('Add design'), onclick: () => seCatalog({ multiplier: 'design', on: 'ship_' + base + '_design_', title: T('{0} designs', itemName(g.lootId)) }) }, icon('plus')));
  const tools = h('div', { class: 'row wrap', style: { gap: '6px' } },
    ro ? null : seSelModeButton(),
    g.active ? null : btn(T('Make active ship'), () => seApply({ operation: 'active_ship', ship: g.id }), 'sm primary', 'check', { disabled: ro }),
    SE.config !== g.active_config ? btn(T('Use this config'), () => seApply({ operation: 'config', ship: g.id, config: +SE.config }), 'sm', 'check', { disabled: ro }) : null,
    btn(g.favorite ? T('Remove from favourites') : T('Make favourite'), () => seApply({ operation: 'favorite', ship: g.id, favorite: !g.favorite }), 'sm', 'star', { disabled: ro }),
    btn(T('Transfer…'), () => seTransfer(v, g), 'sm', 'copy', { disabled: ro, title: T("Moves this ship's equipment to another ship.") }),
    btn(T('Copy to…'), () => seCopyConfig(v, g), 'sm', 'copy', { disabled: ro || v.ships.length < 2, title: T("Copies this ship's equipment to another ship; this ship keeps its own.") }),
    btn(T('Loadouts…'), () => seLoadouts(v, g), 'sm', 'layers', { disabled: ro, title: T('Named setups of this pilot, saved in the save.') }),
    btn(T('Clear'), async () => await confirmBox(T('Empty config {0}?', SE.config), T('Items on the ship, drones and P.E.T. go back to the inventory.'), { ok: T('Clear'), danger: true })
      && seApply({ operation: 'clean_up', ship: g.id, config: +SE.config }), 'sm', 'trash', { disabled: ro }),
    btn(T('Remove'), async () => await confirmBox(T('Remove {0}?', itemName(g.lootId)), T('The ship leaves the hangar; its equipment goes to the inventory. Until you save, Discard undoes it.'),
      { ok: T('Remove'), danger: true }) && seApply({ operation: 'delete_ship', ship: g.id }), 'sm danger', 'trash', { disabled: ro || g.active, title: g.active ? T("The active ship can't be removed: make another ship active first.") : '' }));
  return h('div', { class: 'stack' },
    h('div', { class: 'card se-card' }, strip),
    h('div', { class: 'card se-ship-card f-' + f },
      h('div', { class: 'se-ship-scene' }, shipImage(g.appearance, 230, f)),
      h('div', { class: 'se-ship-info' },
        h('div', { class: 'row wrap', style: { gap: '8px' } }, h('h2', { class: 'se-ship-title' }, itemName(g.lootId)),
          g.active ? badge(T('Active ship'), 'ok') : null, g.favorite ? badge(T('Favorite'), 'orange') : null),
        g.design ? h('div', { class: 'small muted' }, T('Look: {0}', itemName(g.design))) : null,
        h('div', { class: 'se-gauges' }, value('hitpoints_100x100', 'heart', T('Hit points'), g.value.hp), value('shield_100x100', 'shield', T('Shield'), g.value.shield),
          value('speed_100x100', 'gauge', T('Speed'), g.value.speed), value('damage_laser_100x100', 'zap', T('Laser damage'), g.value.damage), value(null, 'box', T('Cargo'), g.value.cargo)),
        g.designs.length > 1 || !ro ? h('div', null, h('div', { class: 'lbl', style: { marginBottom: '6px' } }, T('Look')), designs) : null,
        h('div', { class: 'seg' }, Object.keys(g.configs).map(c => h('button', { class: c === SE.config ? 'on info' : '', onclick: () => { SE.config = c; seRender(); } },
          T('Config {0}', c), c === g.active_config ? ' •' : ''))),
        tools)),
    h('div', { class: 'se-slots' }, g.slots.map(y => seSlotBox(slotName(y), cfg[y], { target: 'ship', slot: y }))),
    seHangarInventory(v, g));
}

// compact inventory in the Hangar tab (the Inventory tab is a separate view): drag an item onto a slot, or drop a fitted item here to
// unequip it. Clicking an item equips it on the selected config (with the usual adaptation) or opens its edit window.
function seHangarInventory(v, g) {
  const ro = v.read_only, usable = v.inventory.filter(e => seIsUsable(e) && e.targets.includes('ship'));
  const groups = groupItems(usable).slice(0, 160);
  const tile = gr => {
    const e = gr[0], ak = seAdaptKind(e, g.lootId);
    const why = ak === 'module' ? ' — ' + T('{0} is added to the module’s ships.', itemName(g.lootId))
      : ak === 'qfc' ? ' — ' + T('The core is bound to {0}.', itemName(g.lootId)) : '';
    return seItemButton({ class: 'se-inv-item' + (ak ? ' incompat' : ''), type: 'button', draggable: !ro,
      ondragstart: ev => seDragStart(ev, e.id, null), ondragend: seDragEnd, title: itemName(e.lootId) + why,
      onclick: ev => { if (ro) return; popMenu(ev.currentTarget, [
        { label: T('Equip on {0} · config {1}', itemName(g.lootId), SE.config) + (ak ? ' (' + T('adapt') + ')' : ''), ic: 'download',
          fn: () => seAskAdapt([e], g).then(ok => ok && seApply({ operation: 'equip_many', items: [e.id], ship: g.id, config: +SE.config, adapt: !!ak })) },
        seIsEditable(e) ? { label: T('Edit…'), ic: 'edit', fn: () => seEdit(e) } : null,
      ].filter(Boolean)); } }, e, itemIcon(e.lootId, 40), h('span', { class: 'name' }, itemName(e.lootId)),
      gr.length > 1 ? h('span', { class: 'se-qty' }, '×' + gr.length) : null);
  };
  return h('div', { class: 'card se-card se-hangar-inv', ondragover: ev => { if (SE.drag?.place) { ev.preventDefault(); ev.currentTarget.classList.add('drop'); } },
    ondragleave: seDragLeave, ondrop: seDropInventory },
    h('div', { class: 'row between', style: { marginBottom: '10px' } }, h('h2', { style: { margin: 0 } }, icon('box'), T('Inventory')),
      h('span', { class: 'small muted' }, T('Drag an item onto a slot; drop a fitted item here to unequip it.'))),
    groups.length ? h('div', { class: 'se-hangar-inv-grid' }, groups.map(tile))
      : h('div', { class: 'empty' }, icon('box'), h('div', null, T('No free item to drag here; drop an equipped item here to unequip it.'))));
}

// copy of the setup: the target gets copies of the items (the source keeps its own); what the target has no slot for is left out
function seCopyConfig(v, g) {
  let target = null;
  const entries = h('div', { class: 'se-ships sar' }, v.ships.filter(x => x.id !== g.id).map(x => h('button', { class: 'se-ship', type: 'button', onclick: ev => {
    target = x.id; entries.querySelectorAll('.se-ship').forEach(b => b.classList.toggle('on', b === ev.currentTarget)); } },
  shipImage(x.appearance, 54, companyLower(v.pilot.company)), h('span', { class: 'se-ship-name' }, itemName(x.lootId)))));
  const drones = h('input', { type: 'checkbox', checked: true }), adapt = h('input', { type: 'checkbox', checked: true });
  const line = (cb, text) => h('label', { class: 'row small', style: { gap: '8px', marginTop: '10px' } }, cb, text);
  const m = modal({ title: T('Copy equipment'), wide: true,
    sub: T('The ship you choose gets copies of both configs of {0}, which keeps its own equipment. On a smaller ship the slots are filled as far as they go; the equipment it has now goes to the inventory.', itemName(g.lootId)),
    body: [entries, line(drones, T('Also copy the drone and P.E.T. equipment')),
      line(adapt, T('Adapt unstable modules and Quantum Fluid Cores to the chosen ship (otherwise those that do not fit it are left out)'))],
    foot: [btn(T('Cancel'), () => m.close(), 'ghost'), btn(T('Copy'), () => { if (!target) return toast(T('Choose a ship.'), 'err'); m.close();
      seApply({ operation: 'copy_config', ship: g.id, target, drones: drones.checked, adapt: adapt.checked }); }, 'primary', 'copy')] });
}

function seTransfer(v, g) {
  let target = null;
  const entries = h('div', { class: 'se-ships sar' }, v.ships.filter(x => x.id !== g.id).map(x => h('button', { class: 'se-ship', type: 'button', onclick: ev => {
    target = x.id; entries.querySelectorAll('.se-ship').forEach(b => b.classList.toggle('on', b === ev.currentTarget)); } },
  shipImage(x.appearance, 54, companyLower(v.pilot.company)), h('span', { class: 'se-ship-name' }, itemName(x.lootId)))));
  const m = modal({ title: T('Transfer equipment'), sub: T('Both configs, drones and P.E.T. equipment of {0} move to the ship you choose.', itemName(g.lootId)), wide: true, body: [entries],
    foot: [btn(T('Cancel'), () => m.close(), 'ghost'), btn(T('Transfer'), () => { if (!target) return toast(T('Choose a ship.'), 'err'); m.close(); seApply({ operation: 'import_action', ship: g.id, target }); }, 'primary')] });
}

function seDrones(v) {
  const g = seShip(v), ro = v.read_only, dcfg = g.drones[SE.config] || {};
  const new_ = ['drone_flax', 'drone_iris', 'drone_apis', 'drone_zeus'].map(l => h('button', { class: 'se-drone-add', type: 'button', disabled: ro,
    title: T('Add {0}', itemName(l)), onclick: () => seApply({ operation: 'give', items: [[l, 1]] }) }, droneImage(l, 1, 40), h('span', null, itemName(l)), icon('plus')));
  const card = d => {
    const c = dcfg[d.id] || { items: [] }, tgt = { target: 'drone', drone: d.id }, tgtDesign = { target: 'drone', drone: d.id, slot: 'design' },
      tgtLook = { target: 'drone', drone: d.id, slot: 'visual' };
    const upgradeLabel = h('b', { class: 'se-lv-value sm' }, '+' + d.upgrade);
    return h('div', { class: 'card se-drone' },
      h('div', { class: 'se-drone-image' }, droneImage(d.lootId, d.level, 76)),
      h('div', { class: 'se-drone-body' },
        h('div', { class: 'row between' }, h('b', { class: 'se-drone-name' }, itemName(d.lootId)),
          btn('', async () => await confirmBox(T('Remove {0}?', itemName(d.lootId)), T('The drone is removed; its items go back to the inventory.'), { ok: T('Remove'), danger: true })
            && seApply({ operation: 'drone_delete', drone: d.id }), 'ghost sm icon', 'trash', { disabled: ro, title: T('Remove') })),
        h('div', { class: 'se-drone-row' }, h('span', { class: 'lbl' }, T('Level')),
          h('div', { class: 'se-pips' }, v.drone_levels.map((points, i) => h('button', { class: 'se-pip' + (i < d.level ? ' on' : ''), type: 'button', disabled: ro,
            title: T('Level {0} ({1} points)', i + 1, fmtN(points)), onclick: () => i + 1 !== d.level && seApply({ operation: 'drone', drone: d.id, level: i + 1 }) }))),
          h('span', { class: 'small dim' }, T('{0} points', fmtN(d.points)))),
        h('div', { class: 'se-drone-row' }, h('span', { class: 'lbl' }, T('Upgrades')),
          slider({ min: 0, max: d.max_upgrade, value: d.upgrade, disabled: ro,
            oninput: e => { upgradeLabel.textContent = '+' + e.target.value; }, onchange: e => seApply({ operation: 'drone', drone: d.id, upgrade: +e.target.value }) }), upgradeLabel),
        h('div', { class: 'se-cells' }, c.items.map(e => seCell(e, tgt)), Array.from({ length: Math.max(0, d.capacity - c.items.length) }, () => seEmptyCell(tgt)),
          h('span', { class: 'se-divider' }),
          c.design ? seCell(c.design, tgtDesign) : seEmptyCell(tgtDesign, 'wand', T('Design slot')),
          c.appearance ? seCell(c.appearance, tgtLook) : seEmptyCell(tgtLook, 'wand', T('Look slot')))));
  };
  return h('div', { class: 'stack' },
    h('div', { class: 'card se-card' }, h('div', { class: 'row wrap between', style: { gap: '12px' } }, shipPicker(v, g),
      h('span', { class: 'pill' }, icon('drone'), T('Drones'), ' ', h('b', null, v.drones.filter(d => !d.single).length + ' / ' + v.max_drones))),
    h('p', { class: 'desc', style: { margin: '10px 0 8px' } }, T("Equipment lives in the selected ship's selected config (as in the game, every ship has two configs).")),
    ro ? null : h('div', { class: 'se-drone-extras' }, new_),
    ro || !v.drones.length ? null : h('div', { class: 'row wrap', style: { gap: '8px', marginTop: '12px' } },
      btn(T('Level and upgrades on all drones…'), () => seDroneAll(v), 'sm', 'edit', { title: T('The same level and upgrade level on every drone.') }),
      btn(T('Design on all drones…'), () => seDesignAll(v, 'design'), 'sm', 'wand', { title: T('The same design on every drone of this config.') }),
      btn(T('Look on all drones…'), () => seDesignAll(v, 'visual'), 'sm', 'wand', { title: T('The same look on every drone of this config.') }))),
    v.drones.length ? h('div', { class: 'se-drones' }, v.drones.map(card)) : h('div', { class: 'card empty' }, icon('drone'), h('div', null, T('No drones.'))));
}

// the same level and upgrade level on every drone (save_editor.op_drone: each drone keeps its own limits)
function seDroneAll(v) {
  const maxLv = v.drone_levels.length, maxUp = Math.max(0, ...v.drones.map(d => d.max_upgrade));
  const st = { doLv: false, level: Math.max(1, ...v.drones.map(d => d.level || 1)), doUp: false, upgrade: 0 };
  const check = (key, text) => h('label', { class: 'row small', style: { gap: '8px' } }, h('input', { type: 'checkbox', checked: st[key],
    onchange: e => { st[key] = e.target.checked; } }), text);
  const m = modal({ title: T('Level and upgrades on all drones'), sub: T('{0} drones; each one stops at its own limit.', v.drones.length), body: [
    h('div', { class: 'stack', style: { gap: '8px' } }, check('doLv', T('Set the level')),
      h('input', { class: 'input num', type: 'number', min: 1, max: maxLv, value: st.level, oninput: e => { st.level = Math.max(1, Math.min(maxLv, Math.round(+e.target.value) || 1)); } })),
    h('div', { class: 'stack', style: { gap: '8px', marginTop: '12px' } }, check('doUp', T('Set the upgrades')),
      h('input', { class: 'input num', type: 'number', min: 0, max: maxUp, value: st.upgrade, oninput: e => { st.upgrade = Math.max(0, Math.min(maxUp, Math.round(+e.target.value) || 0)); } }))],
  foot: [btn(T('Cancel'), () => m.close(), 'ghost'), btn(T('Apply'), async () => {
    const ops = [];
    for (const d of v.drones) {
      const o = { operation: 'drone', drone: d.id };
      if (st.doLv) o.level = Math.min(st.level, maxLv);
      if (st.doUp) o.upgrade = Math.min(st.upgrade, d.max_upgrade);
      if (o.level != null || o.upgrade != null) ops.push(o);
    }
    m.close();
    if (ops.length && await seApply(...ops)) toast(T('{0} drones updated (in the draft).', ops.length), 'ok');
  }, 'primary', 'check')] });
}

// the same design (or look) on every drone of the selected ship's config: one from the inventory, or from the catalog
function seDesignAll(v, slot) {
  const g = seShip(v), apply = lid => seApply({ operation: 'design_all', lootId: lid, ship: g.id, config: +SE.config });
  const kinds = groupItems(v.inventory.filter(e => e.slot === slot).map(e => Object.assign({}, e, { upgrade: 0, level: 0, rng: null })));
  const title = slot === 'design' ? T('Design on all drones') : T('Look on all drones');
  const m = modal({ title, wide: true, sub: T('{0} drones, config {1}. Free copies are used first; missing ones are added. What was in that slot goes back to the inventory.', v.drones.length, SE.config), body: [
    kinds.length ? h('div', { class: 'se-selection' }, kinds.map(gr => seItemButton({ class: 'se-selection-item', type: 'button', onclick: () => { m.close(); apply(gr[0].lootId); } },
      gr[0], itemIcon(gr[0].lootId, 56), h('span', { class: 'name' }, itemName(gr[0].lootId)), h('span', { class: 'se-qty' }, '×' + gr.length))))
      : h('div', { class: 'empty' }, icon('box'), h('div', null, T('None in the inventory.'))),
    h('div', { class: 'se-selection-bottom' }, h('span', { class: 'small muted' }, T('Or pick any of them from the catalog.')),
      btn(T('From the catalog…'), () => { m.close(); seCatalog({ title, slot, pick: apply }); }, 'primary sm', 'plus'))],
  foot: [btn(T('Close'), () => m.close(), 'ghost')] });
}

function sePet(v) {
  const p = v.pet, ro = v.read_only;
  if (!p) return h('div', { class: 'card se-pet-none' }, petImage(0, 150), h('div', null, h('h3', null, T('This pilot has no P.E.T.')),
    h('p', { class: 'muted' }, T('Grant a P.E.T.: it comes at level 0 with starting fuel and slots; then you can set its level and slots here.')),
    btn(T('Grant P.E.T.'), () => seApply({ operation: 'pet', give: true }), 'primary', 'plus', { disabled: ro })));
  const g = seShip(v), pc = (g.pet || {})[SE.config] || {};
  const op = x => seApply(Object.assign({ operation: 'pet' }, x));
  const lvlLabel = h('b', null, p.level), fuelLabel = h('b', { class: 'mono' }, fmtN(p.fuel));
  const name = h('input', { class: 'input', value: p.name || '', maxlength: 24, disabled: ro, onchange: e => e.target.value.trim() && e.target.value.trim() !== p.name && op({ name: e.target.value }) });
  return h('div', { class: 'stack' },
    h('div', { class: 'card se-pet' },
      h('div', { class: 'se-pet-scene' }, h('div', { class: 'se-ring' }), petImage(p.level, 190)),
      h('div', { class: 'se-pet-body stack', style: { gap: '14px' } },
        h('div', { class: 'row wrap', style: { gap: '8px' } }, h('h2', { class: 'se-ship-title' }, p.name || 'P.E.T.'), p.destroyed ? badge(T('Destroyed'), 'err') : badge(T('Ready'), 'ok'),
          p.heat ? badge('HEAT ' + p.heat, 'orange') : null),
        field(T('Name'), name),
        h('div', { class: 'se-lv-edit' },
          h('div', { class: 'se-lv-large' }, h('button', { class: 'btn icon', type: 'button', disabled: ro || p.level <= 0, onclick: () => op({ level: p.level - 1 }) }, icon('minus')),
            h('div', null, h('small', null, T('Level')), lvlLabel),
            h('button', { class: 'btn icon', type: 'button', disabled: ro || p.level >= p.max_level, onclick: () => op({ level: p.level + 1 }) }, icon('plus'))),
          h('div', { class: 'grow' }, slider({ min: 0, max: p.max_level, value: p.level, disabled: ro,
            oninput: e => { lvlLabel.textContent = e.target.value; }, onchange: e => +e.target.value !== p.level && op({ level: +e.target.value }) }),
          h('div', { class: 'row between small dim' }, h('span', null, '0'), h('span', null, T('{0} EP', fmtN(p.ep))), h('span', null, p.max_level)))),
        h('div', null, h('div', { class: 'row between' }, h('span', { class: 'lbl' }, T('Fuel')), h('span', null, fuelLabel, h('span', { class: 'dim' }, ' / ' + fmtN(p.max_fuel)))),
          slider({ min: 0, max: p.max_fuel, step: 100, value: p.fuel, disabled: ro,
            oninput: e => { fuelLabel.textContent = fmtN(+e.target.value); }, onchange: e => op({ fuel: +e.target.value }) }, 'fuel')),
        p.destroyed ? btn(T('Repair'), () => op({ repair: true }), 'sm primary', 'wrench', { disabled: ro }) : null)),
    seCard(T('Open slots'), 'layers', h('p', { class: 'desc' }, T("Slots unlocked with uridium in the game; you can't go below what the level gives.")),
      h('div', { class: 'se-pet-slots' }, Object.keys(p.max_slots).filter(y => y !== 'heat').map(y => h('div', { class: 'se-pet-slot' }, h('span', null, slotName(y)),
        stepBox(p.slot[y] || 0, p.max_slots[y], n => op({ slot: { [y]: n } })))))),
    h('div', { class: 'card se-card' }, h('div', { class: 'row wrap between', style: { gap: '12px' } }, h('h2', { style: { margin: 0 } }, icon('box'), T('Equipment')), shipPicker(v, g)),
      h('div', { class: 'se-slots', style: { marginTop: '12px' } }, v.pet_slots.filter(y => pc[y] && (pc[y].capacity || pc[y].items.length))
        .map(y => seSlotBox(slotName(y), pc[y], { target: 'pet', slot: y, set: y === 'heat' ? 'heat' : '' })))));
}

// ---- selection: several items at once (inventory, ship, drone and P.E.T. slots). SE.sel holds item ids; in selection mode a click on an item
// selects it instead of opening its menu; the bar at the bottom acts on all of them (save_editor: equip_many, unequip_many, remove, replace ...)
function seSelIndex(v) {
  SE.idx = new Map(v.inventory.map(e => [e.id, e]));
  const fitted = c => { for (const e of c.items || []) if (!SE.idx.has(e.id)) SE.idx.set(e.id, e); };
  for (const g of v.ships) {
    for (const cfg of Object.values(g.configs)) Object.values(cfg).forEach(fitted);
    for (const per of Object.values(g.drones)) for (const d of Object.values(per)) { fitted(d); [d.design, d.appearance].filter(Boolean).forEach(e => fitted({ items: [e] })); }
    for (const pc of Object.values(g.pet || {})) Object.values(pc).forEach(fitted);
  }
  for (const i of [...SE.sel]) if (!SE.idx.has(i)) SE.sel.delete(i);           // deleted or replaced meanwhile
}
function seSelClear() { SE.sel.clear(); SE.selMode = false; }
function seSelToggle(ids) {
  const all = ids.every(i => SE.sel.has(i));
  for (const i of ids) all ? SE.sel.delete(i) : SE.sel.add(i);
  if (SE.sel.size) SE.selMode = true;
  seRender();
}
const seSelModeButton = () => btn(SE.selMode ? T('Done selecting') : T('Select several'), () => { SE.selMode ? seSelClear() : SE.selMode = true; seRender(); },
  'sm' + (SE.selMode ? ' primary' : ''), 'check', { title: T('Click items to select them, then act on all of them at once.') });
// fitted where: "Goliath · config 1, 2"
const seWhere = e => !e.ship || !e.configs?.length ? '' : (e.ship === SE.ship ? '' : itemName(SE.v.ships.find(g => g.id === e.ship)?.lootId || '') + ' · ')
  + (e.configs.length > 1 ? T('Configs {0}', e.configs.join(' + ')) : T('Config {0}', e.configs[0]));

function seSelBar(v) {
  if (v.read_only || (!SE.selMode && !SE.sel.size)) return null;
  const es = [...SE.sel].map(i => SE.idx.get(i)).filter(Boolean), ids = es.map(e => e.id), g = seShip(v);
  const here = es.filter(e => e.ship === g.id && e.configs?.includes(String(SE.config)));
  const fitted = es.filter(seIsEquipped);
  const kinds = new Set(es.map(e => e.lootId)).size;
  const go = async (...ops) => { if (await seApply(...ops)) { SE.sel.clear(); seRender(); } };
  return h('div', { class: 'card se-selbar' },
    h('div', { class: 'se-selbar-count' }, h('b', null, T('{0} selected', fmtN(es.length))), es.length ? h('span', { class: 'small muted' }, T('{0} kinds', kinds)) : null,
      !es.length ? h('span', { class: 'small muted' }, T('Click items to select them.')) : null),
    h('div', { class: 'row wrap', style: { gap: '6px' } },
      btn(T('Equip on {0} · config {1}', itemName(g.lootId), SE.config), async () => {
        if (await seAskAdapt(es, g)) go({ operation: 'equip_many', items: ids, ship: g.id, config: +SE.config, adapt: true });
      }, 'sm primary', 'download', { disabled: !es.length, title: T('Each item goes where it belongs (ship, drones or P.E.T.) while there is room.') }),
      btn(T('Equip on both configs'), async () => {
        if (await seAskAdapt(es, g)) go({ operation: 'equip_many', items: ids, ship: g.id, config: 1, adapt: true },
          { operation: 'equip_many', items: ids, ship: g.id, config: 2, adapt: true });
      }, 'sm', 'download', { disabled: !es.length, title: T('Each item is equipped in config 1 and config 2 of {0} (as in the game, the same item can be in both).', itemName(g.lootId)) }),
      here.length ? btn(T('Unequip from this config'), () => go({ operation: 'unequip_many', items: here.map(e => e.id), ship: g.id, config: +SE.config }), 'sm', 'upload') : null,
      fitted.length ? btn(T('Unequip everywhere'), () => go({ operation: 'unequip_many', items: fitted.map(e => e.id) }), 'sm', 'upload') : null,
      es.some(e => e.maximum || e.level || e.rng || SE.v.rights[e.lootId]) ? btn(T('Edit…'), () => seMultiEdit(es), 'sm', 'edit',
        { title: T('Set the same values on every selected item: upgrade, P.E.T. level, attributes, ships, rerolls.') }) : null,
      btn(T('Replace…'), () => seReplace(es), 'sm', 'refresh', { disabled: !es.length }),
      btn(T('Duplicate…'), () => seDuplicateMany(es), 'sm', 'copy', { disabled: !es.length }),
      btn(T('Delete'), async () => await confirmBox(T('Delete {0} items?', es.length), fitted.length
        ? T('{0} of them are equipped: they are taken off first. Until you save, Cancel undoes it.', fitted.length) : T('Until you save, Cancel undoes it.'), { ok: T('Delete'), danger: true })
        && go({ operation: 'remove', items: ids }), 'sm danger', 'trash', { disabled: !es.length }),
      btn(T('Clear selection'), () => { SE.sel.clear(); seRender(); }, 'sm ghost', 'x', { disabled: !es.length }),
      btn(T('Done selecting'), () => { seSelClear(); seRender(); }, 'sm ghost')));
}

// the same upgrade level (each item up to its own limit) and/or P.E.T. level for the selection
function seLevelMany(es) {
  const top = Math.max(0, ...es.map(e => e.maximum || 0)), pet = es.some(e => e.level);
  const st = { upgrade: Math.max(0, ...es.map(e => e.upgrade || 0)), level: Math.max(1, ...es.map(e => e.level || 0)), doUp: top > 0, doLv: pet };
  const out = h('b', { class: 'se-lv-value' }, '+' + st.upgrade), seg = h('div', { class: 'seg' });
  const renderSeg = () => seg.replaceChildren(...[1, 2, 3, 4].map(n => h('button', { class: n === st.level ? 'on info' : '', onclick: () => { st.level = n; renderSeg(); } }, T('Lv {0}', n))));
  renderSeg();
  const check = (key, text) => h('label', { class: 'row small', style: { gap: '8px' } }, h('input', { type: 'checkbox', checked: st[key], onchange: e => { st[key] = e.target.checked; } }), text);
  const m = modal({ title: T('Level of {0} items', es.length), body: [
    top ? h('div', { class: 'stack', style: { gap: '8px' } }, check('doUp', T('Upgrade level (each item up to its own limit)')),
      h('div', { class: 'row', style: { gap: '10px' } }, slider({ min: 0, max: top, value: st.upgrade, oninput: e => { st.upgrade = +e.target.value; out.textContent = '+' + st.upgrade; } }), out)) : null,
    pet ? h('div', { class: 'stack', style: { gap: '8px', marginTop: '12px' } }, check('doLv', T('P.E.T. gear and protocol level')), seg) : null],
  foot: [btn(T('Cancel'), () => m.close(), 'ghost'), btn(T('Apply'), async () => {
    const op = { operation: 'level_many', items: es.map(e => e.id) };
    if (st.doUp && top) op.upgrade = st.upgrade;
    if (st.doLv && pet) op.level = st.level;
    m.close();
    if ('upgrade' in op || 'level' in op) seApply(op);
  }, 'primary', 'check')] });
}

// the same values on every selected item: upgrade level, P.E.T. level, random attributes, the ships a module works on, a core's bound ship,
// rerolls and stars. Items whose kind does not take a value are skipped (save_editor: level_many, rng_many).
function seMultiEdit(es) {
  const v = SE.v, up = es.filter(e => e.maximum), pet = es.filter(e => e.level), rng = es.filter(e => e.rng);
  const types = [...new Set(rng.map(e => e.rng.type))], pools = rng.map(e => v.pools[e.lootId]).filter(Boolean);
  const samePool = types.length === 1 && pools.length === rng.length && pools.every(p => JSON.stringify(p.attribute) === JSON.stringify(pools[0].attribute)
    && p.unit === pools[0].unit && p.max_attributes === pools[0].max_attributes);
  const pool = samePool ? pools[0] : null, fraction = pool?.unit === 'fraction';
  const first = rng.find(e => e.rng.attribute);
  const st = { doUp: false, upgrade: Math.max(0, ...up.map(e => e.upgrade || 0)), doLv: false, level: Math.max(1, ...pet.map(e => e.level || 1)),
    doAttr: false, attribute: (first?.rng.attribute || []).map(([a, x]) => [a, fraction ? x * 100 : x]),
    doShips: false, ships: [...(rng.find(e => e.rng.ships)?.rng.ships || [])],
    doShip: false, ship: rng.find(e => e.rng.ship)?.rng.ship || v.ships.find(g => g.active)?.lootId,
    doQLevel: false, qlevel: Math.max(1, ...rng.filter(e => e.rng.type === 'qfc').map(e => e.rng.level || 1)),
    doRight: false, right: pool?.right ?? 0, doStar: false, star: Math.max(0, ...rng.map(e => e.rng.star || 0)) };
  const sections = [];
  const title = (t, extra) => h('div', { class: 'row between' }, h('div', { class: 'lbl' }, t), extra ? h('span', { class: 'small dim' }, extra) : null);
  const check = (key, text) => h('label', { class: 'row small', style: { gap: '8px' } }, h('input', { type: 'checkbox', checked: st[key], onchange: e => { st[key] = e.target.checked; } }), text);
  if (up.length) {
    const out = h('b', { class: 'se-lv-value' }, '+' + st.upgrade), top = Math.max(...up.map(e => e.maximum));
    sections.push(h('div', { class: 'se-edit' }, title(T('Upgrade level'), T('{0} items, each up to its own limit', up.length)),
      h('div', { class: 'row', style: { gap: '10px' } }, h('input', { type: 'checkbox', checked: st.doUp, onchange: e => { st.doUp = e.target.checked; } }),
        slider({ min: 0, max: top, value: st.upgrade, oninput: e => { st.upgrade = +e.target.value; out.textContent = '+' + st.upgrade; } }), out)));
  }
  if (pet.length) {
    const seg = h('div', { class: 'seg' });
    const render = () => seg.replaceChildren(...[1, 2, 3, 4].map(n => h('button', { class: n === st.level ? 'on info' : '', type: 'button',
      onclick: () => { st.level = n; render(); } }, T('Lv {0}', n))));
    render();
    sections.push(h('div', { class: 'se-edit' }, title(T('P.E.T. level'), T('{0} items', pet.length)),
      h('div', { class: 'row', style: { gap: '10px', alignItems: 'center' } }, h('input', { type: 'checkbox', checked: st.doLv, onchange: e => { st.doLv = e.target.checked; } }), seg)));
  }
  if (rng.length && !pool) sections.push(h('div', { class: 'small muted' }, T('Random attributes are left out: the selected items do not share the same attributes.')));
  if (pool) {
    const head = h('div', { class: 'lbl' }, T('Attributes'));
    const lines = h('div', { class: 'se-attr' });
    const renderAttr = () => lines.replaceChildren(...st.attribute.map((n, i) => h('div', { class: 'se-attr-row' },
      h('select', { class: 'input', onchange: e => { n[0] = e.target.value; renderAttr(); } }, pool.attribute.map(a => h('option', { value: a, selected: a === n[0],
        disabled: a !== n[0] && st.attribute.some(m => m[0] === a) }, attributeName(a)))),
      h('label', { class: 'se-percent' }, h('input', { class: 'input num', type: 'number', min: 0, step: 0.1, value: Math.round(n[1] * 100) / 100,
        oninput: e => { n[1] = Math.max(0, +e.target.value || 0); } }), '%'),
      btn('', () => { st.attribute.splice(i, 1); renderAttr(); }, 'ghost sm icon', 'x', { title: T('Remove') }))),
    st.attribute.length < pool.max_attributes ? btn(T('Add attribute'), () => {
      const a = pool.attribute.find(x => !st.attribute.some(m => m[0] === x)); if (a) { st.attribute.push([a, pool.interval[0]]); renderAttr(); }
    }, 'sm ghost', 'plus') : null);
    renderAttr();
    sections.push(h('div', { class: 'se-edit' }, h('div', { class: 'row between' }, head,
      check('doAttr', T('Apply these attributes'))), h('div', { class: 'small dim' }, T('In the game {0}–{1}%, up to {2} attributes', fmtN(pool.interval[0]), fmtN(pool.interval[1]), pool.max_attributes)), lines));
    if (pool.preference) {
      const chips = h('div', { class: 'se-ship-chips' }), sorted = [...v.all_ships].sort((a, b) => itemName(a).localeCompare(itemName(b)));
      const add = h('select', { class: 'input', onchange: e => { if (e.target.value && !st.ships.includes(e.target.value)) st.ships.push(e.target.value); renderShip(); } });
      const renderShip = () => {
        chips.replaceChildren(...st.ships.map((g, i) => h('span', { class: 'chip' }, gameIcon(g, 22, companyLower(v.pilot.company), 'ship'), itemName(g),
          h('button', { class: 'btn ghost sm icon', type: 'button', onclick: () => { st.ships.splice(i, 1); renderShip(); } }, icon('x')))));
        add.replaceChildren(h('option', { value: '' }, T('Add ship…')), ...sorted.filter(g => !st.ships.includes(g)).map(g => h('option', { value: g }, itemName(g))));
      };
      renderShip();
      sections.push(h('div', { class: 'se-edit' }, title(T('Ships it works on')), h('div', { class: 'row small', style: { gap: '8px', marginBottom: '6px' } },
        h('input', { type: 'checkbox', checked: st.doShips, onchange: e => { st.doShips = e.target.checked; } }), T('Apply to every selected module')), chips, add));
    }
    if (pool.max_level) sections.push(h('div', { class: 'se-edit' }, title(T('Bound ship and level')),
      h('div', { class: 'row small', style: { gap: '8px', marginBottom: '8px' } }, h('input', { type: 'checkbox', checked: st.doShip, onchange: e => { st.doShip = e.target.checked; } }),
        T('Bind every selected core to this ship'), h('select', { class: 'input', style: { maxWidth: '240px' }, onchange: e => { st.ship = e.target.value; } },
          [...v.all_ships].sort((a, b) => itemName(a).localeCompare(itemName(b))).map(g => h('option', { value: g, selected: g === st.ship }, itemName(g))))),
      h('div', { class: 'row small', style: { gap: '8px' } }, h('input', { type: 'checkbox', checked: st.doQLevel, onchange: e => { st.doQLevel = e.target.checked; } }),
        T('Level'), h('input', { class: 'input num', type: 'number', min: 1, max: pool.max_level, value: st.qlevel,
          oninput: e => { st.qlevel = Math.max(1, Math.min(pool.max_level, Math.round(+e.target.value) || 1)); } }))));
    if (pool.right) {
      const k = h('span');
      const c = () => k.replaceChildren(stepBox(st.right, pool.right, n => { st.right = n; c(); }));
      c();
      sections.push(h('div', { class: 'se-edit line' }, check('doRight', T('Rerolls left')), k));
    }
    if (pool.star) {
      const stars = h('div', { class: 'se-stars' });
      const c = () => stars.replaceChildren(...Array.from({ length: pool.star + 1 }, (_, n) => h('button', { type: 'button', class: n && n <= st.star ? 'on' : '',
        title: n ? '★'.repeat(n) : T('No stars'), onclick: () => { st.star = n; c(); } }, icon(n ? 'star' : 'x'))));
      c();
      sections.push(h('div', { class: 'se-edit line' }, check('doStar', T('Stars')), stars));
    }
  }
  const m = modal({ title: T('Edit {0} items', es.length), sub: T('Only the values you tick are written; each item keeps its own limits.'), wide: true,
    body: [h('div', { class: 'small muted', style: { marginBottom: '8px' } }, T('Items that do not have a field are left as they are.')), ...sections],
    foot: [btn(T('Cancel'), () => m.close(), 'ghost'), btn(T('Apply'), async () => {
      const ops = [];
      if (st.doUp && up.length) ops.push({ operation: 'level_many', items: up.map(e => e.id), upgrade: st.upgrade });
      if (st.doLv && pet.length) ops.push({ operation: 'level_many', items: pet.map(e => e.id), level: st.level });
      if (pool && rng.length) {
        const r = { operation: 'rng_many', items: rng.map(e => e.id) };
        if (st.doAttr) {
          if (!st.attribute.length) return toast(T('At least one attribute is needed.'), 'err');
          r.attribute = st.attribute.map(([a, x]) => [a, fraction ? x / 100 : x]);
        }
        if (pool.preference && st.doShips) { if (!st.ships.length) return toast(T('Pick at least one ship.'), 'err'); r.ships = st.ships; }
        if (pool.max_level && st.doShip) r.ship = st.ship;
        if (pool.max_level && st.doQLevel) r.level = st.qlevel;
        if (pool.right && st.doRight) r.right = st.right;
        if (pool.star && st.doStar) r.star = st.star;
        if (Object.keys(r).length > 2) ops.push(r);
      }
      if (!ops.length) return m.close();
      m.close();
      if (await seApply(...ops)) { SE.sel.clear(); toast(T('Selected items updated (in the draft).'), 'ok'); }
    }, 'primary', 'check')] });
}

// replace the selection with another item, one for one, where they were equipped (catalog filtered to their slot when they share one)
function seReplace(es) {
  const slots = [...new Set(es.map(e => e.slot))];
  const slot = slots.length === 1 && slots[0] !== 'other' ? slots[0] : null;
  seCatalog({ title: T('Replace {0} items', es.length), slot, pick: async lid => {
    const keep = h('input', { type: 'checkbox', checked: true });
    if (!await confirmBox(T('Replace {0} items with {1}?', es.length, itemName(lid)),
      T('Each one is deleted and a new {0} takes its place (where it was equipped, in every config). Until you save, Cancel undoes it.', itemName(lid)),
      { ok: T('Replace'), detail: es.some(e => e.upgrade) ? h('label', { class: 'row small', style: { gap: '8px', marginTop: '10px' } }, keep, T('Keep the upgrade level (up to the new item’s limit)')) : null })) return;
    if (await seApply({ operation: 'replace', items: es.map(e => e.id), lootId: lid, keep_level: keep.checked })) { SE.sel.clear(); seRender(); }
  } });
}

function seDuplicateMany(es) {
  const count = h('input', { class: 'input num', type: 'number', min: 1, max: 500, value: 1 });
  const m = modal({ title: T('Duplicate {0} items', es.length), body: [h('div', { class: 'small muted' }, T('Each selected item gets this many identical copies (same level, upgrade and attributes), in the inventory.')),
    field(T('Copies of each'), count)],
  foot: [btn(T('Cancel'), () => m.close(), 'ghost'), btn(T('Duplicate'), () => { m.close();
    seApply({ operation: 'duplicate_many', items: es.map(e => e.id), count: Math.max(1, Math.min(500, Math.round(+count.value) || 1)) }); }, 'primary', 'copy')] });
}

// keep at most N unequipped items of each kind (the best upgraded ones stay)
function seTrim(v) {
  const keep = h('input', { class: 'input num', type: 'number', min: 0, value: 1 });
  const sel = [...new Set([...SE.sel].map(i => SE.idx.get(i)?.lootId).filter(Boolean))];
  const only = h('input', { type: 'checkbox', checked: sel.length > 0, disabled: !sel.length });
  const m = modal({ title: T('Clean up the inventory'), sub: T('Deletes the surplus of each kind of unequipped item; equipped items are never touched. The most upgraded ones are kept.'),
    body: [field(T('Keep at most, of each kind'), keep), h('label', { class: 'row small', style: { gap: '8px', marginTop: '10px' } }, only,
      sel.length ? T('Only the kinds of the selected items ({0})', sel.length) : T('Only the kinds of the selected items (select some first)'))],
    foot: [btn(T('Cancel'), () => m.close(), 'ghost'), btn(T('Clean up'), () => { m.close();
      seApply({ operation: 'trim', keep: Math.max(0, Math.round(+keep.value) || 0), lootIds: only.checked ? sel : undefined }); }, 'danger', 'trash')] });
}

const SE_SORT = [['name', N('Name')], ['kind', N('Kind')], ['count', N('Quantity')], ['upgrade', N('Upgrade')], ['new', N('Newest')]];
const SE_INV_FILTER = [['all', N('All')], ['compat', N('Compatible')], ['incompat', N('Incompatible')], ['unrolled', N('Attributes not rolled')],
  ['unupgraded', N('Not upgraded')]];
function seInventory(v) {
  const g = seShip(v), ro = v.read_only;
  // by default the items that can still go into the selected config: equipped nowhere, or only in the ship's other config (shown with a badge)
  const basePool = SE.invEquipped ? v.inventory : v.inventory.filter(seIsUsable);
  const compat = e => seAdaptKind(e, g.lootId);
  const pool = basePool.filter(e => SE.invFilter === 'compat' ? !compat(e) : SE.invFilter === 'incompat' ? !!compat(e)
    : SE.invFilter === 'unrolled' ? !!(e.rng && !(e.rng.attribute && e.rng.attribute.length))
      : SE.invFilter === 'unupgraded' ? !!(e.maximum && !e.upgrade) : true);
  const equipOp = (id, config, adapt) => ({ operation: 'equip_many', items: [id], ship: g.id, config: config || +SE.config, ...(adapt ? { adapt: true } : {}) });
  const kinds = [...new Set(pool.map(e => e.slot))];
  if (SE.invKind !== 'all' && !kinds.includes(SE.invKind)) SE.invKind = 'all';
  const q = SE.search.toLowerCase();
  const entries = pool.filter(e => (SE.invKind === 'all' || e.slot === SE.invKind) && (!q || itemName(e.lootId).toLowerCase().includes(q) || e.lootId.includes(q)));
  // groups: identical items (same kind, upgrade, level; equipped ones by where they are) in one tile, or each item alone
  const gr = {};
  for (const e of entries) {
    const k = SE.invGroup ? [e.lootId, e.upgrade || 0, e.level || 0, e.rng ? e.id : '', seIsEquipped(e) ? e.ship + ':' + e.configs.join(',') : ''].join('|') : e.id;
    (gr[k] = gr[k] || []).push(e);
  }
  const by = { name: (a, b) => 0, kind: (a, b) => slotName(a[0].slot).localeCompare(slotName(b[0].slot)), count: (a, b) => b.length - a.length,
    upgrade: (a, b) => (b[0].upgrade || 0) - (a[0].upgrade || 0), new: (a, b) => Math.max(...b.map(e => e.id)) - Math.max(...a.map(e => e.id)) }[SE.invSort] || (() => 0);
  const groups = Object.values(gr).sort((a, b) => by(a, b) || itemName(a[0].lootId).localeCompare(itemName(b[0].lootId)));
  const tile = es => {
    const e = es[0], ids = es.map(x => x.id), n = ids.filter(i => SE.sel.has(i)).length, where = seWhere(e);
    const can = e.targets.length > 0, usable = can && seIsUsable(e), here = e.ship === g.id && e.configs.includes(String(SE.config));
    const other = String(3 - SE.config), both = e.ship === g.id && e.configs.length > 1, ak = usable ? seAdaptKind(e, g.lootId) : null;
    const equip = (config) => seAskAdapt([e], g).then(ok => ok && seApply(equipOp(e.id, config, !!ak)));
    return seItemButton({ class: 'se-inv-item' + (n ? ' picked' : '') + (seIsEquipped(e) ? ' fitted' : '') + (ak ? ' incompat' : ''), type: 'button',
      draggable: !ro, ondragstart: ev => seDragStart(ev, e.id, null), ondragend: seDragEnd,
      title: usable && !SE.selMode ? T('Right-click: equip on config {0}', SE.config)
        + (ak === 'module' ? ' — ' + T('{0} is added to the module’s ships.', itemName(g.lootId))
          : ak === 'qfc' ? ' — ' + T('The core is bound to {0}.', itemName(g.lootId)) : '') : where || undefined,
      onclick: ev => { if (ro) return; if (SE.selMode) return seSelToggle(ids); popMenu(ev.currentTarget, [
        usable ? { label: T('Equip on {0} · config {1}', itemName(g.lootId), SE.config) + (ak ? ' (' + T('adapt') + ')' : ''), ic: 'download', fn: () => equip() } : null,
        can && !both && (!e.ship || e.ship === g.id) ? { label: T('Equip on both configs'), ic: 'download',
          fn: () => seAskAdapt([e], g).then(ok => ok && seApply(...['1', '2'].filter(c => !e.configs.includes(c)).map(c => equipOp(e.id, +c, !!ak)))) } : null,
        here ? { label: T('Unequip from config {0}', SE.config), ic: 'upload', fn: () => seApply({ operation: 'unequip_many', items: [e.id], ship: g.id, config: +SE.config }) } : null,
        e.ship === g.id && e.configs.includes(other) && !here ? { label: T('Unequip from config {0}', other), ic: 'upload',
          fn: () => seApply({ operation: 'unequip_many', items: [e.id], ship: g.id, config: +other }) } : null,
        seIsEquipped(e) ? { label: T('Unequip everywhere'), ic: 'upload', fn: () => seApply({ operation: 'unequip_many', items: ids }) } : null,
        seIsEditable(e) ? { label: T('Edit…'), ic: 'edit', fn: () => seEdit(e) } : null,
        { label: T('Duplicate…'), ic: 'copy', fn: () => seDuplicate(e) },
        { label: es.length > 1 ? T('Replace all ({0})…', es.length) : T('Replace…'), ic: 'refresh', fn: () => seReplace(es) },
        { label: T('Select several…'), ic: 'check', fn: () => { SE.selMode = true; seSelToggle(ids); } },
        '-',
        { label: T('Delete one'), ic: 'trash', danger: true, fn: () => seApply({ operation: 'remove', items: [e.id] }) },
        es.length > 1 ? { label: T('Delete all ({0})', es.length), ic: 'trash', danger: true, fn: () => seApply({ operation: 'remove', items: ids }) } : null,
      ].filter(Boolean)); },
      // right-click: equip one of them on the selected config (in selection mode: deselect one)
      oncontextmenu: ev => { if (ro) return; ev.preventDefault();
        if (SE.selMode) { if (n) { SE.sel.delete(ids.find(i => SE.sel.has(i))); seRender(); } return; }
        const x = es.find(seIsUsable); if (can && x) seAskAdapt([x], g).then(ok => ok && seApply(equipOp(x.id, undefined, !!seAdaptKind(x, g.lootId)))); } },
    e, itemIcon(e.lootId, 54), ...lvlBadge(e),
    es.length > 1 ? h('span', { class: 'se-qty' }, (n && n < es.length ? n + '/' : '') + '×' + es.length) : null,
    n ? h('span', { class: 'se-tick' }, icon('check')) : null,
    h('span', { class: 'name' }, itemName(e.lootId)), where ? h('span', { class: 'se-where' + (here ? ' here' : '') }, where) : null);
  };
  const shown = groups.flat().map(e => e.id);
  const toggle = (on, text, fn) => h('label', { class: 'row small se-toggle' }, h('input', { type: 'checkbox', checked: on, onchange: e => { fn(e.target.checked); seRender(); } }), text);
  return h('div', { class: 'stack' },
    h('div', { class: 'card se-card' }, h('div', { class: 'row wrap', style: { gap: '10px' } },
      h('input', { class: 'input game-search', placeholder: T('Search…'), value: SE.search, oninput: e => seSearch(e, v => { SE.search = v; }) }),
      h('label', { class: 'row small', style: { gap: '6px' } }, T('Sort'), h('select', { class: 'input', style: { width: 'auto' }, onchange: e => { SE.invSort = e.target.value; seRender(); } },
        SE_SORT.map(([k, t]) => h('option', { value: k, selected: k === SE.invSort }, T(t))))),
      h('span', { class: 'spacer' }),
      ro ? null : seSelModeButton(),
      ro ? null : btn(T('Clean up…'), () => seTrim(v), 'sm', 'trash', { title: T('Keep at most N unequipped items of each kind.') }),
      ro ? null : btn(T('Add item'), () => seCatalog({}), 'primary sm', 'plus')),
    h('div', { class: 'row wrap between', style: { gap: '12px', marginTop: '12px' } }, shipPicker(v, g),
      h('span', { class: 'small muted' }, SE.invEquipped ? T('All items, with where they are equipped.')
        : T('Items you can still equip in config {0}: free ones, and those only in config {1} (badge).', SE.config, 3 - SE.config))),
    h('div', { class: 'row wrap', style: { gap: '16px', marginTop: '10px' } },
      toggle(SE.invGroup, T('Group identical items'), x => { SE.invGroup = x; }),
      toggle(SE.invEquipped, T('Also show equipped items'), x => { SE.invEquipped = x; }),
      h('div', { class: 'seg', style: { flexWrap: 'wrap' } }, SE_INV_FILTER.map(([k, t]) => h('button', { class: SE.invFilter === k ? 'on info' : '',
        type: 'button', onclick: () => { SE.invFilter = k; seRender(); } }, T(t)))),
      h('span', { class: 'small muted' }, T('{0} items · {1} kinds', fmtN(entries.length), new Set(entries.map(e => e.lootId)).size)),
      SE.selMode && shown.length ? h('span', { class: 'row', style: { gap: '6px' } },
        btn(T('Select all shown'), () => { shown.forEach(i => SE.sel.add(i)); seRender(); }, 'sm ghost'),
        btn(T('Invert'), () => { shown.forEach(i => SE.sel.has(i) ? SE.sel.delete(i) : SE.sel.add(i)); seRender(); }, 'sm ghost')) : null),
    kinds.length > 1 ? h('div', { class: 'seg', style: { marginTop: '12px', flexWrap: 'wrap' } }, ['all', ...kinds].map(t => h('button', { class: t === SE.invKind ? 'on info' : '',
      onclick: () => { SE.invKind = t; seRender(); } }, t === 'all' ? T('All') : t === 'design' ? T('Drone designs') : t === 'visual' ? T('Drone looks') : slotName(t)))) : null),
    entries.length ? h('div', { class: 'card se-card', ondragover: ev => { if (SE.drag?.place) { ev.preventDefault(); ev.currentTarget.classList.add('drop'); } },
      ondragleave: seDragLeave, ondrop: seDropInventory }, h('div', { class: 'se-inv' + (SE.selMode ? ' selecting' : '') }, groups.map(tile)))
      : h('div', { class: 'card empty' }, icon('box'), h('div', null, pool.length ? T('No items match the search.') : T('Inventory is empty: everything is equipped.'))));
}


function seAmmo(v) {
  const ro = v.read_only, groups = {};
  for (const c of v.ammunition) if (!SE.ammoFilled || c[1]) (groups[c[2]] = groups[c[2]] || []).push(c);
  const box = ([l, n]) => h('div', { class: 'se-pocket' + (n ? '' : ' zero') }, itemIcon(l, 44), h('div', { class: 'grow', style: { minWidth: 0 } },
    h('div', { class: 'se-pocket-name', title: l }, itemName(l)), numberBox(n, x => seApply({ operation: 'ammunition', counts: { [l]: x } }), { max: 1e12, cls: 'wide' })));
  const bulkSet = async entries => { const s = await promptBox(T('Same amount for all'), T('Quantity'), '100000'); if (s == null) return;
    const n = Math.max(0, Math.round(+s) || 0); seApply({ operation: 'ammunition', counts: Object.fromEntries(entries.map(c => [c[0], n])) }); };
  const full = h('input', { type: 'checkbox', checked: SE.ammoFilled, onchange: e => { SE.ammoFilled = e.target.checked; seRender(); } });
  return h('div', { class: 'stack' },
    h('div', { class: 'card se-card row wrap', style: { gap: '14px' } }, h('label', { class: 'row small' }, h('span', { class: 'switch' }, full, h('span')), T("Show only what's in stock")),
      h('span', { class: 'spacer' }), h('span', { class: 'small muted' }, T('{0} types in total, {1} in stock.', v.ammunition.length, v.ammunition.filter(c => c[1]).length)),
      ro ? null : btn(T('Same amount for all…'), () => bulkSet(v.ammunition), 'sm ghost', 'edit')),
    ...SE_AMMO.filter(([k]) => groups[k]).map(([k, name]) => seCard(null, null,
      h('div', { class: 'row between', style: { marginBottom: '12px' } }, h('h2', { style: { margin: 0 } }, icon('ammo'), T(name)),
        ro ? null : btn(T('Same amount for all…'), () => bulkSet(groups[k]), 'sm ghost', 'edit')),
      h('div', { class: 'se-pockets' }, groups[k].map(box)))));
}

function seResources(v) {
  const ro = v.read_only, d = v.state, q = SE.resourceSearch.toLowerCase();
  const ore = ([t, l, n]) => h('div', { class: 'se-pocket' + (n ? '' : ' zero') }, itemIcon(l, 44), h('div', { class: 'grow', style: { minWidth: 0 } },
    h('div', { class: 'se-pocket-name' }, itemName(l)), numberBox(n, x => seApply({ operation: 'ore', counts: { [t]: x } }), { max: 1e9, cls: 'wide' })));
  const sources = v.sources.filter(([l]) => !q || l.includes(q) || itemName(l).toLowerCase().includes(q));
  const bulk = async (entries, key) => {
    const s = await promptBox(T('Same amount for all'), T('Quantity'), '100000');
    if (s == null) return;
    const n = Math.max(0, Math.round(+s) || 0);
    seApply({ operation: key, counts: Object.fromEntries(entries.map(x => [x[0], n])) });
  };
  return h('div', { class: 'stack' },
    seCard(null, null, h('div', { class: 'row wrap between', style: { gap: '10px', marginBottom: '12px' } }, h('h2', { style: { margin: 0 } }, icon('gem'), T('Ores')),
      h('div', { class: 'row', style: { gap: '8px' } }, h('span', { class: 'pill' }, icon('box'), T('Cargo'), ' ', h('b', null, fmtN(d.cargo) + ' / ' + fmtN(d.cargo_max))),
        ro ? null : btn(T('Same amount for all…'), () => bulk(v.ores, 'ore'), 'sm ghost', 'edit'))),
    h('div', { class: 'se-pockets' }, v.ores.map(ore))),
    seCard(null, null, h('div', { class: 'row wrap between', style: { gap: '10px', marginBottom: '12px' } }, h('h2', { style: { margin: 0 } }, icon('gift'), T('Collectibles and other resources')),
      h('div', { class: 'row', style: { gap: '8px' } }, h('input', { class: 'input game-search', placeholder: T('Search…'), value: SE.resourceSearch,
        oninput: e => seSearch(e, v => { SE.resourceSearch = v; }) }),
      ro ? null : btn(T('Same amount for all…'), () => bulk(sources, 'source'), 'sm ghost', 'edit'),
      ro ? null : btn(T('Add resource'), () => seCatalog({ multiplier: 'source', title: T('Resources') }), 'primary sm', 'plus'))),
    sources.length ? h('div', { class: 'se-pockets' }, sources.map(([l, n]) => h('div', { class: 'se-pocket' }, itemIcon(l, 44), h('div', { class: 'grow', style: { minWidth: 0 } },
      h('div', { class: 'se-pocket-name', title: l }, itemName(l)), h('div', { class: 'row', style: { gap: '4px' } }, numberBox(n, x => seApply({ operation: 'source', counts: { [l]: x } }), { max: 1e12, cls: 'wide' }),
        ro ? null : btn('', () => seApply({ operation: 'source', counts: { [l]: 0 } }), 'ghost sm icon', 'x', { title: T('Remove') }))))))
      : h('div', { class: 'empty' }, T('No resources.'))));
}

function seBoosters(v) {
  const ro = v.read_only;
  const row = ([l, sec]) => {
    const hour = h('input', { class: 'input num', type: 'number', min: 0, step: 0.5, value: Math.round(sec / 360) / 10, disabled: ro,
      onchange: e => { const s = Math.max(0, Math.round((+e.target.value || 0) * 3600)); if (s !== sec) seApply({ operation: 'booster', durations: { [l]: s } }); } });
    return h('div', { class: 'se-boost' }, itemIcon(l, 48), h('div', { class: 'grow', style: { minWidth: 0 } }, h('b', null, itemName(l)), h('div', { class: 'small muted' }, T('{0} left', fmtDur(sec)))),
      h('label', { class: 'row small' }, hour, T('hours')), ro ? null : btn('', () => seApply({ operation: 'booster', durations: { [l]: 0 } }), 'ghost sm icon', 'x', { title: T('Remove') }));
  };
  const bulkSet = async () => {
    const s = await promptBox(T('Same time for all'), T('Hours'), '24');
    if (s == null) return;
    const sec = Math.max(0, Math.round((+s || 0) * 3600));
    seApply({ operation: 'booster', durations: Object.fromEntries(v.boosters.map(([l]) => [l, sec])) });
  };
  return h('div', { class: 'stack' },
    h('div', { class: 'card se-card row wrap', style: { gap: '10px' } }, h('span', { class: 'small muted grow' }, T('A booster granted from the editor works like one dropped by an alien: it only runs while the game is on.')),
      ro || !v.boosters.length ? null : btn(T('Same time for all…'), bulkSet, 'sm ghost', 'edit'),
      ro ? null : btn(T('Add booster'), () => seCatalog({ multiplier: 'booster', title: T('Boosters') }), 'primary sm', 'plus')),
    v.boosters.length ? h('div', { class: 'card se-card se-boosts' }, v.boosters.map(row)) : h('div', { class: 'card empty' }, icon('zap'), h('div', null, T('No active boosters.'))));
}

// named ship setups (save_editor.op_loadout): save the selected ship's current setup, apply a preset here, or delete it. They are kept in
// the save, so they travel with it and its backups; the same item is reused when it is free or on this ship, otherwise a copy is made.
function seLoadouts(v, g) {
  const list = v.loadouts || [], shipName = itemName(g.lootId), name = h('input', { class: 'input', maxlength: 40, placeholder: T('Preset name') });
  const apply = async lo => {
    if (!await confirmBox(T('Apply "{0}"?', lo.name), T('The setup is written onto {0}: its configs, drones and P.E.T. equipment are replaced. Free items are reused; items on another ship are copied. Unstable modules and QFCs are adapted to this ship.', shipName), { ok: T('Apply') })) return;
    m.close();
    seApply({ operation: 'loadout', action: 'apply', id: lo.id, ship: g.id, adapt: true });
  };
  const m = modal({ title: T('Loadouts'), wide: true, sub: T('Named setups saved in this save. They are written into the draft until Save.'),
    body: [h('div', { class: 'row wrap', style: { gap: '8px', marginBottom: '12px' } }, field(T('Save {0} as a preset', shipName), name),
      btn(T('Save preset'), () => {
        const n = name.value.trim(); if (!n) return toast(T('A name is needed.'), 'err');
        m.close(); seApply({ operation: 'loadout', action: 'save', ship: g.id, name: n });
      }, 'primary', 'save')),
      list.length ? h('div', { class: 'se-loadouts' }, list.map(lo => h('div', { class: 'se-loadout' },
        h('div', { class: 'grow', style: { minWidth: 0 } }, h('b', null, lo.name),
          h('div', { class: 'small muted' }, itemName(lo.ship) + ' · ' + fmtWhen(new Date((lo.saved || 0) * 1000).toISOString()))),
        btn(T('Apply here'), () => apply(lo), 'sm primary', 'check'),
        btn('', async () => await confirmBox(T('Delete "{0}"?', lo.name), T('The preset is removed from the save (the draft until Save).'), { ok: T('Delete'), danger: true })
          && seApply({ operation: 'loadout', action: 'delete', id: lo.id }), 'ghost sm icon', 'trash', { title: T('Delete') }))))
        : h('div', { class: 'empty' }, icon('layers'), h('div', null, T('No presets yet.')))],
    foot: [btn(T('Close'), () => m.close(), 'ghost')] });
}

// Skylab (the pilot's station): modules, storage, robots and transport (save_editor.op_skylab). Unlike the in-game Skylab page, the editor
// writes the state directly: no costs or waiting times, and the draft can still be discarded. Modules can be edited one by one or several at once.
function seSkylab(v) {
  const s = v.skylab, ro = v.read_only;
  for (const id of [...SE.skSel]) if (!s.modules.some(m => m.id === id)) SE.skSel.delete(id);
  const sel = s.modules.map(m => m.id).filter(id => SE.skSel.has(id));
  const op = mods => seApply({ operation: 'skylab', modules: mods });
  const many = (ids, x) => op(Object.fromEntries(ids.map(id => [id, x])));
  const setLevel = async ids => {
    const t = await promptBox(ids.length > 1 ? T('Level for {0} modules', ids.length) : T('Module level'), T('Level'), '20');
    if (t == null) return;
    const n = Math.max(0, Math.round(+t) || 0);
    op(Object.fromEntries(ids.map(id => { const m = s.modules.find(x => x.id === id); return [id, { level: m ? Math.min(n, m.maximum) : n }]; })));
  };
  const icon_ = id => SK_ORE[id] ? itemIcon('resource_ore_' + SK_ORE[id], 40) : h('span', { class: 'se-sky-icon' }, icon('lab'));
  const card = m => {
    const id = m.id, on = SE.skSel.has(id), w = m.warnings || [];
    const lv = h('b', { class: 'se-lv-value sm' }, m.level);
    return h('div', { class: 'card se-sky-module' + (on ? ' picked' : '') + (m.level ? '' : ' off') + (w.length ? ' warn' : '') },
      h('div', { class: 'se-sky-head' },
        h('input', { type: 'checkbox', checked: on, disabled: ro, title: T('Select for the actions below'),
          onchange: () => { on ? SE.skSel.delete(id) : SE.skSel.add(id); seRender(); } }),
        icon_(id),
        h('div', { class: 'grow', style: { minWidth: 0 } }, h('b', null, skModuleName(id)),
          h('div', { class: 'small muted' }, T('Level {0} / {1}', m.level, m.maximum) + (m.remaining != null ? ' · ' + T('upgrading: {0} left', fmtDur(m.remaining)) : ''))),
        m.level ? badge(m.enabled ? T('Running') : T('Off'), m.enabled ? 'ok' : 'warn') : badge(T('Not built'), '')),
      h('div', { class: 'se-sky-row' },
        slider({ min: 0, max: m.maximum, value: m.level, disabled: ro, oninput: e => { lv.textContent = e.target.value; },
          onchange: e => +e.target.value !== m.level && op({ [id]: { level: +e.target.value } }) }), lv,
        m.toggleable && m.level ? h('label', { class: 'switch', title: m.enabled ? T('Switch off') : T('Switch on') },
          h('input', { type: 'checkbox', checked: m.enabled, disabled: ro, onchange: e => op({ [id]: { enabled: e.target.checked } }) }), h('span')) : null,
        m.remaining != null ? btn(T('Cancel upgrade'), () => op({ [id]: { cancel: true } }), 'sm ghost', 'x', { disabled: ro }) : null),
      h('div', { class: 'row wrap', style: { gap: '6px' } }, m.production ? badge(T('{0} / h', fmtN(m.production)), '') : null,
        m.energy ? badge(T('{0} energy', fmtN(m.energy)), 'orange') : null,
        m.efficiency ? badge(T('efficiency {0}%', m.efficiency), '') : null,
        w.includes('base') ? badge(T('Above the base module'), 'warn') : null,
        w.includes('xeno') ? badge(T('Above the Xeno module'), 'warn') : null,
        w.includes('energy') ? badge(T('Not enough energy'), 'err') : null));
  };
  const wn = s.warnings || {}, broke = [];
  if (wn.base) broke.push(T('A module is above the base module.'));
  if (wn.xeno) broke.push(T('The Promerium refinery is above the Xeno module.'));
  if (wn.energy) broke.push(T('The running modules use more energy than the solar module gives.'));
  const warn = broke.length ? h('div', { class: 'alert warning' }, icon('alert'), h('div', { class: 'grow' },
    h('b', null, T('The game would refuse this station')), h('div', null, broke.join(' '))),
    btn(T('Fix automatically'), () => seApply({ operation: 'skylab', fix: true }), 'sm primary', 'wrench',
      { title: T('Raises the base and Xeno modules and the solar module; switches modules off only if energy is still short.') })) : null;
  const maxAll = async () => {
    if (!await confirmBox(T('Every station module to its highest level?'), T('Written straight into the draft: the game’s costs and waiting times do not apply. Discard undoes it.'), { ok: T('Set the highest level') })) return;
    op(Object.fromEntries(s.modules.map(m => [m.id, { level: m.maximum }])));
  };
  const storage = s.ores.map(([id, n, cap, name]) => h('div', { class: 'se-pocket' + (n ? '' : ' zero') }, itemIcon('resource_ore_' + name.toLowerCase(), 40),
    h('div', { class: 'grow', style: { minWidth: 0 } }, h('div', { class: 'se-pocket-name' }, oreName(name)),
      h('div', { class: 'row between small muted' }, h('span', null, T('Capacity {0}', fmtN(cap))), h('span', null, fmtN(n)))),
    numberBox(n, x => seApply({ operation: 'skylab', storage: { [id]: x } }), { max: 1e12, cls: 'wide' })));
  const robots = Object.entries(s.robots || {}).filter(([, r]) => r.active || r.stored);
  return h('div', { class: 'stack' },
    seCard(T('Station modules'), 'lab', h('p', { class: 'desc' }, T('The Skylab of this pilot. The editor writes levels and storage directly (no cost, no waiting); changes stay in the draft until Save.')),
      warn,
      h('div', { class: 'row wrap', style: { gap: '8px' } },
        h('span', { class: 'pill' + (s.energy.used > s.energy.solar ? ' err' : '') }, T('Energy'), ' ', h('b', null, fmtN(s.energy.used) + ' / ' + fmtN(s.energy.solar))),
        h('span', { class: 'small muted' }, T('{0} modules', s.modules.length)),
        h('span', { class: 'spacer' }),
        ro ? null : btn(T('Select all'), () => { s.modules.forEach(m => SE.skSel.add(m.id)); seRender(); }, 'sm ghost', 'check'),
        ro ? null : btn(T('All to max…'), maxAll, 'sm', 'zap', { title: T('Every module to its highest level at once.') }))),
    sel.length ? h('div', { class: 'card se-sky-sel' }, h('b', null, T('{0} modules selected', sel.length)),
      btn(T('Set level…'), () => setLevel(sel), 'sm', 'edit', { disabled: ro }),
      btn(T('Switch on'), () => many(sel, { enabled: true }), 'sm ghost', { disabled: ro }),
      btn(T('Switch off'), () => many(sel, { enabled: false }), 'sm ghost', { disabled: ro }),
      btn(T('Clear selection'), () => { SE.skSel.clear(); seRender(); }, 'sm ghost', 'x')) : null,
    h('div', { class: 'se-sky-grid' }, s.modules.map(card)),
    seCard(T('Storage'), 'gem', h('div', { class: 'se-pockets' }, storage)),
    seCard(T('Robots and transport'), 'cpu',
      robots.length ? h('div', { class: 'kv' }, robots.map(([id, r]) => h('div', null, skModuleName(id),
        h('b', null, T('{0} active', r.active) + (r.stored ? ' · ' + T('{0} in storage', r.stored) : ''))))) : null,
      s.transport ? h('div', { class: 'small muted', style: { marginTop: robots.length ? '8px' : 0 } },
        T('Transport under way: {0} left, {1} ores.', fmtDur(s.transport.remaining), fmtN(s.transport.cargo)))
        : h('div', { class: 'small muted' }, T('No transport under way.'))));
}

function seMaintenance(v) {
  const ro = v.read_only, d = v.state;
  const row = (iconEl, title, description, ...button) => h('div', { class: 'se-maintenance' }, h('span', { class: 'se-maintenance-icon' }, icon(iconEl)),
    h('div', { class: 'grow' }, h('b', null, title), h('div', { class: 'small muted' }, description)), ...button);
  const boxes = Object.fromEntries(SE_RESET.map(([k]) => [k, h('input', { type: 'checkbox', disabled: ro })]));
  return h('div', { class: 'stack' },
    seCard(T('Ship and location'), 'wrench',
      row('heart', T('Repair ship'), T('HP {0} / {1}, shield {2} / {3}.', fmtN(d.hp), fmtN(d.max_hp), fmtN(d.shield), fmtN(d.shield_max)),
        btn(T('Repair'), () => seApply({ operation: 'repair' }), 'sm', 'wrench', { disabled: ro || (d.hp >= d.max_hp && d.shield >= d.shield_max) })),
      row('map', T('Move to home station'), T("Now on {0}; the company's home map is {1}. Use it if you got stuck on a map.", d.map_name, d.main_map),
        btn(T('Move'), () => seApply({ operation: 'home_base' }), 'sm', 'map', { disabled: ro })),
      row('sliders', T('Key bindings'), T("Back to default (the in-game Settings > Reset doesn't reach the server)."),
        btn(T('Reset to default'), async () => await confirmBox(T('Reset key bindings to default?'), T('Your own key bindings are deleted.'), { ok: T('Revert') }) && seApply({ operation: 'keybinds' }),
          'sm', 'undo', { disabled: ro }))),
    seCard(T('Reset state'), 'refresh', h('div', { class: 'stack', style: { gap: '8px' } },
      SE_RESET.map(([k, t]) => h('label', { class: 'row small' }, h('span', { class: 'switch' }, boxes[k], h('span')), T(t)))),
    h('div', { class: 'row', style: { justifyContent: 'flex-end', marginTop: '12px' } }, btn(T('Reset selected'), () => {
      const b = SE_RESET.map(([k]) => k).filter(k => boxes[k].checked);
      if (!b.length) return toast(T('Pick something to reset.'), 'err');
      seApply({ operation: 'reset', sections: b });
    }, 'sm', 'refresh', { disabled: ro }))),
    h('div', { class: 'small dim' }, T('All changes stay in a draft first; pressing Save writes them to the save and backs up its previous state.')));
}

const SE_RENDER = { pilot: sePilot, hangar: seHangar, drones: seDrones, pet: sePet, inventory: seInventory, ammunition: seAmmo, sources: seResources,
  boosters: seBoosters, skylab: seSkylab, maintenance: seMaintenance, stats: seStats };

// Statistics (save_editor.stats; editable since 2026-11-26: save_editor.op_stats): rank points and their parts, kills, deaths, gates and
// their times, best results of the modes. The values computed from elsewhere (EP, honor, level, alien and player points) are shown, their
// sources are edited (the Pilot tab, the kill tables).
const SE_POINTS = [['ExperiencePoints', N('Experience (EP)')], ['honorPoints', N('Honor')], ['yourLevel', N('Level')], ['npcShotPoints', N('Alien points')],
  ['playerShotPoints', N('Player points')], ['missionsCompleted', N('Quests finished')], ['daysSinceRegistration', N('Days since registration')],
  ['DestroyedByEnemies', N('Destroyed by enemies')], ['DestroyedByRadiationZone', N('Radiation deaths')], ['friendlyPlayersDestroyed', N('Friendly kills')]];
const seDuration = sec => sec ? (sec >= 3600 ? Math.floor(sec / 3600) + ':' : '') + String(Math.floor(sec / 60) % 60).padStart(sec >= 3600 ? 2 : 1, '0') + ':' + String(sec % 60).padStart(2, '0') : '—';
// "1:02:03", "2:03" or seconds -> seconds (NaN when unreadable)
const seParseDuration = t => { t = String(t).trim(); if (!t || t === '—') return 0;
  const p = t.split(':').map(Number); if (p.some(x => !Number.isFinite(x) || x < 0)) return NaN; return p.reduce((a, x) => a * 60 + x, 0); };
function seDurationBox(sec, update) {
  return h('input', { class: 'input num', value: sec ? seDuration(sec) : '', placeholder: '—', disabled: SE.v.read_only, style: { width: '90px' },
    onchange: e => { const n = seParseDuration(e.target.value); if (!Number.isFinite(n)) { e.target.value = sec ? seDuration(sec) : ''; return; }
      if (Math.round(n) !== (sec || 0)) update(Math.round(n)); },
    onkeydown: e => { if (e.key === 'Enter') e.target.blur(); } });
}
// a kill table: each kind's count editable (0 removes it), a picker adds a kind
function seKillTable(rows, names, key, titles, empty, withPoints) {
  const ro = SE.v.read_only, op = (k, n) => seApply({ operation: 'stats', [key]: { [k]: n } });
  const have = new Set(rows.map(r => r[r.length - 1]));
  const pick = h('select', { class: 'input', disabled: ro, style: { maxWidth: '260px' } },
    h('option', { value: '' }, T('Add…')), names.filter(([k]) => !have.has(k)).map(([k, n]) => h('option', { value: k }, n)));
  const add = h('div', { class: 'row', style: { gap: '8px', marginTop: '8px' } }, pick,
    btn(T('Add'), () => pick.value && op(pick.value, 1), 'ghost', 'plus', { disabled: ro }));
  const body = rows.length ? h('div', { class: 'bt-table' }, h('table', { class: 'table' },
    h('thead', null, h('tr', null, titles.map(x => h('th', null, x)))),
    h('tbody', null, rows.map(r => { const k = r[r.length - 1], n = r[1];
      return h('tr', null, h('td', null, r[0]), h('td', { class: 'num' }, numberBox(n, x => op(k, x), { max: 1e9 })),
        withPoints ? h('td', { class: 'num' }, fmtN(r[2] * n)) : null); }))))
    : h('div', { class: 'small muted' }, empty);
  return h('div', null, body, add);
}
function seStats(v) {
  const s = v.stats || {}, p = s.points || {}, ro = v.read_only;
  const op = x => seApply(Object.assign({ operation: 'stats' }, x));
  const num = (n, key, max = 1e9) => numberBox(n || 0, x => op({ [key]: x }), { max });
  const line = (name, ctrl) => h('div', { class: 'row', style: { alignItems: 'center', gap: '8px' } }, h('span', { class: 'grow muted' }, name), ctrl);
  const gateRow = k => h('tr', null, h('td', null, k.name),
    h('td', { class: 'num' }, numberBox(k.done || 0, x => op({ gate: { key: k.key, done: x } }), { max: 1e6 })),
    h('td', { class: 'num' }, seDurationBox(k.best, x => op({ gate: { key: k.key, best: x } }))),
    h('td', { class: 'num' }, seDurationBox(k.last, x => op({ gate: { key: k.key, last: x } }))));
  const listed = new Set((s.gates || []).map(k => k.key));
  const gatePick = h('select', { class: 'input', disabled: ro, style: { maxWidth: '260px' } }, h('option', { value: '' }, T('Add…')),
    (s.gate_names || []).filter(([k]) => !listed.has(k)).map(([k, n]) => h('option', { value: k }, n)));
  return h('div', { class: 'stack' },
    seCard(T('Rank points'), 'star', h('div', { class: 'row wrap', style: { gap: '8px', marginBottom: '8px' } },
      badge(T('Rank points') + ': ' + fmtN(p.rankPoints || 0), 'info')),
      h('div', { class: 'se-stats' }, SE_POINTS.map(([k, name]) => h('div', { class: 'row' }, h('span', { class: 'grow muted' }, T(name)), h('b', null, fmtN(p[k] || 0))))),
      h('div', { class: 'small muted', style: { marginTop: '6px' } }, T('EP, honor and level are edited in the Pilot tab; alien and player points come from the kill tables below.'))),
    seCard(T('Account'), 'info', h('div', { class: 'stack', style: { gap: '6px' } },
      line(T('Days since registration'), num(p.daysSinceRegistration, 'days', 36500)),
      line(T('Time played') + ' (' + T('hours') + ')', numberBox(Math.floor((s.play_sec || 0) / 3600), x => op({ play_sec: x * 3600 + (s.play_sec || 0) % 3600 }), { max: 1e6 })))),
    seCard(T('Gates'), 'globe', (s.gates || []).length ? h('div', { class: 'bt-table' }, h('table', { class: 'table' },
      h('thead', null, h('tr', null, [T('Gate'), T('Completions'), T('Best time'), T('Last time')].map(x => h('th', null, x)))),
      h('tbody', null, (s.gates || []).map(gateRow)))) : h('div', { class: 'small muted' }, T('No gates completed yet.')),
      h('div', { class: 'row', style: { gap: '8px', marginTop: '8px' } }, gatePick, btn(T('Add'), () => gatePick.value && op({ gate: { key: gatePick.value, done: 1 } }), 'ghost', 'plus', { disabled: ro })),
      h('div', { class: 'small muted', style: { marginTop: '6px' } }, T('Time runs from entering the first wave to completion; gates finished before this version have no time.') + ' ' + T('Times are written as h:mm:ss or m:ss.'))),
    seCard(T('Destroyed aliens'), 'zap', seKillTable(s.npc || [], s.npc_names || [], 'npc', [T('Aliens'), T('Count'), T('Points')], T('No aliens destroyed yet.'), true)),
    seCard(T('Players and deaths'), 'shield', h('div', { class: 'stack', style: { gap: '6px' } },
      line(T('Destroyed by enemies'), num((s.death || {}).enemy, 'death_by_enemy')), line(T('Radiation deaths'), num((s.death || {}).radiation, 'death_by_radiation')),
      line(T('Other deaths'), num((s.death || {}).other, 'death_other')), line(T('Friendly kills'), num(s.friendly, 'friendly')),
      line(T('Quests finished'), num(s.quest, 'quest')), line(T('Eternal Black Light best wave'), num((s.modes || {}).ebl, 'ebl', 1e6)),
      line(T('Frozen Labyrinth hunts'), num((s.modes || {}).labyrinth, 'labyrinth', 1e6)), line(T('Mimesis best run'), num((s.modes || {}).mimesis, 'mimesis'))),
      h('div', { style: { marginTop: '10px' } }, seKillTable(s.player || [], s.ship_names || [], 'player', [T('Ship'), T('Killed')], T('No players destroyed yet.'), false))));
}

// ---- summary of changes, save, discard
function seChanges() {
  const f = SE.v.diff, ro = SE.v.read_only;
  const value = (k, x) => x == null ? '—' : k === 'company' ? COMPANY_TAG[x] || x : k === 'active_ship' ? itemName(x) : k === 'premium' ? (x ? T('On') : T('Off'))
    : typeof x === 'number' ? fmtN(x) : String(x);
  const fieldTab = k => ({ name: 'pilot', company: 'pilot', level: 'pilot', ep: 'pilot', credits: 'pilot', uridium: 'pilot', honor: 'pilot', premium: 'pilot',
    active_ship: 'hangar', map: 'maintenance', hp: 'maintenance', stats: 'stats', skylab: 'skylab', loadout: 'hangar' }[k] || 'pilot');
  const lootTab = l => !l ? 'inventory' : l.startsWith('resource_ore_') ? 'sources' : l.startsWith('booster_') ? 'boosters'
    : l.startsWith('ammunition_') ? 'ammunition' : l.startsWith('resource_') ? 'sources'
      : l.startsWith('equipment_petgear_') || l.startsWith('equipment_aiprotocol_') || l.startsWith('pet_') ? 'pet'
        : l.startsWith('drone_') ? 'drones' : l.startsWith('ship_') || l.startsWith('equipment_shipupgrade_') || l.startsWith('equipment_core_')
          || l.startsWith('equipment_cannon') || l.startsWith('equipment_drive') || l.startsWith('equipment_lens_') ? 'hangar' : 'inventory';
  const groups = new Map(), add = (tab, el) => { if (!groups.has(tab)) groups.set(tab, []); groups.get(tab).push(el); };
  for (const [k, a, b] of f.fields) add(fieldTab(k), h('div', { class: 'se-diff-field' }, h('span', null, T(SE_FIELD[k] || k)), h('s', null, value(k, a)),
    icon('arrowR'), h('b', null, value(k, b))));
  for (const [l, n] of Object.entries(f.added)) add(lootTab(l), h('div', { class: 'se-diff-item added' }, itemIcon(l, 32), h('span', null, itemName(l)), h('b', null, '+' + fmtN(n))));
  for (const [l, n] of Object.entries(f.leaving)) add(lootTab(l), h('div', { class: 'se-diff-item removed' }, itemIcon(l, 32), h('span', null, itemName(l)), h('b', null, '−' + fmtN(n))));
  for (const [l, a, b] of f.counts) add(lootTab(l), h('div', { class: 'se-diff-field' }, h('span', { class: 'row', style: { gap: '8px' } }, itemIcon(l, 26), itemName(l)),
    h('s', null, fmtN(a)), icon('arrowR'), h('b', null, fmtN(b))));
  for (const l of f.boosters) add('boosters', h('div', { class: 'se-diff-field' }, h('span', { class: 'row', style: { gap: '8px' } }, itemIcon(l, 26), itemName(l))));
  for (const l of new Set(f.levels)) add(l === 'pet' ? 'pet' : lootTab(l), h('div', { class: 'se-diff-field' }, h('span', { class: 'row', style: { gap: '8px' } },
    l === 'pet' ? null : itemIcon(l, 26), l === 'pet' ? 'P.E.T.' : itemName(l))));
  if (f.hardware) add('hangar', h('div', { class: 'small' }, T('{0} items changed place (equipped, unequipped or moved).', f.hardware)));
  const ORDER = ['pilot', 'hangar', 'drones', 'pet', 'inventory', 'ammunition', 'sources', 'boosters', 'skylab', 'maintenance', 'stats'];
  const label = t => T((SE_TABS.find(s => s[0] === t) || [null, t])[1]);
  const go = tab => { m.close(); SE.tab = tab; $('#content').scrollTop = 0; seRender(); };
  const sections = [...ORDER, ...groups.keys()].filter((t, i, a) => a.indexOf(t) === i && groups.has(t))
    .map(t => h('div', { class: 'se-diff' }, h('div', { class: 'row between' }, h('div', { class: 'lbl' }, label(t)),
      btn(T('Open'), () => go(t), 'sm ghost', 'arrowR')), ...groups.get(t)));
  const m = modal({ title: T('Unsaved changes'), sub: T('Grouped by tab; "Open" takes you there. Save writes these to the save; its previous state is kept as a "Before restore" backup.'), wide: true,
    body: [...sections, !f.number ? h('div', { class: 'empty' }, T('No changes.')) : null],
    foot: [btn(T('Close'), () => m.close(), 'ghost'), ro ? null : btn(T('Cancel'), () => { m.close(); seCancel(); }, 'danger', 'undo', { disabled: !f.number }),
      ro ? null : btn(T('Save'), () => { m.close(); seSave(); }, 'primary', 'save', { disabled: !f.number })] });
}

// Ctrl/Cmd+S saves the draft, Ctrl/Cmd+Z / Ctrl/Cmd+Y (or Ctrl+Shift+Z) step through the draft history
document.addEventListener('keydown', e => {
  if (!(e.ctrlKey || e.metaKey) || S.page !== 'saves' || !SE.slot || !SE.v || SE.v.read_only || $('#modal-root')?.childElementCount) return;
  const k = String(e.key).toLowerCase();
  if (k !== 's' && k !== 'z' && k !== 'y' && k !== 'k') return;
  const ae = document.activeElement;
  if ((k === 'z' || k === 'y') && ae && /^(INPUT|TEXTAREA|SELECT)$/.test(ae.tagName)) return;    // the field's own text undo
  e.preventDefault();
  if (k === 's') { if (SE.v.diff?.number) seSave(); else toast(T('No changes to save.'), 'info'); }
  else if (k === 'k') seGlobalSearch();
  else if (k === 'z' && e.shiftKey) seRedo();
  else if (k === 'z') seUndo();
  else seRedo();
});

async function seUndo() {
  if (!SE.v || SE.v.read_only || SE.busy || !SE.v.undo) return;
  SE.busy = true; document.body.classList.add('se-busy');
  const v = await act(() => api('/api/editor/undo', { id: SE.slot }));
  SE.busy = false; document.body.classList.remove('se-busy');
  if (v && SE.slot) { SE.v = v; seRender(); toast(T('Undone.'), 'info'); }
}
async function seRedo() {
  if (!SE.v || SE.v.read_only || SE.busy || !SE.v.redo) return;
  SE.busy = true; document.body.classList.add('se-busy');
  const v = await act(() => api('/api/editor/redo', { id: SE.slot }));
  SE.busy = false; document.body.classList.remove('se-busy');
  if (v && SE.slot) { SE.v = v; seRender(); toast(T('Redone.'), 'info'); }
}

async function seSave() {
  const r = await act(() => api('/api/editor/save', { id: SE.slot }), T('Saved. The previous state was backed up.'));
  if (r && SE.slot) { SE.skSel.clear(); SE.v = null; renderEditor(); }
}
async function seCancel() {
  const n = SE.v?.diff?.number || 0;
  if (!await confirmBox(T('Discard the changes?'), T('The {0} changes in the draft are deleted; the save stays as it is.', n), { ok: T('Discard'), danger: true })) return;
  const r = await act(() => api('/api/editor/discard', { id: SE.slot }), T('Changes discarded.'));
  if (r && SE.slot) { SE.skSel.clear(); SE.v = null; renderEditor(); }
}
