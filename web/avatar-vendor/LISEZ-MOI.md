# Détecteur de visage du visage de KIRA (local, hors ligne)

Sert uniquement à `web/avatar.js` pour que le regard de KIRA suive ton visage quand tu allumes la caméra.
Tout tourne dans la page, sur ton PC : aucune image ne sort, rien n'est enregistré.
Dossier distinct de `web/vendor/` (protégé) ; ne rien y modifier à la main.

| Fichier | Origine | SHA-256 |
|---|---|---|
| `vision_bundle.mjs` | npm `@mediapipe/tasks-vision` 1.5.0 (Apache-2.0) | `841243fae6e875aabc14ee1578edb8ca3eb718aaa2914685dedb9ad198a5e43e` |
| `wasm/vision_wasm_internal.js` | idem | `67b4ad679449712b3711f2979a580f893980e05e6ccec74c89149094387ed8b4` |
| `wasm/vision_wasm_internal.wasm` | idem | `19a52123f13011bc106556d5c40f5deda922e01220ebb9acca9b2c7292bd0122` |
| `blaze_face_short_range.tflite` | modèle « BlazeFace short-range » de Google MediaPipe (float16, v1), `storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/` | `b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f` |

L'intégrité de l'archive npm a été vérifiée (sha512 du registre) avant extraction. Licences : `LICENSE-mediapipe`, `NOTICE-mediapipe`.
Ces fichiers ne sont chargés que par `/avatar.html`, la seule page autorisée à utiliser la caméra et `wasm-unsafe-eval` (`app/main.py`).
