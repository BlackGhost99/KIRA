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

  const api = { cleanForSpeech, wake, MAX_SPOKEN };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.KiraSpeechText = api;
})(typeof window !== "undefined" ? window : globalThis);
