# Changelog

Toutes les modifications notables de **DENYED** sont documentées dans ce fichier.

Le format s'inspire de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) et ce projet suit la [Gestion Sémantique de Version](https://semver.org/lang/fr/).

## [1.0.0] - 2026-11-30

### Ajouté

- **Client Discord Web natif sous QtWebEngine (`PySide6` 6.12)** :
  - Profil web persistant local dans `data/web_profile` (stockage, cookies persistants, cache) prenant en charge les domaines officiels `discord.com`, `ptb.discord.com` et `canary.discord.com`.
  - Sélecteur natif d'écran ou de fenêtre (`QWebEngineDesktopMediaRequest`) exigeant un choix explicite lors d'un partage d'écran.
  - Confirmation explicite de domaine pour les fenêtres d'authentification OAuth externes et ouverture des liens standards dans le navigateur système.
  - Téléchargement de pièces jointes via boîte de dialogue native et relais des notifications web vers la zone de notification Windows (plafonné à 30 notifications actives).
  - Unicité d'instance locale (`QLocalServer` restreint à l'utilisateur courant) ramenant au premier plan la fenêtre existante lors d'un second lancement.
- **Contrôle vocal matériel WASAPI & politique vocale (`VoiceState` + `WasapiWorker`)** :
  - Trois modes vocaux : **Push-to-Talk (`ptt`)** avec délai de relâchement réglable de `0` à `1000 ms` (`200 ms` par défaut) annulable sans coupure en cas de réappui, **Push-to-Mute (`ptm`)** et **Micro libre (`open`)**, plus action **Démuter (Secours)**.
  - Raccourcis globaux hors focus (`pynput`, sans suppression des événements système) acceptant une touche clavier ou un bouton latéral souris `X1`/`X2` (`V` pour PTT/PTM, `F9` pour Muet forcé, `F10` pour Deafen par défaut).
  - **Deafen ciblé** coupant le microphone ainsi que les sessions audio de sortie appartenant au processus DENYED et à ses sous-processus sur les sorties actives (balayage périodique d'environ `500 ms` et restauration de l'état initial des sessions).
  - Suivi du changement de microphone Windows par défaut et tentatives automatiques de reconnexion sur le périphérique explicitement choisi sans substitution silencieuse.
- **Sous-processus gardien audio indépendant (`--audio-guardian`)** :
  - Enregistrement préalable de l'état initial de chaque microphone avec acquittement lié au périphérique avant toute écriture WASAPI.
  - Restauration automatique de l'état initial des microphones enregistrés à la fermeture du canal parent (y compris en cas d'arrêt brutal du seul processus principal), avec 3 tentatives en cas d'indisponibilité temporaire.
- **Bips sonores synthétisés en mémoire (`TonePlayer`)** :
  - Synthèse WAV PCM 16 bits mono `44,1 kHz` en mémoire avec cache LRU, file bornée à 4 entrées et lecture synchrone via `winsound.SND_MEMORY | winsound.SND_NODEFAULT` sur un thread dédié (aucun fichier audio ou icône externe requis).
- **Interface, Overlay, Zone de notification (Tray) & Paramètres** :
  - Overlay vocal sans bordure, toujours au premier plan et transparent aux clics (`WindowTransparentForInput`), déplaçable sur déverrouillage depuis les paramètres, avec opacité réglable (`20 %` à `100 %`), mode compact et masquage optionnel au repos.
  - Recalage multi-écrans automatique de la fenêtre principale et de l'overlay (supportant les coordonnées négatives).
  - Menu complet dans la zone de notification Windows (modes, Muet forcé, Deafen, overlay, barre d'état `Ctrl+Maj+B`, secours, paramètres, `Quitter proprement`).
  - Sauvegarde atomique de `data/config.json` avec copie de sauvegarde `config.json.bak` en cas de JSON corrompu.
- **Confidentialité des journaux & Diagnostic assaini** :
  - Journal rotatif `data/app.log` (`2 Mio` + 3 archives) n'enregistrant qu'une liste blanche stricte d'événements applicatifs et 4 catégories de messages console JavaScript connues (`resize_observer`, `rive_view_model`, `render_window`, `password_login_promise`) via `javaScriptConsoleMessage`, sans tracebacks ni contenu utilisateur arbitraire.
  - Rapport de diagnostic assaini copiable en un clic (versions, état du gardien, reconnexions, latences WASAPI moyenne/maximale, catégories JS récentes).
- **Kit d'installation Windows & Packaging reproductible** :
  - Scripts utilisateur sans droits administrateur : `installer.bat` (`scripts/install.ps1`), `lancer_denyed.bat` (lancement silencieux via `pythonw.exe`), `lancer_denyed_debug.bat` et `desinstaller.bat` (`scripts/uninstall.ps1` avec protection explicite de `data/`).
  - Script déterministe `scripts/build_release.py` générant les archives `.zip` de release, `SHA256SUMS.txt` et `RELEASE_NOTES.md` avec contrôles automatiques anti-fuite.
