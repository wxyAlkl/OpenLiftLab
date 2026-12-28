// Three.js r169, shipped locally under the MIT license in vendor/THREE-LICENSE.txt.
// Coordinates are metres. The landing sill is y=0 and the lobby faces +z.
import * as T from './vendor/three.module.min.js';
const STEP = 3.42,
  PITCH = 3.96;
// A page owns a single mounted scene. Respect every actual car/floor; the
// rendering scale stays 3.42 visual metres so short storeys never clip a cab.
let count = 3,
  floors = 10,
  TOP = 9 * STEP,
  HEAD = TOP + 3.79;
const origin = () => (count - 1) / 2;
let ACCENT = [];
let LIGHTS = [];
const clamp = T.MathUtils.clamp,
  rad = T.MathUtils.degToRad;
const toFloor = (f) => (f - 1) * STEP;
export const landingOpening = (f, y, door) =>
  Math.abs(y - toFloor(f)) < 0.0001 ? clamp(door, 0, 1) : 0;

// Generated finish maps avoid network textures. Grain is deterministic across reloads.
function surface(w, h, draw) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d');
  draw(ctx, w, h);
  const t = new T.CanvasTexture(c);
  t.colorSpace = T.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}
function finish(stops, axis = 'x', grain = 0) {
  return surface(256, 256, (ctx, w, h) => {
    const g = ctx.createLinearGradient(0, 0, axis === 'x' ? w : 0, axis === 'x' ? 0 : h);
    stops.forEach(([t, c]) => g.addColorStop(t, c));
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
    let i = 314;
    const rnd = () => (i = (i * 16807) % 2147483647) / 2147483647;
    if (grain)
      for (let k = 0; k < 16000; k++) {
        ctx.fillStyle = rnd() < 0.5 ? 'white' : 'black';
        ctx.globalAlpha = rnd() * grain;
        ctx.fillRect(rnd() * w, rnd() * h, axis === 'x' ? rnd() * 35 : 1, 1);
      }
  });
}
function label(str, color, bg = '#101d2d', ratio = 2) {
  return new T.MeshBasicMaterial({
    map: surface(128 * ratio, 128, (ctx, w, h) => {
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, w, h);
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.font = '600 ' + (str.length > 3 ? 80 : 91) + 'px "Bahnschrift","Segoe UI",sans-serif';
      ctx.fillStyle = color;
      ctx.fillText(str, w / 2, h * 0.54, w * 0.9);
    }),
  });
}
function palette() {
  const lit = (color) => new T.MeshBasicMaterial({ color });
  const paint = (color, shine = 15, map = null) =>
    new T.MeshPhongMaterial({ color, map, shininess: shine, specular: 0x232e39 });
  const grain = finish(
    [
      [0, '#6c7884'],
      [0.09, '#a1b0bc'],
      [0.25, '#d2dbe0'],
      [0.45, '#a1afbc'],
      [0.67, '#7e8c99'],
      [0.92, '#d8dee0'],
      [1, '#8c98a5'],
    ],
    'x',
    0.058
  );
  const warm = finish(
    [
      [0, '#876343'],
      [0.25, '#b2855d'],
      [0.5, '#ca9a76'],
      [0.8, '#a77c56'],
      [1, '#614831'],
    ],
    'x',
    0.09
  );
  const stone = finish(
    [
      [0, '#8997a1'],
      [0.08, '#b2c1ca'],
      [0.34, '#e2e7e5'],
      [0.8, '#cdd4d5'],
      [0.99, '#909ba4'],
    ],
    'y',
    0.12
  );
  const concrete = finish(
    [
      [0, '#1e2d3a'],
      [0.3, '#536476'],
      [0.75, '#3f5262'],
      [1, '#192939'],
    ],
    'y',
    0.19
  );
  return {
    steel: paint(0xf4f6fa, 40, grain),
    satin: paint(0xb5c0cb, 45, grain),
    dark: paint(0x384c61, 24),
    joint: paint(0x172536),
    black: paint(0x0b1621),
    chrome: paint(0xc8d2d7, 66),
    body: paint(0x667c90),
    rubber: paint(0x192634),
    rail: paint(0x8da2b3, 58),
    back: paint(0xa6b1c3, 3, concrete),
    stone: paint(0xe0dfd9, 8, stone),
    oak: paint(0xffedcf, 9, warm),
    floor: paint(0x889aa7, 35),
    treads: paint(0x405468),
    bronze: paint(0xcea46a),
    yellow: paint(0xf5b54d),
    lamp: lit(0xfff7d6),
    ice: lit(0xcedff3),
    glow: lit(0xffb343),
    led: lit(0x73ffda),
    red: lit(0xff583f),
    ink: lit(0x101c2a),
    glaze: new T.MeshPhongMaterial({
      color: 0x7198ac,
      transparent: true,
      opacity: 0.17,
      depthWrite: false,
      shininess: 70,
    }),
    marks: Array.from({ length: floors }, (_, i) =>
      label(String(i + 1).padStart(2, '0') + 'F', '#f4f8ff', '#253a4e')
    ),
    painted: ACCENT.map((c) => paint(c, 48)),
    light: LIGHTS.map(lit),
    sign: LIGHTS.map((c, i) => label('0' + (i + 1), c, '#101d2d', 1.5)),
    active: ACCENT.map((c) => lit(c)),
    arrow: [label('▲', '#f4f9ff', '#172a3f', 1), label('▼', '#f4f9ff', '#172a3f', 1)],
    on: [label('▲', '#ffc461', '#57391d', 1), label('▼', '#ffc461', '#57391d', 1)],
  };
}

// Batch fixed metalwork and moving subassemblies separately. Door leaves, ropes,
// counterweights and cars remain independent transforms in the kinematic tree.
function parts(scene) {
  const cube = new T.BoxGeometry(),
    pipe = new T.CylinderGeometry(0.5, 0.5, 1, 16);
  const quad = new T.PlaneGeometry(),
    batches = new Map(),
    obj = new T.Object3D();
  const group = (p, x = 0, y = 0, z = 0, move = false) => {
    const g = new T.Group();
    g.position.set(x, y, z);
    p.add(g);
    g.userData.dynamic = move || p.userData.dynamic;
    g.userData.layer = p.userData.layer;
    return g;
  };
  function part(geometry, p, m, x, y, z, w, h, d, rx = 0, ry = 0, rz = 0) {
    const layer = p.userData.layer,
      key = [geometry.id, m.id, layer, p.userData.dynamic ? 1 : 0].join('/');
    if (!batches.has(key))
      batches.set(key, { geometry, m, layer, moving: p.userData.dynamic, list: [] });
    obj.position.set(x, y, z);
    obj.scale.set(w, h, d);
    obj.rotation.set(rx, ry, rz);
    obj.updateMatrix();
    batches.get(key).list.push([p, obj.matrix.clone()]);
  }
  const box = (p, m, ...v) => part(cube, p, m, ...v);
  const rod = (p, m, x, y, z, dia, len, rx = 0, rz = 0) =>
    part(pipe, p, m, x, y, z, dia, len, dia, rx, 0, rz);
  const decal = (p, m, x, y, z, w, h) => part(quad, p, m, x, y, z, w, h, 1);
  const front = group(scene),
    core = group(scene);
  front.userData.layer = 'front';
  core.userData.layer = 'core';
  const matrix = new T.Matrix4(),
    dynamic = [],
    faces = [];
  function update(b) {
    b.list.forEach(([p, m], i) => b.mesh.setMatrixAt(i, matrix.multiplyMatrices(p.matrixWorld, m)));
    b.mesh.instanceMatrix.needsUpdate = true;
  }
  function build() {
    scene.updateMatrixWorld(true);
    for (const b of batches.values()) {
      const mesh = (b.mesh = new T.InstancedMesh(b.geometry, b.m, b.list.length));
      mesh.frustumCulled = false;
      if (b.layer === 'front') faces.push(mesh);
      if (b.moving) {
        mesh.instanceMatrix.setUsage(T.DynamicDrawUsage);
        dynamic.push(b);
      }
      update(b);
      scene.add(mesh);
    }
    batches.clear();
  }
  function animate(showFront) {
    front.visible = showFront;
    faces.forEach((m) => (m.visible = showFront));
    core.updateMatrixWorld(true);
    if (showFront) front.updateMatrixWorld(true);
    for (const b of dynamic) if (b.mesh.visible) update(b);
  }
  return { box, rod, decal, group, front, core, build, animate };
}
function makeWorld(scene, buttons) {
  const kit = parts(scene),
    { box, rod, decal, group, front, core } = kit;
  const m = palette(),
    cars = [],
    landings = [];
  const sides = [-1, 1],
    half = Math.PI / 2;
  const idPanel = (p, x, y, z, w, h) => {
    const tex = surface(256, 80, () => {}),
      mat = new T.MeshBasicMaterial({ map: tex });
    const screen = new T.Mesh(new T.PlaneGeometry(w, h), mat);
    p.add(screen);
    screen.position.set(x, y, z);
    return (str, color) => {
      if (screen.name === str + color) return;
      screen.name = str + color;
      const ctx = tex.image.getContext('2d');
      ctx.fillStyle = '#07121c';
      ctx.fillRect(0, 0, 256, 80);
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.font = 'bold 61px "Bahnschrift",sans-serif';
      ctx.shadowColor = color;
      ctx.shadowBlur = 7;
      ctx.fillStyle = color;
      ctx.fillText(str, 128, 44, 238);
      ctx.shadowBlur = 0;
      tex.needsUpdate = true;
    };
  };
  // Each pair slides in its own plane. A narrow glazed vision panel is cut out
  // of the steel frame, so the car and the interior are visible from the landing.
  function doors(p, z, lobby) {
    return sides.map((side) => {
      const leaf = group(p, 0, 0, z, true);
      const metal = lobby ? m.steel : m.satin;
      box(leaf, metal, side * 0.313, 0.362, 0, 0.62, 0.704, 0.053);
      box(leaf, metal, side * 0.313, 2.102, 0, 0.62, 0.276, 0.053);
      box(leaf, metal, side * 0.091, 1.34, 0, 0.176, 1.25, 0.053);
      box(leaf, metal, side * 0.544, 1.34, 0, 0.158, 1.25, 0.053);
      box(leaf, m.black, side * 0.013, 1.125, 0.026, 0.021, 2.23, 0.013);
      box(leaf, m.chrome, side * 0.62, 1.125, 0.024, 0.017, 2.23, 0.018);
      for (const x of [0.187, 0.458]) box(leaf, m.joint, side * x, 1.34, 0.021, 0.022, 1.26, 0.016);
      for (const y of [0.726, 1.955])
        box(leaf, m.joint, side * 0.324, y, 0.022, 0.29, 0.024, 0.015);
      box(leaf, m.glaze, side * 0.322, 1.34, 0.005, 0.26, 1.21, 0.012);
      return (open) => {
        leaf.position.x = side * 0.64 * open;
      };
    });
  }
  function shaft(p, i) {
    box(p, m.joint, 0, TOP / 2 + 1.38, -2.82, 3.94, TOP + 5.3, 0.19);
    for (const side of sides) {
      const x = 1.855 * side;
      box(p, m.dark, x, TOP / 2 + 1.38, -1.31, 0.16, TOP + 5.3, 3.29);
      box(p, m.body, x, TOP / 2 + 1.38, 0.314, 0.185, TOP + 5.3, 0.075);
      box(p, m.rail, x - side * 0.24, TOP / 2 + 1.38, -0.81, 0.12, TOP + 5.3, 0.16);
      box(p, m.chrome, x - side * 0.31, TOP / 2 + 1.38, -0.81, 0.049, TOP + 5.3, 0.095);
      box(p, m.satin, x - side * 0.47, TOP / 2 + 1.38, -2.39, 0.092, TOP + 5.3, 0.088);
      rod(p, m.black, side * 1.713, TOP / 2 + 1.38, -1.64, 0.06, TOP + 5.3);
      rod(p, m.rail, side * 1.698, TOP / 2 + 1.38, -1.77, 0.045, TOP + 5.3);
    }
    for (let f = 0; f <= floors; f++) {
      const y = f * STEP;
      box(p, m.back, 0, y + 1.7, -2.67, 3.62, 3.36, 0.14);
      box(p, m.body, 0, y, -2.53, 3.65, 0.13, 0.17);
      for (const side of sides) {
        for (const h of [0, 1.7]) {
          box(p, m.rail, side * 1.72, y + h, -0.82, 0.26, 0.105, 0.38);
          rod(p, m.chrome, side * 1.71, y + h, -0.61, 0.052, 0.074, half);
        }
        box(p, m.treads, side * 1.69, y - 0.108, -1.15, 0.32, 0.215, 2.98);
        box(p, m.rail, side * 1.687, y - 0.08, 0.372, 0.352, 0.145, 0.094);
        box(p, m.ice, side * 1.69, y + 0.09, 0.338, 0.23, 0.026, 0.02);
        if (f < floors) box(p, m.chrome, side * 1.789, y + 1.69, -0.21, 0.028, 3.24, 0.11);
      }
      if (f < floors) {
        box(p, m.joint, -1.646, y + 1.34, 0.425, 0.582, 0.368, 0.066);
        decal(p, m.marks[f], -1.646, y + 1.34, 0.46, 0.565, 0.34);
        box(p, m.light[i], -1.65, y + 1.097, 0.45, 0.46, 0.039, 0.025);
      }
    }
    // Pit buffers and overhead machine beam.
    box(p, m.dark, 0, -1.055, -0.98, 3.9, 0.24, 3.5);
    for (const s of sides) {
      rod(p, m.yellow, s * 0.89, -0.67, -0.82, 0.23, 0.54);
      for (let b = 0; b < 6; b++)
        rod(p, m.rubber, s * 0.89, -0.87 + b * 0.078, -0.82, 0.254, 0.033);
      rod(p, m.chrome, s * 0.89, -0.367, -0.82, 0.33, 0.072);
    }
    box(p, m.body, 0, HEAD - 0.49, -1.72, 3.63, 0.22, 1.76);
    box(p, m.dark, 0, HEAD - 0.645, -1.72, 3.69, 0.08, 1.84);
    rod(p, m.painted[i], 0.67, HEAD, -1.697, 0.84, 0.73, 0, half);
    for (let n = 0; n < 6; n++)
      rod(p, m.dark, 0.36 + n * 0.112, HEAD, -1.697, 0.87, 0.037, 0, half);
    const wheel = group(p, 0, HEAD, -1.7, true);
    rod(wheel, m.rubber, 0, 0, 0, 1.34, 0.51, 0, half);
    for (const side of sides) {
      rod(wheel, m.yellow, side * 0.262, 0, 0, 1.38, 0.034, 0, half);
      rod(wheel, m.joint, side * 0.29, 0, 0, 1.17, 0.025, 0, half);
      for (let k = 0; k < 3; k++)
        box(wheel, m.yellow, side * 0.314, 0, 0, 0.026, 1.27, 0.063, (k * Math.PI) / 3);
    }
    rod(wheel, m.chrome, 0, 0, 0, 0.27, 0.91, 0, half);
    return wheel;
  }
  function lobby(p, f, i) {
    const g = group(p, 0, toFloor(f));
    // Limestone jambs, inset display, tiles, sill grooves and projecting slabs.
    box(g, m.dark, 0, -0.148, 1.028, 3.956, 0.304, 1.62);
    box(g, m.satin, 0, -0.113, 1.851, 3.952, 0.106, 0.054);
    box(g, m.black, 0, -0.235, 1.85, 3.95, 0.049, 0.082);
    box(g, m.lamp, 0, -0.27, 1.838, 3.82, 0.018, 0.046);
    for (let t = 0; t < 5; t++) box(g, m.floor, (t - 2) * 0.789, 0.004, 1.11, 0.778, 0.033, 1.38);
    box(g, m.chrome, 0, 0.019, 0.336, 1.48, 0.05, 0.31);
    for (let k = 0; k < 3; k++) box(g, m.dark, 0, 0.046, 0.24 + k * 0.074, 1.34, 0.009, 0.019);
    box(g, m.joint, 0, 2.727, 0.277, 3.959, 0.858, 0.22);
    box(g, m.stone, 0, 2.806, 0.416, 3.937, 0.601, 0.185);
    box(g, m.steel, 0, 2.381, 0.428, 1.536, 0.211, 0.174);
    box(g, m.dark, 0, 2.247, 0.393, 1.36, 0.052, 0.18);
    box(g, m.black, 0, 2.69, 0.522, 0.879, 0.285, 0.042);
    const display = idPanel(g, 0, 2.69, 0.546, 0.81, 0.239);
    box(g, m.painted[i], 0, 3.028, 0.521, 3.782, 0.058, 0.029);
    box(g, m.lamp, 0, 3.071, 0.56, 3.15, 0.024, 0.051);
    for (const side of sides) {
      box(g, m.joint, side * 1.61, 1.28, 0.296, 0.731, 2.51, 0.227);
      box(g, m.stone, side * 1.61, 1.283, 0.412, 0.702, 2.466, 0.195);
      box(g, m.rail, side * 1.955, 1.55, 0.486, 0.046, 3.09, 0.114);
      box(g, m.black, side * 0.728, 1.264, 0.323, 0.197, 2.47, 0.246);
      box(g, m.steel, side * 0.715, 1.261, 0.458, 0.139, 2.469, 0.128);
      box(g, m.chrome, side * 0.647, 1.145, 0.473, 0.02, 2.23, 0.106);
      box(g, m.dark, side * 1.022, 0.165, 0.386, 0.468, 0.243, 0.122);
      box(g, m.dark, side * 1.022, 2.399, 0.384, 0.468, 0.216, 0.121);
      // Glass side lights reveal car movement behind locked landing doors.
      box(g, m.glaze, side * 1.024, 1.293, 0.432, 0.436, 2.0, 0.026);
      for (const x of [0.813, 1.228]) box(g, m.joint, side * x, 1.302, 0.453, 0.028, 2.04, 0.046);
      box(g, m.dark, side * 1.602, 0.106, 0.532, 0.69, 0.135, 0.074);
      box(g, m.chrome, side * 1.606, 3.062, 1.058, 0.424, 0.066, 0.262);
      box(g, m.lamp, side * 1.606, 3.02, 1.058, 0.343, 0.031, 0.206);
    }
    decal(g, m.marks[f - 1], -1.606, 1.541, 0.521, 0.566, 0.319);
    box(g, m.ink, 1.585, 1.197, 0.544, 0.296, 0.64, 0.065);
    box(g, m.steel, 1.585, 1.197, 0.581, 0.256, 0.59, 0.035);
    const switches = [];
    for (const d of [1, -1]) {
      if (f + d < 1 || f + d > floors) continue;
      const idx = d === 1 ? 0 : 1;
      const y = f === floors || f === 1 ? 1.196 : 1.196 + 0.132 * d;
      const key = new T.Mesh(new T.PlaneGeometry(0.196, 0.192), m.arrow[idx]);
      key.position.set(1.587, y, 0.605);
      g.add(key);
      key.userData = { floor: f, way: d };
      buttons.push(key);
      switches.push((calls) => {
        key.material = calls.some((a) => a.floor === f && a.direction === d)
          ? m.on[idx]
          : m.arrow[idx];
      });
    }
    const marker = new T.Mesh(new T.BoxGeometry(1.4, 0.046, 0.032), m.painted[i]);
    marker.position.set(0, 2.307, 0.533);
    g.add(marker);
    const wings = doors(g, 0.25, true);
    landings.push({
      floor: f,
      index: i,
      update(x, height, open, calls) {
        // A stationary landing is coupled to a single levelled car, never to a rounded floor.
        const present = Math.abs(height - toFloor(f)) < 0.0001;
        const pct = landingOpening(f, height, open);
        wings.forEach((update) => update(pct));
        display(
          (x.direction > 0 ? '▲ ' : x.direction < 0 ? '▼ ' : '') + String(x.floor).padStart(2, '0'),
          x.alarm ? '#ff715b' : LIGHTS[i]
        );
        marker.material = present ? m.led : x.inside.includes(f) ? m.glow : m.painted[i];
        switches.forEach((fn) => fn(calls));
      },
    });
  }
  function car(p, i) {
    const g = group(p, 0, 0, 0, true),
      coat = m.painted[i],
      light = m.light[i];
    const shell = (x, y, z, w, h, d, mat) => box(g, mat, x, y, z, w, h, d);
    // Steel sling and vibration-isolated floor.
    shell(0, -0.11, -1.03, 2.67, 0.21, 2.315, m.dark);
    shell(0, -0.198, -1.03, 2.74, 0.063, 2.38, m.rail);
    shell(0, 0.007, -1.07, 2.445, 0.05, 2.03, m.floor);
    shell(0, 0.015, 0.068, 1.55, 0.041, 0.179, m.chrome);
    shell(0, 1.245, -2.079, 2.551, 2.477, 0.129, m.satin);
    shell(0, 2.457, -1.032, 2.638, 0.143, 2.225, m.dark);
    shell(0, 2.383, -0.993, 2.298, 0.041, 1.964, m.lamp);
    for (let k = -3; k <= 3; k++) shell(k * 0.33, 1.231, -2.002, 0.321, 2.263, 0.05, m.oak);
    shell(0, 1.582, -1.963, 1.55, 1.092, 0.04, m.steel);
    shell(0, 1.573, -1.936, 1.46, 0.995, 0.042, m.satin);
    shell(0, 1.042, -1.821, 2.318, 0.058, 0.065, m.chrome);
    for (const s of sides) {
      shell(s * 1.219, 1.237, -1.017, 0.112, 2.409, 2.014, m.satin);
      shell(s * 1.13, 1.081, -1.09, 0.052, 0.056, 1.692, m.chrome);
      shell(s * 0.92, 1.26, -1.935, 0.033, 1.967, 0.048, m.lamp);
      shell(s * 1.306, 1.236, -0.828, 0.071, 2.851, 0.227, coat);
      for (const v of [0.02, 2.36]) {
        shell(s * 1.416, v, -0.825, 0.178, 0.257, 0.295, m.rubber);
        shell(s * 1.399, v, -0.81, 0.159, 0.126, 0.329, m.chrome);
      }
      shell(s * 0.945, 1.206, 0.013, 0.615, 2.408, 0.127, coat);
      shell(s * 1.19, 1.218, 0.103, 0.083, 2.312, 0.041, light);
      shell(s * 0.968, 1.197, 0.086, 0.307, 2.07, 0.031, m.dark);
      shell(s * 0.962, 1.202, 0.105, 0.201, 2.023, 0.013, coat);
      shell(s * 0.643, 1.152, 0.094, 0.045, 2.259, 0.107, m.chrome);
      shell(s * 0.69, 1.155, 0.122, 0.025, 2.199, 0.028, m.lamp);
      shell(s * 1.24, 2.691, -1.194, 0.054, 0.338, 0.052, m.rail);
      shell(s * 0.874, 2.534, -1.005, 0.26, 0.071, 0.362, m.yellow);
      for (const y of [0.16, 2.241]) rod(g, m.chrome, s * 0.967, y, 0.111, 0.062, 0.055, half);
      shell(s * 0.918, 0.201, -0.083, 0.317, 0.122, 0.043, m.black);
    }
    shell(0, 2.396, 0.067, 2.604, 0.317, 0.184, coat);
    shell(0, 2.55, 0.091, 2.584, 0.048, 0.135, light);
    shell(0, -0.061, 0.126, 2.575, 0.071, 0.043, light);
    shell(0, 2.398, 0.174, 0.869, 0.248, 0.045, m.black);
    const screen = idPanel(g, 0, 2.394, 0.205, 0.826, 0.226);
    decal(g, m.sign[i], -0.956, 1.511, 0.132, 0.329, 0.269);
    shell(0.961, 1.368, 0.135, 0.189, 0.595, 0.034, m.black);
    for (let a = 0; a < 5; a++)
      for (const s of sides)
        rod(
          g,
          a === i && s > 0 ? light : m.chrome,
          0.959 + s * 0.041,
          1.532 - a * 0.088,
          0.162,
          0.048,
          0.031,
          half
        );
    // Door operator, traction hitch and guard rail above the car.
    shell(0, 2.681, -0.077, 2.365, 0.196, 0.316, m.satin);
    shell(0, 2.703, 0.09, 2.19, 0.037, 0.042, m.black);
    shell(0, 2.607, -0.983, 2.735, 0.129, 0.193, m.dark);
    shell(0, 2.73, -1.028, 0.719, 0.194, 0.426, m.chrome);
    shell(0, 2.913, -1.827, 2.45, 0.053, 0.055, m.rail);
    for (const s of sides) {
      shell(s * 1.202, 2.732, -1.827, 0.05, 0.387, 0.05, m.chrome);
      rod(g, m.black, s * 0.929, 2.697, 0.12, 0.167, 0.053, half);
      rod(g, m.yellow, s * 0.929, 2.697, 0.15, 0.112, 0.021, half);
    }
    const fan = group(g, -0.732, 2.548, -1.556, true);
    rod(fan, m.ink, 0, 0, 0, 0.524, 0.088);
    for (let k = 0; k < 3; k++)
      box(fan, m.body, 0, 0.048, 0, 0.421, 0.024, 0.093, 0, (k * Math.PI) / 3);
    const weight = group(p, 0, 0, -2.378, true);
    box(weight, m.dark, 0, 1.19, 0, 2.537, 2.39, 0.222);
    for (let n = 0; n < 12; n++) box(weight, m.body, 0, 0.159 + n * 0.171, 0, 2.485, 0.148, 0.269);
    for (const a of [0.057, 2.196]) box(weight, m.yellow, 0, a, 0, 2.615, 0.133, 0.282);
    for (const s of sides) box(weight, m.bronze, s * 1.258, 1.121, 0, 0.116, 2.251, 0.311);
    const ropes = [-1.032, -2.366].map((z) => {
      const line = group(p, 0, HEAD, z, true);
      for (let n = -2; n <= 2; n++)
        rod(line, n % 2 ? m.rail : m.rubber, n * 0.087, -0.5, 0, 0.044, 1);
      return line;
    });
    const wings = doors(g, -0.013, false);
    const wheel = shaft(p, i);
    return (x, height, open, secs) => {
      g.position.y = height;
      weight.position.y = TOP - height;
      wheel.rotation.x = -height / 0.67;
      ropes[0].scale.y = HEAD - height - 2.78;
      ropes[1].scale.y = HEAD - weight.position.y - 2.29;
      wings.forEach((fn) => fn(open));
      screen(
        x.alarm
          ? '!'
          : (x.direction > 0 ? '▲ ' : x.direction < 0 ? '▼ ' : '') +
              String(x.floor).padStart(2, '0') +
              'F',
        x.alarm ? '#ff6848' : LIGHTS[i]
      );
      if (x.light) fan.rotation.y = secs * 4;
    };
  }
  for (let i = 0; i < count; i++) {
    const axis = PITCH * (i - origin()),
      p = group(core, axis),
      face = group(front, axis);
    cars.push(car(p, i));
    for (let f = 1; f <= floors; f++) lobby(face, f, i);
    box(face, m.dark, 0, STEP * floors - 0.117, 0.802, 3.954, 0.29, 2.123);
    box(face, m.rail, 0, STEP * floors + 0.019, 0.814, 3.961, 0.064, 2.193);
    box(face, m.light[i], 0, STEP * floors - 0.197, 1.898, 3.88, 0.034, 0.041);
  }
  kit.build();
  return (state, poses, lobbyShown, t) => {
    const xs = state.cars;
    cars.forEach((move, i) => move(xs[i], poses[i].y, poses[i].door, t));
    if (lobbyShown)
      for (const v of landings) {
        const i = v.index;
        v.update(xs[i], poses[i].y, poses[i].door, state.calls);
      }
    kit.animate(lobbyShown);
  };
}

// Interpolate only between two received snapshots. Never extrapolate a moving
// car through a landing. Split the interval if it contains both motion and a door cycle.
export function tween(a, b, t) {
  const mix = (u, v, r) => u + (v - u) * r;
  if (a.y !== b.y && (a.door || b.door)) {
    const movement = Math.abs(b.y - a.y) / 2.75;
    const total = movement + 0.85 * (a.door + b.door),
      u = total * t,
      first = 0.85 * a.door;
    if (u < first) return { y: a.y, door: Math.max(0, a.door - u / 0.85) };
    if (u < first + movement) return { y: mix(a.y, b.y, (u - first) / movement), door: 0 };
    return { y: b.y, door: clamp((u - first - movement) / 0.85, 0, b.door) };
  }
  return { y: mix(a.y, b.y, t), door: mix(a.door, b.door, t) };
}
export function createStudio(canvas, onSelect, onCloseUp, onFailure, onCall, building) {
  count = building.cars;
  floors = building.floors;
  TOP = (floors - 1) * STEP;
  HEAD = TOP + 3.79;
  ACCENT = Array.from(
    { length: count },
    (_, i) => [0x307ffe, 0x0bc6ac, 0x9d72ff, 0xe99c38, 0xeb6778, 0x378bb4][i % 6]
  );
  LIGHTS = Array.from(
    { length: count },
    (_, i) => ['#94d6ff', '#8cffe3', '#dec2ff', '#ffce98', '#ffbfca', '#aae2ff'][i % 6]
  );
  const renderer = new T.WebGLRenderer({
    canvas,
    antialias: true,
    alpha: true,
    powerPreference: 'high-performance',
  });
  const scene = new T.Scene(),
    camera = new T.OrthographicCamera(-1, 1, 1, -1, 0.1, 2 * TOP + 150);
  scene.add(new T.HemisphereLight(0xf2f6ff, 0xc3c7db, 1.62));
  for (const [x, y, z, color, power] of [
    [7, 15, 9, 0xfff5e3, 1.94],
    [-9, 5, 4, 0xc2deff, 1.01],
    [4, 3, -9, 0xf7e3c2, 1.4],
  ]) {
    const light = new T.DirectionalLight(color, power);
    light.position.set(x, y, z);
    scene.add(light);
  }
  const buttons = [],
    update = makeWorld(scene, buttons);
  const tag = document.querySelector('#camTag'),
    levels = [...document.querySelectorAll('#levels button')];
  const v = new T.Vector3(),
    aim = new T.Vector3(),
    ray = new T.Raycaster();
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  let snapshot,
    watch = 1,
    lens = 'plan',
    yaw,
    pitch,
    zoom,
    pinned = 0,
    all = false,
    active = true,
    dirty = true;
  let poses = [],
    prev = [],
    next = [],
    started = 0,
    duration = 0,
    frame = 0,
    prevRender = 0,
    zoomHeight = 0,
    ready = false,
    focusHeight = 0;
  let drag = null,
    animateTo = 0,
    changed = true;
  function request() {
    dirty = true;
    if (!frame && lens !== 'plan' && active && !document.hidden)
      frame = requestAnimationFrame(render);
  }
  function feed(s, id) {
    const now = performance.now(),
      old = snapshot;
    if (id !== watch) {
      watch = id;
      pinned = 0;
      changed = true;
    }
    const jump =
      !old ||
      s.epoch !== old.epoch ||
      s.time < old.time ||
      s.time - old.time > 3 ||
      now - started > 750 ||
      !s.playing ||
      reduce.matches;
    if (jump || s.time !== old.time) {
      next = s.cars.map((x) => ({ y: toFloor(x.pos), door: x.door }));
      prev = jump || !poses.length ? next : poses;
      duration = jump ? 0 : clamp(now - started, 62, 210);
      started = now;
      if (!old || s.epoch !== old.epoch) {
        pinned = 0;
        ready = false;
      }
    }
    snapshot = s;
    request();
  }
  function resize() {
    const w = canvas.clientWidth,
      h = canvas.clientHeight;
    if (!w || !h) return false;
    const dpr = Math.min(2, Math.max(1.2, devicePixelRatio), Math.sqrt(2600000 / (w * h)));
    const pw = Math.round(w * dpr),
      ph = Math.round(h * dpr);
    if (canvas.width !== pw || canvas.height !== ph) {
      renderer.setSize(pw, ph, false);
      ready = false;
    }
    return w / h;
  }
  function reset() {
    yaw = rad(lens === 'cab' ? 25 : lens === 'shaft' ? -18 : -13);
    pitch = rad(lens === 'cab' ? 13 : lens === 'shaft' ? 10 : 7);
    all = false;
    zoom = 1;
    pinned = 0;
    changed = true;
    request();
  }
  function view(k) {
    lens = k;
    reset();
    if (lens === 'plan') {
      snapshot = null;
      ready = false;
    }
  }
  function command(k, value) {
    if (k === 'home') {
      reset();
      return;
    }
    if (k === 'floor') {
      all = false;
      pinned = value === pinned ? 0 : value;
      zoom = 1;
    }
    if (k === 'all') {
      all = !all;
      pinned = 0;
      zoom = 1;
    }
    if (k === 'in' || k === 'out') {
      if (all) {
        zoom = focusHeight / (zoomHeight || 38);
        all = false;
      }
      zoom = clamp(zoom * (k === 'in' ? 1.255 : 1 / 1.255), 0.33, 4.4);
    }
    changed = true;
    request();
  }
  function frameCamera(now, aspect, dt) {
    const cab = lens === 'cab',
      height = poses[watch - 1].y;
    const ys = poses.map((p) => p.y),
      bottom = Math.min(...ys),
      top = Math.max(...ys);
    const overview = lens === 'shaft' && !pinned && !all && zoom === 1;
    const full = Math.max(TOP + 8, (PITCH * count + 3.7) / aspect);
    const nominal = cab
      ? Math.max(4.88, 5.35 / aspect)
      : Math.max(count === 1 ? 8 : 12.4, (PITCH * count + 3.7) / aspect);
    focusHeight = nominal;
    const span = overview ? Math.max(nominal, top - bottom + 6.42) : nominal;
    const h = all ? full : clamp(span / zoom, 3.4, full);
    const follow = (pinned ? toFloor(pinned) : height) + 1.32;
    const y = overview ? (bottom + top) / 2 + 1.32 : follow;
    const cy =
      all || h >= TOP + 5.35 ? (TOP + 2.91) / 2 : clamp(y, -1.16 + h / 2, TOP + 4.31 - h / 2);
    const extent = h * aspect * 0.5;
    const shift = all
      ? 0
      : clamp(Math.min(1, Math.max(0, ((PITCH * count + 3.7) / 2 - extent) / 3.6)), 0, 1);
    const cx = (watch - 1 - origin()) * PITCH * (cab && !all ? 1 : shift);
    v.set(cx, cy, lens === 'lobby' ? 0.15 : -0.64);
    if (changed) {
      animateTo = now + 630;
      changed = false;
    }
    const alpha = !ready || reduce.matches ? 1 : 1 - Math.exp(-dt / (now < animateTo ? 79 : 42));
    aim.lerp(v, alpha);
    zoomHeight += (h - zoomHeight) * alpha;
    const half = zoomHeight * 0.5;
    camera.top = half;
    camera.bottom = -half;
    camera.right = half * aspect;
    camera.left = -camera.right;
    camera.position
      .set(Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch))
      .multiplyScalar(TOP + 65)
      .add(aim);
    camera.lookAt(aim);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
    ready = true;
    const title = all
      ? floors + ' 层全景'
      : pinned
        ? '定位 ' + pinned + ' 层'
        : overview
          ? count + ' 梯联动'
          : watch + ' 号梯' + (cab ? '  轿厢跟随' : '  层站跟随');
    if (tag.textContent !== title) {
      tag.textContent = title;
      levels.forEach((el) => el.classList.toggle('pinned', Number(el.dataset.look) === pinned));
      document.querySelector('[data-cam="all"]').classList.toggle('pinned', all);
    }
    return aim.distanceTo(v) > 0.002 || Math.abs(zoomHeight - h) > 0.002;
  }
  function render(now) {
    frame = 0;
    if (!snapshot || document.hidden || !active || lens === 'plan') return;
    try {
      const aspect = resize();
      if (!aspect) return;
      const t = duration ? clamp((now - started) / duration, 0, 1) : 1;
      const dt = clamp(now - prevRender, 1, 100);
      poses = next.map((p, i) => (t === 1 ? p : tween(prev[i], p, t)));
      const moving = frameCamera(now, aspect, dt);
      if (dirty || moving || t < 1) {
        update(snapshot, poses, lens === 'lobby', snapshot.time);
        renderer.render(scene, camera);
        prevRender = now;
        dirty = false;
      }
      if (t < 1 || moving) {
        dirty = true;
        frame = requestAnimationFrame(render);
      }
    } catch (e) {
      onFailure(e);
    }
  }
  function aimRay(e) {
    const r = canvas.getBoundingClientRect();
    ray.setFromCamera(
      { x: ((e.clientX - r.left) / r.width) * 2 - 1, y: 1 - ((e.clientY - r.top) / r.height) * 2 },
      camera
    );
    if (lens === 'lobby') return ray.intersectObjects(buttons, false)[0]?.object.userData;
  }
  function choose(e) {
    const key = aimRay(e);
    if (key) {
      if (e.detail === 1) onCall(key.floor, key.way);
      return;
    }
    const pt = ray.ray.intersectPlane(
      new T.Plane(new T.Vector3(0, 0, 1), lens === 'lobby' ? -0.46 : 0),
      new T.Vector3()
    );
    if (!pt || pt.y < -1.2 || pt.y > TOP + 4.75 || Math.abs(pt.x) > (count / 2) * PITCH) return;
    onSelect(clamp(Math.round(pt.x / PITCH + origin()) + 1, 1, count));
    if (e.detail === 2) onCloseUp();
  }
  canvas.addEventListener('pointerdown', (e) => {
    if (!e.isPrimary || e.button !== 0) return;
    canvas.setPointerCapture(e.pointerId);
    drag = { x: e.clientX, y: e.clientY, az: yaw, el: pitch, dist: 0 };
  });
  canvas.addEventListener('pointermove', (e) => {
    if (!e.isPrimary) return;
    if (!drag || drag.done) {
      const key = aimRay(e);
      canvas.classList.toggle('overKey', !!key);
      canvas.title = key ? key.floor + ' 层' + (key.way === 1 ? '上' : '下') + '行外呼' : '';
      return;
    }
    const dx = e.clientX - drag.x,
      dy = e.clientY - drag.y;
    drag.dist = Math.max(drag.dist, Math.hypot(dx, dy));
    if (drag.dist < 4) return;
    yaw = clamp(drag.az - dx * 0.006, -1.35, 1.35);
    pitch = clamp(drag.el + dy * 0.005, -0.52, 0.75);
    request();
  });
  canvas.addEventListener('click', (e) => {
    if (drag && drag.dist < 4) choose(e);
    drag = null;
  });
  canvas.addEventListener('pointerup', () => {
    if (drag) drag.done = true;
  });
  canvas.addEventListener('pointercancel', () => {
    drag = null;
  });
  canvas.addEventListener(
    'wheel',
    (e) => {
      if (!e.deltaY || e.ctrlKey) return;
      e.preventDefault();
      command(e.deltaY < 0 ? 'in' : 'out');
    },
    { passive: false }
  );
  const obs = new ResizeObserver(request);
  obs.observe(canvas);
  const seen = new IntersectionObserver(([entry]) => {
    active = entry.isIntersecting;
    if (active) request();
  });
  seen.observe(canvas);
  document.addEventListener('visibilitychange', request);
  function destroy() {
    active = false;
    lens = 'plan';
    if (frame) cancelAnimationFrame(frame);
    seen.disconnect();
    obs.disconnect();
    document.removeEventListener('visibilitychange', request);
    scene.traverse((x) => {
      x.geometry?.dispose();
      x.material?.map?.dispose();
      x.material?.dispose();
      if (x.isInstancedMesh) x.dispose();
    });
    renderer.dispose();
    renderer.forceContextLoss();
  }
  return { view, feed, command, destroy };
}
