"""Self-contained offline VIP PRO Studio HTML/CSS/JS frontend for DoRa Studio WebView2."""
from __future__ import annotations

import json


_CSS = r"""
:root {
  --bg: #070B14;
  --sidebar: #0B1120;
  --content: #0A101D;
  --card: #101828;
  --card-2: #152035;
  --border: #1E2D47;
  --border-hi: #2B4166;
  --fg: #F1F5F9;
  --muted: #94A3B8;
  --dim: #64748B;
  --primary: #2563EB;
  --primary-fg: #FFFFFF;
  --link: #38BDF8;
  --success: #10B981;
  --warning: #F59E0B;
  --error: #EF4444;
  --violet: #8B5CF6;
  --shadow: 0 18px 42px -18px rgba(0, 0, 0, 0.72);
  --font-sans: 'Segoe UI Variable', 'Segoe UI', system-ui, -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
  --font-mono: 'Cascadia Code', 'JetBrains Mono', Consolas, ui-monospace, monospace;
}

:root[data-theme="light"] {
  --bg: #F3F6FB;
  --sidebar: #FFFFFF;
  --content: #F8FAFC;
  --card: #FFFFFF;
  --card-2: #EEF3FA;
  --border: #DCE5F2;
  --border-hi: #B8CBE5;
  --fg: #0F172A;
  --muted: #475569;
  --dim: #64748B;
  --primary: #2563EB;
  --primary-fg: #FFFFFF;
  --link: #0284C7;
  --success: #059669;
  --warning: #D97706;
  --error: #DC2626;
  --violet: #7C3AED;
  --shadow: 0 14px 32px -16px rgba(15, 23, 42, 0.16);
}

*, *::before, *::after { box-sizing: border-box; }
html, body {
  margin: 0; padding: 0; height: 100%; overflow: hidden;
  background: var(--bg); color: var(--fg);
  font-family: var(--font-sans); font-size: 13px; line-height: 1.45;
  -webkit-font-smoothing: antialiased;
}
button, input, select, textarea { font-family: inherit; font-size: inherit; color: inherit; }
button { cursor: pointer; border: none; background: none; padding: 0; }
button:disabled { opacity: 0.48; cursor: not-allowed !important; }
input, select, textarea { outline: none; }

::-webkit-scrollbar { width: 7px; height: 7px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: rgba(148, 163, 184, 0.25); border-radius: 999px; }
::-webkit-scrollbar-thumb:hover { background: rgba(148, 163, 184, 0.42); }

/* Shell layout */
.shell { display: flex; height: 100vh; width: 100vw; overflow: hidden; }
.rail {
  width: 258px; flex-shrink: 0; background: var(--sidebar);
  border-right: 1px solid var(--border); display: flex; flex-direction: column;
  transition: width 180ms cubic-bezier(0.22, 1, 0.36, 1); user-select: none;
}
.rail.compact { width: 72px; }
.rail.compact .rail-label,
.rail.compact .rail-sec,
.rail.compact .rail-badge,
.rail.compact .brand-text,
.rail.compact .dock-full { display: none !important; }
.rail.compact .rail-item { justify-content: center; padding: 10px 0; }
.rail.compact .dock-mini { display: flex !important; }
.rail.compact .brand-row { justify-content: center; padding: 14px 10px; }
.rail.compact .rail-collapse-btn svg { transform: rotate(180deg); }

.brand-row {
  padding: 14px 12px 14px 14px; border-bottom: 1px solid var(--border);
  display: flex; align-items: center; justify-content: space-between; gap: 6px;
}
.brand-left { display: flex; align-items: center; gap: 10px; min-width: 0; }
.brand-logo {
  width: 34px; height: 34px; border-radius: 10px; flex-shrink: 0;
  display: flex; align-items: center; justify-content: center; color: #fff;
  background: linear-gradient(135deg, #2563EB 0%, #38BDF8 100%);
  box-shadow: 0 8px 22px -6px rgba(37, 99, 235, 0.72), inset 0 1px 0 rgba(255,255,255,0.35);
}
.brand-name-row { display: flex; align-items: center; gap: 5px; flex-wrap: nowrap; }
.brand-name { font-weight: 800; font-size: 13.5px; letter-spacing: -0.01em; white-space: nowrap; }
.brand-sub { font-size: 11px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.vip-gold {
  background: linear-gradient(135deg, rgba(245, 158, 11, 0.24), rgba(245, 158, 11, 0.1));
  border: 1px solid rgba(245, 158, 11, 0.55); color: var(--warning);
  padding: 1px 6px; border-radius: 6px; font-family: var(--font-mono);
  font-size: 10px; font-weight: 800; letter-spacing: 0.04em; white-space: nowrap; flex-shrink: 0;
}
.icon-btn {
  width: 28px; height: 28px; border-radius: 8px; border: 1px solid var(--border);
  background: var(--card); color: var(--muted); display: inline-flex;
  align-items: center; justify-content: center; flex-shrink: 0; transition: color 120ms, border-color 120ms;
}
.icon-btn:hover { color: var(--fg); border-color: var(--primary); }

.rail-nav { flex: 1; overflow-y: auto; padding: 12px 10px; display: flex; flex-direction: column; gap: 18px; }
.rail-group { display: flex; flex-direction: column; gap: 4px; }
.rail-sec {
  padding: 0 10px 4px; font-size: 10.5px; font-weight: 700; letter-spacing: 0.09em;
  text-transform: uppercase; color: var(--dim);
}
.rail-item {
  position: relative; width: 100%; display: flex; align-items: center; gap: 10px;
  padding: 9px 11px; border-radius: 11px; border: 1px solid transparent;
  color: var(--muted); font-weight: 600; font-size: 13px; text-align: left;
  transition: background-color 120ms, border-color 120ms, color 120ms;
}
.rail-item:hover { background: var(--card); color: var(--fg); }
.rail-item.active {
  background: linear-gradient(90deg, rgba(37, 99, 235, 0.22) 0%, rgba(56, 189, 248, 0.06) 100%);
  border-color: rgba(37, 99, 235, 0.52); color: var(--fg);
}
.rail-item.active svg { color: var(--link); }
.rail-bar {
  position: absolute; left: 0; top: 8px; bottom: 8px; width: 3px; border-radius: 0 4px 4px 0;
  background: linear-gradient(180deg, var(--link), var(--primary));
  opacity: 0; transform: scaleY(0.3); transition: opacity 140ms, transform 140ms;
}
.rail-item.active .rail-bar { opacity: 1; transform: scaleY(1); }
.rail-label { flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.rail-badge {
  padding: 1px 6px; border-radius: 6px; font-family: var(--font-mono); font-size: 11px;
  font-weight: 700; background: var(--card); border: 1px solid var(--border); color: var(--muted);
  white-space: nowrap; flex-shrink: 0;
}
.rail-badge.cyan { color: var(--link); border-color: rgba(56, 189, 248, 0.35); }
.rail-badge.green { color: var(--success); border-color: rgba(16, 185, 129, 0.35); }

.rail-dock { padding: 12px; border-top: 1px solid var(--border); display: flex; flex-direction: column; gap: 8px; }
.dock-card {
  background: var(--card); border: 1px solid var(--border); border-radius: 13px;
  padding: 10px 12px; display: flex; flex-direction: column; gap: 6px; font-size: 11.5px;
}
.dock-row { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
.dock-status { display: flex; align-items: center; gap: 7px; min-width: 0; font-weight: 700; }
.dock-sub { color: var(--muted); font-family: var(--font-mono); font-size: 11px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.dock-mini { display: none; justify-content: center; padding: 6px 0; }
.dot { width: 8px; height: 8px; border-radius: 999px; flex-shrink: 0; background: var(--success); }
.dot.busy { background: var(--link); animation: pulseDot 1.6s infinite; }
.dot.warn { background: var(--warning); }
.dot.err { background: var(--error); }
@keyframes pulseDot {
  0%, 100% { box-shadow: 0 0 0 0 rgba(56, 189, 248, 0.65); }
  50% { box-shadow: 0 0 0 6px transparent; }
}
.prog-track { width: 100%; height: 6px; border-radius: 999px; background: var(--card-2); overflow: hidden; }
.prog-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, var(--primary), var(--link)); transition: width 220ms ease; }
.update-rail-btn {
  width: 100%; padding: 8px 11px; border-radius: 10px; border: 1px solid var(--border);
  background: var(--bg); color: var(--muted); font-size: 11.5px; font-weight: 700;
  display: flex; align-items: center; justify-content: space-between; transition: border-color 120ms, color 120ms;
}
.update-rail-btn:hover { border-color: var(--primary); color: var(--fg); }
.update-rail-btn.has-update {
  border-color: var(--warning); color: var(--warning);
  background: rgba(245, 158, 11, 0.12);
}

/* Main workspace */
.workspace { flex: 1; display: flex; flex-direction: column; min-width: 0; background: var(--bg); }
.topbar {
  padding: 13px 22px; border-bottom: 1px solid var(--border); background: var(--content);
  display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-shrink: 0;
}
.topbar-title-wrap { min-width: 0; }
.topbar-title-row { display: flex; align-items: center; gap: 9px; }
.topbar-title { margin: 0; font-size: 16px; font-weight: 800; letter-spacing: -0.015em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.topbar-sub { margin: 2px 0 0; font-size: 12px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.gpu-pill {
  display: inline-flex; align-items: center; gap: 5px; padding: 2px 9px; border-radius: 999px;
  background: var(--card); border: 1px solid var(--border); font-family: var(--font-mono);
  font-size: 11px; color: var(--success); font-weight: 700; flex-shrink: 0;
}
.topbar-actions { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }

.viewport { flex: 1; overflow-y: auto; padding: 20px 24px 32px; contain: layout style; }
.view { display: none; max-width: 1120px; margin: 0 auto; }
.view.active { display: flex; flex-direction: column; gap: 18px; }

/* Cards & surfaces */
.mesh-card {
  border-radius: 16px; border: 1px solid var(--border); padding: 18px 20px;
  background: linear-gradient(155deg, rgba(37, 99, 235, 0.14) 0%, var(--card) 50%, rgba(14, 165, 233, 0.08) 100%);
  box-shadow: 0 8px 20px -14px rgba(0, 0, 0, 0.5);
  display: flex; flex-direction: column; gap: 14px; contain: layout style;
}
.card {
  border-radius: 16px; border: 1px solid var(--border); background: var(--card);
  padding: 18px 20px; display: flex; flex-direction: column; gap: 14px;
  transition: border-color 120ms ease; contain: layout style;
}
.card:hover { border-color: var(--border-hi); }

/* Buttons */
.btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 7px;
  padding: 8px 14px; border-radius: 10px; font-weight: 700; font-size: 12.5px;
  border: 1px solid var(--border); background: var(--bg); color: var(--fg);
  transition: border-color 120ms ease, background-color 120ms ease, opacity 120ms ease; white-space: nowrap;
}
.btn:hover:not(:disabled) { border-color: var(--primary); background: var(--card-2); }
.btn-sm { padding: 5px 10px; font-size: 11.5px; border-radius: 8px; }
.btn-xs { padding: 3px 8px; font-size: 11px; border-radius: 7px; }
.btn-primary {
  background: linear-gradient(135deg, #2563EB 0%, #0EA5E9 100%);
  border-color: transparent; color: #fff;
  box-shadow: 0 8px 18px -10px rgba(37, 99, 235, 0.72);
}
.btn-primary:hover:not(:disabled) {
  filter: brightness(1.06); background: linear-gradient(135deg, #2563EB 0%, #0EA5E9 100%);
}
.btn-cta-lg { padding: 13px 22px; font-size: 14px; border-radius: 12px; }
.btn-cyan { border-color: rgba(56, 189, 248, 0.55); color: var(--link); background: rgba(56, 189, 248, 0.08); }
.btn-cyan:hover:not(:disabled) { background: rgba(56, 189, 248, 0.16); border-color: var(--link); }
.btn-green { background: var(--success); border-color: transparent; color: #fff; }
.btn-green:hover:not(:disabled) { filter: brightness(1.08); background: var(--success); }
.btn-danger { background: var(--error); border-color: transparent; color: #fff; }
.btn-danger:hover:not(:disabled) { filter: brightness(1.08); background: var(--error); }
.btn-danger-soft { border-color: rgba(239, 68, 68, 0.45); color: var(--error); background: rgba(239, 68, 68, 0.08); }
.btn-warn-soft { border-color: rgba(245, 158, 11, 0.5); color: var(--warning); background: rgba(245, 158, 11, 0.1); }

/* Inputs & Selects */
.inp, .sel, .txa {
  width: 100%; border-radius: 10px; border: 1px solid var(--border);
  background: var(--bg); color: var(--fg); padding: 8px 12px; font-size: 12.5px;
  transition: border-color 120ms ease;
}
.inp:focus, .sel:focus, .txa:focus { border-color: var(--primary); }
.sel { cursor: pointer; }
.txa { resize: vertical; min-height: 62px; line-height: 1.45; }
.lbl { display: block; font-size: 11.5px; font-weight: 600; color: var(--muted); margin-bottom: 5px; }
.mono { font-family: var(--font-mono); }

/* Grids & Flex utilities */
.row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.row-between { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.grow { flex: 1; min-width: 0; }
.grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.grid-4 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.grid-5 { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 8px; }
@media (max-width: 960px) {
  .grid-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .grid-3 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 720px) {
  .grid-2, .grid-3, .grid-4 { grid-template-columns: 1fr; }
}

/* Chips & Tabs */
.chip {
  padding: 7px 12px; border-radius: 10px; border: 1px solid var(--border);
  background: var(--bg); color: var(--muted); font-weight: 700; font-size: 12px;
  transition: border-color 120ms ease, background-color 120ms ease, color 120ms ease; text-align: left;
}
.chip:hover { border-color: var(--border-hi); color: var(--fg); }
.chip.active {
  background: rgba(37, 99, 235, 0.16); border-color: rgba(56, 189, 248, 0.65);
  color: var(--fg);
}
.seg-bar {
  display: inline-flex; padding: 3px; border-radius: 11px; background: var(--bg);
  border: 1px solid var(--border); gap: 3px;
}
.seg-bar.full { display: grid; grid-template-columns: repeat(3, 1fr); width: 100%; }
.seg-btn {
  padding: 7px 12px; border-radius: 8px; font-size: 12px; font-weight: 700;
  color: var(--muted); border: 1px solid transparent;
  transition: background-color 120ms ease, border-color 120ms ease, color 120ms ease;
}
.seg-btn.active {
  background: rgba(37, 99, 235, 0.2); border-color: rgba(56, 189, 248, 0.55); color: var(--fg);
}

/* Switches */
.sw-row {
  display: flex; align-items: center; justify-content: space-between; gap: 14px;
  padding: 10px 0; border-bottom: 1px solid var(--border);
}
.sw-row:last-child { border-bottom: none; padding-bottom: 2px; }
.sw-title { font-weight: 700; font-size: 12.5px; }
.sw-desc { font-size: 11.5px; color: var(--muted); margin-top: 1px; }
.sw {
  width: 42px; height: 22px; border-radius: 999px; background: var(--card-2);
  border: 1px solid var(--border); position: relative; flex-shrink: 0; transition: background-color 140ms, border-color 140ms;
}
.sw::after {
  content: ''; position: absolute; width: 16px; height: 16px; border-radius: 999px;
  top: 2px; left: 2px; background: #fff; transition: transform 140ms ease;
}
.sw.on { background: var(--primary); border-color: var(--primary); }
.sw.on.green { background: var(--success); border-color: var(--success); }
.sw.on.warn { background: var(--warning); border-color: var(--warning); }
.sw.on::after { transform: translateX(20px); }

/* Range sliders */
input[type="range"] {
  width: 100%; accent-color: var(--primary); cursor: pointer; height: 5px;
}
input[type="range"].warn-range { accent-color: var(--warning); }

/* Page 1: Smart URL bar, Queue, Quick Config & Timeline */
.url-shell {
  flex: 1; min-width: 240px; display: flex; align-items: center; gap: 9px;
  padding: 0 12px; border-radius: 11px; border: 1px solid var(--border);
  background: var(--bg); transition: border-color 120ms;
}
.url-shell:focus-within { border-color: var(--primary); }
.url-shell input { flex: 1; min-width: 0; background: transparent; border: none; padding: 10px 0; font-size: 13px; }

.queue-card {
  border-radius: 12px; border: 1px solid var(--border); background: var(--bg);
  padding: 9px 11px; display: flex; align-items: center; gap: 11px;
}
.queue-thumb {
  width: 66px; height: 42px; border-radius: 8px; flex-shrink: 0;
  display: flex; align-items: flex-end; justify-content: flex-end; padding: 4px;
  font-family: var(--font-mono); font-size: 9.5px; font-weight: 800; color: #fff;
}
.art-1 { background: linear-gradient(135deg, #1D4ED8 0%, #0EA5E9 100%); }
.art-2 { background: linear-gradient(135deg, #D97706 0%, #2563EB 100%); }
.art-3 { background: linear-gradient(135deg, #059669 0%, #0284C7 100%); }
.art-4 { background: linear-gradient(135deg, #7C3AED 0%, #2563EB 100%); }

.quick-tile {
  border-radius: 12px; border: 1px solid var(--border); background: var(--bg);
  padding: 10px 12px; display: flex; flex-direction: column; gap: 5px;
}
.quick-tile-top { display: flex; align-items: center; justify-content: space-between; font-size: 11.5px; color: var(--muted); }
.quick-link { color: var(--link); font-weight: 700; font-size: 11.5px; }
.quick-link:hover { text-decoration: underline; }
.quick-sel {
  width: 100%; background: transparent; border: none; color: var(--fg);
  font-weight: 700; font-size: 12.5px; padding: 2px 0; cursor: pointer;
}
.quick-sel option { background: var(--card); color: var(--fg); }

.stage-pill {
  border-radius: 11px; border: 1px solid var(--border); background: var(--bg);
  padding: 8px 6px; text-align: center; transition: border-color 140ms, background-color 140ms, color 140ms;
}
.stage-pill .num { font-family: var(--font-mono); font-size: 10.5px; color: var(--dim); }
.stage-pill .name { font-weight: 700; font-size: 11.5px; margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.stage-pill.active { border-color: var(--link); background: rgba(56, 189, 248, 0.12); color: var(--link); }
.stage-pill.active .num { color: var(--link); }
.stage-pill.done { border-color: rgba(16, 185, 129, 0.55); background: rgba(16, 185, 129, 0.1); color: var(--success); }
.stage-pill.done .num { color: var(--success); }
.stage-pill.err { border-color: var(--error); background: rgba(239, 68, 68, 0.12); color: var(--error); }

.timeline-box {
  position: relative; border-radius: 12px; border: 1px solid var(--border);
  background: var(--bg); padding: 11px 12px; display: flex; flex-direction: column; gap: 7px; overflow: hidden;
}
.playhead {
  position: absolute; top: 0; bottom: 0; width: 2px; background: var(--link);
  box-shadow: 0 0 10px var(--link); z-index: 5; transition: left 250ms linear; display: none;
}
.playhead.on { display: block; }
.tl-row { display: flex; align-items: center; gap: 10px; font-size: 11.5px; }
.tl-lbl { width: 118px; flex-shrink: 0; font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tl-track {
  flex: 1; height: 20px; border-radius: 6px; border: 1px solid var(--border);
  background: var(--card); display: flex; align-items: center; padding: 0 7px; gap: 5px; overflow: hidden;
}
.tl-bar { height: 10px; border-radius: 3px; }
.console-box {
  border-radius: 11px; border: 1px solid var(--border); background: var(--bg);
  padding: 10px 12px; font-family: var(--font-mono); font-size: 11.5px;
  max-height: 185px; overflow-y: auto; display: flex; flex-direction: column; gap: 3px;
}
.log-ok { color: var(--success); }
.log-err { color: var(--error); font-weight: 600; }
.log-warn { color: var(--warning); }
.log-video { color: var(--link); font-weight: 700; }
.log-info { color: var(--muted); }

/* Page 2: Storyboard */
.step-pill {
  padding: 4px 11px; border-radius: 999px; font-size: 11.5px; font-weight: 700;
  border: 1px solid var(--border); background: var(--bg);
}
.step-pill.on { background: var(--primary); border-color: var(--primary); color: #fff; }
.scene-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.scene-list { display: flex; flex-direction: column; gap: 12px; }
@media (max-width: 1040px) { .scene-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 720px) { .scene-grid { grid-template-columns: 1fr; } }

.scene-card {
  border-radius: 14px; border: 1px solid var(--border); background: var(--bg);
  overflow: hidden; display: flex; flex-direction: column;
}
.scene-card.ready { border-color: rgba(16, 185, 129, 0.65); }
.scene-card.err { border-color: rgba(239, 68, 68, 0.7); }
.scene-list .scene-card { display: grid; grid-template-columns: 260px 1fr; }
@media (max-width: 820px) { .scene-list .scene-card { grid-template-columns: 1fr; } }

.scene-media {
  position: relative; aspect-ratio: 16 / 9; overflow: hidden;
  display: flex; flex-direction: column; justify-content: space-between; padding: 9px;
}
.scene-list .scene-media { aspect-ratio: auto; min-height: 150px; }
.scene-media video {
  position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; background: #000;
}
.scene-media-top, .scene-media-bot {
  position: relative; z-index: 2; display: flex; align-items: center; justify-content: space-between; gap: 6px;
}
.media-tag {
  padding: 2px 7px; border-radius: 6px; background: rgba(0, 0, 0, 0.68);
  color: #fff; font-family: var(--font-mono); font-size: 11px; font-weight: 700;
}
.scene-body { padding: 12px; display: flex; flex-direction: column; gap: 8px; flex: 1; }
.audit-bar {
  display: flex; align-items: center; justify-content: space-between; gap: 6px;
  padding: 4px 8px; border-radius: 8px; font-size: 10.5px; font-weight: 700;
  border: 1px solid var(--border); background: var(--card); min-width: 0;
}
.audit-bar.ok {
  border-color: rgba(16, 185, 129, 0.45); background: rgba(16, 185, 129, 0.1); color: var(--success);
}
.audit-bar.warn {
  border-color: rgba(245, 158, 11, 0.5); background: rgba(245, 158, 11, 0.11); color: var(--warning);
}
.audit-bar.err {
  border-color: rgba(239, 68, 68, 0.5); background: rgba(239, 68, 68, 0.11); color: var(--error);
}
.sc-dur {
  background: rgba(0, 0, 0, 0.7); color: #fff; border: 1px solid rgba(255, 255, 255, 0.28);
  border-radius: 6px; padding: 1px 5px; font-family: var(--font-mono); font-size: 11px; font-weight: 700; cursor: pointer;
}
.sc-dur option { background: var(--card); color: var(--fg); }
.overflow-menu {
  border-radius: 11px; border: 1px solid var(--border); background: var(--bg);
  padding: 9px; display: flex; flex-wrap: wrap; gap: 7px;
}

/* Page 3: Voice Lab */
.spec-wrap {
  border-radius: 12px; border: 1px solid var(--border); background: var(--bg);
  padding: 10px 12px; display: flex; flex-direction: column; gap: 7px;
}
#spectrum-canvas { width: 100%; height: 68px; display: block; }
.clone-tile {
  border-radius: 13px; border: 1px solid var(--border); background: var(--bg);
  padding: 13px 14px; display: flex; align-items: center; gap: 12px; text-align: left;
  transition: border-color 120ms, background-color 120ms;
}
.clone-tile:hover { border-color: var(--primary); background: var(--card-2); }
.clone-tile.mic:hover { border-color: var(--success); }
.clone-icon {
  width: 42px; height: 42px; border-radius: 11px; background: var(--card);
  border: 1px solid var(--border); display: flex; align-items: center; justify-content: center; flex-shrink: 0;
}
.voice-card {
  border-radius: 12px; border: 1px solid var(--border); background: var(--bg);
  padding: 12px; display: flex; flex-direction: column; gap: 9px; cursor: pointer;
  transition: border-color 120ms, background-color 120ms;
}
.voice-card:hover { border-color: var(--primary); }
.voice-card.active { border-color: var(--link); background: rgba(37, 99, 235, 0.12); }

/* Page 4: Live Subtitle Monitor */
.ai-audio-grid { display: grid; grid-template-columns: 1.25fr 1fr; gap: 20px; align-items: stretch; }
@media (max-width: 920px) { .ai-audio-grid { grid-template-columns: 1fr; } }
.monitor-stage {
  flex: 1; border-radius: 14px; border: 1px solid var(--border); background: var(--bg);
  padding: 14px; display: flex; align-items: center; justify-content: center; min-height: 230px;
}
.monitor-frame {
  position: relative; width: 100%; aspect-ratio: 16 / 9; border-radius: 11px;
  border: 1px solid var(--border-hi); overflow: hidden; display: flex; flex-direction: column;
  justify-content: flex-end; transition: width 160ms ease;
  background: linear-gradient(135deg, #1E3A8A 0%, #0F172A 55%, #0284C7 100%);
}
.monitor-frame.portrait { width: 158px; aspect-ratio: 9 / 16; }
.monitor-frame.portrait .monitor-zh { font-size: 11px; bottom: 26px; }
.monitor-frame.portrait .monitor-vi span { font-size: 10.5px; padding: 3px 7px; }
.monitor-zh {
  position: absolute; left: 0; right: 0; bottom: 14px; text-align: center;
  font-size: 13px; font-weight: 800; color: rgba(255, 255, 255, 0.78);
  text-shadow: 0 1px 4px rgba(0, 0, 0, 0.85); pointer-events: none;
}
.monitor-mask { width: 100%; background: rgba(0, 0, 0, 0.9); transition: height 120ms ease; }
.monitor-vi {
  position: absolute; left: 8px; right: 8px; bottom: 10px; text-align: center; pointer-events: none;
}
.monitor-vi span {
  display: inline-block; padding: 4px 10px; border-radius: 6px; background: rgba(0, 0, 0, 0.78);
  color: #fff; font-size: 12px; font-weight: 800; text-shadow: 0 1px 2px #000;
}

/* Page 5: Vault Cards */
.vault-card {
  border-radius: 14px; border: 1px solid var(--border); background: var(--bg);
  overflow: hidden; display: flex; flex-direction: column;
}
.vault-thumb {
  position: relative; aspect-ratio: 16 / 9; display: flex; flex-direction: column;
  justify-content: space-between; padding: 10px; overflow: hidden;
}
.vault-play {
  align-self: center; width: 42px; height: 42px; border-radius: 999px;
  display: flex; align-items: center; justify-content: center;
  background: linear-gradient(135deg, #2563EB, #38BDF8); color: #fff;
  box-shadow: 0 10px 26px -4px rgba(37, 99, 235, 0.85); transition: transform 140ms;
}
.vault-play:hover { transform: scale(1.08); }

/* Modals & Toast */
.modal-bg {
  position: fixed; inset: 0; z-index: 80; background: rgba(4, 7, 15, 0.8);
  display: none; align-items: center; justify-content: center; padding: 20px;
}
.modal-bg.open { display: flex; }
.modal {
  width: 100%; max-width: 820px; max-height: 90vh; border-radius: 16px;
  border: 1px solid var(--border-hi); background: var(--card); box-shadow: 0 20px 50px rgba(0,0,0,0.6);
  display: flex; flex-direction: column; overflow: hidden;
}
.modal.sm { max-width: 520px; }
.modal.xl { max-width: 980px; }
.modal-hdr {
  padding: 14px 18px; border-bottom: 1px solid var(--border);
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
}
.modal-hdr h3 { margin: 0; font-size: 15px; font-weight: 800; }
.modal-body { padding: 16px 18px; overflow-y: auto; flex: 1; display: flex; flex-direction: column; gap: 12px; }
.modal-ftr {
  padding: 12px 18px; border-top: 1px solid var(--border); background: var(--content);
  display: flex; align-items: center; justify-content: flex-end; gap: 8px;
}

.review-table { width: 100%; border-collapse: collapse; font-size: 12px; }
.review-table th {
  position: sticky; top: 0; background: var(--content); text-align: left;
  padding: 8px 9px; border-bottom: 1px solid var(--border); color: var(--muted); font-weight: 700;
}
.review-table td { padding: 6px 8px; border-bottom: 1px solid var(--border); vertical-align: top; }

.toast {
  position: fixed; bottom: 20px; right: 20px; z-index: 120; max-width: 390px;
  padding: 11px 16px; border-radius: 12px; border: 1px solid var(--primary);
  background: var(--card); color: var(--fg); font-weight: 700; font-size: 12.5px;
  box-shadow: 0 12px 28px rgba(0,0,0,0.45); display: none;
}
.toast.show { display: block; }
.toast.err { border-color: var(--error); color: var(--error); }
.toast.ok { border-color: var(--success); }

.hidden { display: none !important; }
.muted { color: var(--muted); }
.dim { color: var(--dim); }
.text-cyan { color: var(--link); }
.text-green { color: var(--success); }
.text-warn { color: var(--warning); }
.text-err { color: var(--error); }
.trunc { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
"""


_BODY = r"""
<div class="shell">
  <!-- LEFT COLLAPSIBLE NAVIGATION RAIL -->
  <aside id="rail" class="rail">
    <div class="brand-row">
      <div class="brand-left">
        <div class="brand-logo" aria-hidden="true">
          <svg width="16" height="16" fill="currentColor" viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>
        </div>
        <div class="brand-text" style="min-width:0">
          <div class="brand-name-row">
            <span class="brand-name">DoRa Studio</span>
            <span class="vip-gold">PRO</span>
          </div>
          <div class="brand-sub">AI Video · Voice Lab</div>
        </div>
      </div>
      <button type="button" class="icon-btn rail-collapse-btn" onclick="toggleRail()" title="Thu gọn / Mở rộng thanh điều hướng">
        <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M15 19l-7-7 7-7"/></svg>
      </button>
    </div>

    <nav class="rail-nav" aria-label="Điều hướng chính">
      <div class="rail-group">
        <div class="rail-sec">Sản xuất</div>
        <button type="button" data-nav="dub" class="rail-item active">
          <span class="rail-bar"></span>
          <svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M12 2a3 3 0 00-3 3v7a3 3 0 006 0V5a3 3 0 00-3-3z"/><path stroke-linecap="round" stroke-linejoin="round" d="M19 10v2a7 7 0 01-14 0v-2M12 19v3"/></svg>
          <span class="rail-label">Dịch &amp; Lồng tiếng</span>
          <span id="nav-dub-badge" class="rail-badge cyan">0</span>
        </button>
        <button type="button" data-nav="t2v" class="rail-item">
          <span class="rail-bar"></span>
          <svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="3"/><path stroke-linecap="round" stroke-linejoin="round" d="M10 9l5 3-5 3V9z"/></svg>
          <span class="rail-label">Text → Video AI</span>
          <span id="nav-t2v-badge" class="rail-badge">0</span>
        </button>
      </div>

      <div class="rail-group">
        <div class="rail-sec">Phòng Lab AI</div>
        <button type="button" data-nav="voice" class="rail-item">
          <span class="rail-bar"></span>
          <svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 12h2m3-5v10m4-13v16m4-11v6m3-4v2"/></svg>
          <span class="rail-label">Phòng Giọng nói</span>
          <span class="rail-badge green">48k</span>
        </button>
        <button type="button" data-nav="ai" class="rail-item">
          <span class="rail-bar"></span>
          <svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z"/></svg>
          <span class="rail-label">AI &amp; Xuất Video</span>
        </button>
      </div>

      <div class="rail-group">
        <div class="rail-sec">Quản lý</div>
        <button type="button" data-nav="vault" class="rail-item">
          <span class="rail-bar"></span>
          <svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 6h16M4 12h16M4 18h10"/></svg>
          <span class="rail-label">Kho Video &amp; Hệ thống</span>
          <span id="nav-upd-dot" class="dot warn hidden" title="Có bản cập nhật mới"></span>
        </button>
      </div>
    </nav>

    <div class="rail-dock">
      <div class="dock-card dock-full">
        <div class="dock-row">
          <div class="dock-status">
            <span id="dock-dot" class="dot"></span>
            <span id="dock-title" class="trunc">Engine Sẵn sàng</span>
          </div>
          <span id="dock-pct" class="mono text-cyan hidden" style="font-weight:800">0%</span>
        </div>
        <div id="dock-sub" class="dock-sub">Đang kiểm tra phần cứng…</div>
        <div id="dock-prog-wrap" class="hidden" style="display:flex;flex-direction:column;gap:7px;margin-top:3px">
          <div class="prog-track"><div id="dock-bar" class="prog-fill" style="width:0%"></div></div>
          <button type="button" onclick="stopActiveJob()" class="btn btn-danger btn-xs" style="width:100%">■ Dừng tác vụ</button>
        </div>
      </div>
      <div class="dock-mini">
        <span id="dock-mini-dot" class="dot" title="Engine Sẵn sàng"></span>
      </div>
      <button id="rail-update-btn" type="button" onclick="handleUpdateClick()" class="update-rail-btn dock-full">
        <span id="rail-update-lbl">↻ Kiểm tra cập nhật</span>
        <span id="rail-ver-tag" class="mono text-green">v3.0.0</span>
      </button>
    </div>
  </aside>

  <!-- RIGHT STUDIO WORKSPACE -->
  <div class="workspace">
    <header class="topbar">
      <div class="topbar-title-wrap">
        <div class="topbar-title-row">
          <h1 id="hdr-title" class="topbar-title">Dịch &amp; Lồng tiếng Studio</h1>
          <span id="hdr-gpu-pill" class="gpu-pill">
            <span class="dot" style="width:6px;height:6px"></span>
            <span id="hdr-gpu-txt">GPU Ready</span>
          </span>
        </div>
        <p id="hdr-sub" class="topbar-sub">Dán link hoặc chọn video → chọn giọng &amp; phong cách ngay tại chỗ → bấm 1 nút để xuất MP4.</p>
      </div>
      <div class="topbar-actions">
        <button type="button" id="theme-btn" class="icon-btn" onclick="toggleTheme()" title="Chuyển giao diện Sáng / Tối">☾</button>
        <button type="button" id="hdr-play-btn" onclick="playLatestVideo()" class="btn btn-cyan btn-sm">
          <svg width="12" height="12" fill="currentColor" viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>
          Xem gần nhất
        </button>
        <button type="button" onclick="openFolderCurrent()" class="btn btn-sm">
          <svg width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 7a2 2 0 012-2h5l2 2h7a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2V7z"/></svg>
          Thư mục
        </button>
      </div>
    </header>

    <main class="viewport">
      <!-- ==================== PAGE 1: DỊCH & LỒNG TIẾNG ==================== -->
      <section id="page-dub" class="view active">
        <div class="mesh-card">
          <div class="row">
            <div class="url-shell">
              <svg width="16" height="16" fill="none" stroke="var(--link)" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M13.828 10.172a4 4 0 00-5.656 0l-4 4a4 4 0 105.656 5.656l1.102-1.101m-.758-4.899a4 4 0 005.656 0l4-4a4 4 0 00-5.656-5.656l-1.1 1.1"/></svg>
              <input id="dub-url-inp" type="text" placeholder="Dán link YouTube, Douyin, TikTok, Bilibili… rồi nhấn Enter để thêm vào hàng đợi" onkeydown="if(event.key==='Enter') addDubUrl()" />
            </div>
            <button type="button" onclick="pasteDubClipboard()" class="btn">+ Dán nhanh</button>
            <button type="button" onclick="pickDubFiles()" class="btn btn-cyan">+ Thêm video máy</button>
          </div>

          <div style="display:flex;flex-direction:column;gap:8px">
            <div class="row-between" style="font-size:12px">
              <span class="muted" style="font-weight:700">Hàng đợi xử lý (<span id="queue-cnt" class="mono text-cyan">0</span> video)</span>
              <button type="button" onclick="clearDubQueue()" class="dim" style="font-size:11.5px;font-weight:700">Xóa tất cả</button>
            </div>
            <div id="queue-list" class="grid-2"></div>
          </div>

          <div class="grid-3">
            <div class="quick-tile">
              <div class="quick-tile-top">
                <span id="dub-voice-prov-lbl">Giọng lồng tiếng</span>
                <button type="button" class="quick-link" onclick="openPage('voice')">Phòng giọng →</button>
              </div>
              <div class="row" style="flex-wrap:nowrap;gap:6px">
                <select id="dub-quick-voice" class="quick-sel" onchange="onDubQuickVoiceChange(this.value)"></select>
                <button type="button" id="dub-quick-play" onclick="previewCurrentVoice()" class="btn btn-xs btn-cyan" title="Nghe thử nhanh giọng đang chọn">▶</button>
              </div>
            </div>

            <div class="quick-tile">
              <div class="quick-tile-top">
                <span id="dub-tr-prov-lbl">Bộ dịch AI</span>
                <button type="button" class="quick-link" onclick="openPage('ai'); setAiTab('translate')">Ngữ cảnh →</button>
              </div>
              <select id="dub-quick-style" class="quick-sel" onchange="patchSettings({translator_style: this.value})"></select>
            </div>

            <div class="quick-tile">
              <div class="quick-tile-top">
                <span>Cấu hình xuất</span>
                <button type="button" class="quick-link" onclick="openPage('ai'); setAiTab('audio')">Xem trước Sub →</button>
              </div>
              <select id="dub-quick-preset" class="quick-sel" onchange="applyPreset(this.value)">
                <option value="fast">⚡ Siêu tốc (~2x nhanh)</option>
                <option value="balanced">✦ Cân bằng (Khuyên dùng)</option>
                <option value="max">◈ Studio Pro (Chất lượng cao)</option>
              </select>
            </div>
          </div>

          <div class="row" style="gap:10px">
            <button id="dub-start-btn" type="button" onclick="startDubbing()" class="btn btn-primary btn-cta-lg grow">
              <svg width="15" height="15" fill="currentColor" viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>
              Bắt đầu Dịch &amp; Lồng tiếng ngay
            </button>
            <button id="dub-stop-btn" type="button" onclick="stopDubbing()" disabled class="btn btn-cta-lg">
              ■ Dừng
            </button>
          </div>
        </div>

        <div class="card">
          <div class="row-between">
            <div class="row" style="gap:9px">
              <span id="tl-dot" class="dot"></span>
              <span id="tl-status" style="font-weight:800;font-size:13.5px">Sẵn sàng — Dán link hoặc chọn video để bắt đầu</span>
            </div>
            <div class="row" style="gap:10px">
              <span id="tl-pct" class="mono text-cyan" style="font-weight:800">0%</span>
              <button id="dub-console-btn" type="button" onclick="toggleDubConsole()" class="btn btn-xs">Nhật ký kỹ thuật ▾</button>
            </div>
          </div>

          <div id="stage-strip" class="grid-5"></div>

          <div class="timeline-box">
            <div id="tl-playhead" class="playhead" style="left:0%"></div>
            <div class="tl-row">
              <span class="tl-lbl muted">Video gốc</span>
              <div class="tl-track mono muted" style="justify-content:space-between;font-size:11px">
                <span id="tl-video-meta">Giữ nguyên phân giải · GPU NVENC</span>
                <span id="tl-queue-meta">0 nguồn</span>
              </div>
            </div>
            <div class="tl-row">
              <span class="tl-lbl text-cyan">Giọng Việt AI</span>
              <div class="tl-track">
                <span class="tl-bar" style="width:24%;background:var(--primary)"></span>
                <span class="tl-bar" style="width:16%;background:var(--primary);opacity:.78"></span>
                <span class="tl-bar" style="width:32%;background:var(--link)"></span>
                <span class="tl-bar" style="width:20%;background:var(--primary);opacity:.85"></span>
              </div>
            </div>
            <div class="tl-row">
              <span id="tl-music-lbl" class="tl-lbl text-green">Nhạc nền 35%</span>
              <div class="tl-track">
                <span id="tl-music-bar" class="tl-bar" style="width:100%;height:6px;background:var(--success);opacity:.55"></span>
              </div>
            </div>
            <div class="tl-row">
              <span id="tl-sub-lbl" class="tl-lbl text-warn">Phụ đề Việt</span>
              <div class="tl-track">
                <span class="tl-bar" style="width:20%;height:8px;background:var(--warning);opacity:.8"></span>
                <span class="tl-bar" style="width:26%;height:8px;background:var(--warning);opacity:.8"></span>
                <span class="tl-bar" style="width:34%;height:8px;background:var(--warning);opacity:.8"></span>
              </div>
            </div>
          </div>

          <div id="dub-console-wrap" class="hidden">
            <div id="dub-console" class="console-box"></div>
          </div>
        </div>
      </section>

      <!-- ==================== PAGE 2: TEXT -> VIDEO AI ==================== -->
      <section id="page-t2v" class="view">
        <div class="mesh-card">
          <div class="row-between">
            <div class="row" style="gap:6px">
              <span class="step-pill on">① Đọc kịch bản</span>
              <span class="dim">→</span>
              <span class="step-pill">② Copy sang muse.ai / Flow (0đ)</span>
              <span class="dim">→</span>
              <span class="step-pill">③ Nạp clip &amp; Ghép MP4</span>
            </div>
            <button id="t2v-post-chip" type="button" onclick="openPage('ai'); setAiTab('t2v')" class="btn btn-xs btn-cyan">Hậu kỳ: 16:9 · 720p →</button>
          </div>

          <div class="row">
            <input id="t2v-source-inp" type="text" class="inp grow" style="min-width:220px" placeholder="Dán link YouTube hoặc chọn file video mẫu để AI Đạo diễn viết kịch bản…" onchange="syncT2vMeta()" />
            <button type="button" onclick="pasteT2vSource()" class="btn btn-sm">Dán</button>
            <button type="button" onclick="pickT2vSource()" class="btn btn-sm">File</button>
            <select id="t2v-count-sel" class="sel" style="width:124px" onchange="patchT2vSettings({scene_count: this.value})"></select>
            <select id="t2v-style-sel" class="sel" style="width:154px" onchange="patchT2vSettings({visual_style: this.value})"></select>
            <select id="t2v-dur-quick" class="sel" style="width:94px" title="Thời lượng mỗi cảnh (khuyên dùng 8s–15s cho muse.ai để mượt)" onchange="patchT2vSettings({duration: Number(this.value)})"></select>
            <button id="t2v-read-btn" type="button" onclick="startT2vReadScript()" class="btn btn-primary">✦ Chia cảnh AI</button>
          </div>
          <div class="row-between" style="padding-top:4px;border-top:1px solid var(--border)">
            <div class="row" style="gap:8px">
              <span class="muted" style="font-size:11.5px;font-weight:700">Chế độ giọng &amp; Prompt:</span>
              <div class="seg-bar">
                <button id="t2v-mode-muse" type="button" onclick="setT2vAudioMode('muse')" class="seg-btn active" title="Prompt Đạo diễn yêu cầu Muse AI tự tạo giọng thoại tiếng Việt (nhấn nhá, khẩu hình, SFX); khi ghép giữ 100% âm gốc Muse">🎙 Muse tạo giọng &amp; SFX</button>
                <button id="t2v-mode-dora" type="button" onclick="setT2vAudioMode('dora')" class="seg-btn" title="Prompt chỉ tạo hình ảnh chuyển động + SFX nền (không lời thoại), DoRa tự lồng tiếng Việt bằng giọng bạn chọn">🔊 DoRa lồng tiếng</button>
              </div>
            </div>
            <span id="t2v-mode-hint" class="muted" style="font-size:11px">Chuẩn Đạo diễn 10 mục mặc định · Kiểm định 11 tiêu chí · Thoại Việt khớp khẩu hình/thuyết minh &amp; SFX</span>
          </div>
        </div>

        <div class="card">
          <div class="row-between" style="padding-bottom:10px;border-bottom:1px solid var(--border)">
            <div class="row" style="gap:7px">
              <button id="t2v-merge-btn" type="button" onclick="startT2vMerge()" class="btn btn-green btn-sm">Ghép MP4 (0/0)</button>
              <button type="button" onclick="importT2vClips()" class="btn btn-cyan btn-sm">Nạp clip về</button>
              <button id="t2v-enhance-btn" type="button" onclick="enhanceT2vScenes(null)" class="btn btn-sm" title="Nâng cấp &amp; tự kiểm định toàn bộ cảnh hiện có lên Chuẩn Đạo diễn 10 mục (chống ảnh tĩnh + 4 lớp chuyển động + thoại Việt chuẩn)">✦ Chuốt Đạo diễn</button>
              <button type="button" onclick="openWeb('https://muse.ai')" class="btn btn-sm">Mở muse.ai</button>
              <button type="button" onclick="openWeb('https://labs.google/fx/tools/flow')" class="btn btn-sm">Flow</button>
              <button id="t2v-gen-btn" type="button" onclick="startT2vGenerate(null)" class="btn btn-sm">▶ Tạo API</button>
              <button id="t2v-stop-btn" type="button" onclick="stopT2v()" class="btn btn-danger btn-sm hidden">■ Dừng</button>
            </div>
            <div class="row" style="gap:7px">
              <div class="seg-bar">
                <button id="t2v-view-grid" type="button" onclick="setT2vView('grid')" class="seg-btn active">Lưới phim</button>
                <button id="t2v-view-list" type="button" onclick="setT2vView('list')" class="seg-btn">Chi tiết</button>
              </div>
              <button type="button" onclick="addT2vScene()" class="btn btn-sm">+ Cảnh</button>
              <button type="button" onclick="toggleEl('t2v-chars-wrap')" class="btn btn-sm">Nhân vật</button>
              <button type="button" onclick="toggleEl('t2v-menu')" class="btn btn-sm">Dự án ▾</button>
            </div>
          </div>

          <div id="t2v-menu" class="overflow-menu hidden">
            <button type="button" onclick="t2vAction('/api/t2v/export_txt', {clean:true})" class="btn btn-xs btn-cyan">Xuất Prompt Muse (.txt)</button>
            <button type="button" onclick="t2vAction('/api/t2v/import_txt', {})" class="btn btn-xs">Nạp kịch bản .txt</button>
            <button type="button" onclick="t2vAction('/api/t2v/export_txt', {clean:false})" class="btn btn-xs">Xuất kịch bản .txt</button>
            <button type="button" onclick="t2vAction('/api/t2v/sample_txt', {})" class="btn btn-xs">Tạo file mẫu .txt</button>
            <button type="button" onclick="t2vAction('/api/t2v/project/save', {})" class="btn btn-xs">Lưu dự án .json</button>
            <button type="button" onclick="t2vAction('/api/t2v/project/load', {})" class="btn btn-xs">Mở dự án .json</button>
            <button type="button" onclick="clearT2vBoard()" class="btn btn-xs btn-danger-soft">Xóa sạch bảng</button>
            <button type="button" onclick="openModal('modal-guide')" class="btn btn-xs btn-warn-soft">Hướng dẫn 0đ</button>
          </div>

          <div id="t2v-chars-wrap" class="grid-2 hidden" style="padding:10px;border-radius:12px;border:1px solid var(--border);background:var(--bg)">
            <div>
              <label class="lbl">Hồ sơ nhân vật cố định [CHARACTERS] (tự ghép vào mỗi cảnh)</label>
              <textarea id="t2v-chars-inp" class="txa" placeholder="VD: Hero: 20yo young swordsman wearing azure silk robe..." onchange="syncT2vMeta()"></textarea>
            </div>
            <div>
              <label class="lbl">Tiền tố phong cách chung (Prefix)</label>
              <textarea id="t2v-prefix-inp" class="txa" placeholder="VD: 3D Pixar style, cinematic lighting, 8k, smooth motion..." onchange="patchT2vSettings({prefix: this.value})"></textarea>
            </div>
          </div>

          <div id="storyboard-grid" class="scene-grid"></div>

          <div style="border-top:1px solid var(--border);padding-top:10px;display:flex;flex-direction:column;gap:8px">
            <div class="row-between" style="font-size:12px">
              <span id="t2v-status" class="muted" style="font-weight:700">Sẵn sàng</span>
              <div class="row" style="gap:8px">
                <span id="t2v-pct" class="mono text-cyan" style="font-weight:800">0%</span>
                <button type="button" onclick="toggleEl('t2v-log-box')" class="btn btn-xs">Nhật ký ▾</button>
              </div>
            </div>
            <div class="prog-track"><div id="t2v-prog-bar" class="prog-fill" style="width:0%"></div></div>
            <div id="t2v-log-box" class="console-box hidden"></div>
          </div>
        </div>
      </section>

      <!-- ==================== PAGE 3: PHÒNG GIỌNG NÓI ==================== -->
      <section id="page-voice" class="view">
        <div class="mesh-card">
          <div class="row-between">
            <div>
              <div class="row" style="gap:8px;margin-bottom:4px">
                <span class="text-cyan" style="font-size:11px;font-weight:800;letter-spacing:0.08em;text-transform:uppercase">Voice Lab · 48kHz Neural</span>
                <span id="v-engine-badge" class="rail-badge green">Offline 0đ</span>
              </div>
              <h2 id="v-hero-name" style="margin:0;font-size:18px;font-weight:800">Đang tải giọng…</h2>
            </div>
            <div class="row" style="gap:8px">
              <div id="v-ab-switch" class="seg-bar hidden">
                <button id="ab-clone" type="button" onclick="setAbMode('clone')" class="seg-btn active">Clone AI</button>
                <button id="ab-orig" type="button" onclick="setAbMode('orig')" class="seg-btn">Mẫu gốc</button>
              </div>
              <button id="v-preview-btn" type="button" onclick="triggerVoiceLabPreview()" class="btn btn-primary">
                <svg width="13" height="13" fill="currentColor" viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>
                <span id="v-preview-lbl">Nghe thử giọng</span>
              </button>
            </div>
          </div>

          <div class="spec-wrap">
            <canvas id="spectrum-canvas"></canvas>
            <div class="row-between mono dim" style="font-size:11px">
              <span id="spec-caption" class="trunc">“Xin chào mọi người, hôm nay tôi đang thử giọng tiếng Việt tự nhiên trên DoRa Studio.”</span>
              <span id="spec-meta" class="text-cyan" style="font-weight:700">48 kHz · 1.00x</span>
            </div>
            <audio id="ref-audio" class="hidden"></audio>
          </div>

          <div class="grid-2">
            <button type="button" onclick="importCustomVoice()" class="clone-tile">
              <div class="clone-icon text-cyan">
                <svg width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M12 4v12m0-12l-4 4m4-4l4 4"/></svg>
              </div>
              <div style="min-width:0">
                <div style="font-weight:800;font-size:13px">+ Nạp file thu âm giọng bạn (5–10s)</div>
                <div class="muted trunc" style="font-size:11.5px;margin-top:2px">Hỗ trợ WAV / MP3 / M4A / MP4 · Tự lọc nhiễu Offline 0đ</div>
              </div>
            </button>

            <button type="button" onclick="openMicModal()" class="clone-tile mic">
              <div class="clone-icon text-green">
                <svg width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M12 2a3 3 0 00-3 3v7a3 3 0 006 0V5a3 3 0 00-3-3z"/><path stroke-linecap="round" stroke-linejoin="round" d="M19 10v2a7 7 0 01-14 0v-2"/></svg>
              </div>
              <div style="min-width:0">
                <div style="font-weight:800;font-size:13px">● Thu trực tiếp từ Micro máy tính</div>
                <div class="muted trunc" style="font-size:11.5px;margin-top:2px">Đọc câu mẫu 5–10 giây để nhân bản giọng cá nhân ngay</div>
              </div>
            </button>
          </div>
        </div>

        <div class="card">
          <div class="row-between">
            <div id="voice-filters" class="row" style="gap:6px">
              <button type="button" data-vf="all" class="chip active">Tất cả</button>
              <button type="button" data-vf="vieneu" class="chip">Clone Offline (VieNeu)</button>
              <button type="button" data-vf="edge" class="chip">Edge Neural Free</button>
              <button type="button" data-vf="piper" class="chip">Piper Offline (67)</button>
              <button type="button" data-vf="fpt" class="chip">FPT.AI</button>
              <button type="button" data-vf="viettel" class="chip">Viettel AI</button>
            </div>
          </div>

          <div id="voice-gallery" class="grid-3"></div>

          <div class="grid-3" style="border-top:1px solid var(--border);padding-top:14px">
            <div id="v-extra-col">
              <label id="v-extra-lbl" class="lbl">Tùy chỉnh bộ đọc</label>
              <select id="v-extra-sel" class="sel" onchange="onVoiceExtraChange(this.value)"></select>
            </div>

            <div>
              <div class="row-between" style="margin-bottom:5px">
                <span class="lbl" style="margin:0">Tốc độ giọng đọc</span>
                <span id="v-speed-val" class="mono text-cyan" style="font-weight:800;font-size:12px">1.00x</span>
              </div>
              <input id="v-speed-slider" type="range" min="80" max="130" step="5" value="100" oninput="onVoiceSpeedInput(this.value)" onchange="onVoiceSpeedCommit(this.value)" />
            </div>

            <div id="v-apikey-col" class="hidden">
              <label id="v-apikey-lbl" class="lbl">API Key / Token</label>
              <div class="row" style="flex-wrap:nowrap;gap:6px">
                <input id="v-apikey-inp" type="password" class="inp grow" placeholder="Dán API key…" onchange="saveTtsApiKey(this.value)" />
                <button type="button" class="btn btn-xs" onclick="togglePass('v-apikey-inp', this)">Hiện</button>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ==================== PAGE 4: AI & XUẤT VIDEO ==================== -->
      <section id="page-ai" class="view">
        <div id="ai-presets" class="grid-3"></div>

        <div class="card">
          <div class="seg-bar full" id="ai-tabs">
            <button type="button" data-tab="audio" onclick="setAiTab('audio')" class="seg-btn active">Âm thanh &amp; Xem trước Phụ đề</button>
            <button type="button" data-tab="translate" onclick="setAiTab('translate')" class="seg-btn">Bộ dịch AI &amp; Bộ nhớ Phim</button>
            <button type="button" data-tab="t2v" onclick="setAiTab('t2v')" class="seg-btn">Video AI &amp; Hậu kỳ</button>
          </div>

          <!-- TAB 1: AUDIO & LIVE SUBTITLE MONITOR -->
          <div id="ai-pane-audio" class="ai-audio-grid">
            <div style="display:flex;flex-direction:column;gap:14px">
              <div class="grid-2">
                <div>
                  <label class="lbl">Whisper Nhận diện lời nói</label>
                  <select id="ai-whisper" class="sel" onchange="patchSettings({whisper: this.value})">
                    <option value="tiny">tiny · Siêu nhanh</option>
                    <option value="base">base · Nhanh</option>
                    <option value="small">small · Chuẩn (Khuyên dùng)</option>
                    <option value="medium">medium · Chính xác cao nhất</option>
                  </select>
                </div>
                <div>
                  <label class="lbl">Chế độ tách nhạc nền</label>
                  <select id="ai-music-mode" class="sel" onchange="patchSettings({music_mode: this.value})"></select>
                </div>
              </div>

              <div>
                <div class="row-between" style="margin-bottom:5px">
                  <span class="lbl" style="margin:0">Âm lượng nhạc nền giữ lại</span>
                  <span id="ai-music-vol-txt" class="mono text-cyan" style="font-weight:800">35%</span>
                </div>
                <input id="ai-music-vol" type="range" min="0" max="100" step="1" value="35"
                  oninput="document.getElementById('ai-music-vol-txt').textContent=this.value+'%'"
                  onchange="patchSettings({music: Number(this.value)})" />
              </div>

              <div>
                <div class="row-between" style="margin-bottom:5px">
                  <span class="lbl" style="margin:0">Che dải đen phụ đề Trung phía dưới</span>
                  <span id="ai-mask-txt" class="mono text-warn" style="font-weight:800">0% (tắt)</span>
                </div>
                <input id="ai-mask-slider" class="warn-range" type="range" min="0" max="40" step="1" value="0"
                  oninput="updateSubtitleMonitor()"
                  onchange="patchSettings({mask: Number(this.value)})" />
              </div>

              <div>
                <div class="sw-row">
                  <div>
                    <div class="sw-title">Gắn phụ đề tiếng Việt cứng (Burn Subtitles)</div>
                    <div class="sw-desc">Tự động căn cỡ chữ sắc nét cho cả video ngang 16:9 và dọc 9:16</div>
                  </div>
                  <button id="sw-burn" type="button" class="sw on" onclick="toggleBoolSetting('burn')"></button>
                </div>
                <div class="sw-row">
                  <div>
                    <div class="sw-title">Giữ độ phân giải gốc (không phóng to thừa)</div>
                    <div class="sw-desc">Tối ưu tốc độ render 720p/1080p và giảm dung lượng file xuất</div>
                  </div>
                  <button id="sw-keep-res" type="button" class="sw on green" onclick="toggleBoolSetting('keep_resolution')"></button>
                </div>
                <div class="sw-row">
                  <div>
                    <div class="sw-title">Xuất thêm bản sạch (không có phụ đề cứng)</div>
                    <div class="sw-desc">Tắt để chỉ xuất 1 file MP4 nhanh gấp đôi</div>
                  </div>
                  <button id="sw-clean" type="button" class="sw" onclick="toggleBoolSetting('export_clean')"></button>
                </div>
              </div>
            </div>

            <div style="display:flex;flex-direction:column;gap:9px">
              <div class="row-between">
                <span class="text-cyan" style="font-weight:800;font-size:12px">Xem trước Phụ đề &amp; Dải che trực tiếp</span>
                <div class="seg-bar">
                  <button id="mon-169" type="button" onclick="setMonitorAspect('16:9')" class="seg-btn active" style="padding:3px 9px;font-size:11px">16:9</button>
                  <button id="mon-916" type="button" onclick="setMonitorAspect('9:16')" class="seg-btn" style="padding:3px 9px;font-size:11px">9:16</button>
                </div>
              </div>
              <div class="monitor-stage">
                <div id="monitor-frame" class="monitor-frame">
                  <div class="monitor-zh">师父，我们出发吧！</div>
                  <div id="monitor-mask" class="monitor-mask" style="height:0%"></div>
                  <div id="monitor-vi" class="monitor-vi"><span>Sư phụ, chúng ta lên đường thôi!</span></div>
                </div>
              </div>
              <div class="muted" style="text-align:center;font-size:11.5px">Kéo thanh <strong>Che dải đen</strong> bên trái để căn khít che phụ đề Trung gốc</div>
            </div>
          </div>

          <!-- TAB 2: AI TRANSLATOR & SERIES MEMORY -->
          <div id="ai-pane-translate" class="hidden" style="display:flex;flex-direction:column;gap:14px">
            <div class="row-between">
              <span class="muted" style="font-size:11.5px;font-weight:800;text-transform:uppercase;letter-spacing:0.06em">Bộ dịch AI theo ngữ cảnh toàn tập</span>
              <div class="row" style="gap:8px">
                <span id="tr-test-res" class="mono" style="font-size:11.5px"></span>
                <button id="tr-test-btn" type="button" onclick="testTranslator()" class="btn btn-green btn-sm">✓ Test kết nối</button>
              </div>
            </div>

            <div id="tr-providers" class="grid-4"></div>

            <div>
              <label class="lbl">Phong cách dịch lời thoại</label>
              <div id="tr-styles" class="grid-4"></div>
            </div>

            <div id="tr-fields-grid" class="grid-2">
              <div>
                <label class="lbl">Model AI</label>
                <input id="tr-model" type="text" class="inp" onchange="saveTranslatorProviderFields()" />
              </div>
              <div id="tr-apikey-wrap">
                <label class="lbl">API Key (tự lưu cục bộ trên máy bạn)</label>
                <div class="row" style="flex-wrap:nowrap;gap:6px">
                  <input id="tr-apikey" type="password" class="inp grow" placeholder="Dán API Key miễn phí…" onchange="saveTranslatorProviderFields()" />
                  <button type="button" class="btn btn-xs" onclick="togglePass('tr-apikey', this)">Hiện</button>
                </div>
              </div>
              <div id="tr-baseurl-wrap" class="hidden">
                <label class="lbl">Base URL / Endpoint</label>
                <input id="tr-baseurl" type="text" class="inp" onchange="saveTranslatorProviderFields()" />
              </div>
              <div>
                <label class="lbl">Bộ phim / Series (tự nhớ nhân vật &amp; xưng hô qua từng tập)</label>
                <div class="row" style="flex-wrap:nowrap;gap:6px">
                  <input id="tr-series" list="series-datalist" type="text" class="inp grow" placeholder="VD: Đấu Phá Thương Khung…" onchange="patchSettings({translator_series: this.value})" />
                  <datalist id="series-datalist"></datalist>
                  <button type="button" onclick="deleteSeriesMem()" class="btn btn-xs btn-danger-soft" title="Xóa bộ nhớ bộ phim này">× Xóa</button>
                </div>
              </div>
              <div>
                <label class="lbl">Ghi chú ngữ cảnh thêm (tùy chọn)</label>
                <input id="tr-context" type="text" class="inp" placeholder="VD: Tiêu Viêm gọi Dược Lão là Sư phụ, xưng con…" onchange="patchSettings({translator_context: this.value})" />
              </div>
            </div>

            <div>
              <div class="sw-row">
                <div>
                  <div class="sw-title">Cho AI xem khung hình video (Vision Context)</div>
                  <div class="sw-desc">Giúp Gemini phân biệt đúng giới tính nhân vật, bối cảnh và chữ in trên hình</div>
                </div>
                <button id="sw-vision" type="button" class="sw on" onclick="toggleBoolSetting('translator_vision')"></button>
              </div>
              <div class="sw-row">
                <div>
                  <div class="sw-title">Tự rà soát &amp; chuẩn hóa bản dịch toàn tập</div>
                  <div class="sw-desc">Đọc lại toàn bộ thoại để đồng nhất xưng hô và nhịp đọc tự nhiên hơn</div>
                </div>
                <button id="sw-proofread" type="button" class="sw on green" onclick="toggleBoolSetting('translator_proofread')"></button>
              </div>
              <div class="sw-row">
                <div>
                  <div class="sw-title">Xem &amp; sửa phụ đề song ngữ trước khi lồng tiếng</div>
                  <div class="sw-desc">Tự động tạm dừng mở bảng duyệt song ngữ trước khi AI đọc &amp; ghép MP4</div>
                </div>
                <button id="sw-review" type="button" class="sw warn" onclick="toggleBoolSetting('review_subtitles')"></button>
              </div>
            </div>
          </div>

          <!-- TAB 3: VIDEO AI & POST-PRODUCTION -->
          <div id="ai-pane-t2v" class="hidden" style="display:flex;flex-direction:column;gap:14px">
            <div>
              <label class="lbl">Nhà cung cấp API sinh Video AI (khi dùng nút ▶ Tạo API thay vì muse.ai 0đ)</label>
              <div id="t2v-providers" class="grid-4"></div>
            </div>

            <div class="grid-2">
              <div>
                <label class="lbl">Model Video AI</label>
                <input id="t2v-prov-model" type="text" class="inp" onchange="saveT2vProviderFields()" />
              </div>
              <div id="t2v-prov-key-wrap">
                <label class="lbl">API Key Video AI (để trống với Gemini để dùng chung key Bộ dịch)</label>
                <div class="row" style="flex-wrap:nowrap;gap:6px">
                  <input id="t2v-prov-key" type="password" class="inp grow" placeholder="Tùy chọn…" onchange="saveT2vProviderFields()" />
                  <button type="button" class="btn btn-xs" onclick="togglePass('t2v-prov-key', this)">Hiện</button>
                </div>
              </div>
            </div>

            <div class="grid-4">
              <div>
                <label class="lbl">Tỷ lệ khung hình</label>
                <select id="t2v-ratio" class="sel" onchange="patchT2vSettings({aspect_ratio: this.value})"></select>
              </div>
              <div>
                <label class="lbl">Thời lượng / cảnh</label>
                <select id="t2v-dur" class="sel" onchange="patchT2vSettings({duration: Number(this.value)})"></select>
              </div>
              <div>
                <label class="lbl">Độ phân giải xuất</label>
                <select id="t2v-res" class="sel" onchange="patchT2vSettings({resolution: this.value})"></select>
              </div>
              <div>
                <label class="lbl">Âm thanh gốc clip</label>
                <select id="t2v-orig-vol" class="sel" onchange="patchT2vSettings({orig_audio_vol: Number(this.value)})">
                  <option value="0">0% (Tắt tiếng gốc)</option>
                  <option value="0.25">25% (Nhẹ làm nền)</option>
                  <option value="0.5">50% (Cân bằng)</option>
                  <option value="1">100% (Giữ nguyên)</option>
                </select>
              </div>
            </div>

            <div>
              <div class="sw-row">
                <div><div class="sw-title">Yêu cầu Muse / Flow tự tạo giọng thoại tiếng Việt &amp; SFX trong Prompt</div><div class="sw-desc">Chèn chỉ đạo Đạo diễn về giọng thoại, nhấn nhá, khẩu hình &amp; tiếng động hiện trường khi Copy Prompt</div></div>
                <button id="sw-t2v-native-voice" type="button" class="sw on" onclick="toggleBoolT2v('native_voice_prompt')"></button>
              </div>
              <div class="sw-row">
                <div><div class="sw-title">Tự động ghép thành 1 file MP4 sau khi tạo xong cảnh</div><div class="sw-desc">Nối liền mạch toàn bộ cảnh thành video hoàn chỉnh</div></div>
                <button id="sw-t2v-merge" type="button" class="sw on green" onclick="toggleBoolT2v('auto_merge')"></button>
              </div>
              <div class="sw-row">
                <div><div class="sw-title">Tự lồng tiếng Việt bằng giọng đang chọn</div><div class="sw-desc">Đọc lời thoại tiếng Việt của từng cảnh bằng giọng từ Phòng Giọng nói</div></div>
                <button id="sw-t2v-narr" type="button" class="sw on" onclick="toggleBoolT2v('add_narration')"></button>
              </div>
              <div class="sw-row">
                <div><div class="sw-title">Gắn phụ đề tiếng Việt cứng vào video ghép</div><div class="sw-desc">Đồng thời xuất file subtitle_vi.srt đi kèm trong thư mục dự án</div></div>
                <button id="sw-t2v-sub" type="button" class="sw on warn" onclick="toggleBoolT2v('burn_subtitles')"></button>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ==================== PAGE 5: KHO VIDEO & HỆ THỐNG ==================== -->
      <section id="page-vault" class="view">
        <div class="grid-4">
          <div class="card" style="padding:14px 16px;gap:6px">
            <span class="muted" style="font-size:11.5px">Tăng tốc phần cứng</span>
            <div id="tel-gpu" class="text-green" style="font-size:15px;font-weight:800">Đang kiểm tra…</div>
            <div class="row-between" style="margin-top:4px">
              <span class="mono dim" style="font-size:11px">Mã hóa GPU</span>
              <button id="sw-hw" type="button" class="sw on green" onclick="toggleBoolSetting('hw_encode')"></button>
            </div>
          </div>
          <div class="card" style="padding:14px 16px;gap:6px">
            <span class="muted" style="font-size:11.5px">Lõi AI Offline</span>
            <div id="tel-rt" class="text-cyan" style="font-size:15px;font-weight:800">Runtime v5</div>
            <div class="mono dim" style="font-size:11px">VieNeu · Whisper · Demucs</div>
          </div>
          <div class="card" style="padding:14px 16px;gap:6px">
            <span class="muted" style="font-size:11.5px">Kho mô hình cục bộ</span>
            <div id="tel-models" style="font-size:15px;font-weight:800">…</div>
            <button type="button" onclick="openFolderKind('data')" class="quick-link" style="text-align:left">Mở thư mục dữ liệu →</button>
          </div>
          <div class="mesh-card" style="padding:14px 16px;gap:8px;justify-content:space-between">
            <div class="row-between">
              <span id="tel-ver" style="font-weight:800">v3.0.0 PRO</span>
              <span id="tel-upd-badge" class="text-green" style="font-size:11.5px;font-weight:800">Mới nhất</span>
            </div>
            <button id="vault-upd-btn" type="button" onclick="handleUpdateClick()" class="btn btn-primary btn-sm" style="width:100%">↻ Kiểm tra cập nhật</button>
          </div>
        </div>

        <div class="card">
          <div class="row-between">
            <div>
              <h2 style="margin:0;font-size:15px;font-weight:800">Kho video đã xuất</h2>
              <div class="muted" style="font-size:12px;margin-top:2px">Phát trực tiếp trong rạp mini hoặc mở thư mục chứa MP4, phụ đề SRT và bản sạch</div>
            </div>
            <div class="row" style="gap:7px">
              <input id="vault-search" type="search" class="inp" style="width:230px" placeholder="Tìm nhanh theo tên / link…" oninput="debouncedLoadHistory()" />
              <button type="button" onclick="loadHistory()" class="btn btn-sm">↻ Tải lại</button>
            </div>
          </div>
          <div id="vault-grid" class="grid-3"></div>
        </div>

        <div class="card">
          <div style="font-weight:800;font-size:14px">Đường dẫn lưu trữ &amp; Cookies</div>
          <div class="grid-3">
            <div>
              <label class="lbl">Thư mục xuất Dịch &amp; Lồng tiếng</label>
              <div class="row" style="flex-wrap:nowrap;gap:6px">
                <input id="path-output" type="text" class="inp mono grow" onchange="patchSettings({output: this.value})" />
                <button type="button" onclick="pickPath('output')" class="btn btn-sm">Chọn</button>
              </div>
            </div>
            <div>
              <label class="lbl">Thư mục xuất Text → Video AI</label>
              <div class="row" style="flex-wrap:nowrap;gap:6px">
                <input id="path-t2v-output" type="text" class="inp mono grow" onchange="patchT2vSettings({output: this.value})" />
                <button type="button" onclick="pickPath('t2v_output')" class="btn btn-sm">Chọn</button>
              </div>
            </div>
            <div>
              <label class="lbl">Tệp Cookies yt-dlp (tùy chọn)</label>
              <div class="row" style="flex-wrap:nowrap;gap:6px">
                <input id="path-cookies" type="text" class="inp grow" placeholder="cookies.txt…" onchange="patchSettings({cookies: this.value})" />
                <button type="button" onclick="pickPath('cookies')" class="btn btn-sm">Chọn</button>
              </div>
            </div>
          </div>
        </div>
      </section>
    </main>
  </div>
</div>

<!-- ==================== MODALS ==================== -->

<!-- 1. Cinema Video Player Modal -->
<div id="modal-player" class="modal-bg" onclick="if(event.target===this) closePlayerModal()">
  <div class="modal xl">
    <div class="modal-hdr">
      <h3 id="player-title" class="trunc">Trình phát DoRa Cinema</h3>
      <button type="button" class="icon-btn" onclick="closePlayerModal()">✕</button>
    </div>
    <div class="modal-body" style="background:#000;padding:0;align-items:center;justify-content:center">
      <video id="cinema-video" controls autoplay style="width:100%;max-height:68vh;background:#000;display:block"></video>
    </div>
    <div class="modal-ftr" style="justify-content:space-between">
      <span id="player-path" class="mono dim trunc" style="font-size:11px;max-width:60%"></span>
      <div class="row">
        <button type="button" onclick="openExternalPlayerFile()" class="btn btn-sm">Mở trình phát ngoài</button>
        <button type="button" onclick="closePlayerModal()" class="btn btn-primary btn-sm">Đóng</button>
      </div>
    </div>
  </div>
</div>

<!-- 2. Bilingual Subtitle Review Modal -->
<div id="modal-review" class="modal-bg">
  <div class="modal xl">
    <div class="modal-hdr">
      <h3 id="review-title">Xem &amp; chỉnh sửa phụ đề song ngữ</h3>
      <span class="vip-gold">TẠM DỪNG TRƯỚC KHI LỒNG TIẾNG</span>
    </div>
    <div class="modal-body">
      <div id="review-bible" class="hidden" style="padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:var(--bg);font-size:12px"></div>
      <div class="row">
        <input id="rev-find" type="text" class="inp" style="width:200px" placeholder="Tìm từ cần sửa…" />
        <input id="rev-repl" type="text" class="inp" style="width:200px" placeholder="Thay bằng…" />
        <button type="button" onclick="reviewReplaceAll()" class="btn btn-sm btn-cyan">Thay tất cả</button>
      </div>
      <div style="border:1px solid var(--border);border-radius:10px;overflow:auto;max-height:52vh">
        <table class="review-table">
          <thead>
            <tr><th style="width:92px">Thời gian</th><th style="width:36%">Tiếng gốc</th><th>Tiếng Việt (nhấn vào ô để sửa)</th></tr>
          </thead>
          <tbody id="review-tbody"></tbody>
        </table>
      </div>
    </div>
    <div class="modal-ftr">
      <button type="button" onclick="submitReview(false)" class="btn btn-danger-soft">Hủy xử lý</button>
      <button type="button" onclick="submitReview(true)" class="btn btn-primary">▶ Lưu &amp; Tiếp tục lồng tiếng</button>
    </div>
  </div>
</div>

<!-- 3. Mic Recording Modal -->
<div id="modal-mic" class="modal-bg" onclick="if(event.target===this && !micActive) closeMicModal()">
  <div class="modal sm">
    <div class="modal-hdr">
      <h3>● Thu trực tiếp giọng mẫu từ Micro</h3>
      <button type="button" class="icon-btn" onclick="closeMicModal()">✕</button>
    </div>
    <div class="modal-body">
      <div>
        <label class="lbl">Đặt tên hồ sơ giọng của bạn</label>
        <input id="mic-name" type="text" class="inp" value="Giọng của tôi" placeholder="VD: Giọng Nam Reviewer…" />
      </div>
      <div style="padding:12px;border-radius:11px;border:1px solid var(--border);background:var(--bg)">
        <div class="text-cyan" style="font-size:11.5px;font-weight:800;margin-bottom:4px">Câu mẫu khuyên đọc (đọc chậm, rõ ràng trong 5–10 giây):</div>
        <div style="font-size:13px;line-height:1.55">“Xin chào các bạn, chào mừng đến với kênh của mình. Hôm nay chúng ta sẽ cùng khám phá một câu chuyện vô cùng thú vị và hấp dẫn.”</div>
      </div>
      <div class="row-between" style="padding:10px 14px;border-radius:11px;border:1px solid var(--border);background:var(--content)">
        <div class="row">
          <span id="mic-dot" class="dot"></span>
          <span id="mic-status" style="font-weight:700">Sẵn sàng thu âm</span>
        </div>
        <span id="mic-timer" class="mono text-cyan" style="font-size:16px;font-weight:800">0.0s</span>
      </div>
    </div>
    <div class="modal-ftr">
      <button type="button" onclick="closeMicModal()" class="btn">Hủy</button>
      <button id="mic-start-btn" type="button" onclick="startMicRec()" class="btn btn-danger">● Bắt đầu thu</button>
      <button id="mic-save-btn" type="button" onclick="stopAndSaveMic()" class="btn btn-green hidden">✓ Dừng &amp; Tạo giọng Clone</button>
    </div>
  </div>
</div>

<!-- 4. Update Center Modal -->
<div id="modal-update" class="modal-bg" onclick="if(event.target===this && !updBusy) closeModal('modal-update')">
  <div class="modal sm">
    <div class="modal-hdr">
      <h3 id="upd-title">Cập nhật DoRa Studio</h3>
      <button type="button" class="icon-btn" onclick="closeModal('modal-update')">✕</button>
    </div>
    <div class="modal-body">
      <div id="upd-summary" style="font-weight:700"></div>
      <div id="upd-notes" style="padding:10px 12px;border-radius:10px;border:1px solid var(--border);background:var(--bg);white-space:pre-wrap;font-size:12px"></div>
      <div id="upd-prog-wrap" class="hidden" style="display:flex;flex-direction:column;gap:6px">
        <div class="row-between" style="font-size:12px">
          <span id="upd-status" class="text-cyan" style="font-weight:700">Đang tải…</span>
          <span id="upd-pct" class="mono" style="font-weight:800">0%</span>
        </div>
        <div class="prog-track"><div id="upd-bar" class="prog-fill" style="width:0%"></div></div>
      </div>
      <div id="upd-err" class="text-err hidden" style="font-weight:700;font-size:12px"></div>
    </div>
    <div class="modal-ftr">
      <button type="button" onclick="closeModal('modal-update')" class="btn">Để sau</button>
      <button id="upd-apply-btn" type="button" onclick="applyUpdateNow()" class="btn btn-primary">↑ Cập nhật ngay</button>
    </div>
  </div>
</div>

<!-- 5. Zero-Cost Muse/Flow Guide Modal -->
<div id="modal-guide" class="modal-bg" onclick="if(event.target===this) closeModal('modal-guide')">
  <div class="modal">
    <div class="modal-hdr">
      <h3>Hướng dẫn quy trình 0đ: YouTube → muse.ai / Flow → DoRa</h3>
      <button type="button" class="icon-btn" onclick="closeModal('modal-guide')">✕</button>
    </div>
    <div class="modal-body">
      <pre id="guide-pre" style="margin:0;white-space:pre-wrap;font-family:var(--font-sans);font-size:12.5px;line-height:1.6"></pre>
    </div>
    <div class="modal-ftr">
      <button type="button" onclick="openWeb('https://muse.ai')" class="btn btn-cyan">Mở muse.ai</button>
      <button type="button" onclick="closeModal('modal-guide')" class="btn btn-primary">Đã hiểu</button>
    </div>
  </div>
</div>

<div id="toast" class="toast"></div>
"""


_JS = r"""
const TOKEN = window.__DORA_TOKEN__ || '';
const PAGE_META = {
  dub:   { t: 'Dịch & Lồng tiếng Studio', s: 'Dán link hoặc chọn video → chọn giọng & phong cách ngay tại chỗ → bấm 1 nút để xuất MP4.' },
  t2v:   { t: 'Text → Video AI · Storyboard', s: 'Quy trình 3 bước 0đ: Đọc YouTube → Copy sang muse.ai / Flow → Nạp clip & Ghép MP4.' },
  voice: { t: 'Phòng Giọng nói · Voice Lab', s: 'Nhân bản giọng cá nhân Offline 48kHz (VieNeu) hoặc chọn nhanh từ thư viện giọng Việt.' },
  ai:    { t: 'AI & Xuất Video · Trung tâm điều khiển', s: 'Chọn nhanh 1 trong 3 cấu hình sẵn và xem trước trực tiếp phụ đề & dải che trên khung hình.' },
  vault: { t: 'Kho Video & Hệ thống', s: 'Xem lại video đã xuất, theo dõi GPU phần cứng và cập nhật phần mềm tự động.' },
};

let CAT = null;
let STATE = null;
let currentPage = 'dub';
let currentAiTab = 'audio';
let voiceFilter = 'all';
let t2vView = 'grid';
let abMode = 'clone';
let dubConsoleOpen = false;
let autoOpenedErrLog = false;
let autoOpenedT2vLog = false;
let micActive = false;
let updBusy = false;
let lastReviewKey = '';
let currentPlayerPath = '';
let t2vSyncTimer = null;
let historyTimer = null;
let pollTimer = null;
let lastStateRev = 0;
let lastBoardSig = '';
let lastVoiceSig = '';
let lastQueueSig = '';
let lastSeriesSig = '';
let lastExtraSig = '';
let specRafId = 0;
let lastSpecTs = 0;
let specColors = ['#2563EB', '#38BDF8'];

async function api(path, method = 'GET', body = null) {
  const opts = {
    method,
    headers: { 'X-DoRa-Token': TOKEN },
  };
  if (body !== null) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || ('Lỗi HTTP ' + res.status));
  }
  return data;
}

function esc(str) {
  return String(str == null ? '' : str)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}
function jsArg(val) {
  return esc(JSON.stringify(String(val == null ? '' : val)));
}

let toastTimer = null;
function toast(msg, kind = '') {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.className = 'toast show' + (kind ? ' ' + kind : '');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.classList.remove('show'); }, 3200);
}

function toggleEl(id) { document.getElementById(id).classList.toggle('hidden'); }
function openModal(id) { document.getElementById(id).classList.add('open'); }
function closeModal(id) { document.getElementById(id).classList.remove('open'); }

function togglePass(id, btn) {
  const inp = document.getElementById(id);
  const show = inp.type === 'password';
  inp.type = show ? 'text' : 'password';
  btn.textContent = show ? 'Ẩn' : 'Hiện';
}

function toggleRail() {
  document.getElementById('rail').classList.toggle('compact');
  if (currentPage === 'voice') setTimeout(resizeSpectrum, 210);
}

function toggleTheme() {
  const cur = document.documentElement.getAttribute('data-theme') || 'dark';
  const next = cur === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  document.getElementById('theme-btn').textContent = next === 'dark' ? '☾' : '☀';
  try { localStorage.setItem('dora_theme', next); } catch (_) {}
  refreshSpecColors();
  if (currentPage === 'voice') drawSpectrum();
}

function openPage(id) {
  if (!PAGE_META[id]) return;
  currentPage = id;
  document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
  document.getElementById('page-' + id).classList.add('active');
  document.querySelectorAll('[data-nav]').forEach(b => b.classList.toggle('active', b.dataset.nav === id));
  document.getElementById('hdr-title').textContent = PAGE_META[id].t;
  document.getElementById('hdr-sub').textContent = PAGE_META[id].s;
  renderActivePage(true);
  if (id === 'voice') requestAnimationFrame(resizeSpectrum);
  syncSpectrumLoop();
  if (id === 'vault') loadHistory();
}
document.querySelectorAll('[data-nav]').forEach(b => b.addEventListener('click', () => openPage(b.dataset.nav)));

function setAiTab(tab) {
  currentAiTab = tab;
  document.querySelectorAll('#ai-tabs [data-tab]').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
  ['audio', 'translate', 't2v'].forEach(k => {
    document.getElementById('ai-pane-' + k).classList.toggle('hidden', k !== tab);
  });
}

function isFocused(id) {
  return document.activeElement && document.activeElement.id === id;
}
function setValSafe(id, val) {
  const el = document.getElementById(id);
  if (el && !isFocused(id)) el.value = val == null ? '' : String(val);
}

/* ---------------- INIT & CATALOG ---------------- */
async function init() {
  try {
    const savedTheme = localStorage.getItem('dora_theme');
    if (savedTheme === 'light') {
      document.documentElement.setAttribute('data-theme', 'light');
      document.getElementById('theme-btn').textContent = '☀';
    }
  } catch (_) {}
  refreshSpecColors();
  window.addEventListener('resize', () => { if (currentPage === 'voice') resizeSpectrum(); });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      clearTimeout(pollTimer);
      syncSpectrumLoop();
    } else {
      refreshState(false);
      schedulePoll();
      syncSpectrumLoop();
    }
  });

  try {
    CAT = await api('/api/catalog');
    buildCatalogWidgets();
    await refreshState(true);
    schedulePoll();
  } catch (err) {
    toast('Lỗi khởi động giao diện: ' + err.message, 'err');
  }
}

function buildCatalogWidgets() {
  document.getElementById('rail-ver-tag').textContent = 'v' + CAT.app_version;
  document.getElementById('tel-ver').textContent = 'v' + CAT.app_version + ' PRO';
  document.getElementById('tel-rt').textContent = 'Runtime v' + CAT.runtime_version;
  document.getElementById('guide-pre').textContent = CAT.t2v_guide || '';

  // Stage strip (5 pills)
  document.getElementById('stage-strip').innerHTML = CAT.pipeline_steps.map((name, i) => `
    <div class="stage-pill" data-stage="${i}">
      <div class="num">0${i + 1}</div>
      <div class="name">${esc(name)}</div>
    </div>`).join('');

  // Translation style dropdown & chips
  const styleOpts = CAT.translation_styles.map(s => `<option value="${esc(s.key)}">${esc(s.label)}</option>`).join('');
  document.getElementById('dub-quick-style').innerHTML = styleOpts;
  document.getElementById('tr-styles').innerHTML = CAT.translation_styles.map(s => `
    <button type="button" data-tr-style="${esc(s.key)}" class="chip" onclick="patchSettings({translator_style:${jsArg(s.key)}})">${esc(s.label)}</button>`).join('');

  // Translator providers
  const trHints = {
    gemini: 'Xem khung hình · Free tier',
    openai: 'Groq Qwen3 · Rất mạnh tiếng Trung',
    ollama: 'Chạy 100% Offline trên máy',
    marian: 'Offline cổ điển · Không cần key',
  };
  document.getElementById('tr-providers').innerHTML = CAT.translator_providers.map(p => `
    <button type="button" data-tr-prov="${esc(p.key)}" class="chip" onclick="selectTranslatorProvider(${jsArg(p.key)})">
      <div style="font-weight:800">${esc(p.label)}</div>
      <div class="muted" style="font-size:11px;font-weight:500;margin-top:2px">${esc(trHints[p.key] || '')}</div>
    </button>`).join('');

  // Music modes
  document.getElementById('ai-music-mode').innerHTML = CAT.music_modes.map(m =>
    `<option value="${esc(m.key)}">${esc(m.label)}</option>`).join('');

  // Smart presets
  document.getElementById('ai-presets').innerHTML = CAT.presets.map(p => `
    <button type="button" data-preset="${esc(p.key)}" class="chip" style="padding:14px 15px;border-radius:14px;background:var(--card)" onclick="applyPreset(${jsArg(p.key)})">
      <div class="row-between" style="margin-bottom:5px">
        <span style="font-size:13px;font-weight:800">${p.key==='fast'?'⚡ ':p.key==='balanced'?'✦ ':'◈ '}${esc(p.title)}</span>
        <span class="rail-badge ${p.key==='balanced'?'cyan':''}">${esc(p.badge)}</span>
      </div>
      <div class="muted" style="font-size:11.5px;font-weight:500">${esc(p.desc)}</div>
    </button>`).join('');

  // T2V dropdowns & providers
  document.getElementById('t2v-count-sel').innerHTML = CAT.t2v_scene_counts.map(c => `<option value="${esc(c)}">${c === 'Tự động' ? 'Tự động cảnh' : c + ' cảnh'}</option>`).join('');
  document.getElementById('t2v-style-sel').innerHTML = CAT.t2v_visual_styles.map(s => `<option value="${esc(s.key)}">${esc(s.label)}</option>`).join('');
  document.getElementById('t2v-ratio').innerHTML = CAT.t2v_aspect_ratios.map(r => `<option value="${esc(r)}">${esc(r)}</option>`).join('');
  const durOpts = CAT.t2v_durations.map(d => `<option value="${d}">${d} giây${d === 8 || d === 10 ? ' ★' : ''}</option>`).join('');
  document.getElementById('t2v-dur').innerHTML = durOpts;
  document.getElementById('t2v-dur-quick').innerHTML = CAT.t2v_durations.map(d => `<option value="${d}">${d}s${d === 8 || d === 10 ? ' ★' : ''}</option>`).join('');
  document.getElementById('t2v-res').innerHTML = CAT.t2v_resolutions.map(r => `<option value="${esc(r)}">${esc(r)}</option>`).join('');
  document.getElementById('t2v-providers').innerHTML = CAT.t2v_providers.map(p => `
    <button type="button" data-t2v-prov="${esc(p.key)}" class="chip" style="text-align:center" onclick="selectT2vProvider(${jsArg(p.key)})">${esc(p.label)}</button>`).join('');

  // Voice filter buttons
  document.querySelectorAll('#voice-filters [data-vf]').forEach(b => {
    b.addEventListener('click', () => {
      voiceFilter = b.dataset.vf;
      document.querySelectorAll('#voice-filters [data-vf]').forEach(x => x.classList.toggle('active', x === b));
      lastVoiceSig = '';
      renderVoiceLab();
    });
  });
}

/* ---------------- POLLING & RENDERING ---------------- */
function schedulePoll() {
  clearTimeout(pollTimer);
  if (document.hidden) return;
  const busy = STATE && (STATE.dub.busy || STATE.t2v.busy || STATE.update.busy || STATE.mic.recording);
  pollTimer = setTimeout(async () => {
    await refreshState(false);
    schedulePoll();
  }, busy ? 500 : 2500);
}

async function refreshState(force = false) {
  try {
    const url = (!force && lastStateRev > 0) ? ('/api/state?rev=' + lastStateRev) : '/api/state';
    const res = await api(url);
    if (res && res.unchanged) return;
    applyState(res, force);
  } catch (_) {}
}

function applyState(nextState, force = false) {
  if (!nextState || !CAT) return;
  STATE = nextState;
  lastStateRev = Number(nextState.rev || 0);
  renderTelemetryAndDock();
  renderActivePage(force);
  checkPendingReview();
  syncSpectrumLoop();
}

function renderActivePage(force = false) {
  if (!STATE || !CAT) return;
  if (currentPage === 'dub') renderDubPage();
  else if (currentPage === 't2v') renderT2vPage(force);
  else if (currentPage === 'voice') renderVoiceLab();
  else if (currentPage === 'ai') renderAiPage();
  else if (currentPage === 'vault') renderVaultPathsAndUpdate();
}

function activeVoiceDisplay() {
  const s = STATE.settings;
  const p = s.tts_provider || 'piper';
  if (p === 'piper') {
    const v = CAT.piper_voices.find(x => x.key === s.voice) || CAT.piper_voices[0];
    const sp = v.speakers > 1 ? ` · Người #${Number(s.speaker_id || 0) + 1}` : '';
    return { title: v.label + sp, badge: 'Piper Offline', custom: false, refUrl: '' };
  }
  if (p === 'vieneu') {
    const code = (s.tts_providers.vieneu || {}).voice || '';
    const v = STATE.vieneu_voices.find(x => x.key === code) || STATE.vieneu_voices[0] || { label: 'VieNeu 48k', custom: false, ref_url: '' };
    const modeObj = CAT.vieneu_modes.find(m => m.key === s.vieneu_mode) || CAT.vieneu_modes[0];
    return { title: v.label, badge: `VieNeu · ${modeObj.label}`, custom: !!v.custom, refUrl: v.ref_url || '' };
  }
  const list = CAT.online_voices[p] || [];
  const code = (s.tts_providers[p] || {}).voice || '';
  const v = list.find(x => x.key === code) || list[0] || { label: code };
  const pl = (CAT.tts_providers.find(x => x.key === p) || { label: p }).label;
  return { title: v.label, badge: pl, custom: false, refUrl: '' };
}

function renderTelemetryAndDock() {
  const tel = STATE.telemetry;
  const dub = STATE.dub;
  const t2v = STATE.t2v;
  const busy = dub.busy || t2v.busy;
  const pct = dub.busy ? dub.progress : (t2v.busy ? t2v.progress : 0);

  document.getElementById('hdr-gpu-txt').textContent = tel.gpu;
  document.getElementById('tel-gpu').textContent = tel.gpu + (STATE.settings.hw_encode ? ' · Bật' : ' · Tắt');
  document.getElementById('tel-models').textContent = tel.models_size;
  document.getElementById('nav-dub-badge').textContent = STATE.queue.length;
  document.getElementById('nav-t2v-badge').textContent = t2v.scenes.length;

  const dot = document.getElementById('dock-dot');
  const mdot = document.getElementById('dock-mini-dot');
  const cls = busy ? 'dot busy' : ((dub.failed || t2v.failed) ? 'dot err' : 'dot');
  dot.className = cls; mdot.className = cls;

  const vInfo = activeVoiceDisplay();
  document.getElementById('dock-title').textContent = dub.busy ? (dub.preview_busy ? 'Đang nghe thử…' : 'Đang xử lý Video…') : (t2v.busy ? 'Đang chạy Video AI…' : 'Engine Sẵn sàng');
  document.getElementById('dock-sub').textContent = `${tel.gpu} · ${vInfo.badge}`;
  const pctEl = document.getElementById('dock-pct');
  const progWrap = document.getElementById('dock-prog-wrap');
  if (busy) {
    pctEl.classList.remove('hidden');
    pctEl.textContent = Math.round(pct) + '%';
    progWrap.classList.remove('hidden');
    document.getElementById('dock-bar').style.width = pct + '%';
  } else {
    pctEl.classList.add('hidden');
    progWrap.classList.add('hidden');
  }
  if (STATE.mic && STATE.mic.recording) {
    const mt = document.getElementById('mic-timer');
    if (mt) mt.textContent = STATE.mic.elapsed.toFixed(1) + 's';
  }

  // Update indicators
  const upd = STATE.update.available;
  updBusy = STATE.update.busy;
  document.getElementById('nav-upd-dot').classList.toggle('hidden', !upd);
  const rBtn = document.getElementById('rail-update-btn');
  const rLbl = document.getElementById('rail-update-lbl');
  const rTag = document.getElementById('rail-ver-tag');
  if (upd) {
    rBtn.classList.add('has-update');
    rLbl.textContent = '↑ Cập nhật mới';
    rTag.textContent = 'v' + upd.new_version;
    rTag.className = 'mono text-warn';
    document.getElementById('tel-upd-badge').textContent = 'Có v' + upd.new_version;
    document.getElementById('tel-upd-badge').className = 'text-warn';
    document.getElementById('vault-upd-btn').textContent = '↑ Cập nhật lên v' + upd.new_version;
  } else {
    rBtn.classList.remove('has-update');
    rLbl.textContent = '↻ Kiểm tra cập nhật';
    rTag.textContent = 'v' + CAT.app_version;
    rTag.className = 'mono text-green';
    document.getElementById('tel-upd-badge').textContent = 'Mới nhất';
    document.getElementById('tel-upd-badge').className = 'text-green';
    document.getElementById('vault-upd-btn').textContent = '↻ Kiểm tra cập nhật';
  }
  if (document.getElementById('modal-update').classList.contains('open')) {
    syncUpdateModalUI();
  }
}

/* ---------------- PAGE 1: DUBBING ---------------- */
function renderDubPage() {
  const s = STATE.settings;
  const dub = STATE.dub;

  // Queue list (signature-guarded to avoid DOM rebuilds on every poll)
  document.getElementById('queue-cnt').textContent = STATE.queue.length;
  const qSig = STATE.queue.map(i => `${i.id}|${i.kind}|${i.title}`).join('\n');
  if (qSig !== lastQueueSig) {
    lastQueueSig = qSig;
    const qBox = document.getElementById('queue-list');
    if (!STATE.queue.length) {
      qBox.innerHTML = `<div style="grid-column:1/-1;border-radius:12px;border:1px dashed var(--border-hi);background:var(--bg);padding:18px;text-align:center" class="muted">
        Chưa có video nào · Dán link YouTube / Douyin / TikTok ở thanh phía trên hoặc bấm <strong>+ Thêm video máy</strong>
      </div>`;
    } else {
      qBox.innerHTML = STATE.queue.map((item, idx) => `
        <div class="queue-card">
          <div class="queue-thumb art-${(idx % 4) + 1}">${esc(item.kind)}</div>
          <div style="flex:1;min-width:0">
            <div class="trunc" style="font-weight:800;font-size:12.5px" title="${esc(item.source)}">${esc(item.title)}</div>
            <div class="row" style="gap:6px;margin-top:4px;font-size:11px;flex-wrap:nowrap">
              <span class="rail-badge">${esc(item.kind)}</span>
              <span class="muted trunc">${esc(item.source)}</span>
            </div>
          </div>
          <button type="button" onclick="removeDubSource(${jsArg(item.id)})" class="icon-btn" title="Xóa khỏi hàng đợi">×</button>
        </div>`).join('');
    }
  }

  // Quick Voice selector (builds grouped quick options only when voice list changes)
  const qv = document.getElementById('dub-quick-voice');
  const curProv = s.tts_provider || 'piper';
  const curVal = curProv === 'piper' ? `piper|${s.voice}` : `${curProv}|${(s.tts_providers[curProv] || {}).voice || ''}`;
  const listSig = STATE.vieneu_voices.map(v => `${v.key}:${v.label}`).join(',');
  if (qv.dataset.listSig !== listSig) {
    const vOpts = [];
    STATE.vieneu_voices.forEach(v => vOpts.push(`<option value="vieneu|${esc(v.key)}">VieNeu · ${esc(v.label)}</option>`));
    (CAT.online_voices.edge || []).forEach(v => vOpts.push(`<option value="edge|${esc(v.key)}">Edge · ${esc(v.label)}</option>`));
    CAT.piper_voices.forEach(v => vOpts.push(`<option value="piper|${esc(v.key)}">Piper · ${esc(v.label)}</option>`));
    (CAT.online_voices.fpt || []).forEach(v => vOpts.push(`<option value="fpt|${esc(v.key)}">FPT · ${esc(v.label)}</option>`));
    (CAT.online_voices.viettel || []).forEach(v => vOpts.push(`<option value="viettel|${esc(v.key)}">Viettel · ${esc(v.label)}</option>`));
    qv.innerHTML = vOpts.join('');
    qv.dataset.listSig = listSig;
  }
  if (!isFocused('dub-quick-voice') && qv.value !== curVal) {
    qv.value = curVal;
  }

  const trObj = CAT.translator_providers.find(x => x.key === s.translator);
  document.getElementById('dub-tr-prov-lbl').textContent = 'Bộ dịch AI · ' + (trObj ? trObj.label : s.translator);
  setValSafe('dub-quick-style', s.translator_style);
  const presetKey = detectCurrentPreset(s);
  if (presetKey) setValSafe('dub-quick-preset', presetKey);

  // Action buttons
  document.getElementById('dub-start-btn').disabled = dub.busy;
  document.getElementById('dub-stop-btn').disabled = !dub.busy;
  document.getElementById('dub-stop-btn').className = dub.busy ? 'btn btn-danger btn-cta-lg' : 'btn btn-cta-lg';

  // Status, Timeline, Stages
  document.getElementById('tl-dot').className = dub.busy ? 'dot busy' : (dub.failed ? 'dot err' : 'dot');
  document.getElementById('tl-status').textContent = dub.status;
  document.getElementById('tl-pct').textContent = Math.round(dub.progress) + '%';

  const ph = document.getElementById('tl-playhead');
  ph.classList.toggle('on', dub.busy || dub.progress > 0);
  ph.style.left = Math.min(99, Math.max(0, dub.progress)) + '%';
  document.getElementById('tl-video-meta').textContent = (s.keep_resolution ? 'Giữ phân giải gốc' : '1080p') + ' · ' + STATE.telemetry.gpu;
  document.getElementById('tl-queue-meta').textContent = STATE.queue.length + ' video';
  document.getElementById('tl-music-lbl').textContent = s.music_mode === 'off' ? 'Nhạc nền (Tắt)' : `Nhạc nền ${Math.round(s.music)}%`;
  document.getElementById('tl-music-bar').style.opacity = s.music_mode === 'off' ? '0.12' : '0.6';
  document.getElementById('tl-sub-lbl').textContent = s.burn ? 'Phụ đề Việt (Bật)' : 'Phụ đề rời .SRT';

  document.querySelectorAll('#stage-strip [data-stage]').forEach(el => {
    const idx = Number(el.dataset.stage);
    el.className = 'stage-pill';
    if (dub.failed && idx === dub.step) el.classList.add('err');
    else if (dub.step > idx) el.classList.add('done');
    else if (dub.busy && dub.step === idx) el.classList.add('active');
  });

  // Logs (only build HTML when log count changes)
  const cBox = document.getElementById('dub-console');
  const logSig = dub.logs.length + '|' + (dub.logs.length ? dub.logs[dub.logs.length - 1].text : '');
  if (cBox.dataset.cnt !== logSig) {
    cBox.innerHTML = dub.logs.map(l => `<div class="log-${esc(l.level || 'info')}">${esc(l.text)}</div>`).join('');
    cBox.scrollTop = cBox.scrollHeight;
    cBox.dataset.cnt = logSig;
  }
  if (dub.failed && !dubConsoleOpen && !autoOpenedErrLog) {
    autoOpenedErrLog = true;
    toggleDubConsole(true);
  }
  if (!dub.failed) autoOpenedErrLog = false;
}

function toggleDubConsole(forceOpen = null) {
  dubConsoleOpen = forceOpen !== null ? forceOpen : !dubConsoleOpen;
  document.getElementById('dub-console-wrap').classList.toggle('hidden', !dubConsoleOpen);
  document.getElementById('dub-console-btn').textContent = dubConsoleOpen ? 'Ẩn nhật ký ▴' : 'Nhật ký kỹ thuật ▾';
}

async function addDubUrl() {
  const inp = document.getElementById('dub-url-inp');
  const text = inp.value.trim();
  if (!text) return;
  try {
    const res = await api('/api/queue/add', 'POST', { text });
    inp.value = '';
    if (res && res.state) applyState(res.state);
    else await refreshState(true);
    toast(res.added.length ? `Đã thêm ${res.added.length} nguồn vào hàng đợi` : 'Nguồn đã tồn tại hoặc không hợp lệ');
  } catch (e) { toast(e.message, 'err'); }
}

async function pasteDubClipboard() {
  try {
    let text = '';
    try { text = (await api('/api/clipboard')).text || ''; } catch (_) {}
    if (!text && navigator.clipboard) {
      try { text = await navigator.clipboard.readText(); } catch (_) {}
    }
    if (!text.trim()) { toast('Bộ nhớ tạm đang trống — hãy copy link video trước', 'err'); return; }
    const res = await api('/api/queue/add', 'POST', { text });
    if (res && res.state) applyState(res.state);
    else await refreshState(true);
    toast(res.added.length ? `Đã dán thêm ${res.added.length} nguồn vào hàng đợi!` : 'Link đã có sẵn trong hàng đợi');
  } catch (e) { toast(e.message, 'err'); }
}

async function pickDubFiles() {
  try {
    const res = await api('/api/queue/pick_files', 'POST', {});
    if (res && res.state) applyState(res.state);
    else await refreshState(true);
    if (res.added && res.added.length) toast(`Đã thêm ${res.added.length} file video từ máy tính`, 'ok');
  } catch (e) { toast(e.message, 'err'); }
}

async function removeDubSource(id) {
  const res = await api('/api/queue/remove', 'POST', { id });
  if (res && res.state) applyState(res.state);
  else await refreshState(true);
}
async function clearDubQueue() {
  const res = await api('/api/queue/clear', 'POST', {});
  if (res && res.state) applyState(res.state);
  else await refreshState(true);
}

async function onDubQuickVoiceChange(val) {
  const sep = val.indexOf('|');
  if (sep < 0) return;
  const prov = val.slice(0, sep);
  const code = val.slice(sep + 1);
  if (prov === 'piper') {
    await patchSettings({ tts_provider: 'piper', voice: code });
  } else {
    await patchSettings({ tts_provider: prov, tts_providers: { [prov]: { voice: code } } });
  }
}

async function startDubbing() {
  try {
    const pending = document.getElementById('dub-url-inp').value.trim();
    if (pending) await addDubUrl();
    await api('/api/dub/start', 'POST', {});
    await refreshState(true);
    schedulePoll();
  } catch (e) { toast(e.message, 'err'); }
}

async function stopDubbing() {
  try {
    await api('/api/dub/stop', 'POST', {});
    await refreshState(true);
  } catch (e) { toast(e.message, 'err'); }
}

function stopActiveJob() {
  if (STATE && STATE.dub.busy) stopDubbing();
  if (STATE && STATE.t2v.busy) stopT2v();
}

/* ---------------- PAGE 2: TEXT -> VIDEO AI ---------------- */
function renderT2vPage(force = false) {
  const t = STATE.t2v;
  const ts = STATE.t2v_settings;
  setValSafe('t2v-source-inp', t.source_url);
  setValSafe('t2v-count-sel', ts.scene_count);
  setValSafe('t2v-style-sel', ts.visual_style);
  setValSafe('t2v-dur-quick', ts.duration);
  setValSafe('t2v-chars-inp', t.characters);
  setValSafe('t2v-prefix-inp', ts.prefix);

  const museVoiceOn = ts.native_voice_prompt !== false;
  document.getElementById('t2v-mode-muse').classList.toggle('active', museVoiceOn);
  document.getElementById('t2v-mode-dora').classList.toggle('active', !museVoiceOn);
  document.getElementById('t2v-mode-hint').textContent = museVoiceOn
    ? 'Chuẩn Đạo diễn 10 mục mặc định · Kiểm định 11 tiêu chí · Thoại Việt khớp khẩu hình/thuyết minh & SFX'
    : 'Chuẩn Đạo diễn 10 mục (Hình ảnh chuyển động thuần + SFX nền) · DoRa tự lồng tiếng từ Phòng Giọng nói';

  const voiceBadge = ts.add_narration ? ' · Lồng Việt' : ` · Âm gốc ${Math.round((ts.orig_audio_vol ?? 1) * 100)}%`;
  const post = `${ts.aspect_ratio} · ${ts.resolution}${voiceBadge}` + (ts.burn_subtitles ? ' + Sub' : '');
  document.getElementById('t2v-post-chip').textContent = 'Hậu kỳ: ' + post + ' →';

  const readyCnt = t.scenes.filter(s => s.has_video).length;
  document.getElementById('t2v-merge-btn').textContent = `Ghép MP4 (${readyCnt}/${t.scenes.length})`;
  document.getElementById('t2v-merge-btn').disabled = t.busy || readyCnt === 0;
  document.getElementById('t2v-read-btn').disabled = t.busy;
  document.getElementById('t2v-enhance-btn').disabled = t.busy || t.scenes.length === 0;
  document.getElementById('t2v-gen-btn').disabled = t.busy || t.scenes.length === 0;
  document.getElementById('t2v-stop-btn').classList.toggle('hidden', !t.busy);

  const tStatus = document.getElementById('t2v-status');
  tStatus.textContent = t.status;
  tStatus.className = t.failed ? 'text-err' : 'muted';
  document.getElementById('t2v-pct').textContent = Math.round(t.progress) + '%';
  document.getElementById('t2v-prog-bar').style.width = t.progress + '%';
  const lBox = document.getElementById('t2v-log-box');
  const tLogSig = t.logs.length + '|' + (t.logs.length ? t.logs[t.logs.length - 1] : '');
  if (lBox.dataset.cnt !== tLogSig) {
    lBox.innerHTML = t.logs.map(line => `<div class="${line.includes('Lỗi')||line.includes('✕')?'log-err':(line.includes('✓')?'log-ok':'log-info')}">${esc(line)}</div>`).join('');
    lBox.scrollTop = lBox.scrollHeight;
    lBox.dataset.cnt = tLogSig;
  }
  if (t.failed && !autoOpenedT2vLog) {
    autoOpenedT2vLog = true;
    lBox.classList.remove('hidden');
  }
  if (!t.failed) autoOpenedT2vLog = false;

  // Only re-render scene DOM when structural data changed (avoid breaking user typing inside inputs)
  const editingScene = document.activeElement && document.activeElement.closest('#storyboard-grid');
  const sig = t2vView + '|' + JSON.stringify(t.scenes.map(s => [
    s.index, s.status, s.video_url, s.error, s.duration,
    s.title.length, s.prompt.length, s.narration.length, (s.voice_direction || '').length,
    s.audit ? s.audit.score : 0, s.audit ? s.audit.sections_found : 0, s.audit ? (s.audit.passed ? 1 : 0) : 0,
    s.audit ? s.audit.est_speech_sec : 0,
  ]));
  if (force || (!editingScene && sig !== lastBoardSig)) {
    lastBoardSig = sig;
    renderStoryboardCards();
  }
}

async function setT2vAudioMode(mode) {
  if (mode === 'muse') {
    await patchT2vSettings({ native_voice_prompt: true, add_narration: false, orig_audio_vol: 1.0 });
    toast('🎙 Đã bật chế độ Muse tạo giọng & SFX (Chuẩn 10 mục · giữ 100% âm gốc khi ghép MP4)!', 'ok');
  } else {
    await patchT2vSettings({ native_voice_prompt: false, add_narration: true, orig_audio_vol: 0.25 });
    toast('🔊 Đã bật chế độ DoRa lồng tiếng (Chuẩn 10 mục hình ảnh thuần + DoRa tự đọc Việt)!', 'ok');
  }
}

function setT2vView(mode) {
  t2vView = mode;
  document.getElementById('t2v-view-grid').classList.toggle('active', mode === 'grid');
  document.getElementById('t2v-view-list').classList.toggle('active', mode === 'list');
  lastBoardSig = '';
  renderStoryboardCards();
}

function renderStoryboardCards() {
  const wrap = document.getElementById('storyboard-grid');
  wrap.className = t2vView === 'grid' ? 'scene-grid' : 'scene-list';
  const scenes = STATE.t2v.scenes;
  if (!scenes.length) {
    wrap.innerHTML = `<div style="grid-column:1/-1;border-radius:14px;border:1px dashed var(--border-hi);background:var(--bg);padding:34px 20px;text-align:center" class="muted">
      <div style="font-size:14px;font-weight:800;color:var(--fg);margin-bottom:6px">Chưa có cảnh nào trên bảng Storyboard</div>
      <div>Dán link YouTube phía trên rồi bấm <strong>✦ Chia cảnh AI</strong>, hoặc bấm <strong>+ Cảnh</strong> / <strong>Nạp clip về</strong> để bắt đầu.</div>
    </div>`;
    return;
  }
  const baseDurs = (CAT && Array.isArray(CAT.t2v_durations) && CAT.t2v_durations.length)
    ? CAT.t2v_durations
    : [5, 8, 10, 15, 20, 30];
  wrap.innerHTML = scenes.map((sc, i) => {
    const isErr = sc.status.includes('Lỗi') || sc.status.includes('✕');
    const stColor = sc.has_video ? 'var(--success)' : (isErr ? 'var(--error)' : 'var(--warning)');
    const durVal = Number(sc.duration || 8);
    const durChoices = Array.from(new Set([...baseDurs, durVal])).sort((a, b) => a - b);
    const durOpts = durChoices.map(d => `<option value="${d}"${d === durVal ? ' selected' : ''}>${d}s</option>`).join('');
    const au = sc.audit || { score: 0, passed: false, sections_found: 0, est_speech_sec: 0, shot_mode: 'unspecified', issues: [] };
    const issues = Array.isArray(au.issues) ? au.issues : [];
    const auCls = au.passed ? 'ok' : (au.score >= 55 ? 'warn' : 'err');
    const shotTag = au.shot_mode === 'single_continuous' ? '1-shot' : (au.shot_mode === 'multi_shot' ? 'Multi-shot' : (au.shot_mode === 'conflict' ? 'Mâu thuẫn shot' : ''));
    const speechTag = au.est_speech_sec > 0 ? `Thoại ~${au.est_speech_sec}s/${durVal}s` : '';
    const auRight = au.passed
      ? [shotTag, speechTag].filter(Boolean).join(' · ')
      : (issues[0] || 'Bấm ✦ Đạo diễn để chuẩn hóa');
    const auTitle = issues.length
      ? 'Kiểm định 11 tiêu chí Đạo diễn:\n• ' + issues.join('\n• ')
      : `Đạt chuẩn Đạo diễn 10 mục (${au.score}/100đ)${speechTag ? ' · ' + speechTag : ''}`;
    return `
      <div class="scene-card ${sc.has_video ? 'ready' : (isErr ? 'err' : '')}" data-sc-idx="${i}">
        <div class="scene-media art-${(i % 4) + 1}">
          ${sc.has_video ? `<video muted preload="metadata" src="${esc(sc.video_url)}#t=0.1"></video>` : ''}
          <div class="scene-media-top">
            <span class="media-tag">Cảnh ${String(i + 1).padStart(2, '0')}</span>
            <select class="sc-dur" title="Thời lượng riêng cho cảnh này (giây)" onchange="onSceneDurationChange(this)">${durOpts}</select>
          </div>
          <div class="scene-media-bot">
            <span class="media-tag" style="color:${stColor}">${esc(sc.status)}</span>
            ${sc.has_video ? `<button type="button" onclick="openPlayer(${jsArg(sc.video_url)},${jsArg('Cảnh ' + (i + 1) + ': ' + sc.title)},${jsArg(sc.video_path)})" class="media-tag" style="cursor:pointer;border:1px solid rgba(255,255,255,0.35)">▶ Xem</button>` : ''}
          </div>
        </div>
        <div class="scene-body">
          <div class="row-between" style="gap:6px;flex-wrap:nowrap">
            <input type="text" class="inp sc-title" style="padding:5px 8px;font-weight:800;font-size:12px" value="${esc(sc.title)}" oninput="scheduleT2vSync()" />
            <div class="row" style="gap:4px;flex-wrap:nowrap">
              <button type="button" onclick="moveT2vScene(${i}, -1)" class="btn btn-xs" title="Đẩy lên">↑</button>
              <button type="button" onclick="moveT2vScene(${i}, 1)" class="btn btn-xs" title="Đẩy xuống">↓</button>
              <button type="button" onclick="deleteT2vScene(${i})" class="btn btn-xs btn-danger-soft" title="Xóa cảnh">×</button>
            </div>
          </div>
          <div class="audit-bar ${auCls}" title="${esc(auTitle)}">
            <span style="white-space:nowrap">${au.passed ? '✓' : '⚠'} ${au.sections_found}/10 mục · ${au.score}đ</span>
            <span class="trunc" style="font-weight:600;opacity:0.92;max-width:62%;text-align:right">${esc(auRight)}</span>
          </div>
          <textarea class="txa sc-prompt" style="min-height:142px;font-family:var(--font-mono);font-size:11px;line-height:1.45" placeholder="Chuẩn Đạo diễn 10 mục: 1. Scene Context → 4. Timed Visual &amp; Audio Timeline [0.0s-3.0s]... → 7. Voice &amp; Sound Direction → 10. Technical Specifications…" oninput="scheduleT2vSync()" onblur="syncT2vAll('soft')">${esc(sc.prompt)}</textarea>
          <input type="text" class="inp sc-narr" style="padding:6px 9px;font-size:11.5px" placeholder="Lời thoại / lời dẫn tiếng Việt giữ nguyên văn (dùng cho giọng Muse &amp; phụ đề .SRT)…" value="${esc(sc.narration)}" oninput="scheduleT2vSync()" onblur="syncT2vAll('soft')" />
          <input type="text" class="inp sc-vdir" style="padding:5px 9px;font-size:11px;color:var(--link)" placeholder="🎙 Chỉ đạo giọng (khớp khẩu hình / thuyết minh ngoài khung hình) &amp; SFX theo giây…" value="${esc(sc.voice_direction || '')}" oninput="scheduleT2vSync()" />
          ${sc.error ? `<div class="text-err" style="font-size:11px">${esc(sc.error)}</div>` : ''}
          <div class="row-between" style="gap:5px;margin-top:2px">
            <button type="button" onclick="copyScenePrompt(this, ${i})" class="btn btn-xs ${sc.has_video ? '' : 'btn-primary'} grow">📋 Copy Prompt</button>
            <button type="button" onclick="enhanceT2vScenes([${i}])" class="btn btn-xs" title="Chuốt &amp; kiểm định riêng cảnh này lên Chuẩn Đạo diễn 10 mục">✦ Đạo diễn</button>
            <button type="button" onclick="pickSceneClip(${i})" class="btn btn-xs btn-cyan">Clip</button>
            <button type="button" onclick="startT2vGenerate([${i}])" class="btn btn-xs" title="Tạo riêng cảnh này bằng API">▶ API</button>
          </div>
        </div>
      </div>`;
  }).join('');
}

function collectScenesFromDom() {
  const cards = document.querySelectorAll('#storyboard-grid [data-sc-idx]');
  if (!cards.length) return null;
  return Array.from(cards).map((el, idx) => {
    const prev = STATE.t2v.scenes[idx] || {};
    const vdirEl = el.querySelector('.sc-vdir');
    const durEl = el.querySelector('.sc-dur');
    return {
      title: el.querySelector('.sc-title').value,
      prompt: el.querySelector('.sc-prompt').value,
      narration: el.querySelector('.sc-narr').value,
      voice_direction: vdirEl ? vdirEl.value : (prev.voice_direction || ''),
      duration: durEl ? Number(durEl.value) : (prev.duration || STATE.t2v_settings.duration || 8),
    };
  });
}

function scheduleT2vSync() {
  clearTimeout(t2vSyncTimer);
  t2vSyncTimer = setTimeout(() => syncT2vAll(false), 450);
}

async function onSceneDurationChange(selEl) {
  if (selEl) selEl.blur();
  await syncT2vAll(true);
}

async function syncT2vMeta() {
  await api('/api/t2v/sync', 'POST', {
    source_url: document.getElementById('t2v-source-inp').value,
    characters: document.getElementById('t2v-chars-inp').value,
  });
}

async function syncT2vAll(refreshAfter = false) {
  const payload = {
    source_url: document.getElementById('t2v-source-inp').value,
    characters: document.getElementById('t2v-chars-inp').value,
  };
  const sc = collectScenesFromDom();
  if (sc) payload.scenes = sc;
  await api('/api/t2v/sync', 'POST', payload);
  if (refreshAfter === true) await refreshState(true);
  else if (refreshAfter === 'soft') await refreshState(false);
}

async function pasteT2vSource() {
  try {
    let text = (await api('/api/clipboard')).text || '';
    if (!text && navigator.clipboard) text = await navigator.clipboard.readText();
    if (!text.trim()) { toast('Bộ nhớ tạm đang trống', 'err'); return; }
    document.getElementById('t2v-source-inp').value = text.trim();
    await syncT2vMeta();
    toast('Đã dán nguồn kịch bản');
  } catch (e) { toast(e.message, 'err'); }
}

async function pickT2vSource() {
  const res = await api('/api/t2v/pick_source', 'POST', {});
  if (res.path) { await refreshState(); toast('Đã chọn file nguồn kịch bản'); }
}

async function startT2vReadScript() {
  try {
    await syncT2vAll();
    await api('/api/t2v/read_script', 'POST', { source_url: document.getElementById('t2v-source-inp').value });
    await refreshState(true);
    schedulePoll();
  } catch (e) { toast(e.message, 'err'); }
}

async function enhanceT2vScenes(indices) {
  try {
    await syncT2vAll();
    await api('/api/t2v/enhance', 'POST', { indices });
    await refreshState(true);
    schedulePoll();
  } catch (e) { toast(e.message, 'err'); }
}

async function addT2vScene() { await syncT2vAll(); await api('/api/t2v/scene/add', 'POST', {}); await refreshState(true); }
async function deleteT2vScene(i) { await syncT2vAll(); await api('/api/t2v/scene/delete', 'POST', { index: i }); await refreshState(true); }
async function moveT2vScene(i, d) { await syncT2vAll(); await api('/api/t2v/scene/move', 'POST', { index: i, delta: d }); await refreshState(true); }
async function clearT2vBoard() { await api('/api/t2v/clear', 'POST', {}); await refreshState(true); toast('Đã làm sạch bảng kịch bản'); }

async function copyScenePrompt(btn, i) {
  try {
    await syncT2vAll();
    const res = await api('/api/t2v/scene/copy', 'POST', { index: i });
    if (navigator.clipboard && res.text) {
      try { await navigator.clipboard.writeText(res.text); } catch (_) {}
    }
    const old = btn.textContent;
    btn.textContent = '✓ Đã copy';
    toast(
      res.include_voice
        ? `✓ Đã copy Prompt Đạo diễn 10 mục (+ Giọng Việt & SFX) Cảnh ${i + 1} — dán thẳng sang muse.ai!`
        : `✓ Đã copy Prompt Đạo diễn 10 mục (Hình ảnh thuần) Cảnh ${i + 1} — dán sang muse.ai / Flow!`,
      'ok',
    );
    setTimeout(() => { btn.textContent = old; }, 1600);
  } catch (e) { toast(e.message, 'err'); }
}

async function pickSceneClip(i) {
  try {
    await syncT2vAll();
    const res = await api('/api/t2v/scene/pick_clip', 'POST', { index: i });
    if (!res.cancelled) { await refreshState(true); toast(`Đã nạp clip cho Cảnh ${i + 1}`, 'ok'); }
  } catch (e) { toast(e.message, 'err'); }
}

async function importT2vClips() {
  try {
    await syncT2vAll();
    const res = await api('/api/t2v/import_clips', 'POST', {});
    if (!res.cancelled) { await refreshState(true); toast(`Đã khớp & nạp ${res.matched} clip vào Storyboard!`, 'ok'); }
  } catch (e) { toast(e.message, 'err'); }
}

async function startT2vGenerate(indices) {
  try {
    await syncT2vAll();
    await api('/api/t2v/generate', 'POST', { indices, auto_merge: indices ? false : null });
    await refreshState(true);
    schedulePoll();
  } catch (e) { toast(e.message, 'err'); }
}

async function startT2vMerge() {
  try {
    await syncT2vAll();
    await api('/api/t2v/merge', 'POST', {});
    await refreshState(true);
    schedulePoll();
  } catch (e) { toast(e.message, 'err'); }
}

async function stopT2v() {
  await api('/api/t2v/stop', 'POST', {});
  await refreshState();
}

async function t2vAction(endpoint, body) {
  try {
    await syncT2vAll();
    const res = await api(endpoint, 'POST', body);
    document.getElementById('t2v-menu').classList.add('hidden');
    if (!res.cancelled) {
      await refreshState(true);
      toast('Thao tác dự án hoàn tất!', 'ok');
    }
  } catch (e) { toast(e.message, 'err'); }
}

/* ---------------- PAGE 3: VOICE LAB ---------------- */
function allVoiceEntries() {
  const out = [];
  STATE.vieneu_voices.forEach(v => out.push({
    prov: 'vieneu', key: v.key, label: v.label,
    spec: v.custom ? `Mẫu giọng cá nhân · ${v.duration}s` : 'VieNeu 48kHz · Offline 0đ',
    badge: v.custom ? 'Clone Cá nhân' : 'VieNeu 48k',
    custom: !!v.custom, refUrl: v.ref_url || '',
  }));
  (CAT.online_voices.edge || []).forEach(v => out.push({
    prov: 'edge', key: v.key, label: v.label, spec: 'Microsoft Edge Neural · Free', badge: 'Edge Free', custom: false, refUrl: '',
  }));
  CAT.piper_voices.forEach(v => out.push({
    prov: 'piper', key: v.key, label: v.label + (v.speakers > 1 ? ` (${v.speakers} giọng)` : ''),
    spec: v.note, badge: 'Piper Offline', custom: false, refUrl: '',
  }));
  (CAT.online_voices.fpt || []).forEach(v => out.push({
    prov: 'fpt', key: v.key, label: v.label, spec: 'FPT.AI Cloud Studio', badge: 'FPT.AI', custom: false, refUrl: '',
  }));
  (CAT.online_voices.viettel || []).forEach(v => out.push({
    prov: 'viettel', key: v.key, label: v.label, spec: 'Viettel AI Tiếng Việt', badge: 'Viettel AI', custom: false, refUrl: '',
  }));
  return out;
}

function renderVoiceLab() {
  const s = STATE.settings;
  const prov = s.tts_provider || 'piper';
  const curCode = prov === 'piper' ? s.voice : ((s.tts_providers[prov] || {}).voice || '');
  const info = activeVoiceDisplay();

  document.getElementById('v-hero-name').textContent = info.title;
  document.getElementById('v-engine-badge').textContent = info.badge;
  document.getElementById('v-ab-switch').classList.toggle('hidden', !info.custom || !info.refUrl);
  if (!info.custom) abMode = 'clone';

  const spd = Number(s.voice_speed || 1.0);
  document.getElementById('v-speed-val').textContent = spd.toFixed(2) + 'x';
  document.getElementById('spec-meta').textContent = `${info.badge} · ${spd.toFixed(2)}x`;
  if (!isFocused('v-speed-slider')) document.getElementById('v-speed-slider').value = Math.round(spd * 100);

  const pBtn = document.getElementById('v-preview-btn');
  const pLbl = document.getElementById('v-preview-lbl');
  const playing = STATE.dub.preview_busy || !document.getElementById('ref-audio').paused;
  pLbl.textContent = playing ? 'Đang phát mẫu…' : 'Nghe thử giọng';
  pBtn.disabled = STATE.dub.busy && !STATE.dub.preview_busy;

  // Contextual extra controls (VieNeu mode / VIVOS speaker / Edge pitch / API Key)
  const extraCol = document.getElementById('v-extra-col');
  const extraLbl = document.getElementById('v-extra-lbl');
  const extraSel = document.getElementById('v-extra-sel');
  const keyCol = document.getElementById('v-apikey-col');

  if (prov === 'vieneu') {
    extraCol.classList.remove('hidden');
    extraLbl.textContent = 'Chế độ tổng hợp VieNeu Offline';
    const eSig = 'vieneu';
    if (lastExtraSig !== eSig) {
      extraSel.innerHTML = CAT.vieneu_modes.map(m => `<option value="${esc(m.key)}">${esc(m.label)}</option>`).join('');
      lastExtraSig = eSig;
    }
    if (!isFocused('v-extra-sel')) extraSel.value = s.vieneu_mode;
  } else if (prov === 'edge') {
    extraCol.classList.remove('hidden');
    extraLbl.textContent = 'Cao độ giọng (Pitch Edge Neural)';
    const eSig = 'edge';
    if (lastExtraSig !== eSig) {
      extraSel.innerHTML = CAT.voice_pitches.map(p => `<option value="${p}">${p > 0 ? '+' + p : p} Hz${p === 0 ? ' (Mặc định)' : ''}</option>`).join('');
      lastExtraSig = eSig;
    }
    if (!isFocused('v-extra-sel')) extraSel.value = String(s.tts_pitch || 0);
  } else if (prov === 'piper') {
    const pv = CAT.piper_voices.find(x => x.key === s.voice);
    if (pv && pv.speakers > 1) {
      extraCol.classList.remove('hidden');
      extraLbl.textContent = `Người đọc VIVOS (1–${pv.speakers})`;
      const eSig = 'piper|' + pv.key + '|' + pv.speakers;
      if (lastExtraSig !== eSig) {
        let opts = '';
        for (let i = 0; i < pv.speakers; i++) opts += `<option value="${i}">Người đọc #${i + 1}</option>`;
        extraSel.innerHTML = opts;
        lastExtraSig = eSig;
      }
      if (!isFocused('v-extra-sel')) extraSel.value = String(s.speaker_id || 0);
    } else {
      extraCol.classList.add('hidden');
    }
  } else {
    extraCol.classList.add('hidden');
  }

  if (prov === 'fpt' || prov === 'viettel') {
    keyCol.classList.remove('hidden');
    document.getElementById('v-apikey-lbl').textContent = prov === 'fpt' ? 'FPT.AI API Key (console.fpt.ai)' : 'Viettel AI Token (viettelai.vn)';
    setValSafe('v-apikey-inp', (s.tts_providers[prov] || {}).api_key || '');
  } else {
    keyCol.classList.add('hidden');
  }

  // Gallery cards
  const list = allVoiceEntries().filter(v => voiceFilter === 'all' || v.prov === voiceFilter);
  const sig = voiceFilter + '|' + prov + '|' + curCode + '|' + list.length + '|' + STATE.vieneu_voices.map(x => x.key).join(',');
  if (sig === lastVoiceSig) return;
  lastVoiceSig = sig;
  document.getElementById('voice-gallery').innerHTML = list.map(v => {
    const on = v.prov === prov && v.key === curCode;
    return `
      <div class="voice-card ${on ? 'active' : ''}" onclick="selectVoiceCard(${jsArg(v.prov)},${jsArg(v.key)})">
        <div class="row-between" style="align-items:flex-start;flex-wrap:nowrap">
          <div style="min-width:0">
            <div class="trunc" style="font-weight:800;font-size:12.5px">${esc(v.label)}</div>
            <div class="muted trunc" style="font-size:11px;margin-top:2px">${esc(v.spec)}</div>
          </div>
          ${on ? '<span class="rail-badge cyan" style="background:var(--primary);color:#fff;border-color:transparent">Đang dùng</span>' : `<span class="rail-badge">${esc(v.badge)}</span>`}
        </div>
        <div class="row-between" style="border-top:1px solid var(--border);padding-top:8px;font-size:11.5px">
          <button type="button" class="quick-link" onclick="event.stopPropagation(); selectAndPreviewVoice(${jsArg(v.prov)},${jsArg(v.key)})">▶ Nghe thử</button>
          ${v.custom ? `<button type="button" class="text-err" style="font-weight:700" onclick="event.stopPropagation(); deleteCustomVoice(${jsArg(v.key)})">× Xóa mẫu</button>` : `<span class="dim">${esc(v.badge)}</span>`}
        </div>
      </div>`;
  }).join('');
}

async function selectVoiceCard(prov, key) {
  if (prov === 'piper') {
    await patchSettings({ tts_provider: 'piper', voice: key });
  } else {
    await patchSettings({ tts_provider: prov, tts_providers: { [prov]: { voice: key } } });
  }
}

async function selectAndPreviewVoice(prov, key) {
  await selectVoiceCard(prov, key);
  await previewCurrentVoice();
}

function setAbMode(mode) {
  abMode = mode;
  document.getElementById('ab-clone').classList.toggle('active', mode === 'clone');
  document.getElementById('ab-orig').classList.toggle('active', mode === 'orig');
}

async function triggerVoiceLabPreview() {
  const info = activeVoiceDisplay();
  const audioEl = document.getElementById('ref-audio');
  if (!audioEl.paused) { audioEl.pause(); audioEl.currentTime = 0; renderVoiceLab(); syncSpectrumLoop(); return; }
  if (abMode === 'orig' && info.custom && info.refUrl) {
    audioEl.src = info.refUrl;
    audioEl.onended = () => { renderVoiceLab(); syncSpectrumLoop(); };
    try { await audioEl.play(); renderVoiceLab(); syncSpectrumLoop(); } catch (e) { toast('Không phát được bản thu gốc', 'err'); }
    return;
  }
  await previewCurrentVoice();
}

async function previewCurrentVoice() {
  try {
    await api('/api/voice/preview', 'POST', {});
    await refreshState(true);
    schedulePoll();
  } catch (e) { toast(e.message, 'err'); }
}

async function onVoiceExtraChange(val) {
  const p = STATE.settings.tts_provider;
  if (p === 'vieneu') await patchSettings({ vieneu_mode: val });
  else if (p === 'edge') await patchSettings({ tts_pitch: Number(val) });
  else if (p === 'piper') await patchSettings({ speaker_id: Number(val) });
}
function onVoiceSpeedInput(val) {
  document.getElementById('v-speed-val').textContent = (Number(val) / 100).toFixed(2) + 'x';
}
async function onVoiceSpeedCommit(val) {
  await patchSettings({ voice_speed: Number(val) / 100 });
}
async function saveTtsApiKey(val) {
  const p = STATE.settings.tts_provider;
  if (p === 'fpt' || p === 'viettel') {
    await patchSettings({ tts_providers: { [p]: { api_key: val.trim() } } });
    toast('Đã lưu API Key giọng đọc cục bộ!', 'ok');
  }
}

async function importCustomVoice() {
  try {
    const res = await api('/api/voice/import', 'POST', {});
    if (res.cancelled) return;
    lastVoiceSig = '';
    await refreshState(true);
    toast(`✓ Đã tạo giọng nhân bản "${res.profile.name}" (${res.profile.duration.toFixed(1)}s)!`, 'ok');
  } catch (e) { toast(e.message, 'err'); }
}

async function deleteCustomVoice(code) {
  if (!confirm('Xóa hồ sơ giọng mẫu cá nhân này khỏi máy?')) return;
  try {
    await api('/api/voice/delete', 'POST', { code });
    lastVoiceSig = '';
    await refreshState(true);
    toast('Đã xóa hồ sơ giọng mẫu.');
  } catch (e) { toast(e.message, 'err'); }
}

/* Mic Recording Modal */
function openMicModal() {
  micActive = false;
  document.getElementById('mic-dot').className = 'dot';
  document.getElementById('mic-status').textContent = 'Sẵn sàng thu âm';
  document.getElementById('mic-timer').textContent = '0.0s';
  document.getElementById('mic-start-btn').classList.remove('hidden');
  document.getElementById('mic-save-btn').classList.add('hidden');
  openModal('modal-mic');
}

async function startMicRec() {
  try {
    await api('/api/voice/mic/start', 'POST', {});
    micActive = true;
    document.getElementById('mic-dot').className = 'dot err';
    document.getElementById('mic-status').textContent = '● Đang thu âm — hãy đọc câu mẫu…';
    document.getElementById('mic-start-btn').classList.add('hidden');
    document.getElementById('mic-save-btn').classList.remove('hidden');
    await refreshState(true);
    schedulePoll();
  } catch (e) { toast(e.message, 'err'); }
}

async function stopAndSaveMic() {
  try {
    const name = document.getElementById('mic-name').value.trim() || 'Giọng của tôi';
    document.getElementById('mic-save-btn').disabled = true;
    const res = await api('/api/voice/mic/stop', 'POST', { name });
    micActive = false;
    closeModal('modal-mic');
    lastVoiceSig = '';
    await refreshState(true);
    toast(`✓ Đã lưu giọng thu âm "${res.profile.name}" (${res.profile.duration.toFixed(1)}s)!`, 'ok');
  } catch (e) {
    toast(e.message, 'err');
  } finally {
    document.getElementById('mic-save-btn').disabled = false;
  }
}

async function closeMicModal() {
  if (micActive) {
    try { await api('/api/voice/mic/abort', 'POST', {}); } catch (_) {}
    micActive = false;
    await refreshState(true);
  }
  closeModal('modal-mic');
  syncSpectrumLoop();
}

/* Spectrum Canvas Visualizer (zero idle CPU — animates at 30fps ONLY while playing/recording) */
let specPhase = 0;
function refreshSpecColors() {
  const cs = getComputedStyle(document.documentElement);
  specColors = [
    cs.getPropertyValue('--primary').trim() || '#2563EB',
    cs.getPropertyValue('--link').trim() || '#38BDF8',
  ];
}
function isSpectrumLive() {
  const refEl = document.getElementById('ref-audio');
  return !!(STATE && (STATE.dub.preview_busy || STATE.mic.recording)) || !!(refEl && !refEl.paused);
}
function resizeSpectrum() {
  const c = document.getElementById('spectrum-canvas');
  if (!c) return;
  const r = c.getBoundingClientRect();
  if (!r.width) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  c.width = Math.floor(r.width * dpr);
  c.height = Math.floor(r.height * dpr);
  const ctx = c.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  drawSpectrum();
}
function drawSpectrum() {
  const c = document.getElementById('spectrum-canvas');
  if (!c || !c.clientWidth) return;
  const ctx = c.getContext('2d');
  const w = c.clientWidth, h = c.clientHeight;
  ctx.clearRect(0, 0, w, h);
  const [c1, c2] = specColors;
  const live = isSpectrumLive();
  const bars = Math.max(24, Math.min(64, Math.floor(w / 12)));
  const step = w / bars;
  const bw = Math.max(3, step - 4);
  const grad = ctx.createLinearGradient(0, 0, w, 0);
  grad.addColorStop(0, c1);
  grad.addColorStop(0.5, c2);
  grad.addColorStop(1, c1);
  ctx.fillStyle = grad;
  ctx.globalAlpha = live ? 0.94 : 0.42;
  for (let i = 0; i < bars; i++) {
    const norm = i / bars;
    const env = Math.sin(norm * Math.PI);
    const amp = live
      ? (0.24 + 0.72 * Math.abs(Math.sin(specPhase + i * 0.34) * Math.cos(specPhase * 0.65 - i * 0.16))) * env
      : (0.15 + 0.25 * Math.abs(Math.sin(i * 0.42))) * env;
    const bh = Math.max(4, amp * (h - 8));
    const x = i * step + 1.5;
    const y = (h - bh) / 2;
    ctx.fillRect(x, y, bw, bh);
  }
  ctx.globalAlpha = 1;
}
function syncSpectrumLoop() {
  const shouldRun = !document.hidden && currentPage === 'voice' && isSpectrumLive();
  if (shouldRun && !specRafId) {
    lastSpecTs = 0;
    const tick = (now) => {
      if (document.hidden || currentPage !== 'voice' || !isSpectrumLive()) {
        specRafId = 0;
        if (currentPage === 'voice') drawSpectrum();
        return;
      }
      if (!lastSpecTs || now - lastSpecTs >= 32) {
        lastSpecTs = now;
        specPhase += 0.18;
        if (STATE && STATE.mic.recording) {
          document.getElementById('mic-timer').textContent = STATE.mic.elapsed.toFixed(1) + 's';
        }
        drawSpectrum();
      }
      specRafId = requestAnimationFrame(tick);
    };
    specRafId = requestAnimationFrame(tick);
  } else if (!shouldRun && specRafId) {
    cancelAnimationFrame(specRafId);
    specRafId = 0;
    if (currentPage === 'voice') drawSpectrum();
  }
}

/* ---------------- PAGE 4: AI & EXPORT SETTINGS ---------------- */
function detectCurrentPreset(s) {
  if (s.whisper === 'base' && s.music_mode === 'fast') return 'fast';
  if (s.whisper === 'medium' && s.review_subtitles) return 'max';
  if (s.whisper === 'small' && s.music_mode === 'demucs') return 'balanced';
  return '';
}

function renderAiPage() {
  const s = STATE.settings;
  const ts = STATE.t2v_settings;

  const curPreset = detectCurrentPreset(s);
  document.querySelectorAll('#ai-presets [data-preset]').forEach(b => b.classList.toggle('active', b.dataset.preset === curPreset));

  // Audio & Subtitle Monitor
  setValSafe('ai-whisper', s.whisper);
  setValSafe('ai-music-mode', s.music_mode);
  if (!isFocused('ai-music-vol')) {
    document.getElementById('ai-music-vol').value = Math.round(s.music);
    document.getElementById('ai-music-vol-txt').textContent = Math.round(s.music) + '%';
  }
  if (!isFocused('ai-mask-slider')) {
    document.getElementById('ai-mask-slider').value = Math.round(s.mask);
  }
  setSwitch('sw-burn', s.burn);
  setSwitch('sw-keep-res', s.keep_resolution);
  setSwitch('sw-clean', s.export_clean);
  updateSubtitleMonitor();

  // Translator
  const prov = s.translator || 'gemini';
  document.querySelectorAll('#tr-providers [data-tr-prov]').forEach(b => b.classList.toggle('active', b.dataset.trProv === prov));
  document.querySelectorAll('#tr-styles [data-tr-style]').forEach(b => b.classList.toggle('active', b.dataset.trStyle === s.translator_style));

  const pcfg = (s.providers && s.providers[prov]) || {};
  document.getElementById('tr-fields-grid').classList.toggle('hidden', prov === 'marian');
  document.getElementById('tr-apikey-wrap').classList.toggle('hidden', prov !== 'gemini' && prov !== 'openai');
  document.getElementById('tr-baseurl-wrap').classList.toggle('hidden', prov !== 'openai' && prov !== 'ollama');
  setValSafe('tr-model', pcfg.model || '');
  setValSafe('tr-apikey', pcfg.api_key || '');
  setValSafe('tr-baseurl', pcfg.base_url || '');
  setValSafe('tr-series', s.translator_series || '');
  setValSafe('tr-context', s.translator_context || '');
  const sSig = (STATE.series_names || []).join('|');
  if (sSig !== lastSeriesSig) {
    lastSeriesSig = sSig;
    document.getElementById('series-datalist').innerHTML = (STATE.series_names || []).map(n => `<option value="${esc(n)}"></option>`).join('');
  }

  setSwitch('sw-vision', s.translator_vision);
  setSwitch('sw-proofread', s.translator_proofread);
  setSwitch('sw-review', s.review_subtitles);

  // T2V Post-prod
  const tprov = ts.provider || 'gemini_omni';
  document.querySelectorAll('#t2v-providers [data-t2v-prov]').forEach(b => b.classList.toggle('active', b.dataset.t2vProv === tprov));
  const tpcfg = (ts.providers && ts.providers[tprov]) || {};
  setValSafe('t2v-prov-model', tpcfg.model || '');
  setValSafe('t2v-prov-key', tpcfg.api_key || '');
  document.getElementById('t2v-prov-key-wrap').classList.toggle('hidden', tprov === 'pollinations');
  setValSafe('t2v-ratio', ts.aspect_ratio);
  setValSafe('t2v-dur', ts.duration);
  setValSafe('t2v-res', ts.resolution);
  setValSafe('t2v-orig-vol', String(ts.orig_audio_vol));
  setSwitch('sw-t2v-native-voice', ts.native_voice_prompt !== false);
  setSwitch('sw-t2v-merge', ts.auto_merge);
  setSwitch('sw-t2v-narr', ts.add_narration);
  setSwitch('sw-t2v-sub', ts.burn_subtitles);
}

function setSwitch(id, val) {
  const el = document.getElementById(id);
  if (el) el.classList.toggle('on', !!val);
}

function updateSubtitleMonitor() {
  const maskVal = Number(document.getElementById('ai-mask-slider').value || 0);
  const burnOn = document.getElementById('sw-burn').classList.contains('on');
  document.getElementById('ai-mask-txt').textContent = maskVal === 0 ? '0% (tắt)' : maskVal + '%';
  document.getElementById('monitor-mask').style.height = maskVal + '%';
  document.getElementById('monitor-vi').style.display = burnOn ? 'block' : 'none';
}

function setMonitorAspect(ratio) {
  document.getElementById('mon-169').classList.toggle('active', ratio === '16:9');
  document.getElementById('mon-916').classList.toggle('active', ratio === '9:16');
  document.getElementById('monitor-frame').classList.toggle('portrait', ratio === '9:16');
}

async function patchSettings(patch) {
  try {
    const res = await api('/api/settings', 'POST', patch);
    if (res && res.state) applyState(res.state);
    else await refreshState(true);
  } catch (e) { toast(e.message, 'err'); }
}

async function patchT2vSettings(patch) {
  try {
    const res = await api('/api/t2v/settings', 'POST', patch);
    if (res && res.state) applyState(res.state);
    else await refreshState(true);
  } catch (e) { toast(e.message, 'err'); }
}

const BOOL_SW_MAP = {
  burn: 'sw-burn',
  keep_resolution: 'sw-keep-res',
  export_clean: 'sw-clean',
  translator_vision: 'sw-vision',
  translator_proofread: 'sw-proofread',
  review_subtitles: 'sw-review',
  hw_encode: 'sw-hw',
};
const T2V_SW_MAP = {
  native_voice_prompt: 'sw-t2v-native-voice',
  auto_merge: 'sw-t2v-merge',
  add_narration: 'sw-t2v-narr',
  burn_subtitles: 'sw-t2v-sub',
};

async function toggleBoolSetting(key) {
  const next = !STATE.settings[key];
  if (BOOL_SW_MAP[key]) {
    setSwitch(BOOL_SW_MAP[key], next);
    if (key === 'burn') updateSubtitleMonitor();
  }
  await patchSettings({ [key]: next });
}
async function toggleBoolT2v(key) {
  const next = !STATE.t2v_settings[key];
  if (T2V_SW_MAP[key]) setSwitch(T2V_SW_MAP[key], next);
  await patchT2vSettings({ [key]: next });
}

async function applyPreset(key) {
  try {
    const res = await api('/api/preset', 'POST', { key });
    if (res && res.state) applyState(res.state);
    else await refreshState(true);
    toast('✓ Đã áp dụng cấu hình ' + (key === 'fast' ? 'Siêu tốc' : key === 'balanced' ? 'Cân bằng' : 'Studio Pro') + '!', 'ok');
  } catch (e) { toast(e.message, 'err'); }
}

async function selectTranslatorProvider(prov) {
  await patchSettings({ translator: prov });
}

async function saveTranslatorProviderFields() {
  const prov = STATE.settings.translator;
  await patchSettings({
    providers: {
      [prov]: {
        model: document.getElementById('tr-model').value.trim(),
        base_url: document.getElementById('tr-baseurl').value.trim(),
        api_key: document.getElementById('tr-apikey').value.trim(),
      },
    },
  });
}

async function selectT2vProvider(prov) {
  await patchT2vSettings({ provider: prov });
}

async function saveT2vProviderFields() {
  const prov = STATE.t2v_settings.provider;
  await patchT2vSettings({
    providers: {
      [prov]: {
        model: document.getElementById('t2v-prov-model').value.trim(),
        api_key: document.getElementById('t2v-prov-key').value.trim(),
      },
    },
  });
}

async function testTranslator() {
  const btn = document.getElementById('tr-test-btn');
  const out = document.getElementById('tr-test-res');
  btn.disabled = true; btn.textContent = 'Đang thử…'; out.textContent = '';
  try {
    await saveTranslatorProviderFields();
    const res = await api('/api/translator/test', 'POST', {});
    out.className = 'mono text-green';
    out.textContent = '✓ Kết nối OK';
    toast(res.message, 'ok');
  } catch (e) {
    out.className = 'mono text-err';
    out.textContent = '✕ Lỗi kết nối';
    toast(e.message, 'err');
  } finally {
    btn.disabled = false; btn.textContent = '✓ Test kết nối';
  }
}

async function deleteSeriesMem() {
  const name = document.getElementById('tr-series').value.trim();
  if (!name) return;
  if (!confirm(`Xóa bộ nhớ nhân vật & xưng hô của bộ "${name}"?`)) return;
  await api('/api/translator/delete_series', 'POST', { name });
  await refreshState();
  toast(`Đã xóa bộ nhớ bộ phim "${name}"`);
}

/* ---------------- PAGE 5: VAULT, PATHS & UPDATER ---------------- */
function renderVaultPathsAndUpdate() {
  const s = STATE.settings;
  setSwitch('sw-hw', s.hw_encode);
  setValSafe('path-output', s.output);
  setValSafe('path-t2v-output', STATE.t2v_settings.output);
  setValSafe('path-cookies', s.cookies);
}

function debouncedLoadHistory() {
  clearTimeout(historyTimer);
  historyTimer = setTimeout(loadHistory, 220);
}

async function loadHistory() {
  const q = (document.getElementById('vault-search').value || '').trim();
  try {
    const res = await api('/api/history?q=' + encodeURIComponent(q));
    const grid = document.getElementById('vault-grid');
    if (!res.items.length) {
      grid.innerHTML = `<div style="grid-column:1/-1;padding:28px;text-align:center;border:1px dashed var(--border);border-radius:12px" class="muted">
        Chưa có video nào trong lịch sử xuất.
      </div>`;
      return;
    }
    grid.innerHTML = res.items.map((it, idx) => {
      const ok = it.status.includes('Hoàn tất');
      return `
        <div class="vault-card">
          <div class="vault-thumb art-${(idx % 4) + 1}">
            <div class="row-between">
              <span class="media-tag">${esc(it.created)}</span>
              <span class="media-tag" style="color:${ok ? 'var(--success)' : 'var(--error)'}">${esc(it.status)}</span>
            </div>
            ${it.video_url
              ? `<button type="button" class="vault-play" onclick="openPlayer(${jsArg(it.video_url)},${jsArg(it.source)},${jsArg(it.video_path)})" title="Phát video trong ứng dụng"><svg width="15" height="15" fill="currentColor" viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg></button>`
              : `<div style="align-self:center" class="media-tag">Chưa có tệp MP4</div>`}
            <span class="trunc" style="font-size:11px;font-weight:700;color:#fff;text-shadow:0 1px 3px rgba(0,0,0,0.8)">${esc(it.folder)}</span>
          </div>
          <div style="padding:11px 12px;display:flex;flex-direction:column;gap:7px">
            <div class="trunc" style="font-weight:800;font-size:12.5px" title="${esc(it.source)}">${esc(it.source)}</div>
            <div class="row-between" style="font-size:11.5px">
              ${it.video_url ? `<button type="button" class="quick-link" onclick="openPlayer(${jsArg(it.video_url)},${jsArg(it.source)},${jsArg(it.video_path)})">▶ Phát ngay</button>` : '<span class="dim">—</span>'}
              ${it.folder_exists ? `<button type="button" class="quick-link" onclick="openFolderExplicit(${jsArg(it.folder)})">Thư mục →</button>` : '<span class="dim">Đã di chuyển</span>'}
            </div>
          </div>
        </div>`;
    }).join('');
  } catch (err) {
    const grid = document.getElementById('vault-grid');
    if (grid) {
      grid.innerHTML = `<div style="grid-column:1/-1;padding:24px;text-align:center;border:1px dashed var(--border);border-radius:12px" class="muted">
        Chưa tải được lịch sử (${esc(err && err.message ? err.message : 'lỗi kết nối')}). Bấm <strong>↻ Tải lại</strong> để thử lại.
      </div>`;
    }
  }
}

async function pickPath(target) {
  const res = await api('/api/pick_path', 'POST', { target });
  if (res.path) { await refreshState(); toast('Đã cập nhật đường dẫn!', 'ok'); }
}

async function openFolderCurrent() {
  const kind = currentPage === 't2v' ? 't2v' : 'dub';
  await api('/api/open_folder', 'POST', { kind });
}
async function openFolderKind(kind) {
  await api('/api/open_folder', 'POST', { kind });
}
async function openFolderExplicit(path) {
  await api('/api/open_folder', 'POST', { path });
}
async function openWeb(url) {
  await api('/api/open_url', 'POST', { url });
}

/* ---------------- CINEMA PLAYER & LATEST VIDEO ---------------- */
function openPlayer(url, title, fsPath) {
  currentPlayerPath = fsPath || '';
  document.getElementById('player-title').textContent = title || 'Trình phát DoRa Cinema';
  document.getElementById('player-path').textContent = fsPath || '';
  const vid = document.getElementById('cinema-video');
  vid.src = url;
  openModal('modal-player');
}
function closePlayerModal() {
  const vid = document.getElementById('cinema-video');
  vid.pause();
  vid.removeAttribute('src');
  vid.load();
  closeModal('modal-player');
}
async function openExternalPlayerFile() {
  if (!currentPlayerPath) return;
  try { await api('/api/open_file', 'POST', { path: currentPlayerPath }); } catch (e) { toast(e.message, 'err'); }
}
async function playLatestVideo() {
  if (STATE.t2v.last_video_url && currentPage === 't2v') {
    openPlayer(STATE.t2v.last_video_url, 'Video Storyboard mới xuất', STATE.t2v.last_video_path);
    return;
  }
  if (STATE.dub.last_video_url) {
    openPlayer(STATE.dub.last_video_url, 'Video Lồng tiếng mới xuất', STATE.dub.last_video_path);
    return;
  }
  try {
    const res = await api('/api/history');
    const first = (res.items || []).find(x => x.video_url);
    if (first) {
      openPlayer(first.video_url, first.source, first.video_path);
      return;
    }
  } catch (_) {}
  toast('Chưa có video nào được xuất — hãy chạy xử lý trước!');
}

/* ---------------- BILINGUAL SUBTITLE REVIEW MODAL ---------------- */
function checkPendingReview() {
  const rev = STATE.dub.review;
  const modal = document.getElementById('modal-review');
  if (!rev) {
    if (modal.classList.contains('open')) closeModal('modal-review');
    lastReviewKey = '';
    return;
  }
  const key = rev.dest + '|' + rev.rows.length;
  if (key === lastReviewKey) return;
  lastReviewKey = key;

  document.getElementById('review-title').textContent = `Duyệt phụ đề song ngữ (Video ${rev.index}/${rev.total} · ${rev.rows.length} câu)`;
  const bibleEl = document.getElementById('review-bible');
  if (rev.summary || (rev.pronoun_rules && rev.pronoun_rules.length)) {
    bibleEl.classList.remove('hidden');
    bibleEl.innerHTML = (rev.summary ? `<div><strong>Ngữ cảnh tập:</strong> ${esc(rev.summary)}</div>` : '')
      + (rev.pronoun_rules && rev.pronoun_rules.length ? `<div style="margin-top:4px"><strong>Xưng hô:</strong> ${esc(rev.pronoun_rules.join(' · '))}</div>` : '');
  } else {
    bibleEl.classList.add('hidden');
  }
  document.getElementById('review-tbody').innerHTML = rev.rows.map((r, i) => `
    <tr>
      <td class="mono dim">${r.start.toFixed(1)}s–${r.end.toFixed(1)}s</td>
      <td class="muted">${esc(r.zh)}</td>
      <td><input type="text" class="inp rev-vi-inp" data-row="${i}" value="${esc(r.vi)}" style="padding:5px 8px" /></td>
    </tr>`).join('');
  openModal('modal-review');
}

function reviewReplaceAll() {
  const find = document.getElementById('rev-find').value;
  const repl = document.getElementById('rev-repl').value;
  if (!find) return;
  let hits = 0;
  document.querySelectorAll('.rev-vi-inp').forEach(inp => {
    if (inp.value.includes(find)) {
      inp.value = inp.value.split(find).join(repl);
      hits++;
    }
  });
  toast(hits ? `Đã thay thế trong ${hits} dòng phụ đề` : 'Không tìm thấy từ khớp');
}

async function submitReview(approved) {
  const rows = Array.from(document.querySelectorAll('.rev-vi-inp')).map(i => i.value);
  await api('/api/dub/review', 'POST', { approved, rows });
  closeModal('modal-review');
  await refreshState();
}

/* ---------------- UPDATE CENTER MODAL ---------------- */
async function handleUpdateClick() {
  if (STATE && STATE.update.available) {
    syncUpdateModalUI();
    openModal('modal-update');
    return;
  }
  toast('Đang kiểm tra bản cập nhật mới trên GitHub…');
  try {
    const res = await api('/api/update/check', 'POST', {});
    await refreshState();
    if (!res.available) {
      toast(res.message || 'Bạn đang dùng phiên bản mới nhất!', 'ok');
    } else {
      syncUpdateModalUI();
      openModal('modal-update');
    }
  } catch (e) { toast(e.message, 'err'); }
}

function syncUpdateModalUI() {
  const u = STATE.update.available;
  if (!u) return;
  const sizeTxt = u.size > 1048576 ? (u.size / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(u.size / 1024)) + ' KB';
  document.getElementById('upd-title').textContent = `Cập nhật DoRa Studio v${u.new_version}`;
  document.getElementById('upd-summary').textContent = u.mode === 'patch'
    ? `Bản vá nhanh (${sizeTxt}) · Tự khởi động lại trong vài giây (v${u.current_version} → v${u.new_version})`
    : `Bộ cài nâng cấp Runtime (${sizeTxt}) · Nâng cấp nền tảng mới (v${u.current_version} → v${u.new_version})`;
  document.getElementById('upd-notes').textContent = u.notes || 'Cải thiện giao diện, tốc độ và sửa lỗi ổn định.';
  document.getElementById('upd-prog-wrap').classList.toggle('hidden', !STATE.update.busy && !STATE.update.progress);
  document.getElementById('upd-status').textContent = STATE.update.status || 'Đang tải…';
  document.getElementById('upd-pct').textContent = Math.round(STATE.update.progress) + '%';
  document.getElementById('upd-bar').style.width = STATE.update.progress + '%';
  document.getElementById('upd-apply-btn').disabled = STATE.update.busy;
  const errEl = document.getElementById('upd-err');
  errEl.classList.toggle('hidden', !STATE.update.error);
  errEl.textContent = STATE.update.error || '';
}

async function applyUpdateNow() {
  try {
    await api('/api/update/apply', 'POST', {});
    await refreshState();
    syncUpdateModalUI();
    schedulePoll();
  } catch (e) { toast(e.message, 'err'); }
}

window.addEventListener('DOMContentLoaded', init);
"""


def render_vip_pro_html(token: str) -> str:
    """Render the complete 100% offline VIP PRO Studio HTML document with per-session API token."""
    token_js = json.dumps(str(token or ''))
    return (
        '<!DOCTYPE html>\n'
        '<html lang="vi" data-theme="dark">\n'
        '<head>\n'
        '  <meta charset="UTF-8" />\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
        '  <link rel="icon" type="image/svg+xml" href="/favicon.ico" />\n'
        '  <title>DoRa Studio VIP PRO</title>\n'
        f'  <style>{_CSS}</style>\n'
        '</head>\n'
        '<body>\n'
        f'{_BODY}\n'
        f'<script>window.__DORA_TOKEN__ = {token_js};</script>\n'
        f'<script>{_JS}</script>\n'
        '</body>\n'
        '</html>\n'
    )
