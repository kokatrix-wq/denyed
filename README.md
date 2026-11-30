# DENYED

![Windows 10/11 64-bit](https://img.shields.io/badge/Windows-10%20%2F%2011%20(64--bit)-0078D6)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B%20(64--bit)-3776AB)
![PySide6 / QtWebEngine](https://img.shields.io/badge/PySide6%20%2F%20QtWebEngine-6.12.0-41CD52)
![License MIT](https://img.shields.io/badge/License-MIT-blue)

Client desktop Windows léger en **Python 3.11+ / PySide6 / QtWebEngine** encapsulant **Discord Web** avec contrôle matériel WASAPI du microphone (**Push-to-Talk**, **Push-to-Mute**, **Micro libre**), raccourcis globaux hors focus, **Deafen** ciblé des sessions audio du client, sous-processus **gardien audio** indépendant, bips synthétisés en mémoire, zone de notification Windows (Tray) et overlay transparent aux clics.

> **Mention importante :** DENYED est un projet indépendant et un **logiciel tiers non affilié, non approuvé et non soutenu par Discord Inc.**

---

## Sommaire

1. [Fonctionnalités principales](#fonctionnalités-principales)
2. [Installation rapide — Kit d'installation Windows (Recommandé)](#installation-rapide--kit-dinstallation-windows-recommandé)
3. [Installation manuelle (Développeurs / depuis les sources)](#installation-manuelle-développeurs--depuis-les-sources)
4. [Données locales, Mise à jour & Désinstallation](#données-locales-mise-à-jour--désinstallation)
5. [Configurer Discord Web en 3 étapes](#configurer-discord-web-en-3-étapes)
6. [Fonctionnement, raccourcis et réglages](#fonctionnement-raccourcis-et-réglages)
7. [Sécurité, Confidentialité, Garanties et Limites réelles](#sécurité-confidentialité-garanties-et-limites-réelles)
8. [Dépannage](#dépannage)
9. [Développement, Tests & Génération d'une Release](#développement-tests--génération-dune-release)

---

## Fonctionnalités principales

- **Discord Web natif dans QtWebEngine (`PySide6 6.12`)** : prise en charge des domaines officiels `discord.com`, `ptb.discord.com` et `canary.discord.com`, profil Chromium local persistant, sélecteur natif explicite pour le partage d'écran/fenêtre, confirmation de domaine pour les popups OAuth externes et instance unique (`QLocalServer`).
- **Politique vocale matérielle WASAPI** :
  - **Push-to-Talk (`PTT`)** avec délai de relâchement réglable (`0` à `1000 ms`, `200 ms` par défaut) **annulable sans coupure ni double bip** en cas de réappui avant expiration ;
  - **Push-to-Mute (`PTM`)** et **Micro libre** ;
  - Bouton **Démuter (Secours)** repassant immédiatement en micro libre et levant Muet forcé / Deafen.
- **Raccourcis globaux hors focus** : `V` (PTT/PTM), `F9` (Muet forcé) et `F10` (Deafen) par défaut, configurables sur une touche clavier ou un bouton latéral souris `X1`/`X2` sans intercepter ni bloquer les événements système.
- **Deafen limité au client** : coupe le microphone ainsi que les seules sessions audio de sortie appartenant au processus DENYED et à ses sous-processus sur les sorties actives, sans couper la musique, le jeu ou OBS.
- **Sous-processus gardien audio indépendant (`--audio-guardian`)** : enregistre et acquitte l'état initial de chaque microphone avant toute modification WASAPI, puis restaure cet état à la fermeture du canal parent (y compris en cas d'arrêt forcé du seul processus principal).
- **Bips sonores WAV PCM 100 % en mémoire** : synthèse `44,1 kHz` 16 bits mono avec cache LRU et lecture via `winsound.SND_MEMORY` dans un thread dédié à file bornée (4 entrées) — aucun fichier audio ni icône externe requis.
- **Overlay vocal transparent aux clics** : pastille toujours au premier plan (`WindowTransparentForInput`), opacité réglable (`20 %` à `100 %`), format compact, masquage optionnel au repos et recalage multi-écrans automatique.
- **Zone de notification (Tray) & Paramètres complets** : menu rapide dans le Tray, fermeture par `X` réduisant dans le Tray par défaut, sauvegarde atomique de `data/config.json` (avec copie `config.json.bak` si le JSON est corrompu).
- **Confidentialité des journaux & Diagnostic assaini** : `data/app.log` filtré par liste blanche stricte et classification native `javaScriptConsoleMessage` sans jamais consigner de frappes clavier, messages Discord, tracebacks bruts ou tokens.

---

## Installation rapide — Kit d'installation Windows (Recommandé)

**Prérequis :** **Windows 10 ou Windows 11 (64 bits)** et **Python 3.11+ (64 bits)**.  
*(Si Python n'est pas encore installé, `installer.bat` le détecte et affiche la commande directe `winget install Python.Python.3.13` ainsi que le lien officiel.)*

### Étape 1 — Télécharger le kit d'installation

Rendez-vous sur la page **[GitHub Releases](https://github.com/kokatrix-wq/denyed/releases)** et téléchargez :

- **`DENYED-v1.0.0-windows-install-kit.zip`**

*(Optionnel)* Vérifiez l'intégrité de l'archive dans PowerShell en comparant son empreinte avec `SHA256SUMS.txt` :

```powershell
Get-FileHash .\DENYED-v1.0.0-windows-install-kit.zip -Algorithm SHA256
```

### Étape 2 — Extraire dans un dossier utilisateur accessible en écriture

Extrayez l'archive `.zip` dans un emplacement appartenant à votre session utilisateur, par exemple :

- `Documents\DENYED`
- ou `%LOCALAPPDATA%\DENYED`

> **Évitez `C:\Program Files` et `C:\Program Files (x86)`** : DENYED fonctionne sans droits administrateur et enregistre son dossier `data\` directement à côté de `main.py`.

### Étape 3 — Lancer l'assistant d'installation

Double-cliquez sur **`installer.bat`**. L'assistant :

1. vérifie que Windows est en 64 bits, que le dossier est accessible en écriture et que Python 3.11+ 64 bits est disponible ;
2. crée l'environnement virtuel local `.venv` et installe les dépendances figées depuis `requirements.txt` ;
3. exécute un contrôle de santé automatique (`compileall` + chargement de `PySide6`) ;
4. vous propose de créer un raccourci **DENYED** sur le **Bureau** et/ou dans le **Menu Démarrer**.

### Étape 4 — Démarrer DENYED

- **Usage normal (sans fenêtre console noire)** : double-cliquez sur **`lancer_denyed.bat`** ou sur le raccourci **DENYED** (lance `.venv\Scripts\pythonw.exe`).
- **Mode dépannage (console visible)** : double-cliquez sur **`lancer_denyed_debug.bat`** pour conserver la console ouverte et lire le code de sortie en cas d'erreur.

---

## Installation manuelle (Développeurs / depuis les sources)

Depuis PowerShell sur Windows 10/11 64 bits avec Python 3.11+ 64 bits :

```powershell
git clone https://github.com/kokatrix-wq/denyed.git
cd denyed
py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python main.py
```

Vous pouvez remplacer `-3.13` par toute version 64 bits installée (`-3.12`, `-3.11`). Le projet source est transparent et reproductible (aucun exécutable PyInstaller opaque). **Ne copiez jamais un dossier `.venv` d'une machine à une autre** : recréez-le toujours sur la machine cible via `installer.bat` ou `python -m venv .venv`.

---

## Données locales, Mise à jour & Désinstallation

### Rôle du dossier `data/`

Toutes les données locales de DENYED sont stockées dans **`data/`**, toujours résolu à côté de `main.py` quel que soit le répertoire courant ou le raccourci utilisé :

- `data/config.json` : réglages, raccourcis, position des fenêtres et options (avec copie `config.json.bak` si un fichier illisible est détecté) ;
- `data/web_profile/` : stockage local (`storage`), cookies persistants de session Discord et cache (`cache`) de QtWebEngine ;
- `data/app.log` : journal applicatif assaini avec rotation automatique (`2 Mio` maximum + `3` archives).

> **CONFIDENTIALITÉ CRITIQUE — Ne partagez jamais votre dossier `data/` !**  
> Le sous-dossier `data/web_profile/` contient vos **cookies persistants et votre session de connexion Discord**. Le transmettre à un tiers donnerait accès à votre compte.

### Mettre à jour DENYED sans perdre sa session ni ses réglages

1. Quittez proprement DENYED (**clic droit sur l'icône du Tray → Quitter proprement**).
2. Extrayez la nouvelle version du kit (ou mettez à jour les fichiers du projet) en **conservant votre dossier `data/` intact** à côté de `main.py`.
3. Lancez **`installer.bat`** : il mettra à jour ou reconstruira `.venv` sans **jamais** modifier `data/`.

### Désinstaller DENYED

1. Fermez DENYED via **Tray → Quitter proprement**.
2. Double-cliquez sur **`desinstaller.bat`** :
   - supprime les raccourcis **DENYED** (Bureau et Menu Démarrer) ainsi que l'environnement `.venv` ;
   - **protège explicitement `data/`** : vos réglages et votre session locale sont conservés par défaut (une confirmation séparée exigeant de taper `SUPPRIMER` est demandée uniquement si vous souhaitez effacer vos données personnelles).

---

## Configurer Discord Web en 3 étapes

1. **Activer la Détection de la voix dans Discord**  
   Connectez-vous normalement à votre compte dans la fenêtre DENYED. Dans **Paramètres utilisateur → Voix et vidéo**, sélectionnez **Détection de la voix** et laissez le **bouton micro de Discord ouvert** (non coupé) : le moteur natif de DENYED agit directement sur le périphérique Windows et ne modifie jamais le bouton web de Discord.
2. **Sélectionner le même microphone dans Discord et dans DENYED**  
   Choisissez exactement le **même microphone** dans Discord et dans **DENYED → Paramètres → Audio & Micro**. Par défaut, DENYED utilise le périphérique de capture Windows du rôle multimédia ; sélectionner explicitement votre microphone évite toute différence entre rôles Windows (*Par défaut* vs *Communications par défaut*). Vérifiez également que l'accès au microphone est autorisé pour les applications de bureau dans **Paramètres Windows → Confidentialité et sécurité → Microphone**.
3. **Tester les raccourcis et isoler OBS si nécessaire**  
   Testez **`V`** hors de la fenêtre DENYED : maintenir ouvre le micro, relâcher le referme après `200 ms`. **`F9`** active le mute forcé, **`F10`** active Deafen.  
   *Astuce streaming / OBS :* comme le mute WASAPI agit sur l'endpoint du microphone choisi, si vous souhaitez que votre micro physique reste ouvert en permanence dans OBS pendant que DENYED coupe uniquement Discord, routez votre voix vers un câble audio virtuel (tel que **VB-Cable**) via un logiciel de routage audio, puis sélectionnez la sortie de capture de ce câble dans Discord **et** dans DENYED. *(Un pilote de câble virtuel seul ne route pas automatiquement votre micro physique sans logiciel de routage.)*

---

## Fonctionnement, raccourcis et réglages

- **PTT (Push-to-Talk)** : micro muet au repos ; ouverture immédiate à l'appui, fermeture différée (`0` à `1000 ms`) et annulable au relâchement (un réappui pendant le délai maintient le micro ouvert sans coupure ni second bip).
- **PTM (Push-to-Mute)** : micro ouvert au repos ; coupé uniquement tant que la touche est maintenue.
- **Micro libre** : micro ouvert en continu, sauf si **Muet forcé** ou **Deafen** est actif. Le bouton **Démuter (Secours)** bascule en mode Libre, désactive Muet forcé / Deafen et démute le périphérique sélectionné.
- **Deafen** : coupe le microphone ainsi que les sessions audio appartenant au processus DENYED et à ses processus enfants sur toutes les sorties actives. Les nouvelles sessions créées en cours d'appel sont prises en compte au balayage suivant (environ `500 ms`), et l'état initial exact de chaque session est restauré à la désactivation.
- **Signification exacte de `MICRO ACTIF`** : cet état indique uniquement *« microphone ouvert par la politique PTT »*, et **non** *« parole détectée »* ni *« connecté à un salon vocal »*. Sans aucun accès au DOM Discord, l'overlay ne connaît ni la liste des participants, ni qui parle, ni l'état interne du bouton Discord.
- **Capture de raccourcis** : accepte une touche clavier unique ou un bouton latéral souris `X1`/`X2` (sans combinaison). `Échap` annule la capture ; les clics gauche et droit sont ignorés pendant la capture ; les conflits entre raccourcis sont signalés immédiatement. Les événements clavier/souris ne sont pas supprimés vis-à-vis des autres applications.
- **Barre d'état (`Ctrl+Maj+B`)** : affiche ou masque la barre inférieure contenant l'état courant et les boutons rapides (*Paramètres*, *Overlay*, *Deafen*, *Démuter (Secours)*). Les réglages restent accessibles à tout moment depuis l'icône du Tray.
- **Overlay vocal** : transparent aux clics grâce au flag natif Windows Qt (`WindowTransparentForInput`). Pour le déplacer, ouvrez **Paramètres → Overlay → Déverrouiller / verrouiller la position**, faites-le glisser à la souris, puis fermez les paramètres (le verrouillage est rétabli automatiquement). Propose un format compact, une opacité de `20 %` à `100 %`, un masquage automatique au repos et un recalage sur les moniteurs disponibles.
- **Fermeture `X` vs `Quitter proprement`** : par défaut, cliquer sur **X** masque la fenêtre dans la zone de notification (Tray) tout en maintenant le vocal actif. Utilisez **Quitter proprement** dans le menu du Tray pour fermer réellement DENYED et restaurer l'état audio initial (ou décochez *« Réduire dans le Tray à la fermeture »* dans les paramètres).
- **GPU, canal Discord, partage d'écran & OAuth** : le choix de l'accélération GPU et du domaine Discord (`discord.com`, `ptb.discord.com`, `canary.discord.com`) s'applique au prochain lancement. Le partage d'écran ouvre un sélecteur natif exigeant un choix explicite d'écran ou de fenêtre ; les fenêtres OAuth externes demandent une confirmation explicite du domaine HTTPS avant navigation.
- **Organisation des paramètres & Diagnostic** : la fenêtre **Paramètres** regroupe 5 onglets (*Audio & Micro*, *Raccourcis*, *Bips & Retours*, *Overlay*, *Application & Diagnostic*), inclut un bouton **Tester le bip** et permet de copier un **rapport de diagnostic assaini** (versions, mode, état du gardien, nombre de reconnexions, latences moyenne et maximale entre la mise en file et la fin de l'écriture WASAPI, et catégories JS récentes). Le worker audio regroupe les commandes intermédiaires en cas de rafale afin de n'appliquer que l'état cible le plus récent.

---

## Sécurité, Confidentialité, Garanties et Limites réelles

### Conformité technique & Absence de garantie contractuelle

DENYED ne lit ni ne manipule aucun token utilisateur, n'agit pas comme un self-bot, n'appelle aucune API privée et **n'injecte aucun JavaScript ni CSS** dans Discord Web. Le profil Chromium standard se contente d'héberger la page officielle et ses cookies de session.  
Toutefois, **ces choix d'architecture ne constituent ni une garantie contractuelle de conformité aux conditions d'utilisation de Discord, ni une garantie de risque de suspension nul** : DENYED demeure un navigateur dédié tiers non affilié à Discord.

### Cycle de mise à jour & Parité fonctionnelle

Si l'application web Discord évolue côté serveur, **QtWebEngine et DENYED ne se mettent pas à jour automatiquement**. Les versions de dépendances sont volontairement épinglées dans `requirements.txt` pour garantir la reproductibilité : vérifiez périodiquement les mises à jour de sécurité Qt / Chromium et mettez à jour après validation.  
La parité à 100 % avec le client Discord officiel n'est **pas garantie** : le protocole **DAVE E2EE**, certains codecs vidéo/audio, la capture audio lors d'un partage d'écran, les Activités, la vidéo matérielle, les défis CAPTCHA (`hCaptcha` / Cloudflare) et certains flux OAuth dépendent des capacités de `QtWebEngine 6.12` et de la prise en charge web de Discord. Aucun flag désactivant le sandbox Chromium, la vérification TLS ou le chiffrement n'est utilisé.

### Contrôle WASAPI & Latence

Toutes les opérations WASAPI s'exécutent dans un thread COM dédié avec mise en cache de l'endpoint actif. Une latence inférieure à `10 ms` n'est **pas garantie** par Python, l'ordonnanceur Windows ou un périphérique audio donné. En cas de déconnexion d'un microphone, DENYED tente périodiquement de le retrouver et maintient l'alerte visible jusqu'à une écriture réussie ; un microphone explicitement sélectionné n'est **jamais** remplacé silencieusement par un autre périphérique. Le mute endpoint affecte toutes les applications partageant ce même périphérique d'entrée, et un logiciel tiers peut également modifier son état en parallèle.

### Gardien audio indépendant & Limites de restauration

Avant la toute première modification d'un microphone, le sous-processus gardien (`main.py --audio-guardian`, lancé sans fenêtre console via `CREATE_NO_WINDOW`) reçoit son identifiant et son état initial, puis renvoie un acquittement lié à ce périphérique. Lorsque le canal du processus principal se ferme — arrêt normal, exception non gérée, `SIGINT`/`SIGTERM`, ou arrêt forcé du seul processus principal — le gardien restaure l'état initial enregistré (un microphone initialement **muet** est restauré **muet**). Lors d'un arrêt normal, le worker COM restaure également les sessions de sortie affectées par Deafen. Si le gardien cesse de répondre, DENYED suspend immédiatement toute nouvelle commande audio et signale l'erreur.

**Limites réelles :** aucun logiciel ne peut garantir la restauration dans 100 % des pannes système. Un arrêt forcé de l'arbre de processus complet incluant le gardien (`taskkill /T`), une coupure de courant ou un arrêt brutal de Windows, une défaillance du service audio Windows ou un débranchement physique du micro peuvent empêcher la restauration (le gardien effectue jusqu'à 3 tentatives espacées de `200 ms` sur un périphérique temporairement indisponible).

### Bips en mémoire (`winsound`)

Les retours sonores sont des buffers WAV PCM synthétisés en mémoire. La bibliothèque standard Python interdisant la combinaison `winsound.SND_MEMORY | winsound.SND_ASYNC`, DENYED utilise `winsound.SND_MEMORY | winsound.SND_NODEFAULT` de manière synchrone à l'intérieur d'un thread dédié doté d'une file bornée à 4 entrées (éviction du plus ancien en cas de saturation), garantissant une interface graphique non bloquante sans aucun fichier `.wav` sur disque.

### Diagnostic JavaScript ciblé & Confidentialité de `data/app.log`

Via la méthode native `QWebEnginePage.javaScriptConsoleMessage` (sans injection de script ni lecture du DOM), `data/app.log` consigne uniquement quatre catégories connues (`resize_observer`, `rive_view_model`, `render_window`, `password_login_promise`) avec leur sévérité, une source assainie et le numéro de ligne. Tout autre avertissement ou erreur JavaScript est remplacé par l'étiquette fixe `unclassified_message_not_recorded` sans jamais copier son texte dans le fichier. Les paramètres d'URL, fragments et identifiants sont purgés : seuls les chemins publics `/assets/*.js` ou `.mjs` sur les domaines Discord autorisés sont conservés, toutes les autres URLs ou sources externes étant masquées.

> **Attention lors d'un diagnostic console (`lancer_denyed_debug.bat`) :** la sortie console standard de Qt / Chromium conserve ses messages originaux complets non filtrés (y compris les messages natifs Chromium/Qt). Vérifiez toujours son contenu avant de partager une capture d'écran.

---

## Dépannage

- **Raccourcis inactifs en jeu (Administrateur / UIPI / Anti-triche)** : Windows UIPI empêche un processus utilisateur standard de recevoir certains événements clavier/souris lorsqu'une fenêtre élevée (exécutée en Administrateur) a le focus. Privilégiez le lancement du jeu sans élévation ; si l'élévation du jeu est indispensable, lancez DENYED au même niveau de privilèges. Certains systèmes anti-triche bloquent légitimement les hooks globaux même à privilèges égaux : **aucun contournement d'anti-triche n'est fourni**.
- **Overlay invisible en plein écran exclusif** : un overlay fenêtré Qt standard n'est pas injecté dans le pipeline DirectX/Vulkan du jeu. Utilisez le mode **Fenêtré sans bordure (*Borderless Windowed*)** dans votre jeu.
- **Aucune voix transmise dans Discord** : vérifiez (1) que le bon microphone est sélectionné dans Discord **et** DENYED, (2) que le bouton micro interne à Discord n'est pas coupé et que le mode **Détection de la voix** est actif, (3) les autorisations Microphone de Windows, puis cliquez sur **Démuter (Secours)**. N'activez pas deux systèmes de Push-to-Talk en même temps.
- **Affichage noir, saccades ou vidéo instable** : ouvrez **Paramètres → Application & Diagnostic**, décochez **Accélération GPU**, enregistrez puis relancez DENYED. N'ajoutez jamais de flags Chromium désactivant le sandbox ou la sécurité TLS.
- **Notifications absentes** : vérifiez l'option *Notifications Windows* dans DENYED, les paramètres de notifications de Discord et l'assistant de concentration / mode *Ne pas déranger* de Windows.
- **Erreur audio ou micro débranché** : rebranchez le microphone, ouvrez **Paramètres → Audio & Micro → Actualiser**, vérifiez la sélection et enregistrez. Si l'erreur mentionne l'arrêt du gardien, vérifiez l'état du micro dans Windows puis redémarrez DENYED.
- **Diagnostiquer un problème au démarrage** : lancez **`lancer_denyed_debug.bat`** pour visualiser les messages de démarrage et consultez `data/app.log` (ou copiez le rapport assaini depuis l'onglet *Application & Diagnostic*).

---

## Développement, Tests & Génération d'une Release

### Exécuter la compilation et la suite de tests

Tous les tests unitaires, d'intégration, de non-régression et de packaging s'exécutent **100 % hors-ligne**, sans microphone physique requis ni compte Discord connecté :

```powershell
.\.venv\Scripts\python -m compileall -q .
.\.venv\Scripts\python -m unittest discover -s tests -v
```

Validation locale sous Python 3.13 et PySide6 / Qt 6.12.0 : **52 tests automatisés réussis** couvrant la configuration atomique, les modes vocaux et le relâchement différé, la normalisation clavier/souris, la synthèse PCM et le thread `SND_MEMORY`, le protocole et la survie du sous-processus gardien après mort brutale du processus parent, l'isolation des sessions Deafen, le filtrage de confidentialité des journaux et rapports JS, le recalage multi-écrans Qt, la compatibilité `pythonw.exe` et l'intégrité anti-fuite du kit de release.

### Générer les archives `.zip` pour GitHub Releases

Le script déterministe `scripts\build_release.py` (sans aucune dépendance externe hors bibliothèque standard Python) construit et vérifie automatiquement les livrables dans `release\` :

```powershell
.\.venv\Scripts\python scripts\build_release.py
```

Fichiers générés dans `release\` (dossier exclu de Git) :

- `DENYED-v<VERSION>-windows-install-kit.zip` : archive principale prête à l'emploi pour les utilisateurs finaux ;
- `DENYED-v<VERSION>-source-complete.zip` : archive complète incluant la suite `tests\` et `scripts\build_release.py` pour les développeurs et l'audit ;
- `SHA256SUMS.txt` : empreintes SHA-256 des archives ;
- `RELEASE_NOTES.md` : notes de publication prêtes à copier-coller dans GitHub Releases.

### Checklist de validation manuelle sur le poste cible

- [ ] Connexion Discord persistante après fermeture propre et relancement ; lancer une seconde instance ramène la première au premier plan.
- [ ] Salon vocal (incluant DAVE E2EE) avec un interlocuteur, puis test caméra, partage d'écran/fenêtre et audio de partage si proposé.
- [ ] PTT hors focus et en jeu ; touches clavier et boutons souris `X1`/`X2` ; modes PTM et Micro libre.
- [ ] Délai de relâchement PTT ; réappui avant expiration sans coupure micro ni double bip d'ouverture.
- [ ] Priorité Muet forcé / Deafen ; sortie audio DENYED coupée en Deafen sans couper un lecteur externe ; prise en compte d'une nouvelle session audio créée pendant Deafen.
- [ ] Capture de raccourcis, annulation par `Échap`, refus des doublons, actualisation et changement de microphone.
- [ ] Déconnexion / reconnexion d'un micro USB et changement du périphérique d'enregistrement Windows par défaut.
- [ ] Overlay transparent aux clics, déplacement une fois déverrouillé, persistance des coordonnées et masquage automatique au repos.
- [ ] Déconnexion d'un moniteur secondaire, changement de résolution et sortie de veille (recalage automatique de la fenêtre et de l'overlay).
- [ ] Volume des bips, cases individuelles par événement, préécoute *Tester le bip*, mode compact de l'overlay, états cochés du menu Tray et copie du rapport de diagnostic assaini.
- [ ] Notifications Windows, téléchargement de pièces jointes, ouverture des liens externes, popup OAuth avec confirmation de domaine, salons forums/threads et Activités selon support web.
- [ ] Clic sur `X` réduisant dans le Tray tout en gardant le vocal ; `Quitter proprement` restaurant l'état initial exact du microphone (y compris s'il était initialement muet).
- [ ] Hors appel réel, tuer **uniquement le PID du processus principal** (sans `/T`) et constater la restauration immédiate du microphone par le sous-processus gardien.

### Références techniques

- [Qt for Python — `QWebEngineDesktopMediaRequest`](https://doc.qt.io/qtforpython-6/PySide6/QtWebEngineCore/QWebEngineDesktopMediaRequest.html)
- [Documentation Python — `winsound` (`SND_MEMORY`)](https://docs.python.org/3/library/winsound.html)
- [PySide6 sur PyPI](https://pypi.org/project/PySide6/)
