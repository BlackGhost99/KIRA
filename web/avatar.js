/* Visage de KIRA : elle écoute, réfléchit et parle. Pas de chat à lire : la voix d'abord, le texte en sous-titre.
   Même serveur et même session que l'interface (cookies), aucun service externe. */
(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const T = window.KiraSpeechText;
  const G = window.KiraGaze;
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const synth = window.speechSynthesis;

  const S = {
    state: "idle",       // idle | listening | thinking | speaking | paused
    muted: false,        // voix coupée : sous-titres seulement
    mic: true,           // le micro reste ouvert en permanence (Espace le coupe / le rouvre)
    rec: null,           // reconnaissance vocale en cours
    utter: "",           // ce que tu es en train de dire
    turnTimer: null,     // silence qui marque la fin de ta phrase
    openUntil: 0,        // jusqu'à quand la conversation reste ouverte (plus besoin de dire « Kira »)
    spoken: "",          // ce que KIRA est en train de dire (pour ne pas s'entendre elle-même)
    spokeEnd: 0,         // quand elle a fini de parler
    convId: null,
    abort: null,
    mouth: 0,            // ouverture visée 0..1
    mouthNow: 0,
    voice: null,
    cam: { on: false, stream: null, detector: null, face: null, seenAt: 0, lastDetect: 0, lastTime: -1, starting: false },
    watch: false,        // « Elle me voit » : des images de la caméra partent avec chaque message (jamais retenu d'une session à l'autre)
    frames: [], frameTimer: null,   // les 3 dernières petites images, en mémoire seulement
  };
  try { S.convId = sessionStorage.getItem("kira-avatar-conv"); } catch (e) { /* stockage refusé : on continue sans */ }

  // ---------- affichage ----------
  function setState(next) {
    S.state = next;
    document.body.dataset.state = next;
  }
  function caption(text) { $("#caption").textContent = text || ""; }
  function hint(text) { $("#hint").textContent = text || ""; }
  function pressed(id, on) { $(id).setAttribute("aria-pressed", on ? "true" : "false"); }

  // ---------- réseau ----------
  async function call(path, options = {}) {
    const headers = { "X-KIRA-CSRF": "1", ...(options.body !== undefined ? { "Content-Type": "application/json" } : {}) };
    return fetch(path, { credentials: "same-origin", ...options, headers });
  }

  async function ensureLogin() {
    let res = await call("/api/auth/me");
    if (res.status === 401) {
      const refreshed = await call("/api/auth/refresh", { method: "POST" });
      if (refreshed.ok) res = await call("/api/auth/me");
    }
    if (res.ok) return true;
    $("#login").hidden = false;
    $("#pw").focus();
    return false;
  }

  async function onLogin(e) {
    e.preventDefault();
    $("#login-error").textContent = "";
    try {
      const res = await call("/api/auth/login", { method: "POST", body: JSON.stringify({ password: $("#pw").value }) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || "Connexion impossible.");
      $("#pw").value = "";
      $("#login").hidden = true;
      startConversation();
    } catch (err) {
      $("#login-error").textContent = err instanceof TypeError ? "Impossible de joindre KIRA." : err.message;
    }
  }

  async function ask(text, image) {
    stopSpeaking();
    if (S.abort) S.abort.abort();            // une nouvelle question remplace celle qui était en cours
    S.openUntil = Date.now() + T.WINDOW_MS;
    caption(text);
    setState("thinking");
    hint("");
    S.abort = new AbortController();
    let answered = false;
    const payload = { message: text, conversation_id: S.convId };
    if (Array.isArray(image)) payload.images = image;      // courte série (de la plus ancienne à la plus récente) : pour voir un geste
    else if (image) payload.image = image;
    try {
      let res = await call("/api/chat", { method: "POST", body: JSON.stringify(payload), signal: S.abort.signal });
      if (res.status === 401 && (await call("/api/auth/refresh", { method: "POST" })).ok) {
        res = await call("/api/chat", { method: "POST", body: JSON.stringify(payload), signal: S.abort.signal });
      }
      if (res.status === 401) { $("#login").hidden = false; throw new Error("Reconnecte-toi."); }
      if (!res.ok) throw new Error("KIRA n'a pas pu répondre (" + res.status + ").");
      const reader = res.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const chunk = await reader.read();
        if (chunk.done) break;
        buf += dec.decode(chunk.value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const block = buf.slice(0, i);
          buf = buf.slice(i + 2);
          for (const line of block.split("\n")) {
            if (!line.startsWith("data: ")) continue;
            let ev;
            try { ev = JSON.parse(line.slice(6)); } catch (e) { continue; }
            if (ev.type === "conversation") {
              S.convId = ev.id;
              try { sessionStorage.setItem("kira-avatar-conv", String(ev.id)); } catch (e) { /* ignoré */ }
            } else if (ev.type === "status") {
              hint(ev.text || "");
            } else if (ev.type === "message") {
              answered = true;
              say(ev.content || "");
            } else if (ev.type === "error") {
              answered = true;
              fail(ev.message || "Erreur.");
            }
          }
        }
      }
      if (!answered) fail("Je n'ai pas reçu de réponse.");
    } catch (err) {
      if (err.name !== "AbortError") fail(err.message || "Connexion perdue.");
    } finally {
      S.abort = null;
    }
  }

  function fail(message) {
    const failure = T.engineFailure(message);
    if (failure && failure.kind === "private") {
      // La conversation est devenue privée (KIRA a lu des données personnelles) et aucun moteur n'est déclaré « de confiance » :
      // on repart sur une conversation neuve pour ne pas rester bloqué.
      S.convId = null;
      try { sessionStorage.removeItem("kira-avatar-conv"); } catch (e) { /* ignoré */ }
      message = "Cette conversation touchait à des données privées et aucun moteur n'est déclaré de confiance : je repars sur une conversation neuve. Redis-moi ta demande.";
    } else if (failure) {
      // Des moteurs ont été essayés et ont tous échoué (clé refusée, modèle retiré, quota…) : on dit la vraie cause, pas la confidentialité.
      message = "Aucun moteur d'IA n'a pu me répondre (" + failure.detail + "). Vérifie les clés et les modèles dans le fichier .env de KIRA.";
    }
    caption(message);
    hint("");
    setState("idle");
  }

  // ---------- voix de KIRA ----------
  function pickVoice() {
    if (!synth) return null;
    const voices = synth.getVoices().filter((v) => /^fr/i.test(v.lang));
    const rank = (v) => (/natural|online/i.test(v.name) ? 0 : 1) + (/^fr-FR/i.test(v.lang) ? 0 : 0.5);
    return voices.sort((a, b) => rank(a) - rank(b))[0] || null;
  }
  if (synth) synth.addEventListener("voiceschanged", () => { S.voice = pickVoice(); });
  function say(markdown) {
    const { spoken, truncated, skipped } = T.cleanForSpeech(markdown);
    caption(String(markdown || "").trim());
    hint(truncated ? "Je n'ai dit que le début : le reste est écrit." : skipped ? "Le code ou le tableau est écrit, pas dit." : "");
    if (S.muted || !synth || !spoken) { setState("idle"); S.openUntil = Date.now() + T.WINDOW_MS; return; }
    const u = new SpeechSynthesisUtterance(spoken);
    u.lang = "fr-FR";
    u.voice = S.voice || pickVoice();
    u.rate = 1.03;
    u.onstart = () => setState("speaking");
    u.onboundary = () => { S.mouth = 1; };
    u.onend = () => { finishSpeaking(); };
    u.onerror = (e) => {
      finishSpeaking();
      if (e && e.error === "not-allowed") hint("Clique une fois dans la fenêtre pour que je puisse parler.");
    };
    S.spoken = spoken;
    setState("speaking");
    synth.cancel();
    synth.speak(u);
  }
  function finishSpeaking() {
    S.mouth = 0;
    S.spokeEnd = Date.now();
    S.openUntil = Date.now() + T.WINDOW_MS;   // la conversation reste ouverte : tu peux répondre sans dire « Kira »
    if (S.state === "speaking" || S.state === "thinking") setState(S.mic ? "listening" : "idle");
    if (S.mic) hint("Je t'écoute.");
  }
  function stopSpeaking() {
    if (synth) synth.cancel();
    S.mouth = 0;
  }
  // La voix des navigateurs exige un premier geste de ta part : le premier clic ou la première touche la débloque.
  let unlocked = false;
  function unlockVoice() {
    if (unlocked || !synth) return;
    unlocked = true;
    try { const u = new SpeechSynthesisUtterance(" "); u.volume = 0; synth.speak(u); } catch (e) { /* ignoré */ }
  }
  window.addEventListener("pointerdown", unlockVoice, { once: true });
  window.addEventListener("keydown", unlockVoice, { once: true });

  // ---------- écoute (toujours ouverte, dans les deux sens) ----------
  // Le micro ne se coupe jamais pendant qu'elle réfléchit ou parle : si tu parles par-dessus elle, elle se tait et t'écoute.
  function startRec() {
    if (S.rec || !S.mic || !SR || S.state === "paused" || !$("#login").hidden) return;
    const rec = new SR();
    rec.lang = "fr-FR";
    rec.continuous = true;
    rec.interimResults = true;
    S.rec = rec;
    rec.onstart = () => {
      if (S.state === "idle") setState("listening");
      if (!S.spoken || S.state === "listening") hint("Je t'écoute : dis « Kira » ou « bonjour ».");
    };
    rec.onresult = (e) => {
      let text = "", final = false;
      for (let i = 0; i < e.results.length; i++) {
        text += e.results[i][0].transcript + " ";
        final = e.results[i].isFinal;
      }
      text = text.trim();
      if (!text) return;
      const now = Date.now();
      const talking = S.state === "speaking";
      // Sa propre voix captée par le micro : on l'ignore (casque conseillé pour une vraie conversation).
      if ((talking || now - S.spokeEnd < 1500) && T.echoLike(text, S.spoken)) return;
      if (talking && text.length >= 3) { stopSpeaking(); setState("listening"); }   // tu coupes la parole : elle s'arrête
      S.utter = text;
      if (S.state !== "thinking") caption(text);
      clearTimeout(S.turnTimer);
      S.turnTimer = setTimeout(submitUtter, final ? 150 : 1000);                    // une seconde de silence = fin de ta phrase
    };
    rec.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        S.mic = false;
        pressed("#btn-mic", true);
        hint("Le micro est refusé : autorise-le dans les réglages du navigateur.");
      } else if (e.error === "network") {
        hint("La reconnaissance vocale du navigateur a besoin d'Internet.");
      }
    };
    rec.onend = () => {
      S.rec = null;
      if (S.mic) setTimeout(startRec, 250);    // le navigateur coupe après un silence : on relance aussitôt
    };
    try { rec.start(); } catch (err) { S.rec = null; }
  }
  function restartRec() {
    if (S.rec) { try { S.rec.abort(); } catch (e) { /* déjà arrêtée */ } }   // repart d'une liste de résultats vide
  }
  function submitUtter() {
    const text = S.utter.trim();
    S.utter = "";
    restartRec();
    if (!text) return;
    const r = T.interpret(text, Date.now(), S.openUntil);
    if (r.stop) { stopSpeaking(); stopRequest(); setState(S.mic ? "listening" : "idle"); caption(""); return; }
    if (r.accept) { askOrLook(r.command); return; }
    if (r.called) {                              // « Kira » tout seul
      S.openUntil = Date.now() + T.WINDOW_MS;
      say("Oui ?");
      return;
    }
    if (S.state === "listening") caption("");    // pas pour moi : je ne retiens rien
  }
  // « Kira, regarde-moi » : UNE image de la caméra part vers le moteur d'IA, seulement sur ta demande, et n'est pas gardée.
  function captureFrame(width = 640, quality = 0.75) {
    const v = $("#cam");
    if (!S.cam.on || !v || v.readyState < 2 || !v.videoWidth) return null;
    const canvas = document.createElement("canvas");
    canvas.width = width; canvas.height = Math.round(width * v.videoHeight / v.videoWidth);
    canvas.getContext("2d").drawImage(v, 0, 0, canvas.width, canvas.height);
    const url = canvas.toDataURL("image/jpeg", quality);
    return { mime: "image/jpeg", b64: url.slice(url.indexOf(",") + 1) };
  }
  // « Elle me voit » garde en mémoire (jamais écrites, jamais envoyées seules) les 3 dernières petites images, une toutes les 0,6 s :
  // au moment d'envoyer ton message elles partent avec l'image actuelle, pour qu'elle voie un geste et pas seulement une pose.
  function startFrames() {
    stopFrames();
    S.frameTimer = setInterval(() => {
      const f = captureFrame(320, 0.6);
      if (f) { S.frames.push(f); if (S.frames.length > 3) S.frames.shift(); }
    }, 600);
  }
  function stopFrames() {
    if (S.frameTimer) clearInterval(S.frameTimer);
    S.frameTimer = null; S.frames = [];
  }
  // ---------- reconnaissance de ton visage ----------
  // Tout se calcule sur ce PC par le serveur local (OpenCV) ; aucun moteur d'IA n'intervient, la photo n'est pas gardée.
  // Ce n'est jamais une preuve d'identité : un indice, rien de plus.
  async function faceRequest(path, method, image) {
    const res = await call(path, { method, body: image ? JSON.stringify({ image }) : undefined });
    const data = await res.json().catch(() => ({}));
    return { ok: res.ok, status: res.status, data };
  }
  function needCamera() {
    const image = captureFrame();
    if (!image) { S.openUntil = Date.now() + T.WINDOW_MS; say("Ma caméra est éteinte. Allume-la avec le bouton Caméra, ou la touche C, puis redemande-moi."); }
    return image;
  }
  async function whoAmI() {
    const image = needCamera();
    if (!image) return;
    hint("Je regarde qui tu es… (calcul sur ce PC, rien n'est envoyé)");
    try {
      const r = await faceRequest("/api/face/check", "POST", image);
      const d = r.data;
      if (!r.ok) { say(d.error || "Je n'ai pas pu te regarder."); return; }
      if (!d.faces) say("Je ne vois aucun visage. Mets-toi face à la caméra, avec de la lumière devant toi.");
      else if (!d.enrolled) say("Je ne t'ai pas encore appris. Dis « retiens mon visage » ou appuie sur « Retenir mon visage ».");
      else if (d.match) say("Oui, je te reconnais, Brice.");
      else say("Je ne te reconnais pas. Si c'est bien toi, mets-toi face à la lumière, ou ajoute une pose avec « Retenir mon visage ».");
      if (d.score !== null && d.score !== undefined) hint("Similarité " + d.score + " (seuil " + d.threshold + "). C'est un indice, pas une preuve.");
    } catch (e) { say("Je n'ai pas pu joindre mon calcul de visage."); }
  }
  async function enrollFace() {
    if (!needCamera()) return;
    const poses = ["de face", "un peu tourné à gauche", "un peu tourné à droite"];
    let stored = 0;
    for (let i = 0; i < poses.length; i += 1) {
      hint("Pose " + (i + 1) + "/" + poses.length + " : reste " + poses[i] + "…");
      await new Promise((resolve) => setTimeout(resolve, i === 0 ? 1200 : 2200));
      const image = captureFrame();
      if (!image) { say("La caméra s'est éteinte pendant l'enregistrement."); return; }
      try {
        const r = await faceRequest("/api/face/enroll", "POST", image);
        if (!r.ok) { say((r.data.error || "Je n'ai pas pu te retenir.") + (stored ? " (" + stored + " pose(s) déjà gardée(s).)" : "")); return; }
        stored = r.data.enrolled;
      } catch (e) { say("Je n'ai pas pu joindre mon calcul de visage."); return; }
    }
    say("C'est retenu : " + stored + " pose(s) de ton visage, sous forme d'empreintes numériques, sans photo. Demande-moi « qui suis-je ? » pour tester.");
    hint("Pour tout effacer : dis « oublie mon visage ».");
  }
  async function forgetFace() {
    try {
      const r = await faceRequest("/api/face", "DELETE");
      say(r.ok ? "C'est oublié : j'ai effacé " + r.data.forgotten + " pose(s) de ton visage." : (r.data.error || "Je n'ai pas pu l'effacer."));
    } catch (e) { say("Je n'ai pas pu joindre le serveur."); }
  }
  function askOrLook(text) {
    const face = T.faceIntent(text);
    if (face) { ({ who: whoAmI, enroll: enrollFace, forget: forgetFace })[face](); return; }
    const asked = T.lookRequest(text);
    if (!asked && !S.watch) { ask(text); return; }
    const image = captureFrame();
    if (!image) {
      if (!asked) { ask(text); hint("Ma caméra ne donne pas d'image : je te réponds sans te voir."); return; }
      S.openUntil = Date.now() + T.WINDOW_MS;
      say("Ma caméra est éteinte. Allume-la avec le bouton Caméra, ou la touche C, puis redis-moi de te regarder.");
      return;
    }
    const series = S.watch ? S.frames.slice(-3) : [];
    ask(text, series.length ? [...series, image] : image);
    hint(asked && !S.watch ? "Je te regarde… (cette image part vers le moteur d'IA, une seule fois)"
      : "Elle te voit : " + (series.length + 1) + " image(s) récente(s) partent avec ce message.");
  }
  // « Elle me voit » : ce n'est PAS une vidéo en continu, ce sont 4 images fixes (≈ 2 s) jointes à chaque message tant que c'est allumé.
  function toggleWatch() {
    if (S.watch) {
      S.watch = false;
      stopFrames();
      pressed("#btn-see", false);
      hint("Je ne te vois plus : plus aucune image ne part avec tes messages.");
      return;
    }
    S.watch = true;
    pressed("#btn-see", true);
    startFrames();
    if (!S.cam.on) startCamera();
    else hint("Je te vois : 4 images récentes (≈ 2 s) partent avec chacun de tes messages (pas de vidéo, rien n'est gardé).");
  }
  function stopRequest() { if (S.abort) S.abort.abort(); }

  // ---------- animation du visage ----------
  const el = {
    head: $("#head"), halo: $("#halo"), ring: $("#ring"), mouth: $("#mouth"),
    lidL: $("#lid-l"), lidR: $("#lid-r"), pupilL: $("#pupil-l"), pupilR: $("#pupil-r"),
    glintL: $("#glint-l"), glintR: $("#glint-r"),
    browL: $("#brow-l"), browR: $("#brow-r"),
  };
  let nextBlink = 1500, blink = 0, pointer = { x: 0, y: 0 }, gaze = { x: 0, y: 0 }, last = performance.now();
  window.addEventListener("pointermove", (e) => {
    pointer = { x: (e.clientX / innerWidth - 0.5) * 2, y: (e.clientY / innerHeight - 0.5) * 2 };
  });

  function frame(now) {
    const dt = Math.min(64, now - last); last = now;
    const t = now / 1000;
    // Bouche : en parlant elle bat au rythme des mots ; sinon elle se ferme doucement.
    if (S.state === "speaking") {
      S.mouth = Math.max(S.mouth * 0.88, 0.25 + 0.35 * Math.abs(Math.sin(t * 11)) + 0.2 * Math.abs(Math.sin(t * 5.3)));
    } else { S.mouth *= 0.8; }
    S.mouthNow += (S.mouth - S.mouthNow) * Math.min(1, dt / 55);
    const o = Math.max(0, Math.min(1, S.mouthNow));
    const smile = S.state === "idle" || S.state === "listening" ? 3 : 0;
    el.mouth.setAttribute("d", `M-15 30 Q0 ${28 - smile * 0.5} 15 30 Q0 ${33 + smile + o * 24} -15 30 Z`);
    // Clignement
    nextBlink -= dt;
    if (nextBlink <= 0) { blink = 1; nextBlink = 2200 + Math.random() * 3800; }
    blink = Math.max(0, blink - dt / 130);
    const lid = (15 * Math.sin(Math.min(1, blink) * Math.PI)).toFixed(2);   // paupière qui descend sur l'œil
    el.lidL.setAttribute("height", lid); el.lidR.setAttribute("height", lid);
    // Regard : ton visage si la caméra est allumée et te voit, sinon le pointeur ; tête qui flotte à peine
    detectFace(now);
    refreshCamStatus(now);
    const aim = G.target(S.cam.face, S.cam.seenAt, now, pointer);
    gaze = G.smooth(gaze, aim, dt, aim.source === "face" ? 70 : 90);
    const gx = gaze.x * 5, gy = gaze.y * 3.2;      // l'iris va jusqu'au bord de l'œil : le mouvement se voit
    const eye = (iris, glint, cx) => {
      iris.setAttribute("cx", (cx + gx).toFixed(2)); iris.setAttribute("cy", (-12 + gy).toFixed(2));
      glint.setAttribute("cx", (cx - 2 + gx).toFixed(2)); glint.setAttribute("cy", (-14 + gy).toFixed(2));
    };
    eye(el.pupilL, el.glintL, -21); eye(el.pupilR, el.glintR, 21);
    const bob = Math.sin(t * 0.9) * 1.6;
    el.head.setAttribute("transform", `translate(${(gaze.x * 7).toFixed(2)} ${(bob + gaze.y * 4).toFixed(2)}) rotate(${(gaze.x * 4).toFixed(2)})`);
    const brow = S.state === "thinking" ? -4 : S.state === "listening" ? -2 : 0;
    el.browL.setAttribute("transform", `translate(0 ${brow})`); el.browR.setAttribute("transform", `translate(0 ${brow})`);
    // Halo et anneau : l'état se lit à leur rythme
    const pulse = S.state === "speaking" ? 1 + o * 0.08 : 1 + Math.sin(t * (S.state === "thinking" ? 4 : 1.4)) * 0.025;
    el.halo.setAttribute("transform", `scale(${pulse.toFixed(3)})`);
    el.ring.setAttribute("transform", `rotate(${((t * (S.state === "thinking" ? 90 : 12)) % 360).toFixed(1)})`);
    requestAnimationFrame(frame);
  }

  // ---------- caméra : elle te regarde ----------
  function camStatus(text, ok) {
    const el = $("#cam-status");
    el.textContent = text || "";
    el.dataset.ok = ok ? "true" : "false";
  }
  // Mis à jour deux fois par seconde : dit ce que la caméra voit vraiment (jamais d'image affichée).
  let lastStatus = 0;
  function refreshCamStatus(now) {
    if (now - lastStatus < 500) return;
    lastStatus = now;
    const c = S.cam;
    if (!c.on) { if (!c.starting) camStatus("Caméra éteinte (touche C pour que je te regarde).", false); return; }
    if (now - c.seenAt < 1500) camStatus("Caméra : je te vois.", true);
    else camStatus("Caméra allumée, mais je ne vois aucun visage : mets-toi face à l'écran, avec de la lumière devant toi.", false);
  }
  // Tout se passe sur ce PC : le détecteur de visage (web/avatar-vendor) tourne dans la page, l'image ne va nulle part et n'est
  // pas enregistrée. Éteinte par défaut ; ton choix est retenu.
  // L'analyse d'une image prend ≈ 70 ms : dans la page elle figerait l'animation (regard saccadé, en retard). Elle tourne donc dans un
  // worker (web/avatar-detector.js) ; si le navigateur ne peut pas, on retombe sur la page elle-même (plus lent).
  function workerDetector() {
    return new Promise((resolve, reject) => {
      let worker;
      try { worker = new Worker("/avatar-detector.js", { type: "module" }); } catch (e) { reject(e); return; }
      const det = { worker, busy: false, close() { worker.terminate(); } };
      const giveUp = setTimeout(() => { worker.terminate(); reject(new Error("le détecteur n'a pas démarré")); }, 60000);
      worker.onerror = (e) => { clearTimeout(giveUp); worker.terminate(); reject(new Error(e.message || "worker refusé")); };
      worker.onmessage = (e) => {
        const m = e.data;
        if (m.type === "ready") { clearTimeout(giveUp); resolve(det); }
        else if (m.type === "error") { clearTimeout(giveUp); worker.terminate(); reject(new Error(m.message)); }
        else if (m.type === "face") {
          det.busy = false;
          const box = G.biggest(m.boxes.map((boundingBox) => ({ boundingBox })));
          const g = box && G.gazeFromBox(box, m.w, m.h);
          if (g) { S.cam.face = g; S.cam.seenAt = performance.now(); }
        } else if (m.type === "warn" && !S.cam.warned) { S.cam.warned = true; console.warn("Caméra : analyse impossible", m.message); }
      };
      worker.postMessage({ type: "init" });
    });
  }
  async function pageDetector() {
    const mod = await import("/avatar-vendor/vision_bundle.mjs");
    const files = await mod.FilesetResolver.forVisionTasks("/avatar-vendor/wasm", true);
    // Processeur : ce modèle est minuscule (230 Ko) et le GPU peut « réussir » sans rien détecter selon les pilotes.
    return mod.FaceDetector.createFromOptions(files, {
      baseOptions: { modelAssetPath: "/avatar-vendor/blaze_face_short_range.tflite", delegate: "CPU" },
      runningMode: "VIDEO", minDetectionConfidence: 0.5,
    });
  }
  async function loadDetector() {
    try { return await workerDetector(); } catch (e) { console.warn("Détecteur en arrière-plan indisponible, j'analyse dans la page :", e); return pageDetector(); }
  }
  async function startCamera() {
    const c = S.cam;
    if (c.on || c.starting) return;
    if (!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)) { hint("Pas de caméra utilisable dans ce navigateur."); return; }
    c.starting = true;
    hint("J'allume la caméra…");
    camStatus("Caméra : j'allume… (le détecteur de visage se charge, quelques secondes)", false);
    try {
      c.stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480, facingMode: "user" }, audio: false });
      const v = $("#cam");
      v.srcObject = c.stream;
      await v.play();
      c.detector = await loadDetector();
      c.on = true; c.face = null; c.seenAt = 0; c.lastTime = -1;
      pressed("#btn-cam", true);
      try { localStorage.setItem("kira-avatar-cam", "1"); } catch (e) { /* tant pis : elle ne se rallumera pas seule */ }
      hint(S.watch ? "Je te vois : 4 images récentes (≈ 2 s) partent avec chacun de tes messages (pas de vidéo, rien n'est gardé)."
        : "Caméra allumée : je te regarde. Rien n'est envoyé ni enregistré.");
    } catch (e) {
      stopCamera(false);
      const why = e && e.name === "NotAllowedError" ? "Caméra refusée : autorise-la pour que je te regarde."
        : e && e.name === "NotFoundError" ? "Aucune caméra trouvée sur ce PC."
        : e && e.name === "NotReadableError" ? "La caméra est utilisée par un autre programme (Teams, Zoom, l'appareil photo…) : ferme-le."
        : "Je n'arrive pas à allumer la caméra" + (e && e.message ? " (" + e.message + ")." : ".");
      hint(why);
      camStatus(why, false);
      lastStatus = performance.now() + 8000;   // on laisse la raison affichée quelques secondes
    } finally { c.starting = false; }
  }
  function stopCamera(remember = true) {
    const c = S.cam;
    if (c.stream) c.stream.getTracks().forEach((t) => t.stop());
    if (c.detector && c.detector.close) { try { c.detector.close(); } catch (e) { /* déjà fermé */ } }
    const v = $("#cam");
    if (v) v.srcObject = null;
    c.stream = null; c.detector = null; c.on = false; c.face = null;
    S.watch = false;                      // sans caméra, plus d'image jointe aux messages
    stopFrames();
    pressed("#btn-cam", false);
    pressed("#btn-see", false);
    if (remember) { try { localStorage.setItem("kira-avatar-cam", "0"); } catch (e) { /* ignoré */ } }
  }
  function toggleCamera() {
    if (S.cam.on) { stopCamera(); hint("Caméra éteinte."); } else startCamera();
  }
  // Une analyse à la fois ; on n'en lance pas deux sur la même image.
  function detectFace(now) {
    const c = S.cam, v = $("#cam");
    if (!c.on || !c.detector || v.readyState < 2 || v.currentTime === c.lastTime) return;
    if (c.detector.worker) {
      if (c.detector.busy || now - c.lastDetect < 30) return;
      c.lastDetect = now; c.lastTime = v.currentTime; c.detector.busy = true;
      const det = c.detector;
      createImageBitmap(v, { resizeWidth: 320 })
        .then((bitmap) => det.worker.postMessage({ type: "frame", bitmap, t: performance.now() }, [bitmap]))
        .catch(() => { det.busy = false; });
      return;
    }
    if (now - c.lastDetect < 80) return;
    c.lastDetect = now; c.lastTime = v.currentTime;
    try {
      const box = G.biggest(c.detector.detectForVideo(v, now).detections);
      const g = box && G.gazeFromBox(box, v.videoWidth, v.videoHeight);
      if (g) { c.face = g; c.seenAt = now; }
    } catch (e) {   // une image ratée n'est pas grave : on garde la dernière position (on le dit une seule fois dans la console)
      if (!c.warned) { c.warned = true; console.warn("Caméra : analyse impossible", e); }
    }
  }

  // ---------- commandes ----------
  function toggleMic() {
    S.mic = !S.mic;
    pressed("#btn-mic", !S.mic);
    if (S.mic) { hint("Je t'écoute."); startRec(); setState("listening"); }
    else { restartRec(); stopSpeaking(); setState("idle"); hint("Micro coupé : Espace pour me rouvrir l'oreille."); }
  }
  function toggleMute() {
    S.muted = !S.muted;
    pressed("#btn-mute", S.muted);
    if (S.muted) stopSpeaking();
    hint(S.muted ? "Voix coupée : je réponds par écrit." : "");
  }
  function stopAll() {
    stopSpeaking();
    stopRequest();
    S.utter = "";
    setState(S.mic ? "listening" : "idle");
    hint("");
  }
  function openTyped() { $("#typed").hidden = false; $("#typed-input").focus(); }
  function closeTyped() { $("#typed").hidden = true; $("#typed-input").value = ""; }
  function startConversation() {
    caption("");
    if (!SR) { hint("Ce navigateur ne sait pas écouter. Utilise Edge ou Chrome, ou écris avec Entrée."); return; }
    setState("listening");
    hint("Je t'écoute : dis « Kira » ou « bonjour ».");
    startRec();
  }
  async function init() {
    $("#login").addEventListener("submit", onLogin);
    $("#btn-mic").addEventListener("click", toggleMic);
    $("#btn-mute").addEventListener("click", toggleMute);
    $("#btn-stop").addEventListener("click", stopAll);
    $("#btn-cam").addEventListener("click", toggleCamera);
    $("#btn-see").addEventListener("click", toggleWatch);
    $("#btn-who").addEventListener("click", whoAmI);
    $("#btn-enroll").addEventListener("click", enrollFace);
    $("#face").addEventListener("click", stopAll);
    $("#typed").addEventListener("submit", (e) => {
      e.preventDefault();
      const v = $("#typed-input").value.trim();
      closeTyped();
      if (v) askOrLook(v);
    });
    window.addEventListener("keydown", (e) => {
      const typing = e.target && /^(input|textarea)$/i.test(e.target.tagName);
      if (e.key === "Escape") { if (!$("#typed").hidden) closeTyped(); else stopAll(); return; }
      if (typing) return;
      if (e.code === "Space") { e.preventDefault(); toggleMic(); }
      else if (e.key === "Enter") { e.preventDefault(); openTyped(); }
      else if (e.key === "m" || e.key === "M") toggleMute();
      else if (e.key === "c" || e.key === "C") toggleCamera();
    });
    S.voice = pickVoice();
    requestAnimationFrame(frame);
    if (await ensureLogin()) startConversation();
    // Allumée d'office (tu as demandé qu'elle te regarde) tant que tu ne l'as pas éteinte toi-même : ce choix-là est retenu.
    let off = false;
    try { off = localStorage.getItem("kira-avatar-cam") === "0"; } catch (e) { /* ignoré */ }
    if (!off) startCamera();
  }
  init();
})();
