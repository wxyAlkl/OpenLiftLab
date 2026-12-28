// Run with Node 22.7+ from the source folder. No browser or npm packages required.
import assert from 'node:assert/strict';
import { tween, landingOpening } from '../web/elevator3d.js';
const pose = (f, door = 0) => ({ y: (f - 1) * 3.42, door });
let samples = 0;
for (let f = 1; f <= 10; f++) {
  for (let g = 1; g <= 10; g++) {
    for (const a of [pose(f), pose(f, 0.5), pose(f, 1)]) {
      for (const b of [pose(g), pose(g, 0.5), pose(g, 1)]) {
        for (let step = 0; step <= 20; step++) {
          const p = tween(a, b, step / 20);
          assert.ok(p.y >= Math.min(a.y, b.y) - 1e-9 && p.y <= Math.max(a.y, b.y) + 1e-9);
          assert.ok(p.door >= 0 && p.door <= 1);
          if (p.door > 1e-9) assert.ok(p.y === a.y || p.y === b.y);
          if (step === 0 || step === 20) {
            const target = step === 0 ? a : b;
            assert.ok(Math.abs(p.y - target.y) < 1e-9 && Math.abs(p.door - target.door) < 1e-9);
          }
          const sum = Array.from({ length: 10 }, (_, j) =>
            landingOpening(j + 1, p.y, p.door)
          ).reduce((x, y) => x + y, 0);
          assert.ok(Math.abs(sum - p.door) < 1e-9);
          samples++;
        }
      }
    }
  }
}
assert.equal(landingOpening(2, 3.23, 1), 0);
console.log(samples, 'poses checked, including arrivals and departures with partially open doors');
