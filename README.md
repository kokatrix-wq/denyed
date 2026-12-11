# DENYED v2

Client de bureau non officiel pour Discord, construit avec Tauri 2 et Microsoft Edge WebView2. L’application utilise la version Web de Discord. Une connexion à Discord est nécessaire.

## Utiliser DENYED

Les deux paquets Windows 10 et 11 x64 sont distribués via les [releases GitHub](https://github.com/kokatrix-wq/denyed/releases). Les compilations locales se trouvent dans `release/`.

| Fichier | Utilisation |
|---|---|
| `DENYED_2.0.0_x64-setup.exe` | Lancer l’installateur NSIS. Le programme peut télécharger WebView2 Evergreen si le runtime manque. |
| `DENYED_2.0.0_x64-portable.zip` | Extraire l’archive dans un dossier accessible en écriture, puis lancer `denyed.exe`. Installer WebView2 Evergreen au préalable si le runtime manque. |


En mode portable, conserver `portable.flag` et les dossiers `themes/` et `plugins/` à côté de `denyed.exe`. L’application utilise le dossier `data/` au même emplacement pour ses données locales, y compris le profil WebView2. Avant de déplacer le dossier, quitter l’application depuis la zone de notification.

Après installation avec NSIS, les données se trouvent dans `%LOCALAPPDATA%\DENYED`. Le journal de l’application est `app.log` dans le dossier de données.

Après téléchargement, utiliser `Get-FileHash` sur le fichier et comparer son SHA-256 avec la description de la release. Pour une compilation locale, vérifier le manifeste depuis la racine du projet dans PowerShell.

```powershell
Get-Content -LiteralPath .\release\SHA256SUMS.txt | ForEach-Object {
    $expected, $file = $_ -split '  ', 2
    $actual = Get-FileHash -LiteralPath (Join-Path .\release $file) -Algorithm SHA256
    if ($actual.Hash -ne $expected) { throw "Empreinte invalide pour $file" }
    Write-Output "$file OK"
}
```

Cette distribution est produite sans signature Authenticode. Les empreintes vérifient l’intégrité des fichiers à partir d’un manifeste obtenu auprès d’une source de confiance.

## Paramètres

Le menu DENYED de la zone de notification ouvre les paramètres. Les cinq onglets sont **Général**, **Vocal**, **Thèmes**, **Modules** et **Confidentialité**.

## Thèmes et extensions CSS

Dans les paramètres de DENYED, ouvrir **Thèmes** pour accéder au dossier des thèmes et recharger les styles après modification. Placer les thèmes `.css` dans le sous-dossier `themes/` des données locales et les extensions CSS dans le sous-dossier `plugins/` voisin. Les en-têtes `@name`, `@author`, `@version` et `@description` identifient chaque fichier dans les paramètres. Choisir un seul thème à la fois parmi les six fournis, dont **kOka**. Les extensions CSS peuvent être activées indépendamment.

Les extensions utilisateur acceptent uniquement le CSS. Le filtre neutralise les imports, les URL et les références SVG dans les thèmes, les extensions et Quick CSS. L’exemple **Mouvement réduit** est fourni et reste désactivé par défaut.

## Construire la release

Prérequis de compilation sous Windows x64.

- Node.js et npm. Node.js 24 et npm 12 sont les versions utilisées pour le développement de cette release.
- Rust stable avec la cible `x86_64-pc-windows-msvc` et Cargo accessible dans le `PATH`.
- Visual Studio ou Visual Studio Build Tools avec la charge de travail **Développement Desktop en C++** et un SDK Windows. [Prérequis Tauri pour Windows](https://v2.tauri.app/start/prerequisites/#windows)
- Une connexion pour obtenir les dépendances npm et Cargo et les outils de packaging NSIS de Tauri au premier build.

Dans PowerShell, depuis la racine du projet.

```powershell
npm ci
.\scripts\release.ps1
```

Le script lance la CLI Tauri pour la cible x64. La commande `beforeBuildCommand` de Tauri appelle `npm run build` et génère `dist/`. Le script rassemble ensuite l’installateur, le ZIP portable et `SHA256SUMS.txt` dans `release/`.

## Tester dans le navigateur

Avec Chrome ou Edge installé sur la machine, générer `dist/` avant de lancer les tests navigateur.

```powershell
npm run build
npm run test:browser
```

## Validation de la version 2.0.0

Les 15 tests navigateur ont réussi. Les empreintes SHA-256 des deux paquets ont été vérifiées. Les six thèmes et l’extension CSS ont été extraits de chaque paquet et comparés aux sources.

Les essais antérieurs et les parcours restant à valider sont décrits dans [la recette Windows](RECETTE.md).
