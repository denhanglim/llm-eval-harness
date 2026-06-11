/* Eval/HARNESS — ambient point field ("the model space").
   Pure enhancement: dynamic import, so an offline CDN or an old browser
   simply means no background — the dashboard is untouched. */
(async () => {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const canvas = document.getElementById("field");
  if (!canvas) return;

  let THREE;
  try {
    THREE = await import("three");
  } catch {
    return; // no CDN, no scene — fine
  }

  const renderer = new THREE.WebGLRenderer({
    canvas, alpha: true, antialias: false, powerPreference: "low-power",
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(48, 1, 0.1, 100);
  camera.position.set(0, 2.1, 7.5);
  camera.lookAt(0, 0, 0);

  // Grid of points, gently undulating — a quiet field being measured.
  const COLS = 130, ROWS = 56, SPACING = 0.22;
  const COUNT = COLS * ROWS;
  const positions = new Float32Array(COUNT * 3);
  const colors = new Float32Array(COUNT * 3);
  const ink = new THREE.Color(0x9a958a);
  const cobalt = new THREE.Color(0x2436e8);

  let i = 0;
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      positions[i * 3] = (c - COLS / 2) * SPACING;
      positions[i * 3 + 1] = 0;
      positions[i * 3 + 2] = (r - ROWS / 2) * SPACING;
      const tint = Math.random() < 0.045 ? cobalt : ink;
      colors[i * 3] = tint.r; colors[i * 3 + 1] = tint.g; colors[i * 3 + 2] = tint.b;
      i++;
    }
  }

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));

  const material = new THREE.PointsMaterial({
    size: 0.028, vertexColors: true, transparent: true, opacity: 0.85,
    depthWrite: false,
  });
  const points = new THREE.Points(geometry, material);
  scene.add(points);

  // Pointer parallax (desktop only, throttled by rAF anyway)
  const target = { x: 0, y: 0 };
  window.addEventListener("pointermove", (e) => {
    target.x = (e.clientX / window.innerWidth - 0.5) * 0.35;
    target.y = (e.clientY / window.innerHeight - 0.5) * 0.18;
  }, { passive: true });

  function resize() {
    const w = window.innerWidth;
    const h = Math.max(window.innerHeight * 0.9, 480);
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  window.addEventListener("resize", resize, { passive: true });
  resize();

  const pos = geometry.attributes.position;
  let frame = 0;

  function tick(t) {
    requestAnimationFrame(tick);
    // Skip work entirely when hidden or off the overview page.
    if (document.hidden || document.body.dataset.view !== "overview") return;
    frame++;
    if (frame % 2) return; // 30fps is plenty for ambience

    const time = t * 0.00035;
    for (let n = 0; n < COUNT; n++) {
      const x = pos.array[n * 3];
      const z = pos.array[n * 3 + 2];
      pos.array[n * 3 + 1] =
        Math.sin(x * 0.55 + time * 2.1) * 0.22 +
        Math.cos(z * 0.7 - time * 1.6) * 0.18 +
        Math.sin((x + z) * 0.32 + time) * 0.12;
    }
    pos.needsUpdate = true;

    points.rotation.y += (target.x * 0.25 - points.rotation.y) * 0.04;
    points.rotation.x += (target.y * 0.18 - points.rotation.x) * 0.04;
    renderer.render(scene, camera);
  }

  requestAnimationFrame(tick);
  // First paint, then fade in via CSS.
  renderer.render(scene, camera);
  canvas.classList.add("ready");
})();
