/**
 * What is printed on a photographed or rendered page, freed from the paper: how much ink lies on each point (0..255).
 * The paper's brightness is taken from the neighbourhood, so shadows and creases disappear; the table around it stays empty.
 */
export function inkOf(rgba: Uint8ClampedArray, width: number, height: number): Uint8ClampedArray {
  const cell = Math.max(6, Math.round(width / 110)); // wider than a note head
  const cols = Math.ceil(width / cell), rows = Math.ceil(height / cell);
  const gray = new Uint8ClampedArray(width * height);
  const bright = new Float32Array(cols * rows);
  for (let y = 0, i = 0; y < height; y++) {
    const row = Math.floor(y / cell) * cols;
    for (let x = 0; x < width; x++, i++) {
      const g = 0.299 * rgba[i * 4] + 0.587 * rgba[i * 4 + 1] + 0.114 * rgba[i * 4 + 2];
      gray[i] = g;
      const c = row + Math.floor(x / cell);
      if (g > bright[c]) bright[c] = g;
    }
  }
  const around = (source: Float32Array, take: (values: number[]) => number) => {
    const out = new Float32Array(source.length);
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
      const values: number[] = [];
      for (let y = Math.max(0, r - 1); y <= Math.min(rows - 1, r + 1); y++) for (let x = Math.max(0, c - 1); x <= Math.min(cols - 1, c + 1); x++) values.push(source[y * cols + x]);
      out[r * cols + c] = take(values);
    }
    return out;
  };
  // The brightest nearby is the paper (a beam or a stain may fill a whole cell); then evened out.
  const paper = around(around(bright, (v) => Math.max(...v)), (v) => v.reduce((a, b) => a + b, 0) / v.length);
  const ink = new Uint8ClampedArray(width * height);
  for (let y = 0, i = 0; y < height; y++) {
    const fy = Math.min(rows - 1, Math.max(0, (y + 0.5) / cell - 0.5)), r = Math.floor(fy), r2 = Math.min(rows - 1, r + 1), v = fy - r;
    for (let x = 0; x < width; x++, i++) {
      const fx = Math.min(cols - 1, Math.max(0, (x + 0.5) / cell - 0.5)), c = Math.floor(fx), c2 = Math.min(cols - 1, c + 1), u = fx - c;
      const p = (paper[r * cols + c] * (1 - u) + paper[r * cols + c2] * u) * (1 - v) + (paper[r2 * cols + c] * (1 - u) + paper[r2 * cols + c2] * u) * v;
      if (p < 70) continue;
      const dark = (p - gray[i]) / p;
      const t = Math.min(1, Math.max(0, (dark - 0.16) / 0.32));
      ink[i] = 255 * t * t * (3 - 2 * t);
    }
  }
  // Beside the paper: solid dark and reaching in from the picture's edge. A thick pen stroke on the sheet is none of it.
  const sheet = [...bright].sort((a, b) => a - b)[Math.floor(bright.length * 0.85)], solid = new Float32Array(cols * rows);
  for (let y = 0, i = 0; y < height; y++) for (let x = 0; x < width; x++, i++) solid[Math.floor(y / cell) * cols + Math.floor(x / cell)] += ink[i] / 255 / (cell * cell);
  const dark = around(solid, (v) => v.reduce((a, b) => a + b, 0) / v.length);
  let table = new Float32Array(cols * rows);
  const open: number[] = [], enter = (c: number) => { if (!table[c] && bright[c] < 0.62 * sheet && (dark[c] > 0.5 || paper[c] < 0.62 * sheet)) { table[c] = 1; open.push(c); } };
  for (let c = 0; c < cols; c++) { enter(c); enter((rows - 1) * cols + c); }
  for (let r = 0; r < rows; r++) { enter(r * cols); enter(r * cols + cols - 1); }
  for (let c = open.pop(); c !== undefined; c = open.pop()) {
    if (c % cols) enter(c - 1);
    if (c % cols < cols - 1) enter(c + 1);
    if (c >= cols) enter(c - cols);
    if (c < (rows - 1) * cols) enter(c + cols);
  }
  for (let n = 0; n < 2; n++) table = around(table, (v) => Math.max(...v));
  for (let y = 0, i = 0; y < height; y++) for (let x = 0; x < width; x++, i++) if (table[Math.floor(y / cell) * cols + Math.floor(x / cell)]) ink[i] = 0;
  return ink;
}
