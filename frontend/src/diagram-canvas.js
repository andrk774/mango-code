/* Mango diagram canvas. Shared, dependency-free UI for Code and Messenger. */
const NS = 'http://www.w3.org/2000/svg';
const shapes = { process: ['Блок', '#e9f1ff'], database: ['База данных', '#e7f6ef'], decision: ['Условие', '#f2ebff'], note: ['Заметка', '#fff5d6'] };
const empty = () => ({ nodes: [], edges: [] });
const clone = value => JSON.parse(JSON.stringify(value));
function element(tag, text, attributes = {}) {
  const result = document.createElement(tag);
  if (text !== undefined) result.textContent = text;
  for (const [key, value] of Object.entries(attributes)) result.setAttribute(key, value);
  return result;
}
function svg(tag, attributes, text) {
  const result = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attributes)) result.setAttribute(key, value);
  if (text !== undefined) result.textContent = text;
  return result;
}
export class MangoDiagram extends HTMLElement {
  constructor() {
    super(); this.attachShadow({ mode: 'open' }); this.doc = empty(); this.selected = ''; this.history = []; this.readOnly = false;
  }
  connectedCallback() { this.render(); }
  disconnectedCallback() { this.stopDrag?.(); }
  get value() { return clone(this.doc); }
  set value(value) {
    if (JSON.stringify(value) === JSON.stringify(this.doc)) return;
    this.stopDrag?.(); this.doc = clone(value || empty()); this.history = []; this.render();
  }
  set disabled(value) { if (this.readOnly !== Boolean(value)) { this.readOnly = Boolean(value); this.render(); } }
  commit(next) {
    if (this.readOnly) return;
    this.history.push(clone(this.doc)); if (this.history.length > 30) this.history.shift();
    this.doc = next; this.render(); this.emit();
  }
  emit() { this.dispatchEvent(new CustomEvent('diagram-change', { detail: this.value, bubbles: true })); }
  action(label, callback, disabled = false) {
    const button = element('button', label, { type: 'button' });
    button.disabled = disabled; button.onclick = callback; return button;
  }
  download(name, content, type) {
    const link = element('a'); const url = URL.createObjectURL(new Blob([content], { type }));
    link.href = url; link.download = name; link.click(); setTimeout(() => URL.revokeObjectURL(url), 30000);
  }
  render() {
    if (!this.isConnected) return;
    const root = this.shadowRoot; root.replaceChildren();
    const style = element('style', `
      :host{display:block;color:#24354b;font:14px system-ui,sans-serif;min-width:0}
      *{box-sizing:border-box}button,input,select{font:inherit;color:inherit}
      button{border:1px solid #dae3ef;border-radius:10px;padding:9px 12px;background:white;cursor:pointer;min-height:40px}
      button:hover:enabled{background:#edf4ff;border-color:#a2c1f5}button:disabled{opacity:.5;cursor:default}
      :focus-visible{outline:3px solid #508dec;outline-offset:2px}
      .toolbar,.properties,.links{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:12px;background:#f8faff;border:1px solid #e2e8f2;border-radius:14px}
      .properties{margin-top:10px;background:white}input,select{padding:9px;border:1px solid #dae3ef;border-radius:8px;min-width:0;max-width:100%}
      input{flex:1;min-width:140px}.viewport{overflow:auto;border:1px solid #e2e8f2;border-radius:14px;margin-top:10px;max-height:560px;background:#fbfcff}
      svg.canvas{display:block;width:1600px;height:1000px;touch-action:pan-x pan-y}
      .block{cursor:grab;touch-action:none}.block:active{cursor:grabbing}.block.selected>rect,.block.selected>path{stroke:#347be0;stroke-width:3}
      .hint{color:#687b92;margin:10px 2px;font-size:12px}.links{margin-top:10px}.link-list{display:flex;gap:6px;flex-wrap:wrap;margin:10px 0}
      .danger{color:#b83949}.export{margin-left:auto} @media(prefers-color-scheme:dark){:host{color:#e1e8f2}.toolbar,.properties,.links{background:#1c2839;border-color:#35465f}button,input,select{background:#26354a;color:#e1e8f2;border-color:#43516a}.hint{color:#adbdd0}}
    `);
    root.append(style);
    const toolbar = element('div', undefined, { class: 'toolbar', role: 'toolbar', 'aria-label': 'Инструменты схемы' });
    for (const [kind, [label]] of Object.entries(shapes)) toolbar.append(this.action('+ ' + label, () => {
      const id = crypto.randomUUID(); this.selected = id;
      this.commit({ ...this.value, nodes: [...this.doc.nodes, { id, kind, label, x: 60 + (this.doc.nodes.length % 5) * 240, y: 70 + (Math.floor(this.doc.nodes.length / 5) % 8) * 100 }] });
    }, this.readOnly || this.doc.nodes.length >= 80));
    toolbar.append(this.action('Отменить', () => { const prev = this.history.pop(); if (prev) { this.doc = prev; this.render(); this.emit(); } }, this.readOnly || !this.history.length));
    const save = this.action('Экспорт SVG', () => {
      const drawing = this.shadowRoot.querySelector('svg.canvas').cloneNode(true);
      drawing.setAttribute('xmlns', NS); drawing.querySelectorAll('[tabindex]').forEach(n => n.removeAttribute('tabindex'));
      this.download('mango-diagram.svg', new XMLSerializer().serializeToString(drawing), 'image/svg+xml');
    }); save.className = 'export'; toolbar.append(save); root.append(toolbar);
    root.append(element('p', this.readOnly ? 'Просмотр схемы. Для редактирования нужны права записи.' : 'Добавьте блоки, соедините их стрелками. Перетаскивайте блоки или используйте стрелки клавиатуры. Холст можно прокручивать.', { class: 'hint' }));
    const viewport = element('div', undefined, { class: 'viewport', tabindex: '0', 'aria-label': 'Холст схемы' });
    const drawing = svg('svg', { class: 'canvas', viewBox: '0 0 1600 1000', width: 1600, height: 1000, role: 'group', 'aria-label': 'Схема' });
    const defs = svg('defs', {}); const pattern = svg('pattern', { id: 'grid', width: 24, height: 24, patternUnits: 'userSpaceOnUse' });
    pattern.append(svg('circle', { cx: 1, cy: 1, r: 1, fill: '#dbe3ef' })); defs.append(pattern);
    const arrow = svg('marker', { id: 'arrow', viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: 'auto-start-reverse' });
    arrow.append(svg('path', { d: 'M0 0 10 5 0 10Z', fill: '#7185a0' })); defs.append(arrow); drawing.append(defs, svg('rect', { width: 1600, height: 1000, fill: 'url(#grid)' }));
    const find = id => this.doc.nodes.find(n => n.id === id);
    for (const edge of this.doc.edges) {
      const a = find(edge.source), b = find(edge.target); if (!a || !b) continue;
      const forward = b.x >= a.x, x1 = a.x + (forward ? 180 : 0), x2 = b.x + (forward ? 0 : 180), y1 = a.y + 40, y2 = b.y + 40;
      drawing.append(svg('path', { d: `M${x1} ${y1} C${(x1+x2)/2} ${y1} ${(x1+x2)/2} ${y2} ${x2} ${y2}`, stroke: '#7185a0', 'stroke-width': 2, fill: 'none', 'marker-end': 'url(#arrow)' }));
      drawing.append(svg('text', { x: (x1+x2)/2, y: (y1+y2)/2 - 8, fill: '#465e7c', 'font-size': 12, 'font-family': 'system-ui', 'text-anchor': 'middle' }, edge.label));
    }
    for (const n of this.doc.nodes) {
      const group = svg('g', { transform: `translate(${n.x},${n.y})`, class: 'block' + (this.selected === n.id ? ' selected' : ''), tabindex: 0, role: 'button', 'aria-label': n.label });
      const fill = shapes[n.kind]?.[1] || shapes.process[1];
      if (n.kind === 'decision') group.append(svg('path', { d: 'M90 0 180 40 90 80 0 40Z', fill, stroke: '#a4b4cb' }));
      else { group.append(svg('rect', { width: 180, height: 80, rx: n.kind === 'note' ? 3 : 14, fill, stroke: '#a4b4cb' })); if (n.kind === 'database') group.append(svg('path', { d: 'M0 15 Q90 40 180 15', fill: 'none', stroke: '#a4b4cb' })); }
      group.append(svg('title', {}, n.label));
      const label = svg('text', { x: 90, y: 37, 'text-anchor': 'middle', fill: '#24354b', 'font-size': 14, 'font-family': 'system-ui' });
      const chars = Array.from(n.label); label.append(svg('tspan', { x: 90 }, chars.slice(0,22).join('')), svg('tspan', { x: 90, dy: 18 }, chars.slice(22,43).join('') + (chars.length > 43 ? '…' : ''))); group.append(label);
      group.onclick = () => { if (this.selected !== n.id) { this.selected = n.id; const scroll = [viewport.scrollLeft, viewport.scrollTop]; this.render(); const v = root.querySelector('.viewport'); v.scrollLeft = scroll[0]; v.scrollTop = scroll[1]; } };
      group.onkeydown = event => {
        if (this.readOnly || !['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Enter',' '].includes(event.key)) return;
        event.preventDefault(); this.selected = n.id;
        if (event.key === 'Enter' || event.key === ' ') { this.render(); root.querySelector('input')?.focus(); return; }
        const step = event.shiftKey ? 50 : 10, next = this.value, node = next.nodes.find(x => x.id === n.id);
        node.x = Math.max(0, Math.min(1400, node.x + (event.key === 'ArrowRight' ? step : event.key === 'ArrowLeft' ? -step : 0)));
        node.y = Math.max(0, Math.min(900, node.y + (event.key === 'ArrowDown' ? step : event.key === 'ArrowUp' ? -step : 0)));
        this.commit(next); [...root.querySelectorAll('.block')].find(e => e.getAttribute('aria-label') === n.label)?.focus();
      };
      group.onpointerdown = event => {
        if (this.readOnly || event.button !== 0) return;
        event.preventDefault(); this.stopDrag?.(); const x = event.clientX, y = event.clientY, original = this.value; let moved = false;
        const move = e => { if (e.pointerId !== event.pointerId) return; moved = true; const dx = Math.round(e.clientX - x), dy = Math.round(e.clientY - y); group.setAttribute('transform', `translate(${Math.max(0,Math.min(1400,n.x+dx))},${Math.max(0,Math.min(900,n.y+dy))})`); };
        const up = e => { if (e.pointerId !== event.pointerId) return; this.stopDrag(); if (!moved) return; const node = original.nodes.find(a => a.id === n.id); node.x = Math.max(0,Math.min(1400,n.x+Math.round(e.clientX-x))); node.y = Math.max(0,Math.min(900,n.y+Math.round(e.clientY-y))); this.selected = n.id; const scroll = [viewport.scrollLeft, viewport.scrollTop]; this.commit(original); const v = root.querySelector('.viewport'); v.scrollLeft=scroll[0]; v.scrollTop=scroll[1]; };
        this.stopDrag = () => { window.removeEventListener('pointermove',move); window.removeEventListener('pointerup',up); window.removeEventListener('pointercancel',cancel); this.stopDrag=null; };
        const cancel = () => { this.stopDrag(); group.setAttribute('transform',`translate(${n.x},${n.y})`); };
        window.addEventListener('pointermove',move); window.addEventListener('pointerup',up); window.addEventListener('pointercancel',cancel);
      };
      drawing.append(group);
    }
    viewport.append(drawing); root.append(viewport);
    const selected = find(this.selected);
    if (selected) {
      const properties = element('div', undefined, { class: 'properties' }), input = element('input', undefined, { 'aria-label': 'Текст блока', maxlength: 160 });
      input.value = selected.label; input.disabled = this.readOnly;
      input.onchange = () => this.commit({ ...this.value, nodes: this.doc.nodes.map(n => n.id === selected.id ? { ...n, label: input.value } : n) });
      properties.append(element('span', 'Текст блока'), input, this.action('Удалить блок', () => this.commit({ nodes: this.doc.nodes.filter(n=>n.id!==selected.id), edges: this.doc.edges.filter(e=>e.source!==selected.id&&e.target!==selected.id) }), this.readOnly)); root.append(properties);
    }
    const links = element('div', undefined, { class: 'links' });
    const selectors = ['Откуда', 'Куда'].map(label => { const select = element('select', undefined, { 'aria-label': label }); for (const n of this.doc.nodes) { const option=element('option',n.label);option.value=n.id;select.append(option); } select.disabled=this.readOnly; return select; });
    if (this.doc.nodes.length>1) selectors[1].selectedIndex=1;
    const label = element('input',undefined,{'aria-label':'Подпись связи',placeholder:'Подпись стрелки',maxlength:80}); label.disabled=this.readOnly;
    links.append(element('span','Связь'),...selectors,label,this.action('Соединить',()=>{
      const [source,target]=selectors.map(s=>s.value);if(!source||!target||source===target)return;
      this.commit({...this.value,edges:[...this.doc.edges,{id:crypto.randomUUID(),source,target,label:label.value}]});
    },this.readOnly||this.doc.nodes.length<2||this.doc.edges.length>=160));root.append(links);
    const edgeList = element('div',undefined,{class:'link-list'});
    for(const edge of this.doc.edges) edgeList.append(this.action(`${find(edge.source)?.label} → ${find(edge.target)?.label} ×`,()=>this.commit({...this.value,edges:this.doc.edges.filter(e=>e.id!==edge.id)}),this.readOnly)); root.append(edgeList);
  }
}
if (!customElements.get('mango-diagram')) customElements.define('mango-diagram', MangoDiagram);
