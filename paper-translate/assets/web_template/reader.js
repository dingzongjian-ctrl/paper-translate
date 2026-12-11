const root = document.getElementById('pair-reader');
const get = (id) => document.getElementById(id);
const payload = JSON.parse(get('pair-data').textContent);
get('pair-data').textContent = '';
const model = payload.model,
  pageCount = model.pages.length;
const left = get('pair-pdf'),
  right = get('pair-zh');
const form = get('pair-jump'),
  pageField = get('pair-page'),
  menu = get('pair-index');
const leftPages = [],
  rightPages = [],
  groups = [],
  bySource = new Map();
const expectedScroll = new WeakMap(),
  mobile = matchMedia('(max-width:790px)');
let ready = false,
  active = false,
  zoom = 1,
  side = 'zh',
  width = 0,
  pdfLimit = Number(get('pair-align').value),
  measuredLimit = 0,
  current = 0;
let activePane = right,
  queuedDriver,
  frame = 0,
  layoutFrame = 0,
  marked,
  statusTimer;
const source = new Map();
for (const el of document.querySelectorAll('main[id],main [id]')) source.set(el.id, el);

function status(message) {
  const el = get('pair-status');
  el.textContent = message;
  el.hidden = false;
  clearTimeout(statusTimer);
  statusTimer = setTimeout(() => {
    el.hidden = true;
  }, 5500);
}
function newEl(tag, cls) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  return node;
}
function copy(node) {
  if (!node) return null;
  const clone = node.cloneNode(true);
  clone.removeAttribute?.('id');
  clone.querySelectorAll?.('[id]').forEach((n) => n.removeAttribute('id'));
  clone
    .querySelectorAll?.(
      '.block-meta,.story-backlinks,.explanation,.english,.source-link,.equation-heading',
    )
    .forEach((n) => n.remove());
  return clone;
}
function appendCopy(target, node) {
  const cloned = copy(node);
  if (cloned) target.append(cloned);
}

// Ranges are sliced at the same boundary on both sides of a page/column break.
// MathML, references, and other inline objects stay intact.
const rangeCache = new WeakMap();
function rangeIndex(host) {
  if (rangeCache.has(host)) return rangeCache.get(host);
  const slots = [];
  let total = 0;
  function walk(node) {
    if (node.nodeType === Node.TEXT_NODE) {
      const text = node.nodeValue;
      for (let j = 0; j < text.length; ) {
        const cp = text.codePointAt(j),
          ch = String.fromCodePoint(cp);
        j += ch.length;
        total++;
        slots.push({
          n: node,
          o: j,
          size: total,
          score: /[。！？；.!?;\n]/u.test(ch) ? 2 : /[，、,：:\s]/u.test(ch) ? 1 : 0,
        });
      }
    } else if (node.nodeType === Node.ELEMENT_NODE && node.matches('math,svg,img,sup,sub,a,code')) {
      total += Math.max(1, node.textContent.length);
      slots.push({
        n: node.parentNode,
        o: Array.prototype.indexOf.call(node.parentNode.childNodes, node) + 1,
        size: total,
        score: 0,
      });
    } else {
      for (const child of node.childNodes) walk(child);
    }
  }
  walk(host);
  const cuts = new Map();
  function cut(fraction) {
    if (cuts.has(fraction)) return cuts.get(fraction);
    const wanted = total * fraction,
      reach = Math.min(24, Math.max(3, total * 0.09));
    let best,
      rating = -Infinity;
    for (const point of slots) {
      const dist = Math.abs(point.size - wanted);
      const score = -dist + (dist <= reach ? point.score * reach * 0.55 : 0);
      if (score > rating) {
        best = point;
        rating = score;
      }
      if (point.size > wanted + reach) break;
    }
    cuts.set(fraction, best);
    return best;
  }
  const value = { cut };
  rangeCache.set(host, value);
  return value;
}
function excerpt(host, start, end) {
  if (start === 0 && end === 1) return copy(host);
  const range = document.createRange(),
    index = rangeIndex(host);
  range.selectNodeContents(host);
  const a = start > 0 && index.cut(start),
    b = end < 1 && index.cut(end);
  if (a) range.setStart(a.n, a.o);
  if (b) range.setEnd(b.n, b.o);
  const fragment = range.cloneContents();
  fragment.querySelectorAll('[id]').forEach((n) => n.removeAttribute('id'));
  return fragment;
}

function content(item, el) {
  const src = source.get(item.id);
  if (item.kind === 'title') {
    appendCopy(el, document.querySelector('main .cover h1'));
    return;
  }
  if (!src) return;
  switch (item.kind) {
    case 'heading':
      appendCopy(el, src.querySelector('h2,h3') || src);
      break;
    case 'figure':
      appendCopy(el, src.querySelector('figure') || src);
      break;
    case 'table': {
      const caption = src.querySelector('.table-caption');
      const tables = src.querySelectorAll('.table-scroll,.table-panel');
      appendCopy(el, caption);
      for (const t of tables) if (!t.closest('details')) appendCopy(el, t);
      if (!tables.length) appendCopy(el, src.querySelector('.image-button,table') || src);
      break;
    }
    case 'equation': {
      const math = src.querySelector('.image-button,.display-math,math');
      appendCopy(el, math || src);
      break;
    }
    case 'reference': {
      // Keep the translated title and complete bibliographic record selectable.
      if (item.start === 0) {
        const h = newEl('h3');
        h.textContent = [
          src.querySelector('.reference-num')?.textContent,
          src.querySelector('h3')?.textContent,
        ]
          .filter(Boolean)
          .join(' ');
        el.append(h);
      }
      const original = src.querySelector('.reference-original');
      if (original) {
        const b = newEl('div', 'pr-bib');
        b.append(excerpt(original, item.start, item.end));
        el.append(b);
      } else if (!src.querySelector('h3')) appendCopy(el, src);
      break;
    }
    case 'authors': {
      const byline = src.querySelector('.block-meta span');
      if (byline) {
        const p = newEl('p');
        p.textContent = byline.textContent;
        el.append(p);
      }
      const author = src.querySelector('dl');
      if (author) {
        for (const dd of author.querySelectorAll('dd')) {
          const row = newEl('p');
          row.textContent = [dd.previousElementSibling?.textContent.split(' · ')[0], dd.textContent]
            .filter(Boolean)
            .join('　');
          el.append(row);
        }
      } else appendCopy(el, src);
      break;
    }
    case 'contents': {
      const table = src.querySelector('table');
      if (table) {
        const body = table.cloneNode(true);
        for (const button of body.querySelectorAll('.source-link'))
          button.replaceWith(button.textContent.match(/\d+/)?.[0] || '');
        el.append(body);
      } else appendCopy(el, src);
      break;
    }
    case 'paragraph': {
      const text = src.querySelector('.zh') || src;
      el.append(excerpt(text, item.start, item.end));
      break;
    }
    default:
      appendCopy(el, src);
  }
}

function createPages() {
  const l = document.createDocumentFragment(),
    r = document.createDocumentFragment();
  model.pages.forEach((page, i) => {
    const lp = newEl('div', 'pr-sheet pr-pdf-sheet'),
      rp = newEl('div', 'pr-sheet pr-zh-sheet');
    lp.dataset.page = rp.dataset.page = String(i + 1);
    lp.setAttribute('aria-label', '原 PDF 第 ' + (i + 1) + ' 页');
    rp.setAttribute('aria-label', '中文译文第 ' + (i + 1) + ' 页');
    const nodes = [];
    for (const item of page.items) {
      const el = newEl('div', 'pr-block');
      el.dataset.source = item.id;
      el.dataset.kind = item.kind;
      content(item, el);
      rp.append(el);
      const node = { item, el, index: i, top: 0, height: 0 };
      nodes.push(node);
      if (!bySource.has(item.id)) bySource.set(item.id, []);
      bySource.get(item.id).push(node);
    }
    if (!nodes.length) {
      const note = newEl('p', 'pr-empty');
      note.textContent = '此页没有单独对应的译文段落。';
      rp.append(note);
    }
    const folio = newEl('div', 'pr-folio');
    folio.textContent = String(i + 1);
    rp.append(folio);
    nodes.sort((a, b) => a.item.box[1] - b.item.box[1]);
    groups.push({ nodes, plan: pageAlignment(page, nodes) });
    leftPages.push(lp);
    rightPages.push(rp);
    l.append(lp);
    r.append(rp);
  });
  left.append(l);
  right.append(r);
  pdfViewer.observe(leftPages);
  const observer = new ResizeObserver(() => scheduleLayout());
  for (const g of groups) for (const n of g.nodes) observer.observe(n.el);
  for (const a of document.querySelectorAll('#toc a[href^="#"]')) {
    const id = decodeURIComponent(a.hash.slice(1));
    if (!bySource.has(id)) continue;
    const link = newEl('a', a.classList.contains('sub') ? 'sub' : '');
    link.href = '#' + id;
    link.dataset.jump = id;
    link.textContent = a.textContent;
    menu.append(link);
  }
}
function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}
// The reference line moves to the exact top/bottom only at the document edges.
function probe(pane, scroll) {
  const range = Math.max(0, pane.scrollHeight - pane.clientHeight);
  if (range < 1) return 0;
  const guide = pane.clientHeight * 0.2;
  const front = Math.min(2 * guide, range / 2),
    back = Math.min(pane.clientHeight - guide, range / 2);
  const startOffset = guide * Math.min(1, scroll / front);
  const endOffset = (pane.clientHeight - guide) * Math.max(0, 1 - (range - scroll) / back);
  return scroll + startOffset + endOffset;
}
function scrollFor(pane, absolute) {
  let lo = 0,
    hi = Math.max(0, pane.scrollHeight - pane.clientHeight);
  for (let k = 0; k < 24; k++) {
    const mid = (lo + hi) / 2;
    if (probe(pane, mid) < absolute) lo = mid;
    else hi = mid;
  }
  return (lo + hi) / 2;
}
function locationOf(pane) {
  const pages = pane === left ? leftPages : rightPages;
  const absolute = probe(pane, pane.scrollTop);
  let lo = 0,
    hi = pages.length;
  while (hi - lo > 1) {
    const m = (lo + hi) >> 1;
    if (pages[m].offsetTop <= absolute) lo = m;
    else hi = m;
  }
  const sheet = pages[lo],
    offset = absolute - sheet.offsetTop;
  if (offset > sheet.offsetHeight && lo + 1 < pages.length)
    return { i: lo, y: 1, gap: offset - sheet.offsetHeight };
  const group = groups[lo];
  const at = clamp(offset, 0, sheet.offsetHeight);
  const anchor = group.nodes.reduce(
    (best, n) => (!best || Math.abs(n.top - at) < Math.abs(best.top - at) ? n : best),
    null,
  );
  return {
    i: lo,
    fraction: at / sheet.offsetHeight,
    y: anchor?.item.box[1] ?? 0,
    anchor: anchor?.item.id,
    start: anchor?.item.start,
    dy: anchor ? (at - anchor.top) / width : 0,
  };
}
function move(pane, loc) {
  const group = groups[loc.i],
    sheet = (pane === left ? leftPages : rightPages)[loc.i];
  const anchor =
    loc.anchor && group.nodes.find((n) => n.item.id === loc.anchor && n.item.start === loc.start);
  let local;
  if (loc.gap) local = group.plan.height + loc.gap;
  else if (anchor) local = anchor.top + loc.dy * width;
  else if (Number.isFinite(loc.fraction)) local = loc.fraction * group.plan.height;
  else local = group.plan.point(loc.x ?? 0.5, loc.y).y;
  setPosition(pane, sheet.offsetTop + local);
}
function setPosition(pane, absolute) {
  const target = scrollFor(pane, absolute);
  if (Math.abs(pane.scrollTop - target) > 0.55) pane.scrollTop = target;
  expectedScroll.set(pane, [pane.scrollTop, pane.scrollLeft]);
}
function displayPage(i) {
  current = i;
  if (document.activeElement !== pageField) pageField.value = i + 1;
  get('pair-prev').disabled = i === 0;
  get('pair-next').disabled = i === pageCount - 1;
}
function scheduleLayout() {
  if (active && !layoutFrame)
    layoutFrame = requestAnimationFrame(() => {
      layoutFrame = 0;
      layout();
    });
}
function layout(restore) {
  if (!active) return;
  const saved = restore || (ready ? locationOf(activePane) : { i: 0, y: 0 });
  const inset = mobile.matches ? 12 : 24;
  // Both sides use the same page width, including when a narrow screen shows only one pane.
  const w = Math.max(120, Math.min(left.clientWidth, right.clientWidth) - inset) * zoom;
  const changed = Math.abs(w - width) > 0.4 || measuredLimit !== pdfLimit;
  width = w;
  measuredLimit = pdfLimit;
  if (changed || !ready) {
    groups.forEach((group, i) => {
      leftPages[i].style.width = rightPages[i].style.width = w + 'px';
      rightPages[i].style.setProperty(
        '--pr-font',
        clamp((10.5 * w) / model.pages[i].w, mobile.matches ? 10.5 : 11.3, 25) + 'px',
      );
      group.plan.size(w, pdfLimit);
    });
  }
  for (const group of groups) for (const n of group.nodes) n.height = n.el.offsetHeight;
  groups.forEach((g, i) => {
    g.plan.place();
    leftPages[i].style.height = rightPages[i].style.height = g.plan.height + 'px';
  });
  ready = true;
  move(left, saved);
  move(right, saved);
  displayPage(saved.i);
  pdfViewer.refresh();
  if (marked) mark(marked.node);
  root.style.setProperty('--pr-toolbar-h', root.querySelector('.pr-toolbar').offsetHeight + 'px');
}
function sync(pane) {
  if (!ready || !active) return;
  activePane = pane;
  const loc = locationOf(pane);
  const peer = pane === left ? right : left;
  const horizontalRange = pane.scrollWidth - pane.clientWidth;
  if (horizontalRange > 0)
    peer.scrollLeft = (pane.scrollLeft / horizontalRange) * (peer.scrollWidth - peer.clientWidth);
  peer.scrollTop = pane.scrollTop;
  expectedScroll.set(peer, [peer.scrollTop, peer.scrollLeft]);
  displayPage(loc.i);
}
function listen(pane) {
  for (const event of ['wheel', 'touchstart', 'pointerdown', 'keydown'])
    pane.addEventListener(
      event,
      () => {
        activePane = pane;
        expectedScroll.delete(pane);
      },
      { passive: true },
    );
  pane.addEventListener(
    'scroll',
    () => {
      if (!active || !ready) return;
      const expected = expectedScroll.get(pane);
      if (
        expected &&
        Math.abs(expected[0] - pane.scrollTop) < 1.1 &&
        Math.abs(expected[1] - pane.scrollLeft) < 1.1
      )
        return;
      expectedScroll.delete(pane);
      queuedDriver = pane;
      if (!frame)
        frame = requestAnimationFrame(() => {
          frame = 0;
          sync(queuedDriver);
        });
    },
    { passive: true },
  );
}
listen(left);
listen(right);

function closeMenu() {
  menu.hidden = true;
  get('pair-menu').setAttribute('aria-expanded', 'false');
}
function goPage(number, remember = false) {
  if (!ready) return;
  const i = clamp(number - 1, 0, pageCount - 1);
  const pane = mobile.matches ? (side === 'pdf' ? left : right) : left;
  const sheet = (pane === left ? leftPages : rightPages)[i];
  const top = clamp(
    sheet.offsetTop - (mobile.matches ? 6 : 10),
    0,
    pane.scrollHeight - pane.clientHeight,
  );
  const apply = () => {
    pane.scrollTop = top;
    expectedScroll.set(pane, [pane.scrollTop, pane.scrollLeft]);
    sync(pane);
    pageField.value = i + 1;
  };
  if (remember && (i !== current || Math.abs(pane.scrollTop - top) > 1))
    visits.jump(apply, '#pair-page-' + (i + 1));
  else apply();
}
function clearMark() {
  if (marked) {
    marked.node.el.classList.remove('pr-marked');
    marked.boxes?.forEach((box) => box.remove());
    marked = null;
  }
}
function mark(node) {
  clearMark();
  node.el.classList.add('pr-marked');
  if (node.item.quality === 'page') {
    marked = { node };
    return;
  }
  const boxes = groups[node.index].plan.rectangles(node.item.box).map(([x, y, w, h]) => {
    const box = newEl('span', 'pr-mark');
    Object.assign(box.style, { left: x + 'px', top: y + 'px', width: w + 'px', height: h + 'px' });
    leftPages[node.index].append(box);
    return box;
  });
  marked = { node, boxes };
}
function goToNode(node) {
  if (!node || !ready) return;
  for (const pane of [left, right]) setPosition(pane, leftPages[node.index].offsetTop + node.top);
  displayPage(node.index);
  mark(node);
}
function jumpToNode(node) {
  if (node) visits.jump(() => goToNode(node), '#pair-page-' + (node.index + 1));
}
function followPdf(i, x, y, origin) {
  if (!active || !groups[i]) return;
  const loc = { i, x, y: clamp(y, 0, 1) };
  const distance = (n) =>
    Math.abs(n.item.box[1] - loc.y) + Math.max(0, n.item.box[0] - x, x - n.item.box[2]);
  const nodes = groups[i].nodes.filter((n) => n.item.quality !== 'page');
  const nearest = nodes.reduce((best, n) => (!best || distance(n) < distance(best) ? n : best), null);
  visits.jump(
    () => {
      move(left, loc);
      move(right, loc);
      displayPage(i);
      clearMark();
      if (nearest && distance(nearest) < 0.06) mark(nearest);
    },
    '#pair-page-' + (i + 1),
    origin,
  );
}
function nodeAtReadingLine() {
  if (!ready) return null;
  const loc = locationOf(activePane);
  const at = probe(activePane, activePane.scrollTop) - leftPages[loc.i].offsetTop;
  if (marked?.node.index === loc.i && Math.abs(marked.node.top - at) < activePane.clientHeight * 0.18)
    return marked.node;
  return groups[loc.i].nodes.find((n) => n.item.id === loc.anchor && n.item.start === loc.start) || null;
}
function setSide(value) {
  const loc = active && ready ? locationOf(activePane) : null;
  side = value;
  root.dataset.side = value;
  root
    .querySelectorAll('[data-side]')
    .forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.side === value)));
  if (mobile.matches) {
    activePane = value === 'pdf' ? left : right;
    left.inert = value !== 'pdf';
    right.inert = value !== 'zh';
    if (loc) move(activePane, loc);
  } else {
    left.inert = false;
    right.inert = false;
  }
}
function enter(id, page) {
  root.hidden = false;
  document.body.classList.add('pr-active');
  active = true;
  if (!leftPages.length) createPages();
  setSide(side);
  layout();
  if (id && bySource.has(id)) goToNode(bySource.get(id)[0]);
  else if (page) goPage(page);
  if (!get('pair-open-original').dataset.wired) {
    const link = get('pair-open-original');
    const activate = () => {
      link.href = pdfViewer.original();
      link.dataset.wired = 'true';
    };
    link.addEventListener('click', activate);
    link.addEventListener('contextmenu', activate);
    link.addEventListener('auxclick', activate);
    link.dataset.wired = 'true';
  }
}
function replaceHash(hash) {
  try {
    history.replaceState(history.state, '', hash);
  } catch {
    location.hash = hash;
  }
}
function hideReader() {
  if (frame) {
    cancelAnimationFrame(frame);
    frame = 0;
  }
  active = false;
  root.hidden = true;
  document.body.classList.remove('pr-active');
  closeMenu();
}
function detail(id) {
  const target = id || nodeAtReadingLine()?.item.id || 'start';
  const elem = source.get(target) || get('start');
  hideReader();
  replaceHash('#' + encodeURIComponent(elem.id));
  requestAnimationFrame(() => {
    elem.scrollIntoView({ block: 'start', behavior: 'instant' });
  });
}
function capturePair() {
  if (!active || !ready) return null;
  return {
    view: 'pair',
    loc: locationOf(activePane),
    zoom,
    pdfLimit,
    side,
    driver: activePane === left ? 'pdf' : 'zh',
    width,
    height: left.clientHeight,
    panes: [left, right].map((p) => [p.scrollLeft, p.scrollTop]),
    mark: marked && { id: marked.node.item.id, page: marked.node.index, start: marked.node.item.start },
  };
}
function restorePair(position) {
  if (!active) enter();
  zoom = position.zoom;
  pdfLimit = position.pdfLimit || Number(get('pair-align').value);
  get('pair-align').value = String(pdfLimit);
  get('pair-zoom').value = String(zoom);
  setSide(position.side);
  activePane = (mobile.matches ? side : position.driver) === 'pdf' ? left : right;
  layout(position.loc);
  [left, right].forEach((pane, i) => {
    pane.scrollLeft = (position.panes[i][0] * width) / position.width;
    if (
      position.pdfLimit &&
      Math.abs(width - position.width) < 1 &&
      Math.abs(left.clientHeight - position.height) < 1
    )
      pane.scrollTop = position.panes[i][1];
    expectedScroll.set(pane, [pane.scrollTop, pane.scrollLeft]);
  });
  clearMark();
  const prev = position.mark;
  if (prev) {
    const node = bySource
      .get(prev.id)
      ?.find((n) => n.index === prev.page && n.item.start === prev.start);
    if (node) mark(node);
  }
}
const visits = readingHistory({
  capture: capturePair,
  restore: restorePair,
  active: () => active,
  hide: hideReader,
});
const pdfViewer = makePdfRenderer(payload, left, groups, status, followPdf, visits.capture);
get('viewer')?.addEventListener('paper-reader-render-image', ({ detail }) => {
  const region = model.imageRegions?.[detail.key];
  if (region) detail.result = pdfViewer.renderImage(region, detail.width, detail.signal);
});
get('pair-detail').addEventListener('click', () => visits.jump(() => detail()));
get('pair-menu').addEventListener('click', () => {
  menu.hidden = !menu.hidden;
  get('pair-menu').setAttribute('aria-expanded', String(!menu.hidden));
});
menu.addEventListener('click', (ev) => {
  const a = ev.target.closest('[data-jump]');
  if (a) {
    ev.preventDefault();
    closeMenu();
    jumpToNode(bySource.get(a.dataset.jump)?.[0]);
  }
});
root.addEventListener('click', (ev) => {
  if (!menu.hidden && !ev.target.closest('#pair-menu,#pair-index')) closeMenu();
});
document.addEventListener('keydown', (ev) => {
  if (active && ev.key === 'Escape') closeMenu();
});
get('pair-prev').addEventListener('click', () => goPage(current, true));
get('pair-next').addEventListener('click', () => goPage(current + 2, true));
get('pair-count').textContent = pageCount;
form.addEventListener('submit', (ev) => {
  ev.preventDefault();
  const value = Number(pageField.value);
  if (Number.isInteger(value) && value >= 1 && value <= pageCount) {
    pageField.blur();
    goPage(value, true);
  } else {
    pageField.value = current + 1;
    pageField.select();
  }
});
get('pair-align').addEventListener('change', (ev) => {
  const saved = locationOf(activePane);
  pdfLimit = Number(ev.target.value);
  layout(saved);
});
get('pair-zoom').addEventListener('change', (ev) => {
  const saved = locationOf(activePane);
  zoom = Number(ev.target.value);
  layout(saved);
});
root
  .querySelectorAll('.pr-mobile-views button')
  .forEach((b) => b.addEventListener('click', () => setSide(b.dataset.side)));
window.addEventListener('resize', () => {
  if (active) {
    setSide(side);
    scheduleLayout();
  }
});
right.addEventListener('click', (ev) => {
  const link = ev.target.closest('a[href^="#"]');
  if (link) {
    if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
    const id = decodeURIComponent(link.hash.slice(1));
    if (bySource.has(id)) {
      ev.preventDefault();
      jumpToNode(bySource.get(id)[0]);
    } else if (source.has(id)) {
      ev.preventDefault();
      visits.jump(() => detail(id));
    }
    return;
  }
  if (ev.target.closest('button,summary,details') || window.getSelection()?.toString()) return;
  const block = ev.target.closest('.pr-block');
  if (block) {
    const node = bySource.get(block.dataset.source)?.find((n) => n.el === block);
    if (node) mark(node);
  }
});
left.addEventListener('click', (ev) => {
  if (window.getSelection()?.toString()) return;
  const sheet = ev.target.closest('.pr-pdf-sheet');
  if (!sheet) return;
  const page = Number(sheet.dataset.page) - 1,
    rect = sheet.getBoundingClientRect();
  const point = groups[page].plan.originalPoint(ev.clientX - rect.left, ev.clientY - rect.top);
  if (!point) return;
  const { x, y } = point;
  const candidates = groups[page].nodes.filter(
    (n) => n.item.quality !== 'page' && x >= n.item.box[0] - 0.008 && x <= n.item.box[2] + 0.008,
  );
  const distance = (n) => Math.max(0, n.item.box[1] - y, y - n.item.box[3]);
  candidates.sort(
    (a, b) =>
      distance(a) - distance(b) || a.item.box[3] - a.item.box[1] - (b.item.box[3] - b.item.box[1]),
  );
  if (candidates.length && distance(candidates[0]) < 0.04) jumpToNode(candidates[0]);
});
const storyLink = document.querySelector('.page-nav a[data-peer-link],.page-nav a');
if (storyLink) {
  get('pair-story').href = storyLink.getAttribute('href');
  get('pair-story').hidden = false;
}
const back = newEl('button');
back.id = 'pair-back';
back.type = 'button';
back.textContent = '原文对照';
const nav = document.querySelector('.page-tabs,.page-nav,.toolbar-controls');
if (nav) nav.prepend(back);
back.addEventListener('click', () => {
  let id = decodeURIComponent(location.hash.slice(1));
  const main = document.querySelector('main');
  if (main) {
    const y = (document.querySelector('.topbar')?.getBoundingClientRect().bottom || 0) + 35;
    const hit = document.elementFromPoint(
      main.getBoundingClientRect().left + main.clientWidth * 0.52,
      y,
    );
    id = hit?.closest('article[id],figure[id],section[id]')?.id || id;
  }
  visits.jump(() => {
    enter(id);
    replaceHash('#pair-page-' + (current + 1));
  });
});
function route() {
  let hash;
  try {
    hash = decodeURIComponent(location.hash.slice(1));
  } catch {
    return;
  }
  const page = /^pair-page-(\d+)$/.exec(hash);
  if (page || !hash || hash === 'start' || hash === 'pair') enter(null, page ? Number(page[1]) : 1);
  else if (active && source.has(hash)) detail(hash);
}
window.addEventListener('hashchange', () => {
  if (!visits.restoreEntry()) route();
});
setSide('zh');
route();
