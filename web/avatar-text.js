/* Texte de l'avatar : ce que KIRA dit à voix haute et le mot d'appel. Pur (sans DOM), donc testable avec Node. */
(function (root) {
  "use strict";

  const MAX_SPOKEN = 600;

  function plain(s) {
    return String(s).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  }

  /* Markdown -> phrase à dire. Le code, les tableaux et les adresses sont lus à l'écran, pas à voix haute. */
  function cleanForSpeech(markdown, max = MAX_SPOKEN) {
    let text = String(markdown || "");
    let skipped = false;
    text = text.replace(/```[\s\S]*?(```|$)/g, () => { skipped = true; return " "; });
    text = text.replace(/^\s*\|.*\|\s*$/gm, () => { skipped = true; return " "; });
    text = text.replace(/\$\$[\s\S]*?\$\$/g, () => { skipped = true; return " "; });
    text = text.replace(/!\[[^\]]*\]\([^)]*\)/g, " ");
    text = text.replace(/\[([^\]]+)\]\([^)]*\)/g, "$1");
    text = text.replace(/https?:\/\/\S+/g, " ");
    text = text.replace(/`([^`]*)`/g, "$1");
    text = text.replace(/^\s{0,3}#{1,6}\s+/gm, "");
    text = text.replace(/^\s*[-*+]\s+/gm, "");
    text = text.replace(/^\s*\d+[.)]\s+/gm, "");
    text = text.replace(/[*_~>]+/g, "");
    text = text.replace(/\s+/g, " ").trim();
    let truncated = false;
    if (text.length > max) {
      const cut = text.slice(0, max);
      const stop = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf("? "), cut.lastIndexOf("! "));
      text = (stop > max / 2 ? cut.slice(0, stop + 1) : cut.replace(/\s+\S*$/, "")).trim();
      truncated = true;
    }
    return { spoken: text, truncated, skipped };
  }

  /* « Kira, quelle heure est-il ? » -> { called: true, command: "quelle heure est-il ?" }.
     « kira » seul -> called sans commande (KIRA répond qu'elle écoute). Sans mot d'appel -> called: false. */
  const WAKE = /^\s*(?:hey\s+|salut\s+|ok\s+|dis\s+)?(kira|kyra|quira|kiara|keira|kirat)\b[\s,.:;!?-]*/i;

  function wake(transcript) {
    const t = String(transcript || "");
    const m = plain(t).match(WAKE);
    if (!m) return { called: false, command: "" };
    // plain() n'allonge jamais le texte : la même longueur coupe le texte d'origine au bon endroit.
    return { called: true, command: t.slice(m[0].length).trim() };
  }

  /* Conversation continue : après une réponse, la fenêtre reste ouverte et tout ce qui se dit est pour KIRA, sans « Kira ».
     Fermée, elle ne réagit qu'à son nom ou à une salutation seule (« bonjour », « salut »…). */
  const WINDOW_MS = 45000;
  const GREETING = /^\s*(?:bonjour|bonsoir|salut|coucou|hello|hey|hi)(?:\s+(?:a tous|tout le monde|ca va))?\s*[.!?]*\s*$/i;
  const STOP = /^\s*(?:stop|tais[- ]?toi|silence|arrete(?:[- ]toi)?|chut)\s*[.!]*\s*$/i;

  function interpret(heard, now, openUntil, answerGreetings = true) {
    const t = String(heard || "").trim();
    const none = { accept: false, command: "", called: false, stop: false };
    if (!t) return none;
    const w = wake(t);
    const open = now < openUntil;
    let text = t, called = false;
    if (w.called) { called = true; text = w.command; if (!text) return { accept: false, command: "", called: true, stop: false }; }
    else if (!open && !(answerGreetings && GREETING.test(plain(t)))) return none;
    if (STOP.test(plain(text))) return { accept: false, command: "", called, stop: true };
    return { accept: true, command: text, called, stop: false };
  }

  /* Ce que le micro entend pendant que KIRA parle est souvent sa propre voix : on le reconnaît pour ne pas lui répondre à elle-même. */
  function words(s) { return plain(s).split(/[^a-z0-9]+/).filter(Boolean); }
  function echoLike(heard, spoken) {
    const h = words(heard);
    if (!h.length) return false;
    const pool = new Set(words(spoken));
    if (!pool.size) return false;
    return h.filter((w) => pool.has(w)).length / h.length >= 0.7;
  }

  /* « regarde-moi », « tu me vois ? », « analyse mes traits » : Brice demande qu'elle le regarde par la caméra. */
  const LOOK = [
    /\bregarde[- ]moi\b/, /\bregarde mon (visage|expression|tete)\b/, /\btu me (vois|regardes)\b/, /\bpeux[- ]tu me (voir|regarder)\b/,
    /\b(vois|voit)[- ]tu (quelque chose|comment|mon)\b/, /\banalyse (mes traits|mon visage|mon expression)\b/, /\bdecris[- ]moi\b/,
    /\bcomment (je (suis|parais|vais))\b.*\b(tete|visage|mine)\b/, /\bj['’]ai quelle (tete|mine)\b/, /\bregarde ma (tete|mine)\b/,
    // relances typiques d'un test de vue : « je fais quel signe ? », « qu'est-ce que j'ai fait ? », « tu vois ma main ? »
    /\bje (fais|viens de faire) quel (geste|signe)\b/, /\bquel (geste|signe) (je|j['’]ai)\b/,
    /\bla,? qu['’]est[- ]ce que (je fais|j['’]ai fait|je viens de faire)\b/, /\btu vois (ma main|mes mains|mon visage|ce que je)\b/,
    /\bregarde (ma main|mes mains|ce que (je|j['’]))\b/,
  ];
  function lookRequest(command) {
    const t = plain(command);
    return LOOK.some((re) => re.test(t));
  }

  // Reconnaissance de ton visage (calcul local) : « retiens mon visage », « qui suis-je ? », « oublie mon visage ».
  const FACE = {
    forget: [/\b(oublie|efface|supprime|retire)\b.*\b(mon visage|ma tete|mes traits)\b/],
    enroll: [/\b(retiens|retenir|enregistre|enregistrer|memorise|memoriser|apprends|apprendre)\b.*\b(mon visage|ma tete|mes traits)\b/],
    who: [/\bqui suis[- ]je\b/, /\b(tu |me )?me reconnais\b/, /\breconnais[- ]tu (moi|mon visage)\b/, /\bsais[- ]tu qui je suis\b/,
      // « reconnaissance du visage » dit seul (la reconnaissance vocale l'entend souvent « naissance du visage ») : un essai de la reconnaissance
      /^(la |de la |test (de )?(la )?|essai (de )?(la )?)?(re)?co?nnaissance (du|de mon|de ton) visage$/, /^(la )?naissance du visage$/],
  };
  function faceIntent(command) {
    const t = plain(command);
    for (const kind of ["forget", "enroll", "who"]) if (FACE[kind].some((re) => re.test(t))) return kind;
    return null;
  }

  // Erreur « Aucun fournisseur compatible disponible (mode X). <détail> » du routeur : sans détail, aucun moteur n'a même été essayé
  // (conversation privée sans moteur de confiance) ; avec détail, des moteurs ont échoué (clé refusée, modèle retiré, quota).
  function engineFailure(message) {
    const m = String(message || "");
    if (!/fournisseur compatible/i.test(m)) return null;
    const detail = m.replace(/^.*?\(mode \w+\)\.?\s*/i, "").trim();
    return detail ? { kind: "engines", detail } : { kind: "private", detail: "" };
  }

  const api = { cleanForSpeech, wake, interpret, echoLike, lookRequest, faceIntent, engineFailure, WINDOW_MS, MAX_SPOKEN };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.KiraSpeechText = api;
})(typeof window !== "undefined" ? window : globalThis);
