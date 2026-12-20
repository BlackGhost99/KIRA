/* Texte de l'avatar : ce que KIRA dit à voix haute et le mot d'appel. Sans réseau ni DOM. */
const assert = require('assert/strict');
const path = require('path');
const { cleanForSpeech, wake, MAX_SPOKEN } = require(path.resolve(__dirname, '..', 'web', 'avatar-text.js'));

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

console.log('avatar-text OK');
