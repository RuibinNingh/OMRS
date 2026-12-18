/** 设置页契约：八分区装配、局部导航与页面生命周期。 */
import { createScheduleBanner } from './schedule-banner.js';
import { morph } from '../../core/dom.js';
import { view } from './view.js';
import { createAppearance } from './appearance.js';
import { createEntryBackground } from './entry-background.js';
import { createAccess } from './access.js';
import { createDevices } from './devices.js';
import { createAi } from './ai.js';
import { createAgent } from './agent.js';
import { createStorage } from './storage.js';
import { createService } from './service.js';
import { createLogExport } from './logs.js';
import { createMcpKeys } from './mcp-keys.js';
import { createTuning } from './tuning.js';
import { createBoxdetect } from './boxdetect.js';
import { createZuoyebangService } from './zuoyebang.js';
import { SECTIONS, SECTION_KEY, sectionOf } from './state.js';

let scheduleBanner = null;
let root = null;
let onKeys = null;
let appearance = null;
let entryBackground = null;
let access = null;
let devices = null;
let ai = null;
let agent = null;
let storage = null;
let service = null;
let logExport = null;
let mcpKeys = null;
let tuning = null;
let zuoyebang = null;
let boxdetect = null;
let current = 'appearance';

function openSection(value, { focus = false } = {}) {
  current = sectionOf(value);
  try { localStorage.setItem(SECTION_KEY, current); } catch { /* 本次切换仍有效。 */ }
  root?.querySelectorAll('.st-nav-item').forEach(tab => {
    const active = tab.dataset.stSection === current;
    tab.setAttribute('aria-selected', String(active));
    tab.tabIndex = active ? 0 : -1;
    if (active && focus) tab.focus();
  });
  root?.querySelectorAll('.st-section').forEach(panel => panel.classList.toggle('active', panel.id === `st-sec-${current}`));
  return current;
}

function navKey(event) {
  const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[event.key];
  if (!step && event.key !== 'Home' && event.key !== 'End') return;
  event.preventDefault();
  const index = SECTIONS.indexOf(current);
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? SECTIONS.length - 1
    : (index + step + SECTIONS.length) % SECTIONS.length;
  openSection(SECTIONS[next], { focus: true });
}

export const page = {
  id: 'settings', title: '设置',
  mount(host, ctx) {
    root = host.querySelector('#st-app') || host;
    morph(root, view());
    scheduleBanner = createScheduleBanner(root);
    scheduleBanner.load();
    appearance = createAppearance(root, ctx.bus);
    entryBackground = createEntryBackground(root);
    service = createService(root);
    logExport = createLogExport(root);
    mcpKeys = createMcpKeys(root);
    access = createAccess(root, id => service?.restart(id));
    devices = createDevices(root);
    ai = createAi(root);
    agent = createAgent(root, ctx.bus);
    storage = createStorage(root);
    tuning = createTuning(root);
    boxdetect = createBoxdetect(root, { bus: ctx.bus });
    zuoyebang = createZuoyebangService(root, { bus: ctx.bus });
    let saved = '';
    try { saved = localStorage.getItem(SECTION_KEY) || ''; } catch { /* 使用默认分区。 */ }
    const routeQuery = new URLSearchParams(window.location.hash.split('?')[1] || '');
    openSection(routeQuery.get('section') || saved);
    appearance.sync();
    onKeys = event => {
      if (event.target.closest('.st-nav')) navKey(event);
      else if (event.target.matches('[role="button"][data-action]') && (event.key === 'Enter' || event.key === ' ')) {
        event.preventDefault();
        event.target.click();
      }
    };
    root.addEventListener('keydown', onKeys);
    access.load();
    devices.load();
    entryBackground.load();
    ai.load();
    agent.load();
    storage.load();
    tuning.load().then(() => {
      if (routeQuery.get('section') === 'data' && routeQuery.get('focus') === 'weekday_capacity') {
        const target = root?.querySelector('#st-tuning-weekday_capacity') || root?.querySelector('#st-tuning-card');
        target?.scrollIntoView({ block: 'nearest' });
        target?.focus();
      }
    });
    service.load();
    mcpKeys.load();
    if (current === 'access' && routeQuery.get('focus') === 'mcp') {
      requestAnimationFrame(() => root?.querySelector('[data-action="settings.mcpCreate"]')?.focus());
    }
    zuoyebang.load();
    boxdetect.load();
    return () => {
      scheduleBanner?.dispose(); scheduleBanner = null;
      root?.removeEventListener('keydown', onKeys);
      boxdetect?.dispose(); boxdetect = null;
      zuoyebang?.dispose(); zuoyebang = null;
      logExport?.dispose(); logExport = null;
      access?.dispose(); devices?.dispose(); devices = null; ai?.dispose(); agent?.dispose(); storage?.dispose(); tuning?.dispose(); service?.dispose(); mcpKeys?.dispose(); entryBackground?.dispose();
      appearance?.dispose();
      root = null; onKeys = null; appearance = null; entryBackground = null; access = null; ai = null; agent = null; storage = null; tuning = null; service = null; mcpKeys = null;
    };
  },
  actions: {
    boxLoad: () => boxdetect?.load(),
    boxSave: () => boxdetect?.save(),
    boxTest: () => boxdetect?.test(),
    boxProvider: () => boxdetect?.provider(),
    boxClearKey: () => boxdetect?.clearKey(),
    boxControl: ({ arg }) => boxdetect?.control(arg),
    boxChanged: () => boxdetect?.changed(),
    zybLoad: () => zuoyebang?.load(),
    zybSave: () => zuoyebang?.save(),
    zybTest: () => zuoyebang?.test(),
    zybClearKey: () => zuoyebang?.clearKey(),
    zybMode: () => zuoyebang?.modeChanged(),
    zybChanged: () => zuoyebang?.changed(),
    section: ({ arg }) => openSection(arg),
    theme: ({ arg }) => appearance?.theme(arg),
    density: ({ arg }) => appearance?.density(arg),
    invert: ({ el }) => appearance?.invert(el.checked),
    timeZone: ({ value }) => appearance?.timeZone(value),
    entryQuality: ({ value }) => { appearance?.entryQuality(value); entryBackground?.render(); },
    entryBackgroundMode: ({ arg }) => entryBackground?.mode(arg),
    entryBackgroundStyle: () => entryBackground?.render(),
    entryBackgroundBlur: ({ value }) => entryBackground?.blur(value),
    entryBackgroundChoose: ({ event }) => entryBackground?.choose(event),
    saveEntryBackground: () => entryBackground?.save(),
    savePin: () => access?.savePin(),
    logout: () => access?.logout(),
    disablePin: () => access?.disablePin(),
    networkChanged: () => access?.networkChanged(),
    saveAccess: () => access?.saveAccess(),
    devicesRefresh: () => devices?.load(),
    deviceRename: ({ arg }) => devices?.rename(arg),
    deviceRevoke: ({ arg }) => devices?.revoke(arg),
    devicesRevokeOthers: () => devices?.revokeOthers(),
    installApp: () => appearance?.install(),
    toggleKey: () => ai?.toggleKey(),
    clearKey: () => ai?.clearKey(),
    saveAi: () => ai?.save(),
    saveAgent: () => agent?.save(),
    agentTest: () => agent?.test(),
    agentToggleKey: () => agent?.toggleKey(),
    agentClearKey: () => agent?.clearKey(),
    backupExport: () => storage?.backupExport(),
    saveTuning: () => tuning?.save(),
    checkTuning: () => tuning?.check(),
    restoreWeights: () => tuning?.restoreWeights(),
    backupPick: () => root?.querySelector('#opt-import-file')?.click(),
    backupImport: ({ event }) => storage?.backupImport(event),
    scanImages: () => storage?.scanImages(),
    compress: () => storage?.compress(),
    refreshStatus: () => service?.load(),
    restart: () => service?.restart(),
    sourceExport: () => service?.sourceExport(),
    logExport: () => logExport?.open(),
    mcpCreate: () => mcpKeys?.create(),
    mcpRefresh: () => mcpKeys?.load(),
    mcpRevoke: ({ arg }) => mcpKeys?.revoke(arg),
    mcpEdit: ({ arg }) => mcpKeys?.edit(arg),
    mcpCopy: () => mcpKeys?.copy(),
    mcpHide: () => mcpKeys?.clearSecret(),
  },
};
