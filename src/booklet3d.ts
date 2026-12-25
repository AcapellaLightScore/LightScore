// A booklet as a thing in space (D71): sheets of paper with a thickness, that bend as they turn, under one
// lamp from the upper left, with soft shadow on what lies beneath. Drawn with WebGL on one canvas over
// the page. Two things are not drawn here but left open: the pages with the player on them, which is
// the page itself, lying beneath and moved to the same place (`right`, `left`); the canvas only lays
// light and shade over it. So a booklet that lies open and flat before the eye changes nothing there.
// Lengths are CSS px at the size where the open pages are the screen; x from the fold, y down, z up.
import { readTheme, type ThemeSnapshot } from './design-system/theme';

/** How far the eye is from the screen, in its longer sides. */
const EYE = 1.7;
const COLUMNS = 22;
const CORNER = 5;
const NODES = COLUMNS + CORNER + 1;
const FLOATS = 11;
/** How thick a leaf is, of its width (the cover twice that). */
const LEAF = 0.003;
/** What a surface is made of (`kind` in the shader). */
const COVER = 0;
const PAPER = 1;
const PLAYER = 2;
const BLOCK = 3;
const RIM = 4;
const CARD = 5;

export interface BookletShape {
  /** The screen. */
  screen: { w: number; h: number };
  page: { w: number; h: number };
  /** Where the player stands on the right page; on a double page it runs over the fold to the left one. */
  print: { x: number; y: number; w: number; h: number };
  double: boolean;
  /** Sheets that turn: the cover, and the leaves that come along with it. */
  sheets: number;
  /** How thick what lies beneath them is. */
  thickness: number;
}

export interface BookletPose {
  /** Its middle on the screen, and which point across the open booklet that is. */
  x: number;
  y: number;
  middle: number;
  size: number;
  /** Radians, as CSS turns things. */
  turn: [x: number, y: number, z: number];
  /** For each sheet: 0 closed .. 1 turned over; and how much it bends meanwhile. */
  sheets: { turned: number; bend: number }[];
  /** The height over the cloth (px on the screen), and how dark it is around. */
  height: number;
  dusk: number;
  /** 0: a booklet; 1: the pages are the screen, with no fold and no edge left. */
  flat: number;
}

const VERTEX = `#version 300 es
in vec3 at; in vec3 normal; in vec2 on; in vec2 light; in float kind;
uniform mat4 view; uniform mat3 turned; uniform vec3 screen;
out vec3 n; out vec2 p; out vec2 l; flat out int k;
void main() {
  vec4 q = view * vec4(at, 1.);
  gl_Position = vec4(2. * q.x / screen.x - q.w, q.w - 2. * q.y / screen.y, -q.z / screen.z, q.w);
  n = turned * normal; p = on; l = light; k = int(kind + .5);
}`;
// `p`: px on the sheet (on the block's sides: along it, and down through its leaves 0..1).
const FRAGMENT = `#version 300 es
precision highp float;
in vec3 n; in vec2 p; in vec2 l; flat in int k;
uniform sampler2D cover; uniform sampler2D paper;
uniform vec2 page; uniform vec4 print; uniform float seam, soft, fold, grain, leaves;
uniform vec3 leaf, leafInner, leafGap, lamp, shade;
out vec4 o;
const vec3 LAMP = normalize(vec3(-.5, -.62, .78));
const vec3 ROOM = normalize(vec3(.8, .1, .6)); // the lit page opposite, and the room
void main() {
  vec3 m = normalize(n);
  float toLamp = dot(m, LAMP) / LAMP.z;
  float lit = .4 * (.5 + .5 * l.x) + .4 * l.y * max(toLamp, 0.) + .2 * max(dot(m, ROOM), 0.) / ROOM.z * (.4 + .6 * l.x);
  // Its sheen: smooth card catches the lamp where it bends toward it (none when it lies flat).
  float gleam = max(pow(max(dot(m, normalize(LAMP + vec3(0, 0, 1))), 0.), 22.) - pow(normalize(LAMP + vec3(0, 0, 1)).z, 22.), 0.) * l.y;
  if (k == ${BLOCK}) {
    float at = p.y * leaves, wide = fwidth(at);
    float line = smoothstep(.0, .22 + wide, abs(fract(at) - .5) * 2. - .02);
    vec3 c = mix(leafGap, mix(leaf, leafInner, step(.5, fract(floor(at) * .5 + .01))), mix(1. - line, .62, smoothstep(.35, .9, wide)));
    o = vec4(c * (.42 + .75 * lit) * (1. - .35 * p.y), 1.);
    return;
  }
  if (k == ${RIM}) { o = vec4(leaf * (.35 + .8 * lit), 1.); return; }
  if (k == ${COVER}) {
    vec3 c = texture(cover, p / page).rgb;
    // (What shines on the cover shines by itself.)
    float own = smoothstep(.45, .95, max(c.r, max(c.g, c.b))) * .55;
    o = vec4(c * mix(lit, max(lit, 1.), own) + lamp * gleam * .05, 1.);
    return;
  }
  // The fold: where the pages go down into it.
  float gutter = 1. - fold * (.62 * exp(-p.x / (page.x * .018)) + .2 * exp(-p.x / (page.x * .09)));
  lit *= gutter;
  // From behind, the lamp shines through a single leaf, warm, and shows what the paper is made of.
  vec3 fibre = texture(paper, p / grain).rgb;
  float through = k != ${CARD} ? smoothstep(0., .8, -toLamp) * l.y * (1.35 - .7 * p.y / page.y) : 0.;
  vec3 c = fibre * lit + lamp * gleam * .06 + lamp * lamp * fibre * through * 2.;
  if (k == ${PLAYER}) {
    vec2 in0 = p - print.xy, in1 = print.xy + print.zw - p;
    float edge = min(min(mix(in0.x, 1e5, seam), in1.x), min(in0.y, in1.y));
    float bare = 1. - smoothstep(0., soft, edge);
    float dark = clamp(1. - lit, 0., 1.), more = clamp(lit - 1., 0., 1.) * .12 + gleam * .06 + through * .07;
    vec4 over = vec4(shade * dark + lamp * more, dark);
    o = mix(over, vec4(c, 1.), bare);
    return;
  }
  o = vec4(c, 1.);
}`;
// Around it: the dusk over the repertoire, and the booklet's shadow on the cloth.
const GROUND_VERTEX = `#version 300 es
in vec2 at; void main() { gl_Position = vec4(at, 0., 1.); }`;
const GROUND = `#version 300 es
precision highp float;
uniform vec3 screen; uniform vec4 box; uniform vec4 fall; uniform float dusk, tilt, scale; uniform vec3 shade;
out vec4 o;
float along(float x, float half_, float blur) { vec2 e = 1.5 * vec2(x + half_, x - half_) / blur; e = e / sqrt(1. + e * e); return .5 * (e.x - e.y); }
float under(vec2 p, vec2 off, float blur) { vec2 q = p - box.xy - off; float c = cos(tilt), s = sin(tilt); q = vec2(c * q.x + s * q.y, c * q.y - s * q.x); return along(q.x, box.z, blur) * along(q.y, box.w, blur); }
void main() {
  vec2 p = vec2(gl_FragCoord.x, screen.y * scale - gl_FragCoord.y) / scale;
  float a = (1. - dusk) * (1. - .62 * under(p, fall.xy, fall.z)) * (1. - fall.w * under(p, vec2(1., 2.), 4.));
  o = vec4(shade * (1. - a), 1. - a);
}`;

type Uniforms = Record<string, WebGLUniformLocation>;

function program(gl: WebGL2RenderingContext, vertex: string, fragment: string, inputs: string[]): { program: WebGLProgram; at: Uniforms } {
  const made = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]] as const) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(made, shader);
  }
  inputs.forEach((name, i) => gl.bindAttribLocation(made, i, name));
  gl.linkProgram(made);
  if (!gl.getProgramParameter(made, gl.LINK_STATUS)) throw new Error(`booklet: ${gl.getProgramInfoLog(made)} ${gl.getAttachedShaders(made)?.map((s) => gl.getShaderInfoLog(s))}`);
  const at: Uniforms = {};
  for (let i = 0; i < gl.getProgramParameter(made, gl.ACTIVE_UNIFORMS); i++) {
    const { name } = gl.getActiveUniform(made, i)!;
    at[name] = gl.getUniformLocation(made, name)!;
  }
  return { program: made, at };
}

/** The drawing tools, made once: they are the slow part, and a page may have only so many. */
export class BookletPress {
  readonly canvas: HTMLCanvasElement;
  private readonly gl: WebGL2RenderingContext;
  private readonly sheet;
  private readonly ground;
  private readonly corners = new Float32Array(FLOATS * 24000);
  private count = 0;
  private readonly buffer: WebGLBuffer;
  private readonly screenful: WebGLBuffer;
  private readonly pictures: { of: HTMLCanvasElement; texture: WebGLTexture }[] = [];
  private shape!: BookletShape;
  private scale = 1;
  /** Along a sheet, from the fold to its edge: how far, and how much its rounded corner takes off. */
  private readonly way = new Float32Array(NODES);
  private readonly inset = new Float32Array(NODES);
  private readonly turning: Curve[] = [];
  private readonly lying = new Curve();

  /** Null where the browser cannot draw it. */
  static make(canvas: HTMLCanvasElement): BookletPress | null {
    try {
      const gl = canvas.getContext('webgl2', { alpha: true, antialias: true, depth: true, premultipliedAlpha: true, powerPreference: 'high-performance' });
      return gl && new BookletPress(canvas, gl);
    } catch (err) {
      console.warn(err);
      return null;
    }
  }

  private constructor(canvas: HTMLCanvasElement, gl: WebGL2RenderingContext) {
    this.canvas = canvas;
    this.gl = gl;
    this.sheet = program(gl, VERTEX, FRAGMENT, ['at', 'normal', 'on', 'light', 'kind']);
    this.ground = program(gl, GROUND_VERTEX, GROUND, ['at']);
    this.buffer = gl.createBuffer();
    this.screenful = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.screenful);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer);
    gl.bufferData(gl.ARRAY_BUFFER, this.corners.byteLength, gl.DYNAMIC_DRAW);
    gl.depthFunc(gl.LEQUAL);
  }

  get lost() {
    return this.gl.isContextLost();
  }

  /** Another booklet: its shape, its cover, and the paper of its pages (a tile, repeating every `grain` px). */
  lay(shape: BookletShape, cover: HTMLCanvasElement, paper: HTMLCanvasElement, grain: number, scale: number) {
    const { gl } = this;
    this.shape = shape;
    this.scale = scale;
    this.canvas.width = Math.round(shape.screen.w * scale);
    this.canvas.height = Math.round(shape.screen.h * scale);
    const { w } = shape.page;
    const radius = w * 0.014;
    for (let i = 0; i < NODES; i++) {
      const round = Math.max(0, i - COLUMNS) / CORNER;
      this.way[i] = i <= COLUMNS ? ((w - radius) * i) / COLUMNS : w - radius + radius * Math.sin((round * Math.PI) / 2);
      this.inset[i] = radius * (1 - Math.cos((round * Math.PI) / 2));
    }
    while (this.turning.length < shape.sheets) this.turning.push(new Curve());
    [cover, paper].forEach((picture, unit) => {
      if (this.pictures[unit]?.of === picture) return;
      gl.deleteTexture(this.pictures[unit]?.texture ?? null);
      const texture = gl.createTexture();
      this.pictures[unit] = { of: picture, texture };
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, picture);
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      const sharp = gl.getExtension('EXT_texture_filter_anisotropic');
      if (sharp) gl.texParameterf(gl.TEXTURE_2D, sharp.TEXTURE_MAX_ANISOTROPY_EXT, 8);
      if (unit === 0) for (const side of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, side, gl.CLAMP_TO_EDGE);
    });
    const theme = readTheme();
    const rgb = (role: Parameters<ThemeSnapshot['color']>[0]) => {
      const { r, g, b } = theme.color(role);
      return [r / 255, g / 255, b / 255];
    };
    const { at } = this.sheet;
    gl.useProgram(this.sheet.program);
    gl.uniform1i(at.cover, 0);
    gl.uniform1i(at.paper, 1);
    gl.uniform1f(at.grain, grain);
    gl.uniform2f(at.page, w, shape.page.h);
    gl.uniform4f(at.print, shape.print.x, shape.print.y, shape.print.w, shape.print.h);
    gl.uniform1f(at.seam, shape.double ? 1 : 0);
    gl.uniform1f(at.leaves, Math.round(shape.thickness / w / 0.0042));
    gl.uniform3fv(at.leaf, rgb('booklet-leaf'));
    gl.uniform3fv(at.leafInner, rgb('booklet-leaf-inner'));
    gl.uniform3fv(at.leafGap, rgb('booklet-leaf-gap'));
    gl.uniform3fv(at.lamp, rgb('booklet-lamp'));
    gl.uniform3fv(at.shade, rgb('booklet-dusk'));
    gl.useProgram(this.ground.program);
    gl.uniform3fv(this.ground.at.shade, rgb('booklet-dusk'));
    gl.uniform1f(this.ground.at.scale, scale);
  }

  /** Nothing moves: lets go of the picture's memory. */
  rest() {
    this.canvas.width = this.canvas.height = 1;
  }

  /** Draws it, and says where the player lies on its pages (`left`: null while that page is not to be seen). */
  draw(pose: BookletPose): { right: DOMMatrix; left: DOMMatrix | null } {
    const { gl, shape, turning, lying } = this;
    const { screen, page, print } = shape;
    const far = EYE * Math.max(screen.w, screen.h);
    const eye = new DOMMatrix();
    eye.m34 = -1 / far;
    const deg = 180 / Math.PI;
    const turned = new DOMMatrix().rotate(pose.turn[0] * deg, 0, 0).multiply(new DOMMatrix().rotate(0, pose.turn[1] * deg, 0));
    const rolled = new DOMMatrix().rotate(0, 0, pose.turn[2] * deg).multiply(turned);
    const view = new DOMMatrix()
      .translate(screen.w / 2, screen.h / 2)
      .multiply(eye)
      .translate(pose.x - screen.w / 2, pose.y - screen.h / 2)
      .multiply(rolled)
      .scale(pose.size, pose.size, pose.size)
      .translate(-pose.middle, -page.h / 2);

    // The sheets, one over the other: the first is the cover.
    const { sheets } = shape;
    // (Closed, they lie close: a slit between them would flicker like a seam.)
    const gap = page.w * LEAF * (1 - pose.flat);
    for (let i = 0; i < sheets; i++) {
      const { turned: t, bend } = pose.sheets[i];
      turning[i].bend(this.way, t, bend, gap * ((sheets - i - 0.5) * (1 - t) + (i + 1) * t));
    }
    lying.bend(this.way, 0, 0, 0);

    this.count = 0;
    const lamp = rolled.inverse().transformPoint(new DOMPoint(-0.5, -0.62, 0.78));
    this.block();
    for (let i = 0; i < sheets; i++) this.rim(turning[i], page.w * (i === 0 ? 2 * LEAF : LEAF), pose.size);
    const edges = this.count;
    for (let i = 0; i < sheets; i++) {
      const above = turning[i - 1];
      const below = turning[i + 1] ?? lying;
      const last = i === sheets - 1;
      this.surface(turning[i], 1, above, below, i === 0 ? COVER : PAPER, lamp);
      this.surface(turning[i], -1, below, above, i === 0 ? CARD : last && shape.double ? PLAYER : PAPER, lamp);
    }
    this.surface(lying, 1, turning[sheets - 1], undefined, PLAYER, lamp);

    gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    gl.clear(gl.DEPTH_BUFFER_BIT);
    this.drawGround(pose, view);
    gl.enable(gl.DEPTH_TEST);
    gl.useProgram(this.sheet.program);
    const { at } = this.sheet;
    gl.uniformMatrix4fv(at.view, false, view.toFloat32Array());
    const r = rolled;
    gl.uniformMatrix3fv(at.turned, false, [r.m11, r.m12, r.m13, r.m21, r.m22, r.m23, r.m31, r.m32, r.m33]);
    gl.uniform3f(at.screen, screen.w, screen.h, far * 1.5);
    gl.uniform1f(at.fold, 1 - pose.flat);
    gl.uniform1f(at.soft, 0.001 + 12 * (1 - pose.flat));
    gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.corners, 0, this.count * FLOATS);
    let from = 0;
    [3, 3, 2, 2, 1].forEach((size, i) => {
      gl.enableVertexAttribArray(i);
      gl.vertexAttribPointer(i, size, gl.FLOAT, false, FLOATS * 4, from * 4);
      from += size;
    });
    // The two sides of a sheet lie in one place: only the one toward the eye is drawn.
    gl.disable(gl.CULL_FACE);
    gl.drawArrays(gl.TRIANGLES, 0, edges);
    gl.enable(gl.CULL_FACE);
    gl.drawArrays(gl.TRIANGLES, edges, this.count - edges);
    gl.disable(gl.CULL_FACE);

    // The player on the right page, and what of it lies on the last sheet, which is nearly flat by the time one sees it.
    const right = view.translate(shape.double ? -screen.w / 2 : print.x, print.y);
    let left: DOMMatrix | null = null;
    const last = turning[sheets - 1];
    if (shape.double) {
      const [x, z] = last.at(this.way, print.w);
      if (x < 0) {
        left = view
          .translate(0, print.y, last.z[0])
          .rotate(0, Math.atan2(z - last.z[0], -x) * deg, 0)
          .scale(Math.hypot(x, z - last.z[0]) / print.w, 1, 1)
          .translate(-screen.w / 2, 0);
      }
    }
    return { right, left };
  }

  private drawGround(pose: BookletPose, view: DOMMatrix) {
    const { gl, shape } = this;
    const { at } = this.ground;
    let reach = 0;
    for (let i = 0; i < shape.sheets; i++) reach = Math.max(reach, -this.turning[i].x[NODES - 1]);
    const a = view.transformPoint(new DOMPoint(-reach, shape.page.h / 2, 0));
    const b = view.transformPoint(new DOMPoint(shape.page.w, shape.page.h / 2, 0));
    const x0 = a.x / a.w;
    const x1 = b.x / b.w;
    gl.disable(gl.DEPTH_TEST);
    gl.useProgram(this.ground.program);
    gl.uniform3f(at.screen, shape.screen.w, shape.screen.h, 1);
    gl.uniform4f(at.box, (x0 + x1) / 2, (a.y / a.w + b.y / b.w) / 2, Math.abs(x1 - x0) / 2, (pose.size * shape.page.h) / 2);
    const h = pose.height;
    gl.uniform4f(at.fall, 6 + h * 0.55, 10 + h * 0.95, 13 + h * 1.5, 0.85 / (1 + h * 0.4));
    gl.uniform1f(at.tilt, pose.turn[2]);
    gl.uniform1f(at.dusk, pose.dusk);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.screenful);
    for (let i = 1; i < 5; i++) gl.disableVertexAttribArray(i);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  private corner(x: number, y: number, z: number, nx: number, ny: number, nz: number, u: number, v: number, open: number, lit: number, kind: number) {
    const c = this.corners;
    let i = this.count++ * FLOATS;
    c[i++] = x; c[i++] = y; c[i++] = z;
    c[i++] = nx; c[i++] = ny; c[i++] = nz;
    c[i++] = u; c[i++] = v; c[i++] = open; c[i++] = lit; c[i] = kind;
  }

  /** One side of a sheet (`side` 1: the one that is on top while it is closed); `over`: the sheet that keeps the light off it. */
  private surface(sheet: Curve, side: 1 | -1, over: Curve | undefined, behind: Curve | undefined, kind: number, lamp: DOMPoint) {
    const { way, inset } = this;
    const h = this.shape.page.h;
    sheet.shade(side, over, behind, lamp);
    const { x, z, cos, sin, open, lit } = sheet;
    for (let i = 0; i < NODES - 1; i++) {
      const [a, b] = side > 0 ? [i, i + 1] : [i + 1, i];
      for (const [j, low] of [[a, 0], [a, 1], [b, 0], [b, 0], [a, 1], [b, 1]]) {
        const y = low ? h - inset[j] : inset[j];
        this.corner(x[j], y, z[j], -sin[j] * side, 0, cos[j] * side, way[j], y, open[j], lit[j], kind);
      }
    }
  }

  /** Its cut edge: what one sees of a sheet that stands on end. */
  private rim(sheet: Curve, thick: number, size: number) {
    const { way, inset } = this;
    const { x, z, cos, sin } = sheet;
    const h = this.shape.page.h;
    const t = Math.max(thick, 0.9 / size) / 2;
    const quad = (i: number, yi: number, j: number, yj: number, nx: number, ny: number, nz: number) => {
      for (const [k, y, s] of [[i, yi, 1], [i, yi, -1], [j, yj, 1], [j, yj, 1], [i, yi, -1], [j, yj, -1]]) this.corner(x[k] - sin[k] * t * s, y, z[k] + cos[k] * t * s, nx, ny, nz, way[k], y, 0.8, 0.8, RIM);
    };
    for (let i = 0; i < NODES - 1; i++) {
      quad(i, inset[i], i + 1, inset[i + 1], 0, -1, 0);
      quad(i, h - inset[i], i + 1, h - inset[i + 1], 0, 1, 0);
    }
    const e = NODES - 1;
    quad(e, inset[e], e, h - inset[e], cos[e], 0, sin[e]);
  }

  /** The leaves beneath, as one block: its sides, and its back at the fold. */
  private block() {
    const { way, inset } = this;
    const { page, thickness } = this.shape;
    const h = page.h;
    const wall = (x0: number, y0: number, x1: number, y1: number, along: number) => {
      const long = Math.hypot(x1 - x0, y1 - y0) || 1;
      const nx = (y1 - y0) / long;
      const ny = -(x1 - x0) / long;
      for (const [x, y, d] of [[x0, y0, 0], [x0, y0, 1], [x1, y1, 0], [x1, y1, 0], [x0, y0, 1], [x1, y1, 1]]) this.corner(x, y, -d * thickness, nx, ny, 0, along, d, 1 - 0.5 * d, 1, BLOCK);
    };
    for (let i = 0; i < NODES - 1; i++) {
      wall(way[i], inset[i], way[i + 1], inset[i + 1], way[i]);
      wall(way[i + 1], h - inset[i + 1], way[i], h - inset[i], way[i]);
    }
    wall(page.w, inset[NODES - 1], page.w, h - inset[NODES - 1], 0);
    // The fold, rounded: the cover's own paper goes around it.
    const steps = 5;
    for (let i = 0; i < steps; i++) {
      const [a, b] = [i, i + 1].map((k) => (k / steps) * Math.PI);
      const ring = (r: number, y: number) => this.corner((-Math.sin(r) * thickness) / 2, y, ((Math.cos(r) - 1) * thickness) / 2, -Math.sin(r), 0, Math.cos(r), page.w * 0.2, y, 1, 1, PAPER);
      ring(a, 0); ring(a, h); ring(b, 0); ring(b, 0); ring(a, h); ring(b, h);
    }
  }
}

/** A sheet from the side: where it runs from the fold to its edge, and the light that reaches it. */
class Curve {
  readonly x = new Float32Array(NODES);
  readonly z = new Float32Array(NODES);
  readonly cos = new Float32Array(NODES);
  readonly sin = new Float32Array(NODES);
  /** How much of the room it sees, and whether the lamp reaches it (0..1). */
  readonly open = new Float32Array(NODES);
  readonly lit = new Float32Array(NODES);

  /** `turned` 0..1; `bend`: how far its edge is ahead of its fold, in radians (behind: negative). */
  bend(way: Float32Array, turned: number, bend: number, height: number) {
    const length = way[NODES - 1];
    const at = (s: number) => Math.min(Math.max(turned * Math.PI + bend * (0.5 - (1 - s / length) ** 1.7), 0), Math.PI);
    let x = 0;
    let z = height;
    for (let i = 0; i < NODES; i++) {
      if (i) {
        const step = way[i] - way[i - 1];
        const a = at((way[i] + way[i - 1]) / 2);
        x += step * Math.cos(a);
        z += step * Math.sin(a);
      }
      const a = at(way[i]);
      this.x[i] = x;
      this.z[i] = z;
      this.cos[i] = Math.cos(a);
      this.sin[i] = Math.sin(a);
    }
  }

  /** Where it is, `s` along it. */
  at(way: Float32Array, s: number): [x: number, z: number] {
    let i = 1;
    while (i < NODES - 1 && way[i] < s) i++;
    const f = (s - way[i - 1]) / (way[i] - way[i - 1]);
    return [this.x[i - 1] + (this.x[i] - this.x[i - 1]) * f, this.z[i - 1] + (this.z[i] - this.z[i - 1]) * f];
  }

  /** How far up the sheet `over` one side hides the room, seen from node `i`: from the fold up to its edge (-1: nothing .. 1: all). */
  private horizon(i: number, side: 1 | -1, over: Curve | undefined): number {
    let horizon = -1;
    if (!over) return horizon;
    const tx = this.cos[i];
    const tz = this.sin[i];
    for (let j = 1; j < NODES; j += 2) {
      const dx = over.x[j] - this.x[i];
      const dz = over.z[j] - this.z[i];
      const long = Math.hypot(dx, dz);
      if (long && (dz * tx - dx * tz) * side > 0) horizon = Math.max(horizon, (dx * tx + dz * tz) / long);
    }
    return horizon;
  }

  /** The light on one side, which faces the sheet `over`; or, the lamp being on the other side of it, on that one (`behind`). */
  shade(side: 1 | -1, over: Curve | undefined, behind: Curve | undefined, lamp: DOMPoint) {
    const far = Math.hypot(lamp.x, lamp.z);
    for (let i = 0; i < NODES; i++) {
      const tx = this.cos[i];
      const tz = this.sin[i];
      const horizon = this.horizon(i, side, over);
      // (Paper throws light on paper: between two sheets it never gets as dark as the gap is narrow.)
      this.open[i] = Math.sqrt((1 - horizon) / 2);
      const facing = (lamp.z * tx - lamp.x * tz) * side > 0;
      const past = Math.min(Math.max(((lamp.x * tx + lamp.z * tz) / far - (facing ? horizon : this.horizon(i, side > 0 ? -1 : 1, behind)) + 0.12) / 0.5, 0), 1);
      this.lit[i] = past * past * (3 - 2 * past);
    }
  }
}
