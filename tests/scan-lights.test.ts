import { describe, expect, it } from 'vitest';
import { Lights, type World } from '../src/scanLights';

const world = (set = 16, over: Partial<World> = {}): World => ({ left: 16, right: 844, h: 150, set, voices: 4, way: (voice, x) => 75 + (voice * 22 - 35 + 6 * Math.sin(x / 60)) * Math.max(0, Math.sin(((x - 16) / 828) * Math.PI)), wild: 1, ...over });
const frames = (lights: Lights, sec: number, at: World, look: () => void = () => {}) => {
  for (let t = 0; t < sec; t += 1 / 30) {
    lights.live(1 / 30, at);
    look();
  }
};

describe("the lights looking for a scan's melody", () => {
  it('stay in the window, whatever they are up to, and have momentum', () => {
    const lights = new Lights(5), moods = new Set<string>();
    let fastest = 0, atEdge = 0, all = 0;
    frames(lights, 90, world(), () => {
      for (const l of lights.all) {
        moods.add(l.mood);
        all++;
        if (l.y < 14 || l.y > 136) atEdge++;
        expect(l.x >= 16 && l.x <= 844 && l.y >= 13 && l.y <= 137).toBe(true);
        fastest = Math.max(fastest, Math.hypot(l.vx, l.vy));
      }
    });
    for (const mood of ['darting', 'looking', 'dancing', 'home', 'giving up', 'resting']) expect(moods).toContain(mood);
    expect(fastest).toBeLessThan(500);
    expect(atEdge / all).toBeLessThan(0.002); // they turn before it, they don't slide along it
  });

  it('some reach the golden point, some go out on the way', () => {
    const lights = new Lights(5);
    let home = 0, out = 0;
    const before = lights.all.map((l) => l.mood);
    frames(lights, 90, world(), () => lights.all.forEach((l, i) => {
      if (l.mood === 'resting' && before[i] !== 'resting') l.x > 830 ? home++ : out++;
      before[i] = l.mood;
    }));
    expect(home).toBeGreaterThan(3);
    expect(out).toBeGreaterThan(3);
  });

  it("keep to their voice's way where it is read, and find it when the reading overtakes them", () => {
    const lights = new Lights(8), at = world(600);
    frames(lights, 20, at, () => {
      for (const l of lights.all) if (l.mood === 'on its way' && l.x < 600) expect(Math.abs(l.y - at.way(l.voice, l.x))).toBeLessThan(0.5);
    });
    const early = new Lights(8);
    frames(early, 5, world());
    frames(early, 20, world(844));
    expect(early.all.every((l) => l.mood === 'on its way' || l.mood === 'resting')).toBe(true);
  });

  it('forget their trails, live the same life again, and move along with the window', () => {
    const [a, b] = [new Lights(3), new Lights(3)];
    frames(a, 12, world());
    frames(b, 12, world());
    expect(a.all).toEqual(b.all);
    for (const l of a.all) for (const p of l.trail) expect(a.now - p.at).toBeLessThan(a.trailSec + 0.05);
    a.live(1 / 30, world(16, { right: 314, h: 76 }));
    for (const l of a.all) for (const p of [l, ...l.trail]) if (l.mood !== 'resting' || l.trail.length) expect(p.x <= 314.1 && p.y <= 76).toBe(true);
  });

  it('come together, one a voice, when a stretch is read, draw it along its way and part again', () => {
    const lights = new Lights(5);
    frames(lights, 3, world(200));
    expect(lights.met).toBe(false);
    let set = 200, waited = 0;
    while (!lights.met && waited < 6) frames(lights, 1 / 30, world(set, { calling: true }), () => (waited += 1 / 30));
    expect(lights.met).toBe(true);
    const drawing = () => lights.all.filter((l) => l.mood === 'riding');
    expect(new Set(drawing().map((l) => l.voice)).size).toBe(drawing().length);
    for (; set < 320; set += 2) {
      const at = world(set, { calling: true });
      lights.live(1 / 30, at);
      for (const l of drawing()) expect(Math.abs(l.x - set) + Math.abs(l.y - at.way(l.voice, l.x))).toBeLessThan(12);
    }
    frames(lights, 0.5, world(320));
    expect(drawing()).toHaveLength(0);
  });
});
