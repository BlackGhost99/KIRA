# Détecteur de visage du visage de KIRA (local, hors ligne)

Sert uniquement à `web/avatar.js` pour que le regard de KIRA suive ton visage quand tu allumes la caméra.
Tout tourne dans la page, sur ton PC : aucune image ne sort, rien n'est enregistré.
Dossier distinct de `web/vendor/` (protégé) ; ne rien y modifier à la main.

| Fichier | Origine | SHA-256 |
|---|---|---|
| `vision_bundle.mjs` | npm `@mediapipe/tasks-vision` 1.5.0 (Apache-2.0) | `841243fae6e875aabc14ee1578edb8ca3eb718aaa2914685dedb9ad198a5e43e` |
| `wasm/vision_wasm_module_internal.js` | idem (variante « module », la seule qui marche dans un worker) | `359a23ccd39f2f4184bc5938d5788c859eff7f0760c36dc29b5facc3522210c8` |
| `wasm/vision_wasm_module_internal.wasm` | idem | `9551169cf8ba633aef26ce709ec4fc9084540b119706440f66ce8f967418cf1a` |
| `blaze_face_short_range.tflite` | modèle « BlazeFace short-range » de Google MediaPipe (float16, v1), `storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/` | `b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f` |

L'intégrité de l'archive npm a été vérifiée (sha512 du registre) avant extraction. Licences : `LICENSE-mediapipe`, `NOTICE-mediapipe`.
Ces fichiers ne sont chargés que par `/avatar.html`, la seule page autorisée à utiliser la caméra et `wasm-unsafe-eval` (`app/main.py`).

**Envois bloqués.** MediaPipe tente d'envoyer des statistiques d'usage à `odml.pa.googleapis.com`. La politique de sécurité de la page
(`connect-src 'self'`) refuse cet envoi : c'est voulu, ne l'élargis jamais. Le message d'erreur correspondant dans la console est normal.
L'analyse tourne dans un worker (`web/avatar-detector.js`) pour ne pas figer l'animation ; sans worker, la page analyse elle-même (plus lent).
