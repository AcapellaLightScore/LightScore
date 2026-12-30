// The small lights looking for a scan's melody (scanGrowth.ts; owner, 30 Dec 2026: "as if they had a little life
// of their own"). Each has weight and momentum, and a mind: it notices something, darts there, looks at it,
// thinks better of it, goes back once more, meets another and circles with it for a while. In the end it flies
// home to the golden point, or gives up, winds itself up and goes out. Where the music has been read there is
// nothing to look for: there it keeps to its voice's way. No drawing here; the same `seed` lives the same life.

const TRAIL_SEC = 3.6; // how long a trail stays
const STEP = 1 / 50;
const COUNT = 12; // at most so many

export interface World {
  left: number; // the golden points, and the height of both
  right: number;
  h: number;
  set: number; // read up to here
  voices: number;
  /** The height of a voice's own way. */
  way(voice: number, x: number): number;
  /** How far they stray (0..1). */
  wild: number;
  /** A stretch has been read: one light a voice comes to its edge, and they draw it out together. */
  calling?: boolean;
}

interface Dance { x: number; y: number; angle: number; spin: number; until: number }
interface Spot { x: number; y: number }
export interface Light extends Spot {
  voice: number;
  vx: number;
  vy: number;
  /** Where it has been, oldest first; `at` in the lights' own seconds. */
  trail: { x: number; y: number; at: number }[];
  mood: 'resting' | 'on its way' | 'darting' | 'looking' | 'dancing' | 'home' | 'giving up' | 'called' | 'riding';
  until: number; // when this mood ends
  goal: Spot;
  last: Spot; // what it looked at before
  pace: number;
  bend: number; // it goes there in an arc
  patience: number; // seconds of looking left
  fresh: boolean; // just out of what is read: it first looks for a place of its own
  faithful: boolean; // it will reach the golden point
  shy: number; // no dance before this time
  dance: Dance | null;
  glow: number; // 0..1
}

const between = (x: number, low: number, high: number) => Math.min(Math.max(low, high), Math.max(low, x));

export class Lights {
  readonly all: Light[];
  readonly trailSec = TRAIL_SEC;
  now = 0;
  /** How warm the golden point is from those that have just come home (0..1). */
  warm = 0;
  private seed: number;
  private size: { left: number; right: number; h: number } | null = null;
  private launched = 0;
  /** Those that were called are all at the edge. */
  met = false;

  constructor(seed: number) {
    this.seed = seed >>> 0;
    this.all = Array.from({ length: COUNT }, (_, i) => ({
      voice: 0, x: 0, y: 0, vx: 0, vy: 0, trail: [], mood: 'resting', until: i * 1.15, goal: { x: 0, y: 0 }, last: { x: 0, y: 0 },
      pace: 1, bend: 0, patience: 0, fresh: true, faithful: true, shy: 0, dance: null, glow: 0,
    }));
  }

  /** Lets time pass; the first time, enough of it that they are all over the window already. */
  live(sec: number, world: World) {
    if (!this.size) sec += 16;
    else this.fit(world);
    this.size = { left: world.left, right: world.right, h: world.h };
    for (let left = sec; left > 1e-6; left -= STEP) this.step(Math.min(STEP, left), world);
  }

  private chance() {
    this.seed = (this.seed + 0x6d2b79f5) >>> 0;
    let x = Math.imul(this.seed ^ (this.seed >>> 15), 1 | this.seed);
    x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x;
    return ((x ^ (x >>> 14)) >>> 0) / 2 ** 32;
  }
  private some(low: number, high: number) {
    return low + (high - low) * this.chance();
  }

  /** The window has another size: everything moves with it. */
  private fit(world: World) {
    const was = this.size!;
    if (was.left === world.left && was.right === world.right && was.h === world.h) return;
    const kx = (world.right - world.left) / (was.right - was.left || 1);
    const ky = world.h / (was.h || 1);
    for (const light of this.all)
      for (const p of [light, light.goal, light.last, ...light.trail, ...(light.dance ? [light.dance] : [])]) {
        p.x = world.left + (p.x - was.left) * kx;
        p.y *= ky;
      }
  }

  private step(dt: number, world: World) {
    this.now += dt;
    this.warm *= Math.exp(-dt / 0.9);
    const cruise = Math.max(30, (world.right - world.left) / 12);
    const small = between(world.h / 110, 0.6, 1);
    const room = Math.round(between((world.right - world.left) / 60, 6, COUNT)); // fewer in a small window
    this.call(world);
    for (const [index, light] of this.all.entries()) {
      while (light.trail.length && this.now - light.trail[0].at > TRAIL_SEC) light.trail.shift();
      if (light.mood === 'resting') {
        if (index < room && this.now >= light.until && !light.trail.length) this.launch(light, world, cruise);
        continue;
      }
      if (light.mood === 'called' || light.mood === 'riding') this.join(light, world, cruise, dt);
      else if (light.x < world.set || light.mood === 'on its way') this.follow(light, world, cruise, dt);
      else this.search(light, world, cruise, small, dt);
      const end = light.trail[light.trail.length - 1];
      if (light.glow > 0 && (!end || this.now - end.at > 0.03)) light.trail.push({ x: light.x, y: light.y, at: this.now });
    }
  }

  private launch(light: Light, world: World, cruise: number) {
    light.voice = this.launched++ % Math.max(1, world.voices);
    Object.assign(light, { x: world.left, y: world.h / 2, vx: cruise, vy: 0, mood: 'on its way', glow: 1, dance: null });
    light.patience = this.some(4, 11);
    light.faithful = this.chance() < 0.6;
    light.shy = this.now + 1.5;
  }

  /** Calls one light a voice, the nearest; lets them go again when the stretch is drawn. */
  private call(world: World) {
    const called = this.all.filter((l) => l.mood === 'called' || l.mood === 'riding');
    if (!world.calling) {
      this.met = false;
      for (const light of called) {
        light.fresh = true;
        if (light.x >= world.right - 3) this.arrive(light);
        else this.notice(light, world);
      }
      return;
    }
    for (let voice = 0; voice < world.voices; voice++) {
      if (called.some((l) => l.voice === voice)) continue;
      const near = this.all.filter((l) => l.voice === voice && l.glow > 0.5 && l.mood !== 'giving up').sort((a, b) => Math.abs(a.x - world.set) - Math.abs(b.x - world.set))[0];
      if (!near) continue;
      Object.assign(near, { mood: 'called', dance: null });
      called.push(near);
    }
    // The others make room, further on.
    const small = between(world.h / 110, 0.6, 1);
    for (const light of this.all) {
      const searching = light.mood === 'darting' || light.mood === 'looking' || light.mood === 'dancing';
      if (!searching || light.x > world.set + 70 * small || (light.mood === 'darting' && light.goal.x > world.set + 90 * small)) continue;
      light.fresh = true;
      this.notice(light, world);
      light.goal.x = Math.max(light.goal.x, Math.min(world.right - 18, world.set + this.some(110, 260) * small));
      light.pace = Math.max(light.pace, 2);
    }
    this.met = called.length > 0 && called.every((l) => l.mood === 'riding');
  }

  /** It has heard: straight to the edge of what is read, and then along with it. */
  private join(light: Light, world: World, cruise: number, dt: number) {
    const before = { x: light.x, y: light.y };
    const far = Math.hypot(world.set - light.x, world.way(light.voice, world.set) - light.y);
    if (light.mood === 'called' && far < 9) light.mood = 'riding';
    if (light.mood === 'riding') {
      light.x += (world.set - light.x) * (1 - Math.exp(-dt * 14));
      light.y += (world.way(light.voice, light.x) - light.y) * (1 - Math.exp(-dt * 14));
    } else if (light.x < world.set - 9) {
      light.x += Math.min(cruise * 4, (world.set - light.x) * 3 + 20) * dt;
      light.y += (world.way(light.voice, light.x) - light.y) * (1 - Math.exp(-dt * 9));
    } else {
      const speed = Math.min(cruise * 3.4, far * 3.4 + 30), grip = 1 - Math.exp(-dt * 6);
      light.vx += (((world.set - light.x) / far) * speed - light.vx) * grip;
      light.vy += (((world.way(light.voice, world.set) - light.y) / far) * speed - light.vy) * grip;
      light.x = between(light.x + light.vx * dt, world.left, world.right);
      light.y = between(light.y + light.vy * dt, world.h * 0.09, world.h * 0.91);
      return;
    }
    light.vx = (light.x - before.x) / dt;
    light.vy = (light.y - before.y) / dt;
  }

  /** Where it is read: along the voice's own way, always the same. */
  private follow(light: Light, world: World, cruise: number, dt: number) {
    light.dance = null;
    light.vx += (cruise - light.vx) * (1 - Math.exp(-dt * 3));
    light.x += light.vx * dt;
    const way = world.way(light.voice, light.x);
    // (One that was searching when the reading overtook it: it has found its way.)
    const y = light.y + (way - light.y) * (light.mood === 'on its way' ? 1 : 1 - Math.exp(-dt * 5));
    light.vy = (y - light.y) / dt;
    light.y = y;
    if (light.x < world.set) {
      if (Math.abs(way - y) < 0.3) light.mood = 'on its way';
      return;
    }
    if (light.x >= world.right - 2) return this.arrive(light);
    light.last = { x: light.x, y: light.y };
    light.fresh = true;
    this.notice(light, world);
  }

  /** Something catches its eye. */
  private notice(light: Light, world: World) {
    const room = world.right - Math.max(light.x, world.set);
    const small = between(world.h / 110, 0.6, 1);
    light.dance = null;
    const narrow = world.right - world.set < 90 * small;
    const tired = light.patience <= 0;
    if (narrow || (tired && (!light.faithful || room < 150 * small))) {
      light.mood = light.faithful || narrow ? 'home' : 'giving up';
      light.goal = light.mood === 'home' ? { x: world.right, y: world.h / 2 } : { x: light.x + 14 * small, y: light.y };
      light.bend = this.some(-0.7, 0.7);
      light.pace = this.some(1.3, 1.9);
      light.until = this.now + 2.4;
      return;
    }
    const before = { x: light.x, y: light.y };
    const mind = this.chance();
    const others = this.all.filter((o) => o !== light && o.glow > 0 && o.x > world.set && Math.hypot(o.x - light.x, o.y - light.y) < 170 * small);
    let x: number, y: number;
    if (light.fresh) {
      // Off to somewhere in all that is still open.
      x = light.x + room * this.some(0.08, 0.75);
      y = world.h * this.some(0.2, 0.8);
    } else if (tired) {
      // On toward home, not by the shortest way.
      x = light.x + this.some(60, 130) * small;
      y = world.h * this.some(0.2, 0.8);
    } else if (mind < 0.17) ({ x, y } = light.last); // wait, wasn't there something?
    else if (mind < 0.36 && others.length) ({ x, y } = others[Math.floor(this.chance() * others.length)]);
    else {
      // Mostly a short hop close by, now and then a long one; more on than back.
      const far = (this.chance() < 0.7 ? this.some(26, 66) : this.some(90, 190)) * small;
      const angle = this.chance() < 0.76 ? this.some(-1.25, 1.25) : this.some(1.9, 4.4);
      x = light.x + Math.cos(angle) * far;
      y = light.y + Math.sin(angle) * far;
      // What it is looking for lies about where its melody will be.
      y += (world.way(light.voice, x) - y) * (1 - 0.75 * world.wild);
    }
    light.last = before;
    light.goal = { x: between(x, world.set + 12, world.right - 18), y: between(y, world.h * 0.24, world.h * 0.76) };
    light.mood = 'darting';
    light.pace = light.fresh || tired ? this.some(1.3, 1.9) : this.some(1.1, 2.2);
    light.bend = this.some(0.35, 1.1) * (this.chance() < 0.5 ? -1 : 1);
    light.until = this.now + (light.fresh ? 7 : 2.8);
    light.fresh = false; // it gives up on what it can't reach
  }

  private search(light: Light, world: World, cruise: number, small: number, dt: number) {
    light.patience -= dt;
    let ax = 0, ay = 0;
    const steer = (vx: number, vy: number, grip: number) => {
      ax += (vx - light.vx) * grip;
      ay += (vy - light.vy) * grip;
    };
    const dx = light.goal.x - light.x, dy = light.goal.y - light.y;
    const far = Math.hypot(dx, dy) || 1;
    if (light.mood === 'darting' || light.mood === 'home') {
      // Toward it in an arc, slowing down as it gets close.
      const top = cruise * light.pace;
      const speed = light.mood === 'home' ? Math.max(cruise * 0.8, Math.min(top, far * 2.4)) : Math.min(top, far * 2.6 + 8);
      const turn = light.bend * between(far / (90 * small), 0, 1);
      // ... and it sways a little under way, as anything that flies by itself.
      const sway = 0.55 * Math.sin(this.now * 2.3 + light.bend * 9) * between(far / (70 * small), 0, 1);
      const cos = Math.cos(turn + sway), sin = Math.sin(turn + sway);
      steer(((dx * cos - dy * sin) / far) * speed, ((dx * sin + dy * cos) / far) * speed, 3.1);
      if (light.mood === 'home') {
        if (far < 5 || light.x > world.right - 2) return this.arrive(light);
      } else if (far < 8 * small + 2 || this.now > light.until) {
        light.mood = 'looking';
        if (far > 12 * small) light.goal = { x: light.x + light.vx * 0.1, y: light.y + light.vy * 0.1 }; // not reached: whatever is here, then
        // A glance, or a longer look.
        light.until = this.now + (this.chance() < 0.6 ? this.some(0.12, 0.4) : this.some(0.6, 1.3));
        light.bend = this.chance() < 0.5 ? -1 : 1;
      }
    } else if (light.mood === 'looking') {
      // Round what it has found, close up.
      const r = 6.5 * small, speed = 36 * small;
      const out = (far - r) * 4;
      steer((dx / far) * out - (dy / far) * speed * light.bend, (dy / far) * out + (dx / far) * speed * light.bend, 7);
      if (this.now > light.until) this.notice(light, world);
    } else if (light.mood === 'dancing' && light.dance) {
      const d = light.dance;
      const side = this.all.find((o) => o.dance === d) === light ? 0 : Math.PI;
      if (!side) {
        d.angle += d.spin * dt;
        d.x = Math.min(world.right - 26, d.x + cruise * 0.55 * dt);
      }
      const r = 13 * small * (0.85 + 0.25 * Math.sin(d.angle * 0.37));
      const px = d.x + Math.cos(d.angle + side) * r, py = d.y + Math.sin(d.angle + side) * r;
      steer((px - light.x) * 7 - Math.sin(d.angle + side) * r * d.spin, (py - light.y) * 7 + Math.cos(d.angle + side) * r * d.spin, 10);
      if (this.now > d.until || !this.all.some((o) => o !== light && o.dance === d)) {
        light.shy = this.now + this.some(2.5, 6);
        this.notice(light, world);
      }
    } else if (light.mood === 'giving up') {
      // Ever tighter round itself, then gone.
      const left = between((light.until - this.now) / 2.4, 0, 1);
      const r = 2 + 15 * small * left, speed = 62 * small * (0.45 + 0.55 * left);
      const out = (far - r) * 4;
      const side = light.bend < 0 ? -1 : 1;
      steer((dx / far) * out - (dy / far) * speed * side, (dy / far) * out + (dx / far) * speed * side, 9);
      light.glow = Math.min(light.glow, left * 1.8);
      if (left <= 0) return this.rest(light);
    }
    // The edge of the window turns it back softly.
    const near = world.h * 0.25;
    const over = light.y < near ? near - light.y : light.y > world.h - near ? world.h - near - light.y : 0;
    ay += over * 42;
    if (over * light.vy < 0) ay -= light.vy * 26 * (Math.abs(over) / near); // the closer, the less it goes on toward it
    light.vx += ax * dt;
    light.vy += ay * dt;
    light.x = between(light.x + light.vx * dt, world.set + 0.01, world.right);
    light.y = between(light.y + light.vy * dt, world.h * 0.09, world.h * 0.91);

    if ((light.mood === 'darting' || light.mood === 'looking') && this.now > light.shy) {
      const other = this.all.find((o) => o !== light && (o.mood === 'darting' || o.mood === 'looking') && this.now > o.shy && o.voice !== light.voice && Math.hypot(o.x - light.x, o.y - light.y) < 24 * small);
      if (other) {
        const dance = { x: (light.x + other.x) / 2, y: between((light.y + other.y) / 2, world.h * 0.26, world.h * 0.74), angle: 0, spin: (this.chance() < 0.5 ? -1 : 1) * this.some(4.2, 5.6), until: this.now + this.some(1.6, 3.4) };
        const first = this.all.indexOf(light) < this.all.indexOf(other) ? light : other;
        dance.angle = Math.atan2(first.y - dance.y, first.x - dance.x);
        for (const one of [light, other]) Object.assign(one, { mood: 'dancing', dance });
      }
    }
  }

  private arrive(light: Light) {
    this.warm = 1;
    light.trail.push({ x: light.x, y: light.y, at: this.now });
    this.rest(light);
  }
  /** Its trail fades where it is; then it sets out anew. */
  private rest(light: Light) {
    Object.assign(light, { mood: 'resting', glow: 0, dance: null, until: this.now + this.some(0.3, 2) });
  }
}
