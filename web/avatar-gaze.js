/* Regard de KIRA : traduit la position de ton visage dans l'image de la caméra en direction du regard. Sans réseau ni DOM. */
(function (root) {
  "use strict";
  const GAIN = 2.6;          // ton visage bouge peu devant l'écran : on amplifie pour que son regard se voie
  const NEUTRAL_Y = 0.42;    // assis devant l'écran, ton visage est un peu au-dessus du milieu de l'image : c'est « droit devant »
  const LOST_MS = 1800;      // sans visage depuis ce délai, elle revient au pointeur (ou au centre)

  const clamp = (v) => Math.max(-1, Math.min(1, v));

  /* box = { originX, originY, width, height } en pixels de l'image (w × h). La caméra voit « à l'envers » : si tu es à
     droite de l'écran, ton visage est à gauche de l'image brute, et KIRA doit regarder vers la droite. */
  function gazeFromBox(box, w, h) {
    if (!box || !(w > 0) || !(h > 0)) return null;
    const cx = (box.originX + box.width / 2) / w;
    const cy = (box.originY + box.height * 0.4) / h;   // entre les yeux plutôt qu'au centre du visage
    return { x: clamp((0.5 - cx) * 2 * GAIN), y: clamp((cy - NEUTRAL_Y) * 2 * GAIN) };
  }

  /* Lissage exponentiel : dt en ms, tau = durée caractéristique (plus petit = plus nerveux). */
  function smooth(prev, next, dt, tau) {
    const k = 1 - Math.exp(-Math.max(0, dt) / tau);
    return { x: prev.x + (next.x - prev.x) * k, y: prev.y + (next.y - prev.y) * k };
  }

  /* Ce que KIRA regarde : ton visage s'il est vu récemment, sinon le pointeur. */
  function target(face, seenAt, now, pointer) {
    if (face && now - seenAt < LOST_MS) return { x: face.x, y: face.y, source: "face" };
    return { x: pointer.x, y: pointer.y, source: "pointer" };
  }

  /* Un seul visage compte : le plus grand (le plus proche de l'écran). */
  function biggest(detections) {
    let best = null, area = 0;
    for (const d of detections || []) {
      const b = d && d.boundingBox;
      if (!b) continue;
      const a = b.width * b.height;
      if (a > area) { area = a; best = b; }
    }
    return best;
  }

  const api = { gazeFromBox, smooth, target, biggest, GAIN, LOST_MS };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.KiraGaze = api;
})(typeof window !== "undefined" ? window : globalThis);
