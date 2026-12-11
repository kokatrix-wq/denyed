# Recette Windows x64

## Résultats de l’intégration

Sur Windows x64, la compilation optimisée, le contrôle du format Rust, Clippy avec avertissements bloquants et les 19 tests Rust ont réussi. Les 14 tests Chromium utilisent des pages simulées, des routes interceptées et un microphone synthétique.

Sur le ZIP portable final extrait dans un dossier neuf, la fenêtre principale a été visible en 285 ms (289 ms sur la première génération). Le formulaire de connexion Discord a ensuite été observé dans WebView2. Cette mesure porte sur la fenêtre native. Le temps jusqu’au formulaire n’a pas été chronométré. Une requête de test a reçu une réponse locale 204 et le compteur est passé de 4 à 5. Relancer le programme a restauré la première fenêtre. Aucun compte n’a été utilisé.

| Rôle | Contribution | Emplacement |
|---|---|---|
| Astra | Configuration persistante, contrats IPC, capacités locales, intégration Rust | CONTRACT.md, src-tauri/src/config.rs, lib.rs, storage.rs, status.rs |
| Sol | Fenêtres, tray, raccourcis clavier/souris, pipe RPC | src-tauri/src/windows.rs, tray.rs, hotkeys.rs, rpc.rs |
| Carbon | Protection WebView2, filtrage réseau, contrôle des pistes vocales | src-tauri/src/telemetry.rs, src-bridge/ |
| Neon | Métadonnées, filtre CSS, styles à chaud et six modules | src-tauri/src/themes.rs, src-bridge/plugins/, themes/, plugins/ |
| Luna | Paramètres et overlay | src-ui/ |
| Terra | Chaîne MSVC, tests Rust et audit des logs | Tests intégrés à src-tauri/src/ |
| Hydrogen | NSIS, archive portable, empreintes et tests de démarrage | scripts/release.ps1, release/, README.md, CHANGELOG.md |

La coordination a intégré le build TypeScript et les tests navigateur dans scripts/build.mjs et tests/bridge-browser.test.mjs. Les substitutions de modèles approuvées sont Sol 6.2 pour les trois rôles Gemini, Luna 6 pour l’interface et Terra 6.1 pour la QA.

Depuis la racine du projet, les commandes de vérification sont les suivantes.

    npm ci
    npm run build
    npm run test:browser
    Push-Location src-tauri
    cargo fmt --check
    cargo clippy --all-targets -- -D warnings
    cargo test
    cargo build --release --target x86_64-pc-windows-msvc
    Pop-Location
    .\scripts\release.ps1

Le serveur RPC accepte un client local simultané. Si le client Discord officiel occupe discord-ipc-0, DENYED continue sans prendre le contrôle du pipe.

## Essais interactifs

Pour les essais de communication, utiliser deux comptes de test sur deux appareils, un casque et une source audio identifiable. Relever les versions de Windows, de WebView2 et le canal Discord. Garder les identifiants, le contenu des conversations et les journaux réseau hors du rapport.

| Essai | Manipulation | Résultat à constater |
|---|---|---|
| Démarrage | Chronométrer séparément le lancement jusqu’à la fenêtre visible et jusqu’à Discord utilisable, à froid puis à chaud. | Comparer chaque mesure à la cible de deux secondes, en indiquant l’état du réseau et du cache. |
| Vocal et DAVE | Rejoindre un appel, vérifier sa protection depuis les contrôles Discord, parler dans les deux sens et se reconnecter. | Les deux appareils confirment l’audio et la protection de l’appel après reconnexion. |
| Partage d’écran | Partager un écran puis une fenêtre. Activer l’audio quand le sélecteur le propose. Lire une source identifiable et arrêter le partage. | Le correspondant identifie image et son pour chaque source testée. Consigner séparément les options absentes du sélecteur. |
| PTT hors focus | Maintenir puis relâcher PTT depuis un jeu. Refaire avec X1/X2 et réappuyer avant expiration du délai. Enregistrer simultanément le micro dans OBS. | Le correspondant entend uniquement les périodes ouvertes, sans coupure au réappui. OBS conserve un signal continu. |
| PTM, mute et deafen | Maintenir PTM, relâcher, puis basculer mute et deafen depuis un autre processus. Recommencer après reconnexion. | Les deux sens audio correspondent aux commandes. L’overlay et Discord reflètent les états observés. |
| Thèmes et modules | Activer deux thèmes, modifier le premier, recharger, saisir un QuickCSS, retirer les thèmes puis redémarrer. Tester chaque module sur le canal choisi. | L’apparence change sur place, les styles désactivés disparaissent et les préférences persistent. |
| Confidentialité | Lire le compteur, déclencher un appel de test vers une route filtrée, ouvrir ensuite un salon et charger une image. Examiner app.log. | Le compteur augmente, le salon et l’image restent utilisables. Le journal contient uniquement des événements techniques prévus. |
| Présence | Activer le RPC, appliquer le redémarrage si indiqué et lancer un jeu compatible. Vérifier depuis le second appareil, puis fermer le jeu. | Le correspondant observe l’activité puis sa disparition. Noter toute collision avec le client Discord officiel. |
| Notifications et bureau | Accorder la permission, recevoir une notification de test hors focus, fermer au tray puis relancer le programme et déverrouiller/reverrouiller l’overlay. | Toast Windows visible selon les réglages système, instance principale restaurée, clics transmis sous l’overlay verrouillé. |
| Charge | Avec le même canal et le même scénario, mesurer le processus natif et ses processus WebView2 pendant une minute, au repos puis en défilement, avec et sans modules. | Reporter mémoire privée et différence CPU observée. La cible de 1 % concerne le surcoût des modules. |
