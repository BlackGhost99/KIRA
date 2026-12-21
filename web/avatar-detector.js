/* Détecteur de visage de KIRA, dans un worker : l'analyse (≈ 70 ms) ne fige plus l'animation du visage.
   Reçoit une image réduite, renvoie le cadre du plus grand visage (en pixels de cette image). Rien ne sort du PC. */
import { FilesetResolver, FaceDetector } from "/avatar-vendor/vision_bundle.mjs";

let detector = null;

async function load() {
  const files = await FilesetResolver.forVisionTasks("/avatar-vendor/wasm", true);
  return FaceDetector.createFromOptions(files, {
    baseOptions: { modelAssetPath: "/avatar-vendor/blaze_face_short_range.tflite", delegate: "CPU" },
    runningMode: "VIDEO", minDetectionConfidence: 0.5,
  });
}

self.onmessage = async (e) => {
  const m = e.data;
  if (m.type === "init") {
    try { detector = await load(); self.postMessage({ type: "ready" }); }
    catch (err) { self.postMessage({ type: "error", message: String((err && err.message) || err) }); }
  } else if (m.type === "frame") {
    let boxes = [];
    try {
      if (detector) boxes = detector.detectForVideo(m.bitmap, m.t).detections.map((d) => d.boundingBox);
    } catch (err) { self.postMessage({ type: "warn", message: String((err && err.message) || err) }); }
    const w = m.bitmap.width, h = m.bitmap.height;
    m.bitmap.close();
    self.postMessage({ type: "face", boxes, w, h });
  }
};
