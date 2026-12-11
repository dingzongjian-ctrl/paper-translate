function makePdfRenderer(payload, pane, groups, status, follow, capture) {
  let opening, originalUrl, library;
  const visible = new Set();
  const jobs = new Map();
  function bytes(encoded) {
    if (typeof Uint8Array.fromBase64 === 'function') return Uint8Array.fromBase64(encoded);
    const binary = atob(encoded),
      out = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) out[i] = binary.charCodeAt(i);
    return out;
  }
  function blobUrl(encoded, type) {
    return URL.createObjectURL(new Blob([bytes(encoded)], { type }));
  }
  function original() {
    if (!originalUrl) originalUrl = blobUrl(payload.pdf, 'application/pdf');
    return originalUrl;
  }
  async function open() {
    if (!opening)
      opening = (async () => {
        const runtime = payload.runtime;
        const modules = blobUrl(runtime.module, 'text/javascript');
        const workerUrl = blobUrl(runtime.worker, 'text/javascript');
        library = await import(modules);
        library.GlobalWorkerOptions.workerSrc = workerUrl;
        // Local files have an opaque origin. Use PDF.js's supported in-process worker
        // there so a browser's module-worker policy cannot strand the loading task.
        if (location.protocol === 'file:') await import(workerUrl);
        const dirs = { cMapUrl: 'cmaps', standardFontDataUrl: 'standard_fonts', wasmUrl: 'wasm' };
        class LocalBinaryData {
          async fetch({ kind, filename }) {
            const item = runtime.resources[dirs[kind] + '/' + filename];
            if (!item) throw Error('Missing embedded PDF resource: ' + filename);
            return bytes(item);
          }
        }
        const loading = library.getDocument({
          data: bytes(payload.pdf),
          BinaryDataFactory: LocalBinaryData,
          cMapUrl: 'cmaps/',
          standardFontDataUrl: 'standard_fonts/',
          wasmUrl: 'wasm/',
          useWorkerFetch: false,
          isEvalSupported: false,
          useSystemFonts: true,
          cMapPacked: true,
          verbosity: 0,
        });
        return loading.promise;
      })();
    return opening;
  }
  async function renderImage(region, width, signal) {
    const doc = await open();
    const page = await doc.getPage(region.page);
    if (signal.aborted) return null;
    const viewport = page.getViewport({ scale: 1 });
    const [left, top, right, bottom] = region.box;
    const cropWidth = (right - left) * viewport.width;
    const cropHeight = (bottom - top) * viewport.height;
    const scale = Math.min(
      (width * Math.max(2, window.devicePixelRatio || 1)) / cropWidth,
      6400 / cropWidth,
      6400 / cropHeight,
      Math.sqrt(12000000 / (cropWidth * cropHeight)),
    );
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.floor(cropWidth * scale));
    canvas.height = Math.max(1, Math.floor(cropHeight * scale));
    const task = page.render({
      canvas,
      viewport,
      transform: [scale, 0, 0, scale, -left * viewport.width * scale, -top * viewport.height * scale],
    });
    const cancel = () => task.cancel();
    signal.addEventListener('abort', cancel, { once: true });
    try {
      await task.promise;
      return canvas;
    } finally {
      signal.removeEventListener('abort', cancel);
      if (signal.aborted) canvas.width = canvas.height = 0;
    }
  }
  function paint(sheet, job) {
    const source = job.raw || (job.preview?.complete && job.preview.naturalWidth ? job.preview : null);
    const plan = job.plan;
    if (!source || (job.painted === source && job.revision === plan.revision)) return;
    const ratio = Math.min(
      Math.max(2, window.devicePixelRatio || 1),
      2.5,
      3600 / plan.width,
      10000 / plan.height,
      Math.sqrt(16000000 / (plan.width * plan.height)),
    );
    const canvas = (job.canvas ||= document.createElement('canvas'));
    const cw = Math.ceil(plan.width * ratio),
      ch = Math.ceil(plan.height * ratio);
    if (canvas.width !== cw || canvas.height !== ch) {
      canvas.width = cw;
      canvas.height = ch;
    }
    const ctx = canvas.getContext('2d', { alpha: false });
    ctx.setTransform(cw / plan.width, 0, 0, ch / plan.height, 0, 0);
    ctx.fillStyle = 'white';
    ctx.fillRect(0, 0, plan.width, plan.height);
    const sw = source.naturalWidth || source.width,
      sh = source.naturalHeight || source.height;
    for (const t of plan.tiles) {
      const sx = t.left * sw,
        sy = t.from * sh,
        dx = t.left * plan.paperWidth - plan.cropX;
      ctx.drawImage(
        source,
        sx,
        sy,
        (t.right - t.left) * sw,
        (t.to - t.from) * sh,
        dx,
        t.top,
        (t.right - t.left) * plan.paperWidth,
        (t.to - t.from) * plan.paperHeight,
      );
    }
    canvas.setAttribute('aria-hidden', 'true');
    if (canvas.parentNode !== sheet) sheet.prepend(canvas);
    job.painted = source;
    job.revision = plan.revision;
  }
  function sizeLayer(layer, plan, rotation = 0) {
    const sideways = rotation === 90 || rotation === 270;
    const x = rotation === 90 || rotation === 180 ? plan.paperWidth : 0;
    const y = rotation === 180 || rotation === 270 ? plan.paperHeight : 0;
    Object.assign(layer.style, {
      inset: 'auto',
      left: -plan.cropX + 'px',
      top: '0px',
      width: (sideways ? plan.paperHeight : plan.paperWidth) + 'px',
      height: (sideways ? plan.paperWidth : plan.paperHeight) + 'px',
      transformOrigin: '0 0',
      transform: rotation ? 'translate(' + x + 'px,' + y + 'px) rotate(' + rotation + 'deg)' : 'none',
    });
  }
  function alignOverlays(job) {
    const plan = job.plan;
    if (job.layer) sizeLayer(job.layer, plan, job.rotation);
    if (job.links) sizeLayer(job.links, plan);
    for (const { element, x, y, rotation } of job.overlays) {
      const shift = plan.point(x, y).y - y * plan.paperHeight;
      if (rotation === 90 || rotation === 270)
        element.style.translate = (rotation === 90 ? shift : -shift) + 'px 0';
      else element.style.translate = '0 ' + (rotation === 180 ? -shift : shift) + 'px';
    }
  }
  function release(sheet) {
    const job = jobs.get(sheet);
    if (!job) return;
    jobs.delete(sheet);
    job.task?.cancel();
    job.text?.cancel();
    if (job.preview) job.preview.onload = null;
    if (job.raw) job.raw.width = job.raw.height = 0;
    job.canvas?.remove();
    if (job.canvas) job.canvas.width = job.canvas.height = 0;
    job.layer?.remove();
    job.links?.remove();
    sheet.classList.remove('pr-rendered');
  }
  async function linkLayer(doc, page, viewport, sheet, job, valid) {
    const annotations = await page.getAnnotations({ intent: 'display' });
    if (!valid()) return;
    const layer = document.createElement('div');
    layer.className = 'pr-pdf-links';
    job.links = layer;
    for (const a of annotations) {
      if (a.subtype !== 'Link' || !a.dest || !a.rect) continue;
      const [x0, y0, x1, y1] = viewport.convertToViewportRectangle(a.rect);
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'pr-pdf-link';
      button.title = button.ariaLabel = '跳转到 PDF 引用位置';
      Object.assign(button.style, {
        left: (Math.min(x0, x1) / viewport.width) * 100 + '%',
        top: (Math.min(y0, y1) / viewport.height) * 100 + '%',
        width: (Math.abs(x1 - x0) / viewport.width) * 100 + '%',
        height: (Math.abs(y1 - y0) / viewport.height) * 100 + '%',
      });
      button.addEventListener('click', async (event) => {
        event.stopPropagation();
        const origin = capture();
        try {
          const dest = typeof a.dest === 'string' ? await doc.getDestination(a.dest) : a.dest;
          if (!Array.isArray(dest) || !valid()) return;
          const index = Number.isInteger(dest[0]) ? dest[0] : await doc.getPageIndex(dest[0]);
          const target = await doc.getPage(index + 1),
            v = target.getViewport({ scale: 1 });
          let x = v.viewBox[0],
            y = v.viewBox[3];
          if (dest[1]?.name === 'XYZ') {
            x = dest[2] ?? x;
            y = dest[3] ?? y;
          } else if (['FitH', 'FitBH'].includes(dest[1]?.name)) y = dest[2] ?? y;
          else if (['FitV', 'FitBV'].includes(dest[1]?.name)) x = dest[2] ?? x;
          else if (dest[1]?.name === 'FitR') {
            x = dest[2];
            y = dest[5];
          }
          const point = v.convertToViewportPoint(x, y);
          if (valid()) follow(index, point[0] / v.width, point[1] / v.height, origin);
        } catch {
          status('未能解析此 PDF 引用的位置。');
        }
      });
      job.overlays.push({
        element: button,
        x: (x0 + x1) / 2 / viewport.width,
        y: (y0 + y1) / 2 / viewport.height,
      });
      layer.append(button);
    }
    sheet.append(layer);
    alignOverlays(job);
  }
  function show(sheet) {
    if (jobs.has(sheet) || !pane.clientWidth) return;
    const plan = groups[Number(sheet.dataset.page) - 1].plan;
    if (!plan.width) return;
    const job = { plan, sourceWidth: plan.paperWidth, overlays: [] };
    jobs.set(sheet, job);
    const valid = () => jobs.get(sheet) === job;
    const preview = document.querySelector('main img[data-key="page' + sheet.dataset.page + '"]');
    if (preview) {
      job.preview = new Image();
      job.preview.onload = () => {
        if (valid() && !job.raw) paint(sheet, job);
      };
      job.preview.src = preview.src;
    }
    (async () => {
      const doc = await open();
      if (!valid()) return;
      const page = await doc.getPage(Number(sheet.dataset.page));
      if (!valid()) return;
      const viewport = page.getViewport({
        scale: plan.paperWidth / page.getViewport({ scale: 1 }).width,
      });
      job.rotation = viewport.rotation;
      const pixelRatio = Math.min(
        Math.max(2, window.devicePixelRatio || 1),
        2.5,
        3200 / viewport.width,
        8192 / viewport.height,
        Math.sqrt(12000000 / (viewport.width * viewport.height)),
      );
      const canvas = document.createElement('canvas');
      canvas.width = Math.ceil(viewport.width * pixelRatio);
      canvas.height = Math.ceil(viewport.height * pixelRatio);
      canvas.setAttribute('aria-hidden', 'true');
      job.task = page.render({ canvas, viewport, transform: [pixelRatio, 0, 0, pixelRatio, 0, 0] });
      await job.task.promise;
      if (!valid()) return;
      job.raw = canvas;
      paint(sheet, job);
      sheet.classList.add('pr-rendered');
      const layer = document.createElement('div');
      job.layer = layer;
      layer.className = 'pr-text-layer';
      layer.setAttribute('aria-label', '可选取的原文');
      layer.style.visibility = 'hidden';
      sizeLayer(layer, plan, job.rotation);
      layer.style.setProperty('--total-scale-factor', viewport.scale);
      sheet.append(layer);
      job.text = new library.TextLayer({
        textContentSource: page.streamTextContent(),
        container: layer,
        viewport,
      });
      await Promise.all([job.text.render(), linkLayer(doc, page, viewport, sheet, job, valid)]);
      if (!valid()) return;
      sizeLayer(layer, plan, job.rotation);
      const plane = layer.getBoundingClientRect();
      for (const span of layer.querySelectorAll('span:not(.markedContent)')) {
        const rect = span.getBoundingClientRect();
        if (rect.width || rect.height)
          job.overlays.push({
            element: span,
            rotation: job.rotation,
            x: (rect.left + rect.width / 2 - plane.left) / plane.width,
            y: (rect.top + rect.height / 2 - plane.top) / plane.height,
          });
      }
      alignOverlays(job);
      layer.style.visibility = '';
    })().catch((error) => {
      if (!valid() || error.name === 'RenderingCancelledException' || error.name === 'AbortException')
        return;
      if (!job.canvas || !sheet.classList.contains('pr-rendered')) {
        const hasPreview = !!preview;
        status(
          hasPreview
            ? '此页正在使用已内嵌的 PDF 原页图，可点“打开 PDF”查看原文件。'
            : '此浏览器未能渲染原页，可点“打开 PDF”查看原文件。',
        );
      }
    });
  }
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          visible.add(entry.target);
          show(entry.target);
        } else {
          visible.delete(entry.target);
          release(entry.target);
        }
      }
    },
    { root: pane, rootMargin: '450px 0px' },
  );
  return {
    original,
    renderImage,
    observe(sheets) {
      for (const sheet of sheets) observer.observe(sheet);
    },
    refresh() {
      for (const sheet of visible) {
        const job = jobs.get(sheet);
        if (!job || Math.abs(job.sourceWidth - job.plan.paperWidth) > 0.4) {
          release(sheet);
          show(sheet);
        } else if (job.revision !== job.plan.revision) {
          paint(sheet, job);
          alignOverlays(job);
        }
      }
    },
  };
}
