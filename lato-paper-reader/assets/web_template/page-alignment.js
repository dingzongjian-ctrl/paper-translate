// Map the printed page to two equal-height sheets. Each tile is an unscaled crop of the
// same PDF viewport. Different tiles may receive different amounts of white space.
function pageAlignment(page, nodes) {
  const { bands, gutter, ink, columns } = page.alignment;
  const zones = bands.map((band) =>
    band.map((cuts, column) =>
      cuts.slice(0, -1).map((from, j) => ({
        from,
        to: cuts[j + 1],
        left: band.length === 2 && column === 1 ? gutter : 0,
        right: band.length === 2 && column === 0 ? gutter : 1,
        nodes: [],
        top: 0,
      })),
    ),
  );
  const tiles = zones.flat(2);
  function tileAt(x, y) {
    return (
      tiles.find(
        (t) => x >= t.left && (x < t.right || t.right === 1) && y >= t.from && (y < t.to || t.to === 1),
      ) || tiles[0]
    );
  }
  for (const node of nodes) {
    const { box, lane } = node.item;
    const x = lane === 'left' ? gutter / 2 : lane === 'right' ? (1 + gutter) / 2 : (box[0] + box[2]) / 2;
    const tile = tileAt(x, box[1]);
    tile.nodes.push(node);
  }
  const plan = {
    tiles,
    width: 0,
    height: 0,
    paperWidth: 0,
    paperHeight: 0,
    cropX: 0,
    scale: 1,
    revision: 0,
  };
  function size(width, limit) {
    // Remove only blank lateral margins when magnifying, retaining every printed mark.
    const scale = Math.min(limit, Math.max(1, 0.966 / Math.max(0.01, ink[1] - ink[0])));
    const trim = 1 - 1 / scale,
      margin = 0.017 / scale;
    const minCrop = Math.max(0, ink[1] + margin - 1 / scale);
    const maxCrop = Math.min(trim, ink[0] - margin);
    const crop =
      scale === 1 ? 0 : clamp(trim / 2, Math.min(minCrop, maxCrop), Math.max(minCrop, maxCrop));
    plan.width = width;
    plan.scale = scale;
    plan.paperWidth = width * scale;
    plan.paperHeight = (plan.paperWidth * page.h) / page.w;
    plan.cropX = clamp(crop, 0, trim) * plan.paperWidth;
    for (const node of nodes) {
      const item = node.item;
      let [x, r] = columns[item.lane];
      if (item.kind === 'figure' && item.quality === 'rect') [x, , r] = item.box;
      const a = clamp(x * plan.paperWidth - plan.cropX, 0, width - 1);
      const b = clamp(r * plan.paperWidth - plan.cropX, a + 1, width);
      node.el.style.left = a + 'px';
      node.el.style.width = b - a + 'px';
    }
  }
  function place() {
    const bottom = { left: 0, right: 0 };
    const spacing = clamp(plan.width * 0.006, 3, 9);
    let y = 0;
    for (const zone of zones) {
      const ends = zone.map((column) => {
        let cursor = y;
        for (const tile of column) {
          const natural = (n) => (n.item.box[1] - tile.from) * plan.paperHeight;
          const floor = (n) =>
            Math.max(
              n.item.lane === 'right' ? 0 : bottom.left,
              n.item.lane === 'left' ? 0 : bottom.right,
            );
          // Delay the intact strip just enough to clear the preceding translation.
          tile.top = tile.nodes.reduce((start, n) => Math.max(start, floor(n) - natural(n)), cursor);
          for (const n of tile.nodes) {
            n.top = Math.max(tile.top + natural(n), floor(n));
            n.el.style.top = n.top + 'px';
            const end = n.top + n.height + spacing;
            if (n.item.lane !== 'right') bottom.left = end;
            if (n.item.lane !== 'left') bottom.right = end;
          }
          cursor = tile.top + (tile.to - tile.from) * plan.paperHeight;
        }
        return cursor;
      });
      y = Math.max(...ends);
    }
    plan.height = Math.ceil(Math.max(y, Math.max(bottom.left, bottom.right) + plan.paperHeight * 0.034));
    // ResizeObserver can run again without changing the geometry. Repaint only on a real change.
    const signature = [
      plan.width,
      plan.paperWidth,
      plan.cropX,
      plan.height,
      ...tiles.map((t) => t.top),
    ].join('/');
    if (signature !== plan.signature) {
      plan.signature = signature;
      plan.revision++;
    }
  }
  function point(x, y) {
    const t = tileAt(clamp(x, 0, 1), clamp(y, 0, 1));
    return { x: x * plan.paperWidth - plan.cropX, y: t.top + (y - t.from) * plan.paperHeight };
  }
  function originalPoint(x, y) {
    const sourceX = (x + plan.cropX) / plan.paperWidth;
    const tile = tiles.find(
      (t) =>
        sourceX >= t.left &&
        (sourceX < t.right || t.right === 1) &&
        y >= t.top &&
        y <= t.top + (t.to - t.from) * plan.paperHeight,
    );
    return tile ? { x: sourceX, y: tile.from + (y - tile.top) / plan.paperHeight } : null;
  }
  function rectangles(box) {
    const result = [];
    for (const tile of tiles) {
      const x = Math.max(box[0], tile.left),
        r = Math.min(box[2], tile.right);
      const y = Math.max(box[1], tile.from),
        b = Math.min(box[3], tile.to);
      if (x >= r || y >= b) continue;
      result.push([
        x * plan.paperWidth - plan.cropX,
        tile.top + (y - tile.from) * plan.paperHeight,
        (r - x) * plan.paperWidth,
        (b - y) * plan.paperHeight,
      ]);
    }
    return result;
  }
  return Object.assign(plan, { size, place, point, originalPoint, rectangles });
}
