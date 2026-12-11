# Journal des modifications

## 2.0.0

- Nouvelle application Windows basée sur Tauri 2 et WebView2, avec Discord Web dans une fenêtre dédiée.
- Cinq onglets dans les réglages (**Général**, **Vocal**, **Thèmes**, **Modules** et **Confidentialité**).
- Noyau Windows avec menu de notification, raccourcis vocaux globaux, overlay et gestion de l’instance unique.
- Filtre natif WebView2 installé avant la navigation vers Discord. Le pont vocal utilise des références faibles pour suivre les pistes micro sans les retenir en mémoire.
- Distribution x64 via un installateur NSIS et une archive portable. L’archive contient l’exécutable, le marqueur `portable.flag`, les thèmes et l’exemple d’extension CSS. Les données portables sont créées dans `data/` à côté de l’exécutable.
- Ajout de `scripts/release.ps1` pour compiler les paquets et générer `release/SHA256SUMS.txt`.
- Les empreintes de `DENYED_2.0.0_x64-setup.exe` et de `DENYED_2.0.0_x64-portable.zip` concordent avec `release/SHA256SUMS.txt`. En mode portable, la fenêtre est apparue en 285 ms sur la machine de build avec un profil vierge. L’écran de connexion a chargé, le compteur du bridge est passé de 4 à 5 et le second lancement a restauré la fenêtre initiale. La vérification NSIS couvre l’intégrité du paquet non signé. L’installation et les parcours avec compte restent à valider.
