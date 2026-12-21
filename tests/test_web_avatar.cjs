/* Texte de l'avatar : ce que KIRA dit à voix haute et le mot d'appel. Sans réseau ni DOM. */
const assert = require('assert/strict');
const path = require('path');
const { cleanForSpeech, wake, lookRequest, faceIntent, engineFailure, MAX_SPOKEN } = require(path.resolve(__dirname, '..', 'web', 'avatar-text.js'));

// --- ce qui est dit ---
assert.equal(cleanForSpeech('Bonjour **Brice**, ça va ?').spoken, 'Bonjour Brice, ça va ?');
assert.equal(cleanForSpeech('## Titre\n- un\n- deux\n1. trois').spoken, 'Titre un deux trois');
assert.equal(cleanForSpeech('Voir [la doc](https://exemple.org/x) ici').spoken, 'Voir la doc ici');
assert.equal(cleanForSpeech('Lien https://exemple.org/long/chemin fin').spoken, 'Lien fin');

// le code, les tableaux et les formules sont écrits, pas lus
const code = cleanForSpeech('Voici :\n```python\nprint(1)\n```\nVoilà.');
assert.equal(code.spoken, 'Voici : Voilà.');
assert.equal(code.skipped, true);
assert.equal(cleanForSpeech('| a | b |\n|---|---|\n| 1 | 2 |\nFin').spoken, 'Fin');
assert.equal(cleanForSpeech('Ainsi $$E=mc^2$$ donc oui').spoken, 'Ainsi donc oui');
// un bloc de code jamais refermé ne doit pas être lu à voix haute
assert.equal(cleanForSpeech('Début\n```js\nlet x = 1;').spoken, 'Début');

// texte long : coupé proprement sur une fin de phrase, et signalé
const long = ('Phrase courte numéro un. ').repeat(80);
const cut = cleanForSpeech(long);
assert.equal(cut.truncated, true);
assert.ok(cut.spoken.length <= MAX_SPOKEN);
assert.ok(cut.spoken.endsWith('.'));
assert.equal(cleanForSpeech('Court.').truncated, false);
assert.equal(cleanForSpeech('').spoken, '');
assert.equal(cleanForSpeech(null).spoken, '');

// --- mot d'appel ---
assert.deepEqual(wake('Kira, quelle heure est-il ?'), { called: true, command: 'quelle heure est-il ?' });
assert.deepEqual(wake('hey kira ouvre mes projets'), { called: true, command: 'ouvre mes projets' });
assert.deepEqual(wake('Kira'), { called: true, command: '' });
assert.deepEqual(wake('KYRA : fais le point'), { called: true, command: 'fais le point' });
assert.equal(wake('Salut Kira, ça va ?').called, true);
assert.equal(wake('je parle de Kira plus tard').called, false);   // son nom au milieu d'une phrase n'est pas un appel
assert.equal(wake('Kirami est un autre mot').called, false);        // « kira » doit être un mot entier
assert.equal(wake('').called, false);
assert.equal(wake(undefined).called, false);
// l'accent de la commande est conservé
assert.equal(wake('Kira, où est mon énergie ?').command, 'où est mon énergie ?');

// --- conversation continue ---
const { interpret, echoLike, WINDOW_MS } = require('../web/avatar-text.js');
const T0 = 1_000_000;
assert.equal(interpret('Kira, quelle heure est-il ?', T0, 0).command, 'quelle heure est-il ?');
assert.equal(interpret('on mange à quelle heure ce soir', T0, 0).accept, false);          // fermée : ignoré
assert.equal(interpret('et demain ?', T0, T0 + 5000).command, 'et demain ?');             // ouverte : pas besoin de « Kira »
assert.equal(interpret('et demain ?', T0 + 6000, T0 + 5000).accept, false);               // la fenêtre s'est refermée
assert.equal(interpret('Bonjour', T0, 0).accept, true);                                    // salutation seule : elle répond
assert.equal(interpret('Bonjour', T0, 0, false).accept, false);                            // réglage coupé
assert.equal(interpret('bonjour madame, un café', T0, 0).accept, false);                   // une vraie phrase pour quelqu'un d'autre
assert.deepEqual(interpret('Kira', T0, 0), { accept: false, command: '', called: true, stop: false });
assert.equal(interpret('Kira stop', T0, 0).stop, true);
assert.equal(interpret('tais-toi', T0, T0 + 5000).stop, true);
assert.equal(interpret('tais-toi', T0, 0).stop, false);                                    // fermée : ignoré
assert.ok(WINDOW_MS >= 30000);
// --- écho : le micro entend sa voix ---
const said = "Bonjour Brice, je vais très bien, merci. Et toi, comment ça se passe ?";
assert.equal(echoLike('je vais très bien merci', said), true);
assert.equal(echoLike('Bonjour Brice', said), true);
assert.equal(echoLike('non attends, explique-moi la relativité', said), false);            // toi qui parles par-dessus elle
assert.equal(echoLike('', said), false);
assert.equal(echoLike('salut', ''), false);

// « regarde-moi » déclenche la caméra ; une question ordinaire non
for (const yes of ['regarde-moi', 'Regarde moi', 'tu me vois ?', 'Tu me vois', 'peux-tu me voir', 'analyse mes traits', "J'ai quelle tête", 'décris-moi', 'regarde mon visage']) {
  assert.equal(lookRequest(yes), true, yes);
}
// relances d'un test de vue (« je fais quel signe ? »…) : elles joignent aussi une image
for (const yes of ['Là je fais quel signe ?', 'je fais quel geste', 'Et là, qu\'est-ce que j\'ai fait ?', 'tu vois ma main ?', 'regarde ma main', 'Tu vois mon visage']) {
  assert.equal(lookRequest(yes), true, yes);
}
for (const no of ['qu\'est-ce que je fais de ma vie ?', 'quel signe astrologique es-tu', 'tu vois la différence', 'regarde la météo', 'j\'ai fait mes devoirs']) {
  assert.equal(lookRequest(no), false, no);
}
for (const no of ['regarde la météo', 'explique-moi la relativité', 'tu vois le problème ?', 'comment vas-tu', 'décris la relativité', '']) {
  assert.equal(lookRequest(no), false, no);
}

// reconnaissance de ton visage : trois intentions distinctes, et jamais pour une question ordinaire
const faceCases = {
  who: ['qui suis-je', 'Qui suis-je ?', 'tu me reconnais ?', 'est-ce que tu me reconnais', 'reconnais-tu mon visage', 'sais-tu qui je suis'],
  enroll: ['retiens mon visage', 'enregistre mon visage', 'mémorise mon visage', 'apprends mon visage', 'peux-tu retenir mon visage'],
  forget: ['oublie mon visage', 'efface mon visage', 'supprime mon visage'],
};
for (const [kind, phrases] of Object.entries(faceCases)) {
  for (const p of phrases) assert.equal(faceIntent(p), kind, p);
}
for (const none of ['regarde-moi', 'tu me vois ?', 'explique la reconnaissance faciale', 'qui est Einstein', 'oublie ce que je viens de dire', 'retiens ce mot', '']) {
  assert.equal(faceIntent(none), null, none);
}
// erreur du routeur : confidentialité (rien essayé) ou vrais échecs de moteurs (clé refusée, modèle retiré)
assert.equal(engineFailure('Aucun fournisseur compatible disponible (mode QUALITY). ').kind, 'private');
assert.equal(engineFailure('Aucun fournisseur compatible disponible (mode PRIVATE).').kind, 'private');
const real = engineFailure('Aucun fournisseur compatible disponible (mode QUALITY). gemini: configuration (HTTP 404) | groq: configuration (HTTP 401)');
assert.equal(real.kind, 'engines');
assert.equal(real.detail, 'gemini: configuration (HTTP 404) | groq: configuration (HTTP 401)');
assert.equal(engineFailure('Aucun fournisseur compatible disponible (mode QUALITY). gemini: rate_limit (HTTP 429) Les moteurs sont saturés ou limités pour l\'instant.').kind, 'engines');
assert.equal(engineFailure('Connexion perdue.'), null);
assert.equal(engineFailure(''), null);
// « regarde-moi » reste une demande de description, pas une reconnaissance
assert.equal(lookRequest('regarde-moi'), true);
assert.equal(lookRequest('qui suis-je'), false);
// la reconnaissance vocale entend « naissance du visage » pour « reconnaissance du visage » (vu en vrai le 21/12)
for (const heard of ['reconnaissance du visage', 'naissance du visage', 'La reconnaissance du visage.', 'test de la reconnaissance du visage']) {
  assert.equal(faceIntent(heard.replace(/[.]/g, '')), 'who', heard);
}
assert.equal(faceIntent('explique la naissance du visage chez l\'embryon'), null);
assert.equal(faceIntent('comment fonctionne la reconnaissance du visage dans les telephones'), null);
console.log('avatar-text OK');

// --- regard : ton visage dans l'image -> direction du regard ---
const G = require(path.resolve(__dirname, '..', 'web', 'avatar-gaze.js'));
const centre = G.gazeFromBox({ originX: 280, originY: 160, width: 80, height: 100 }, 640, 480);
assert.ok(Math.abs(centre.x) < 0.01 && Math.abs(centre.y) < 0.15, 'visage au centre : regard au centre');
const leftInImage = G.gazeFromBox({ originX: 40, originY: 160, width: 80, height: 100 }, 640, 480);
assert.ok(leftInImage.x > 0.5, 'visage à gauche de l\'image brute = toi à droite de l\'écran : elle regarde à droite');
const rightInImage = G.gazeFromBox({ originX: 520, originY: 160, width: 80, height: 100 }, 640, 480);
assert.ok(rightInImage.x < -0.5);
const high = G.gazeFromBox({ originX: 280, originY: 0, width: 80, height: 100 }, 640, 480);
assert.ok(high.y < -0.3, 'visage en haut de l\'image : elle lève les yeux');
assert.equal(G.gazeFromBox({ originX: 0, originY: 0, width: 10, height: 10 }, 0, 480), null);
assert.equal(G.gazeFromBox(null, 640, 480), null);
assert.ok(Math.abs(G.gazeFromBox({ originX: 0, originY: 0, width: 640, height: 480 }, 640, 480).x) <= 1, 'toujours borné');

// lissage : se rapproche sans dépasser, plus vite avec un petit tau
const s1 = G.smooth({ x: 0, y: 0 }, { x: 1, y: 1 }, 50, 150);
assert.ok(s1.x > 0 && s1.x < 1);
assert.ok(G.smooth({ x: 0, y: 0 }, { x: 1, y: 1 }, 50, 50).x > s1.x);
assert.deepEqual(G.smooth({ x: 0.3, y: 0 }, { x: 1, y: 1 }, 0, 150), { x: 0.3, y: 0 });

// cible : visage récent sinon pointeur
const ptr = { x: 0.2, y: -0.2 };
assert.equal(G.target({ x: 0.9, y: 0 }, 1000, 1500, ptr).source, 'face');
assert.equal(G.target({ x: 0.9, y: 0 }, 1000, 1000 + G.LOST_MS + 1, ptr).source, 'pointer');
assert.equal(G.target(null, 0, 10, ptr).source, 'pointer');

// plusieurs visages : le plus grand
const two = [{ boundingBox: { originX: 0, originY: 0, width: 30, height: 30 } }, { boundingBox: { originX: 5, originY: 5, width: 90, height: 90 } }, {}];
assert.equal(G.biggest(two).width, 90);
assert.equal(G.biggest([]), null);
assert.equal(G.biggest(undefined), null);
console.log('avatar-gaze OK');
