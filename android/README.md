# KIRA pour Android (présence astrale)

Une présence discrète qui relève la boîte d'envoi du serveur de KIRA et annonce ce qu'elle a à te dire
(notification + voix du téléphone), et l'écoute mains libres : tu dis « Kira, … » sans toucher l'écran et sa réponse est lue à voix haute (service au premier plan avec notification permanente, `ListenService`). Après sa réponse, tu peux enchaîner 25 s sans redire « Kira » ; « Kira, stop » la fait taire. Les phrases qui ne l'appellent pas sont jetées sur place. Même serveur, même mémoire que sur le PC. Java, aucune bibliothèque externe.

## Construire
```bash
# Java 17 + SDK Android (plateforme 35) ; ANDROID_HOME pointe sur le SDK
cd android && gradle testDebugUnitTest assembleDebug     # APK : app/build/outputs/apk/debug/app-debug.apk
```
`local.properties` (chemin du SDK) n'est pas versionné. Un APK de débogage est signé avec la clé de débogage de ton PC :
pour distribuer une version « release », il faudra une vraie clé de signature (jamais dans le dépôt).

## Appairer
1. Le téléphone et le PC doivent se joindre : même Wi-Fi, ou un réseau privé (Tailscale). Relance le serveur avec
   `KIRA_HOST=<adresse du PC sur ce réseau>` (par défaut il n'écoute que sur le PC lui-même, `127.0.0.1`).
2. Sur le PC : `python scripts/kira_local.py pair-code` donne un code valable quelques minutes, à usage unique.
3. Dans l'application : adresse du serveur (ex. `192.168.1.20:8765`) + code, puis « Appairer ».
4. Réglages : voix, pause, heures calmes (par défaut 22-7, sans voix), annonce d'essai.

## Ce que fait l'application (et ne fait pas)
- Elle ne reçoit que les messages `urgent` et `useful` (les `later` restent sur le PC). Chaque appareil reçoit chaque message
  une fois ; un message de plus de 48 h n'est plus annoncé.
- Le jeton de l'appareil (`kdev_…`, haché côté serveur) ne donne accès qu'à la boîte d'envoi et à la conversation. Il peut être révoqué depuis le
  panneau des appareils : l'application le détecte et demande un nouvel appairage.
- Conversation : `POST /api/device/chat` (jeton de l'appareil, même agent et même mémoire que sur le PC ; chaque échange est tracé
  sans son contenu). Le micro est ouvert en continu tant que l'écoute est active (réglage « Écoute mains libres », coupable à tout moment). C'est la reconnaissance
  vocale d'Android, réglée sur « hors ligne si possible » : selon le téléphone elle peut passer par le service du fabricant. Après un redémarrage, Android 14+
  peut refuser de rouvrir le micro en arrière-plan : ouvre l'application une fois. Un téléphone volé donne donc accès à la conversation tant que son jeton n'est pas révoqué dans le panneau des appareils.
- Pas de contrôle de l'écran, pas de capteurs pour l'instant (étapes suivantes, avec accords un par un).
- Le trafic est en HTTP clair sur ton réseau privé : n'utilise pas un Wi-Fi public.
- Limite d'Android : en veille profonde, le système peut retarder les relèves jusqu'au réveil du téléphone ; l'application te
  propose le réglage batterie. Une notification poussée (Firebase) réglerait cela plus tard.
