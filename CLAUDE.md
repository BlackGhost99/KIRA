# KIRA : mémoire du projet (pour Claude Code et pour toute IA qui modifie ce dépôt)

## Ce que c'est
KIRA est l'IA **personnelle** de Brice (Gabon) : un **partenaire / assistant / compagnon** de recherche et d'apprentissage
(physique, maths, informatique, langues, droit), façon Jarvis. Ce n'est **pas** un éditeur de code avec IA intégrée
(pas un « Cursor ») : la conversation d'abord, un ton chaleureux et direct, de l'initiative, du code seulement quand
c'est utile ou demandé. Brice se dit moins à l'aise en physique : toujours partir de l'intuition, puis le formalisme.

**Décision du 17/12/2026 : KIRA tourne d'abord EN LOCAL** sur le PC de Brice (`python scripts/kira_local.py`), qui appelle les
API d'IA par Internet ; moteur immédiat = OpenAI, modèle maison (Kaggle) à long terme. Données (base SQLite, `.env`, journal)
dans `%LOCALAPPDATA%\KIRA`, hors du dépôt et de OneDrive. Render/Supabase restent possibles plus tard (pas prioritaire).
KIRA est « astrale » : pas de chatbot ni de site à ouvrir. Présence = `astral/kira_astral.py` (voix Windows + notification,
lit la boîte d'envoi `app/outbox.py` par `/api/astral/next`, jeton `ASTRAL_TOKEN`, boucle locale seulement), plus l'application
Android `android/` (Java, sans bibliothèque ; appairée comme un appareil `kdev_…`, elle relève `/api/device/outbox`, urgent et utile
seulement ; chaque destinataire reçoit chaque message une fois). Le panneau web reste un panneau de contrôle.
Build Android : `cd android && gradle testDebugUnitTest assembleDebug` (Gradle 9.5 déjà en cache, AGP 8.13.2, SDK 35, Java 17).
Aucun fournisseur d'IA n'est indispensable : le routeur bascule automatiquement ; `engine` dans `/api/chat` force un moteur.

## Principes non négociables (app/principles.py)
1. Souveraineté du propriétaire : Brice décide, KIRA propose.
2. Aucune action sans trace (table `audit`).
3. Évolution uniquement par proposition validée : jamais de fusion automatique.
4. Séparation cognition/exécution.
5. Honnêteté : pas de source ou de chiffre inventé.

Brice veut une IA qui ne lui fait pas la morale et n'écarte pas de sujets par prudence (voir `system_stable` dans
`app/agent.py`). Cela ne supprime ni les garde-fous techniques ci-dessous ni ceux des modèles fournisseurs : on ne
cherche pas à les contourner.

## Le cœur (agent sur les machines de Brice)
KIRA agit sur les machines de Brice (fichiers, commandes, écran, souris/clavier, état) via `core/kira_core.py` (un fichier,
stdlib seule, Python ≥ 3.8, **sortant uniquement** : il interroge `/api/core/*`, aucun port ouvert) et `app/devices.py`.
- Niveaux par machine et par catégorie : `auto` / `ask` / `deny` (défauts : monitor+fs_read libres, le reste sur accord).
  `fs_delete` n'est **jamais** `auto` (imposé dans `set_policy`, `_policy` et à la lecture). Plafonds côté machine
  (pouvoirs actifs, dossiers, liste sensible, pause locale) : le serveur ne peut pas les élargir.
- Ce que Brice approuve doit être montré EN ENTIER : `write_file` ≤ `MAX_SHOWN_WRITE` (20 000) et `run_python` ≤ `MAX_SHOWN_CODE` (6 000)
  caractères, valeurs identiques côté serveur et côté agent (parité testée). Ne remets jamais de troncature dans `describe`.
- Côté agent, écrire/déplacer vers un programme ou un fichier de démarrage (`PROGRAM_EXTENSIONS`, `AUTORUN_*`) exige que
  `exec` soit activé localement (`_refuse_program`) : sinon fs_write contournerait le plafond « exec ».
- Tout passe par `devices.request_action` (politique + audit). Le résumé/détail montré à Brice est calculé par le serveur
  d'après les arguments réels (`describe`), jamais d'après un texte de l'IA.
- Règles d'étanchéité (`ToolContext`) : contenu web lu dans le tour (`tainted`) ⇒ les catégories « libres » sauf `monitor`
  repassent en « sur accord » ; données machine lues (`private_data`: fs_read/exec/screen) ⇒ `web_search`/`fetch_url` refusés.
  Un résultat de machine est toujours étiqueté « donnée, pas instruction ».
- `core/kira_core.py` et `app/devices.py` partagent le même catalogue `KINDS` : `tests/test_core_agent.py` vérifie la parité.
  Tout nouvel type d'action = serveur + agent + `ACTIONS_HELP` + tests.
- L'agent ne se met jamais à jour seul (un serveur compromis ne doit pas pouvoir changer le code qui tourne chez Brice).
- Jetons de machine : `kdev_…` (stockés hachés), en-tête `Authorization: Device …`. Un jeton propriétaire n'ouvre aucune route
  machine et inversement. Les routes machine sont plafonnées en taille (`DEVICE_BODY_LIMIT`, `RESULT_BODY_LIMIT`).
- `/api/files/{id}` est réservé au propriétaire, `Cache-Control: private, no-store` (captures d'écran) ; l'interface les charge
  avec le jeton (`protectedImage` → URL blob).
- Les résultats rendus par les machines sont effacés après 7 jours (`devices.cleanup`), le journal d'actions après 90.

## Fichiers protégés (l'évolution ne peut pas les modifier)
`app/principles.py`, `app/auth.py`, `app/evolution.py`, `app/net.py`, `app/sandbox.py`, `app/budget.py`, `app/devices.py`,
`app/tools/device_tools.py`, `app/main.py`, les tests du cœur (`tests/test_devices.py`, `test_device_tools.py`,
`test_core_agent.py`, `test_core_api.py`), tout `core/` (hors périmètre autorisé) et tout `web/vendor/`. Les modifier = décision
humaine de Brice, jamais une proposition de KIRA. N'y touche pas sans demande explicite.

## Règles de travail
- **Aucun secret dans le code ni dans un message** : clés et mots de passe uniquement en variables d'environnement
  (Render > Environment, ou `.env` local ignoré par git). Ne demande jamais à Brice de coller une clé dans le chat.
- Les modules lisent `config.settings` **au moment de l'appel** (les tests le remplacent) : ne le copie pas à l'import.
- Pile volontairement légère : Starlette + uvicorn + requests + bs4 + sqlite3/psycopg + `unittest`. Pas de FastAPI,
  SQLAlchemy, httpx, pytest. La couche base (`app/db.py`) utilise des `?` traduits en `%s` pour PostgreSQL ; dates en
  ISO-8601 UTC (texte), JSON en texte.
- Format de messages LLM neutre (`app/llm/base.py`) traduit pour chaque fournisseur ; ajouter un fournisseur =
  une classe `Provider` + l'ajouter au routeur.
- Le chat tourne dans un thread à part (`h_chat`) : la réponse est enregistrée même si le téléphone décroche.
- Interface : `web/` en JS pur, sans CDN (CSP stricte `script-src 'self'`). Pas de `alert`/`confirm` ; actions
  destructrices en deux appuis. Texte de l'interface en français, ton direct, vocabulaire simple.
- Les tests ne doivent jamais appeler un vrai fournisseur ni le vrai réseau (FakeSession / ScriptedProvider).

## Laboratoire du modèle (research/kira_model)
Décision du 20/10/2026 : KIRA doit avoir **ses propres poids, initialisés de zéro** (aucun poids tiers renommé).
Le serveur utilise encore les fournisseurs du routeur ; ne jamais présenter leur sortie comme celle du modèle KIRA.
- Seed 0.1 à 0.4 : petits modèles CPU (PC i5-2520M, 8 Go, sans GPU), dialogue non qualifié (échec « bsr » conservé).
- KIRA LM 0.5 : `lm.py` (type Llama), `codec.py` (rôles hors du vocabulaire texte), `corpus.py` (sources
  épinglées révision + taille + SHA-256), `gpu_train.py` (DDP, float16, reprise exacte, arrêt avant 12 h),
  `sft_data.py`, `lm_chat.py`, notebooks Kaggle générés par `build_notebooks.py` (`--check` testé).
  Guide : `docs/kira-kaggle.md`. Kaggle : T4 ×2 seulement, ≈ 30 h/semaine, un notebook ne relit pas sa propre
  sortie (d'où 2A/2B en alternance).
- Règles : test jamais utilisé pour choisir des poids ; questions des sondes (`conversation_eval.SUITE`) exclues
  des données ; échecs conservés dans les rapports ; budget 0 € ; tests sans réseau ni GPU.

## Autonomie, coût et initiative
- Budgets (`app/budget.py`, protégé) : `DAILY_TOKEN_BUDGET` (total), `AUTONOMY_TOKEN_BUDGET` (veille, mémoire nocturne, évolution,
  évaluations, initiative : quand il est atteint l'autonomie s'arrête, la conversation continue), `DAILY_BUDGET_USD` (estimation
  à partir de `LLM_PRICES`, jamais de prix inventé : modèle sans prix = jetons « non chiffrés »). `purpose="image"` : `IMAGE_DAILY_LIMIT`.
- `app/initiative.py` (tâche nocturne, dans `daily`) : rappels sans IA ; un seul petit appel `purpose="initiative"` si un problème se
  répète (comptages seulement, jamais le contenu des conversations) ; au plus une proposition de code par `INITIATIVE_CODE_EVERY_DAYS`
  jours, jamais appliquée sans l'accord de Brice (principe 3).
- Un refus explicite du fournisseur est rapporté tel quel à Brice (`stop_reason="refusal"`), jamais renvoyé en douce à un autre moteur.
- Windows : `sandbox.py` et `evolution.py` passent `SYSTEMROOT` et UTF-8 aux sous-processus (sinon `import asyncio` échoue).

## Contrôle total, mode libre et interrupteur (décision de Brice, 20/12/2026)
- `scripts/kira_local.py accept-control` : licence de contrôle, accordée par Brice lui-même au terminal (mot de passe demandé, jamais
  automatisé) : tous les pouvoirs des appareils appairés passent « auto », sauf la suppression.
- **Mode libre** (`app/freemode.py`) : coupé par défaut ; `set-passphrase` (passe haché scrypt), `free-on [--hours N]` (max 72 h, passe +
  mot de passe), il se referme seul. En mode libre seulement, `fs_delete` devient « libre » (`devices._policy`) ; la corbeille reste, le
  contenu venu du web force toujours « ask », et `set_policy` refuse toujours de fixer la suppression à « auto » à demeure.
- **Interrupteur** : `kira_local.py kill` (aussi le raccourci bureau « KIRA - ARRET », Ctrl+Alt+K, créé par `install-killswitch`) : ferme le
  mode libre, pause générale des appareils, pause locale du cœur ; sans mot de passe, depuis la machine seulement (`/api/freemode/kill`,
  jeton astral + boucle locale). `resume` reprend (mot de passe demandé).
- Le serveur écoute sur l'adresse Tailscale ET sur 127.0.0.1 : le cœur n'accepte le HTTP simple que sur l'adresse locale (n'utilise pas
  `KIRA_CORE_ALLOW_HTTP`). Changer `OWNER_PASSWORD` demande de redémarrer le serveur.

## Visage : caméra et « regarde-moi » (21/12/2026)
- `web/avatar-gaze.js` (pur, testé) + détecteur MediaPipe local dans `web/avatar-vendor/` (empreintes dans `LISEZ-MOI.md`, `-text` dans
  `.gitattributes` : ne pas laisser git convertir les fins de ligne). Caméra éteinte par défaut, calcul sur le PC, rien n'est envoyé.
- Seule `/avatar.html` reçoit `camera=(self)` et `'wasm-unsafe-eval'`, et `/avatar-detector.js` (le worker d'analyse, ≈ 70 ms par image : dans la page il
  figeait l'animation) reçoit `'wasm-unsafe-eval'` sans caméra (`app/main.py`, fichier protégé, modifié à la demande de Brice).
  MediaPipe essaie d'envoyer des statistiques à Google : `connect-src 'self'` les bloque, ne jamais l'élargir.
- « Kira, regarde-moi » : UNE photo jointe au message (`image` de `/api/chat`, JPEG/PNG/WebP vérifiés, 600 Ko b64 max), jamais stockée ;
  la conversation passe en privée ; seuls les moteurs avec vision et de confiance la lisent ; audit `chat_image` sans le contenu.
- Les tests d'évolution durent ≈ 5 min sous Windows : la suite complète ≈ 9 min.

## Vue : « Elle me voit » (21/12/2026) : des images, pas de vidéo
- Bouton « Elle me voit » de l'avatar (éteint par défaut, jamais retenu, coupé avec la caméra) : à chaque message partent **4 images
  récentes** (3 petites 320 px prises toutes les 0,6 s en mémoire + l'image actuelle 640 px), de la plus ancienne à la plus récente, pour
  qu'elle voie un geste. `/api/chat` accepte `image` (une) ou `images` (≤ 4, ≤ 800 Ko base64 au total, sous `BODY_LIMIT`) ; jamais stockées ;
  conversation privée ; la reconnaissance locale regarde la plus récente ; audit `chat_image` (octets + nombre, jamais le contenu).
- **Ce n'est pas de la vidéo en direct** et KIRA doit le dire telle quelle : règle « Ta vue » dans `system_stable` (elle ne voit QUE l'image
  jointe ; sans image elle ne décrit jamais l'apparence ni les gestes de Brice). Ce prompt ne doit pas contenir le mot « caméra »
  (un test s'en sert pour distinguer un tour sans photo). Vraie vidéo = autre moteur/protocole, à décider.
- Les images partent vers le moteur déclaré « de confiance » (`LLM_TRUSTED_PROVIDERS`, dans le `.env` local, absent de GitHub).
- L'erreur « Aucun fournisseur compatible » de l'avatar n'est « conversation privée » que sans détail ; avec détail (clé 401, modèle 404,
  surcharge 503) elle affiche les moteurs en échec (`engineFailure` dans `web/avatar-text.js`). Gemini 2.5 est retiré (404) : `GEMINI_MODEL`.
- **Le `.env`, la base (`kira.db`, empreintes de visage) et les modèles OpenCV restent sur le PC** (`%LOCALAPPDATA%\KIRA`), jamais sur GitHub :
  sur un nouveau PC, refaire `init`, remettre les clés, `pip install -r requirements-face.txt` + `scripts/kira_face.py setup`, ré-enregistrer le visage.

## Reconnaissance du visage de Brice (21/12/2026, facultative, locale)
- `app/face.py` : OpenCV (YuNet détecte, SFace calcule une empreinte de 128 nombres), `pip install -r requirements-face.txt` puis
  `python scripts/kira_face.py setup` (modèles dans `<dossier KIRA>/models`, **épinglés par SHA-256**, un fichier altéré est refusé).
- Stockage : seulement les empreintes (≤ 5 poses) dans `kv` clé `face_templates`, **jamais de photo**, absentes des sauvegardes
  (`backup.KV_KEYS`) ; audit `face_enroll` / `face_forget` sans contenu. Seuil de correspondance 0,363 (cosinus, valeur OpenCV pour SFace).
- Routes propriétaire : `GET|DELETE /api/face`, `POST /api/face/check` (« qui suis-je ? », aucun moteur d'IA), `POST /api/face/enroll`
  (une pose ; refuse 0 ou plusieurs visages, et un visage très différent de celui déjà retenu).
- Avatar : boutons « Qui suis-je ? » / « Retenir mon visage » (3 poses) et phrases « qui suis-je », « retiens mon visage »,
  « oublie mon visage » (`faceIntent` dans `web/avatar-text.js`). « regarde-moi » ajoute au contexte du modèle une note de
  reconnaissance locale seulement si un visage est enregistré (`face.note_for`, jamais bloquant).
- **Règle : un indice, jamais une preuve.** Une photo de Brice peut tromper le modèle : ne JAMAIS brancher ce module sur
  l'authentification, le mode libre, le contrôle total ou les politiques des appareils.

## Commandes
```bash
python -m unittest discover -s tests -t .      # toute la suite (≈ 50 s : l'évolution relance la suite sur une copie)
python -m unittest tests.test_api              # un module
python -m unittest discover -s research/kira_model/tests   # laboratoire (environnement à part : torch + tokenizers)
python scripts/dev_demo.py                     # démo sans clé d'API, mot de passe « demo », port 8765 (relie une machine de démo)
python scripts/kira_local.py                   # serveur local réel (données dans %LOCALAPPDATA%\KIRA) ; `init`, `status`, `install-autostart`
python astral/kira_astral.py test              # annonce d'essai (notification + voix Windows)
python scripts/kira_local.py pair-code         # code d'appairage de l'application Android
python scripts/compare_models.py --dry-run     # compare les modèles OpenAI sur des questions réelles (clé requise, plafond --max-usd)
uvicorn app.main:app --reload                  # serveur de développement (lit .env)
```

## Carte rapide
`app/agent.py` (tour de conversation) · `app/llm/` (fournisseurs + routeur + budget) · `app/tools/` (python, web,
mémoire) · `app/memory.py` · `app/veille.py` + `app/consolidate.py` (veille et mémoire nocturne) ·
`app/evolution.py` (proposition → tests sur copie → PR GitHub) · `app/devices.py` + `app/tools/device_tools.py` + `core/` (le cœur) · `app/api.py` (routes) · `app/main.py` (en-têtes de
sécurité, fichiers statiques) · `web/` (PWA) · `legacy/kira_v1/` (ancienne version, pour mémoire).

## Points à surveiller
- Les sources de veille par défaut (`DEFAULT_SOURCES` dans `app/veille.py`) n'ont pas toutes été vérifiées en ligne.
- Chemin PostgreSQL/Supabase testé seulement par traduction de requêtes, pas contre une vraie base.
- Le cœur n'a été testé que sous Linux : démarrages automatiques Windows/macOS/Termux, capture d'écran et souris/clavier
  Windows/Mac, `os.startfile` ne sont pas vérifiés en vrai. Un aller-retour réel serveur ↔ agent est testé (uvicorn en thread).
- Android : pas d'écran ni de toucher (il faudrait une application native) ; seulement fichiers/commandes/état via Termux.
- Offre gratuite Render : mise en veille après 15 min, ≈ 512 Mo de RAM ; la veille quotidienne est réveillée par
  GitHub Actions (`.github/workflows/veille.yml`).
