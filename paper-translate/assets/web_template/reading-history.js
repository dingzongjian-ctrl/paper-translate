// Each deliberate jump gets a browser history entry. Scroll events never create entries.
// The browser stores the departure viewport, including for local-file companion pages.
function readingHistory(paired) {
  // Preserve saved positions and return links across versions of companion pages.
  const stateKey = 'latoReadingPosition';
  const flag = 'lato-return';
  const buttons = [];
  const fallback = [];
  const departing = new Map();
  const uniqueKey = () => globalThis.crypto?.randomUUID?.() || String(Date.now()) + '-' + Math.random();
  let restoring = false;
  if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
  const entry = () => history.state?.[stateKey] || {};
  function save(value) {
    try {
      history.replaceState({ ...history.state, [stateKey]: value }, '');
      return true;
    } catch {
      return false;
    }
  }
  function update() {
    for (const button of buttons) button.disabled = !entry().back && !fallback.length;
  }
  function classicPosition() {
    const main = document.querySelector('main');
    const bar = document.querySelector('.topbar')?.getBoundingClientRect().bottom || 0;
    const bounds = main?.getBoundingClientRect();
    const probe =
      bounds &&
      document.elementFromPoint(
        Math.min(innerWidth - 2, Math.max(4, bounds.left + bounds.width * 0.48)),
        Math.min(innerHeight - 2, bar + 34),
      );
    const block = probe?.closest('article[id],figure[id],section[id],header[id]');
    return {
      view: 'classic',
      x: scrollX,
      y: scrollY,
      width: innerWidth,
      id: block?.id,
      offset: block ? block.getBoundingClientRect().top - bar : 0,
      mode: document.getElementById('mode')?.value,
    };
  }
  function capture() {
    return paired?.capture() || classicPosition();
  }
  function saveDeparture(at = capture()) {
    const old = entry();
    const key = old.key || uniqueKey();
    departing.set(key, at);
    return save({ ...old, key, at });
  }
  function restore(position) {
    if (position.view === 'pair' && paired) {
      paired.restore(position);
      return;
    }
    paired?.hide();
    const mode = document.getElementById('mode');
    if (mode && position.mode && mode.value !== position.mode) {
      mode.value = position.mode;
      mode.dispatchEvent(new Event('change'));
    }
    const scroll = () => {
      const block = position.id && document.getElementById(position.id);
      const bar = document.querySelector('.topbar')?.getBoundingClientRect().bottom || 0;
      const y =
        block && Math.abs(innerWidth - position.width) > 1
          ? scrollY + block.getBoundingClientRect().top - bar - position.offset
          : position.y;
      window.scrollTo({ left: position.x, top: y, behavior: 'instant' });
    };
    scroll();
    requestAnimationFrame(scroll);
  }
  function restoreEntry() {
    const value = entry();
    update();
    const at = departing.get(value.key) || value.at;
    if (!at) return false;
    restore(at);
    return true;
  }
  function jump(action, hash, origin) {
    const prev = origin || capture();
    try {
      if (!saveDeparture(prev)) throw Error();
      const key = uniqueKey();
      history.pushState({ [stateKey]: { back: true, key } }, '', hash || location.href);
      liveKey = key;
    } catch {
      fallback.push(prev);
    }
    action();
    update();
  }
  function back() {
    if (restoring) return;
    if (fallback.length) {
      restore(fallback.pop());
      update();
      return;
    }
    if (!entry().back) return;
    saveDeparture();
    restoring = true;
    history.back();
  }
  function wire(button) {
    if (!button) return;
    button.addEventListener('click', back);
    buttons.push(button);
  }
  const template = document.getElementById('pair-return');
  wire(template);
  const nav = document.querySelector('.page-tabs,.page-nav,.toolbar-controls');
  if (nav) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'reader-return';
    button.id = 'reading-return';
    button.textContent = '返回上次位置';
    button.title = '返回跳转前的阅读位置';
    nav.append(button);
    wire(button);
  }
  const url = new URL(location.href);
  if (url.searchParams.has(flag)) {
    save({ ...entry(), back: true });
    url.searchParams.delete(flag);
    try {
      history.replaceState(history.state, '', url.href);
    } catch {}
  }
  if (!entry().key) save({ ...entry(), key: uniqueKey() });
  let liveKey = entry().key;
  update();
  window.addEventListener('popstate', () => {
    // Scroll restoration is manual. The departing viewport is still on screen when
    // the browser activates the destination entry, including native Back/Forward.
    if (liveKey && liveKey !== entry().key) departing.set(liveKey, capture());
    liveKey = entry().key;
    restoring = false;
    restoreEntry();
  });
  window.addEventListener('pageshow', () => {
    restoring = false;
    restoreEntry();
  });
  // Keep both ends of a forward/back traversal precise, including a reopened file.
  window.addEventListener('pagehide', () => {
    saveDeparture();
  });
  document.addEventListener(
    'click',
    (ev) => {
      if (ev.button !== 0 || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
      const link = ev.target.closest?.('a[href]');
      if (!link || link.target === '_blank' || link.hasAttribute('download')) return;
      if (link.matches('[data-peer-link="true"],#pair-story')) {
        const target = new URL(link.href, location.href);
        if (target.origin !== location.origin || target.pathname === location.pathname) return;
        if (!saveDeparture()) return;
        target.searchParams.set(flag, '1');
        link.href = target.href;
        return;
      }
      if (paired?.active() || !link.getAttribute('href').startsWith('#') || link.matches('.skip-link'))
        return;
      let id;
      try {
        id = decodeURIComponent(link.hash.slice(1));
      } catch {
        return;
      }
      const target = document.getElementById(id);
      if (!target || !document.querySelector('main')?.contains(target)) return;
      ev.preventDefault();
      jump(() => target.scrollIntoView({ block: 'start', behavior: 'instant' }), link.hash);
    },
    true,
  );
  return { capture, jump, restoreEntry };
}
