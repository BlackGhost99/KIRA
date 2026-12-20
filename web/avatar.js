/* Visage de KIRA : elle écoute, réfléchit et parle. Pas de chat à lire : la voix d'abord, le texte en sous-titre.
   Même serveur et même session que l'interface (cookies), aucun service externe. */
(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const T = window.KiraSpeechText;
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

  async function ask(text) {
    stopSpeaking();
    if (S.abort) S.abort.abort();            // une nouvelle question remplace celle qui était en cours
    S.openUntil = Date.now() + T.WINDOW_MS;
    caption(text);
    setState("thinking");
    hint("");
    S.abort = new AbortController();
    let answered = false;
    try {
      let res = await call("/api/chat", { method: "POST", body: JSON.stringify({ message: text, conversation_id: S.convId }), signal: S.abort.signal });
      if (res.status === 401 && (await call("/api/auth/refresh", { method: "POST" })).ok) {
        res = await call("/api/chat", { method: "POST", body: JSON.stringify({ message: text, conversation_id: S.convId }), signal: S.abort.signal });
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
    if (r.accept) { ask(r.command); return; }
    if (r.called) {                              // « Kira » tout seul
      S.openUntil = Date.now() + T.WINDOW_MS;
      say("Oui ?");
      return;
    }
    if (S.state === "listening") caption("");    // pas pour moi : je ne retiens rien
  }
  function stopRequest() { if (S.abort) S.abort.abort(); }

  // ---------- animation du visage ----------
  const el = {
    head: $("#head"), halo: $("#halo"), ring: $("#ring"), mouth: $("#mouth"),
    lidL: $("#lid-l"), lidR: $("#lid-r"), pupilL: $("#pupil-l"), pupilR: $("#pupil-r"),
    glintL: $("#glint-l"), glintR: $("#glint-r"),
    browL: $("#brow-l"), browR: $("#brow-r"),
  };
  let nextBlink = 1500, blink = 0, pointer = { x: 0, y: 0 }, last = performance.now();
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
    // Regard qui suit le pointeur, tête qui flotte à peine
    const gx = pointer.x * 3.2, gy = pointer.y * 2.2;
    const eye = (iris, glint, cx) => {
      iris.setAttribute("cx", (cx + gx).toFixed(2)); iris.setAttribute("cy", (-12 + gy).toFixed(2));
      glint.setAttribute("cx", (cx - 2 + gx).toFixed(2)); glint.setAttribute("cy", (-14 + gy).toFixed(2));
    };
    eye(el.pupilL, el.glintL, -21); eye(el.pupilR, el.glintR, 21);
    const bob = Math.sin(t * 0.9) * 1.6;
    el.head.setAttribute("transform", `translate(${(pointer.x * 2).toFixed(2)} ${(bob + pointer.y).toFixed(2)}) rotate(${(pointer.x * 1.5).toFixed(2)})`);
    const brow = S.state === "thinking" ? -4 : S.state === "listening" ? -2 : 0;
    el.browL.setAttribute("transform", `translate(0 ${brow})`); el.browR.setAttribute("transform", `translate(0 ${brow})`);
    // Halo et anneau : l'état se lit à leur rythme
    const pulse = S.state === "speaking" ? 1 + o * 0.08 : 1 + Math.sin(t * (S.state === "thinking" ? 4 : 1.4)) * 0.025;
    el.halo.setAttribute("transform", `scale(${pulse.toFixed(3)})`);
    el.ring.setAttribute("transform", `rotate(${((t * (S.state === "thinking" ? 90 : 12)) % 360).toFixed(1)})`);
    requestAnimationFrame(frame);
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
    $("#face").addEventListener("click", stopAll);
    $("#typed").addEventListener("submit", (e) => {
      e.preventDefault();
      const v = $("#typed-input").value.trim();
      closeTyped();
      if (v) ask(v);
    });
    window.addEventListener("keydown", (e) => {
      const typing = e.target && /^(input|textarea)$/i.test(e.target.tagName);
      if (e.key === "Escape") { if (!$("#typed").hidden) closeTyped(); else stopAll(); return; }
      if (typing) return;
      if (e.code === "Space") { e.preventDefault(); toggleMic(); }
      else if (e.key === "Enter") { e.preventDefault(); openTyped(); }
      else if (e.key === "m" || e.key === "M") toggleMute();
    });
    S.voice = pickVoice();
    requestAnimationFrame(frame);
    if (await ensureLogin()) startConversation();
  }
  init();
})();
