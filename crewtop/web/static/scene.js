const THREE_URL = './vendor/three.module.js';
const PERIOD = 1000 / 30;
const TRAVEL = 1050;
const RADIUS = 4.35;
const TILT = Math.sqrt(3) / 2;

function layout(agents) {
  return agents.map((agent, i) => {
    const angle = 2 * Math.PI * (i - 1) / (agents.length - 1 || 1);
    return {...agent, x: i ? RADIUS * Math.sin(angle) : 0, z: i ? -RADIUS * Math.cos(angle) : 0};
  });
}

// The camera looks down at 60 degrees. Project the same stations into the SVG
// so the labels stay sharp and the map survives loss of the graphics context.
function mapLayer(nodes, flat) {
  function shape(parent, tag, attrs) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
    parent.append(el);
    return el;
  }
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '-300 -300 600 600');
  svg.setAttribute('aria-hidden', 'true');
  if (flat) {
    shape(svg, 'ellipse', {rx:275, ry:238, fill:'#34241f', stroke:'#a06c45', 'stroke-width':3});
    for (const n of nodes.slice(1)) {
      shape(svg, 'line', {x2:n.x*50, y2:n.z*50*TILT, stroke:'#956747', 'stroke-width':3});
    }
  }
  nodes.forEach((n, i) => {
    const group = shape(svg, 'g', {transform:'translate(' + n.x*50 + ' ' + n.z*50*TILT + ')'});
    if (flat) {
      shape(group, 'circle', {r:i ? 25 : 42, fill:'#191419', stroke:n.color, 'stroke-width':6});
      shape(group, 'circle', {r:10, fill:n.signal});
    }
    if (i && nodes.length > 11) return;
    const name = Array.from(n.name);
    const label = name.length > 10 ? name.slice(0,9).join('') + '…' : n.name;
    const w = Math.max(62, Math.min(130, name.length*12 + 24));
    shape(group, 'rect', {x:-w/2, y:i ? 24 : 42, width:w, height:30, rx:10, fill:'#191312'});
    const text = shape(group, 'text', {y:i ? 46 : 64, fill:n.color, 'text-anchor':'middle',
      'font-size':20, 'font-weight':600});
    text.textContent = label;
  });
  return svg;
}

function workshop(T, canvas, context) {
  const renderer = new T.WebGLRenderer({canvas, context, alpha:true, antialias:true});
  const world = new T.Scene();
  const camera = new T.OrthographicCamera(-6, 6, 6, -6, .1, 60);
  camera.position.set(0, 20*TILT, 10);
  camera.lookAt(0, 0, 0);
  const key = new T.DirectionalLight(0xffdab1, 2.1);
  key.position.set(-4, 8, 3);
  const lamp = new T.PointLight(0xffae5b, 18, 7);
  lamp.position.set(0, 2.8, 0);
  world.add(key, lamp, new T.HemisphereLight(0xffeee1, 0x89615d, 1.25));
  const box = new T.BoxGeometry();
  const drum = new T.CylinderGeometry(1, 1, 1, 48);
  const bead = new T.SphereGeometry(1, 12, 8);
  const paints = new Map();
  function part(parent, geo, color, x,y,z, w,h,d, lit=false) {
    const id = color + lit;
    if (!paints.has(id)) paints.set(id, lit ? new T.MeshBasicMaterial({color}) :
      new T.MeshStandardMaterial({color, roughness:.72}));
    const mesh = new T.Mesh(geo, paints.get(id));
    mesh.position.set(x,y,z);
    mesh.scale.set(w,h,d);
    parent.add(mesh);
    return mesh;
  }
  const brass = '#ce9054', walnut = '#51352c', ink = '#211c23';
  // Turned walnut workbench with brass inlay and minute marks.
  part(world, drum, ink, 0,-.42,0, 5.59,.55,5.59);
  part(world, drum, brass, 0,-.19,0, 5.61,.09,5.61);
  part(world, drum, '#402c25', 0,-.08,0, 5.53,.16,5.53);
  part(world, drum, brass, 0,.01,0, 3.35,.02,3.35);
  part(world, drum, '#302322', 0,.03,0, 3.31,.02,3.31);
  part(world, drum, '#996037', 0,.05,0, 1.58,.02,1.58);
  part(world, drum, walnut, 0,.065,0, 1.51,.02,1.51);
  for (let i=0; i<48; i++) {
    const a = i*Math.PI/24;
    part(world, box, brass, 5.28*Math.sin(a),.02,5.28*Math.cos(a), .055,.03,i%4 ? .12 : .32).rotation.y = a;
  }
  const stations = new T.Group();
  world.add(stations);
  const parcels = new Map();
  let size = 0;
  return {
    rebuild(nodes) {
      stations.clear();
      parcels.clear();
      nodes.forEach((n, i) => {
        if (i) {
          part(stations, box, brass, n.x/2,.06,n.z/2, .055,.03,RADIUS).rotation.y = Math.atan2(n.x,n.z);
          const parcel = part(stations, box, '#ffe2a0', 0,0,0, .29,.29,.29,true);
          parcels.set(n.name, parcel);
        }
        const bot = new T.Group();
        stations.add(bot);
        bot.position.set(n.x,.08,n.z);
        bot.scale.setScalar(i ? Math.min(1, 14/nodes.length) : 1.38);
        part(bot, drum, ink, 0,.08,0, .76,.16,.76);
        part(bot, drum, n.color, 0,.18,0, .72,.065,.72,true);
        part(bot, drum, walnut, 0,.24,0, .65,.1,.65);
        // Enamel desk automata with visor, twin lamps and a signal beacon.
        part(bot, box, n.color, 0,.63,0, .96,.71,.78);
        const face = new T.Group();
        bot.add(face);
        face.position.set(0,1.005,.37);
        face.rotation.x = -.84;
        part(face, box, ink, 0,0,0, .85,.5,.14);
        for (const side of [-1,1]) {
          part(face, bead, '#fff1bb', side*.19,0,.09, .066,.094,.05,true);
          part(bot, drum, brass, side*.53,.57,0, .12,.36,.12);
        }
        part(bot, drum, brass, 0,1.1,-.24, .04,.4,.04);
        part(bot, bead, n.signal, 0,1.38,-.24, .17,.17,.17,true);
      });
    },
    draw(width, packets, now) {
      if (size !== width) {
        size = width;
        renderer.setPixelRatio(Math.min(1.5, window.devicePixelRatio || 1));
        renderer.setSize(size, size, false);
      }
      for (const [name, parcel] of parcels) {
        const packet = packets.get(name);
        parcel.visible = Boolean(packet);
        if (!packet) continue;
        const t = (now - packet.start) / TRAVEL;
        parcel.position.set(packet.node.x*t, 1.5 + Math.sin(t*Math.PI), packet.node.z*t);
        parcel.rotation.y = t*Math.PI;
      }
      renderer.render(world, camera);
    },
    dispose() {
      for (const geometry of [box, drum, bead]) geometry.dispose();
      for (const paint of paints.values()) paint.dispose();
      renderer.dispose();
    }
  };
}

// Snapshots contain Manager first, then workers. Dispatches can precede the
// working status event, so hold them briefly without running an idle loop.
export function openScene(host) {
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const canvas = document.createElement('canvas');
  canvas.setAttribute('aria-hidden', 'true');
  let engine, nodes = [], signature, closed = false, flat = false;
  let frame = 0, timer = 0, last = -Infinity;
  const packets = new Map();
  const pending = new Map();

  function cancel() {
    cancelAnimationFrame(frame);
    clearTimeout(timer);
    frame = timer = 0;
  }
  function fallback() {
    if (closed || flat) return;
    flat = true;
    cancel();
    packets.clear();
    pending.clear();
    engine?.dispose();
    engine = null;
    host.replaceChildren(mapLayer(nodes, true));
  }
  function draw() {
    cancel();
    if (closed || !engine || document.hidden || !host.clientWidth) return;
    const now = performance.now();
    const wait = last + PERIOD - now;
    if (wait > 0) {
      timer = setTimeout(draw, Math.ceil(wait));
      return;
    }
    for (const [name, p] of packets) {
      if (now - p.start >= TRAVEL) packets.delete(name);
    }
    last = now;
    try { engine.draw(host.clientWidth, packets, now); }
    catch { fallback(); return; }
    if (packets.size) frame = requestAnimationFrame(draw);
  }
  function rebuild() {
    if (flat) host.replaceChildren(mapLayer(nodes, true));
    if (!engine) return;
    try {
      engine.rebuild(nodes);
      host.replaceChildren(canvas, mapLayer(nodes, false));
      draw();
    } catch { fallback(); }
  }
  function lost(event) { event.preventDefault(); fallback(); }
  function visibility() { if (document.hidden) cancel(); else draw(); }
  function preference() { if (motion.matches) fallback(); }
  canvas.addEventListener('webglcontextlost', lost);
  document.addEventListener('visibilitychange', visibility);
  motion.addEventListener('change', preference);
  let width = host.clientWidth;
  const observer = new ResizeObserver(() => {
    if (width === host.clientWidth) return;
    width = host.clientWidth;
    draw();
  });
  observer.observe(host);
  async function start() {
    try {
      if (motion.matches) return fallback();
      const context = canvas.getContext('webgl2', {alpha:true, antialias:true});
      if (!context) return fallback();
      const T = await import(THREE_URL);
      if (closed || flat) return;
      engine = workshop(T, canvas, context);
      rebuild();
    } catch { fallback(); }
  }
  start();
  return {
    update(agents) {
      const next = JSON.stringify(agents);
      if (closed || signature === next) return;
      signature = next;
      nodes = layout(agents);
      const now = performance.now();
      for (const [name, sent] of pending) {
        const node = nodes.find(n => n.name === name);
        if (node?.status === 'working' && now - sent < TRAVEL) {
          packets.set(name, {node, start:now});
        }
        if (!node || node.status !== 'idle' || now - sent >= TRAVEL) pending.delete(name);
      }
      for (const [name, p] of packets) {
        const node = nodes.slice(1).find(n => n.name === name);
        if (!node || node.status !== 'working') packets.delete(name);
        else p.node = node;
      }
      rebuild();
    },
    dispatch(name) {
      if (closed || flat || document.hidden) return;
      const node = nodes.slice(1).find(n => n.name === name);
      if (!node) return;
      if (node.status !== 'working') {
        pending.set(name, performance.now());
        return;
      }
      packets.set(name, {node, start:performance.now()});
      draw();
    },
    close() {
      closed = true;
      cancel();
      observer.disconnect();
      document.removeEventListener('visibilitychange', visibility);
      motion.removeEventListener('change', preference);
      canvas.removeEventListener('webglcontextlost', lost);
      engine?.dispose();
      engine = null;
      packets.clear();
      pending.clear();
      host.replaceChildren();
    }
  };
}
