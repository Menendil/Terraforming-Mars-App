# Mars — application Android (Bluetooth, sans internet)

2 à 5 joueurs, chacun sur son téléphone Android (7.0 ou plus récent). Aussi jouable seul.

## Construire l'APK avec GitHub

1. Créez un dépôt **privé et vide** sur github.com.
2. Dans ce dossier (décompressé), avec [Git](https://git-scm.com/download/win) installé :

       git init
       git add .
       git commit -m "Mars Android"
       git branch -M main
       git remote add origin https://github.com/VOTRE_NOM/VOTRE_DEPOT.git
       git push -u origin main

3. Onglet **Actions** du dépôt → « APK Android » → attendez la coche verte.
4. En bas de la page de cette exécution, téléchargez **mars-apk** et décompressez-le : `app-debug.apk`.

## Installer et jouer

1. Envoyez l'APK à chaque téléphone (câble USB ou partage Bluetooth), ouvrez-le et autorisez
   l'installation depuis cette source.
2. L'hôte : votre nom → « Créer une partie ». Acceptez les autorisations et la visibilité Bluetooth.
3. Les invités : votre nom → « Rejoindre » → scannez le QR code de l'hôte (ou tapez son code).
4. L'hôte appuie sur « Commencer la partie ».

**Mode hybride** : dans le salon, cochez « Mode hybride » et ajoutez des joueurs pour vous passer un même téléphone
(par exemple 3 joueurs sur 2 téléphones). L'écran est masqué à chaque changement de joueur.

Aucun appairage n'est nécessaire. Sur Android 11 ou plus ancien, l'invité doit activer la localisation.
La visibilité dure 5 minutes : le bouton « Code / QR » de l'hôte permet de la relancer.
Pendant la partie, le téléphone hôte s'appelle « Mars-1234 » en Bluetooth ; son nom est remis ensuite.

À savoir :
- L'hôte garde l'application ouverte ; la partie vit sur son téléphone.
- Sauvegarde automatique à la fin de chaque génération, sur l'appareil hôte, et sauvegarde manuelle dans l'onglet « Joueurs ». Pour
  reprendre, rassemblez le même nombre de joueurs.
- « Mes sauvegardes » (accueil ou salon) : voir, reprendre, supprimer, exporter ou importer un fichier, y compris entre téléphone et PC.
- Un invité déconnecté reprend sa place en rejoignant avec le même nom.

## Version PC (Windows)

Onglet **Actions** → « PC Windows » → téléchargez **mars-pc**, décompressez et lancez `Mars.exe` : le jeu s'ouvre dans
le navigateur, sans internet. De 1 à 5 joueurs sur le même PC, ou
« Jouer avec des téléphones » en Bluetooth (Windows 10 ou 11) : le PC rejoint un téléphone hôte avec son code à
4 chiffres, ou héberge la partie et affiche un QR code à scanner. Gardez la fenêtre noire ouverte.

## Extensions

Dans le salon, l'hôte choisit pour Vénus et Colonies : les cartes compatibles (sans badge ni règle de l'extension),
la mécanique avec les cartes qui s'en servent, ou les deux. Les cartes promo et Prélude 2 s'ajoutent à part.
Seules les cartes projet sont reprises, sauf pour Prélude 2 qui ajoute aussi ses 5 corporations et ses 25 préludes :
15 utilisables seuls, 10 avec la mécanique de Vénus, de Colonies ou de Turmoil (Recession est retirée contre MarsBot). Absent : Self-replicating Robots.
Les cartes inédites (`game/data/inedites.json`) sont onze cartes maison, en option : 2 corporations, 3 préludes et 6 projets.
Leur prix suit un barème tiré des cartes officielles. Syndicat des huit heures et Presse d'opposition sont retirées en solo.
Turmoil ajoute les partis, les délégués et les événements mondiaux (règle de base : une politique et un bonus par parti).

## Plateaux

Sept plateaux : Tharsis, Hellas, Elysium, Utopia Planitia, Vastitas Borealis, Terra Cimmeria et Amazonis Planitia, chacun avec
ses jalons et ses récompenses. Amazonis Planitia est plus grand (91 cases) et ses pistes sont plus longues : 11 océans, 18 %
d'oxygène, +14 °C, Vénus à 33 %. Un jalon qui demande une extension absente (Pionnier, Planétologue, Lobbyiste) est remplacé
par un autre, tiré au hasard.

## Mode test

Dans les réglages d'une nouvelle partie, « Mode test » laisse chaque humain choisir sa corporation et ses 2 préludes parmi
toutes les cartes de la partie. Deux joueurs peuvent prendre la même. Les IA reçoivent leur tirage habituel.

## Joueurs IA

Dans le salon, « Joueurs IA » ajoute de 1 à 4 adversaires qui jouent comme des joueurs, avec toutes les extensions, en
facile, normal ou difficile (`game/ai.py`). À chaque coup, l'IA essaie ses actions dans une copie de la partie où tout ce
qu'elle ne peut pas voir est remélangé. Ses coups sont enregistrés dans la sauvegarde. Tests : `python game/test_ai.py 12`.

## MarsBot (extension Automa)

Seul dans le salon, choisissez MarsBot comme adversaire, en facile, normal, difficile ou brutal. Il suit le livret officiel
sur toutes les cartes sauf Amazonis Planitia, sans ses corporations. Les règles de Vénus, de Colonies et de Turmoil ne sont pas
encore gérées contre lui : seules les cartes compatibles s'ajoutent.

## Contenu

- `game/` : règles et cartes (Python, JSON), interface (`web/`), protocole multijoueur (`host.py`).
  Sur PC : `cd game && python server.py`.
- `android/` : écran et transport Bluetooth (Java).
- `android/app/debug.keystore` : clé de test, sans secret, pour que les mises à jour s'installent par-dessus.

Tests : `cd game && python test.py && python test_host.py`.
Règles adaptées de https://github.com/terraforming-mars/terraforming-mars (GPL-3.0, voir LICENSE).
