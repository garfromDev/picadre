# picadre
Utilities for Raspberry based picframe picture viewer

## Préparation. de la carte
installer un raspbian sur la carte
flasher l'image de sauvegarde sur la carte

## Ajout clef ssh si manquante (normalement fournie par l'image)
ssh-keygen -t ed25519 -C "garfromdev@gmail.com"
eval "$(ssh-agent -s)"
ssh-add ~/.ssh/id_ed25519
Puis ajout de la clef ssh dans github pour cloner le repo picadre
Penser à faire 
git config --global user.email "garfromdev@gmail.com"
git config --global user.name "garfromDev"

## backup sur le NAS
créer le fichier picadre/rsync.pwd contenant le mdp pour lasynchro NAS
il faut restreindre les droits du fichier rsync.pwd : chmod 600 rsync.pwd
Le mdp est dans le trousseau du mac sous 192.168.1.25

## requirements
sudo apt install imagemagick

## démarage automatique de picframe
Le service utilisateur `picframe.service` (`~/.config/systemd/user/`) lance `labwc`, dont
`~/.config/labwc/autostart` exécute `~/start_picframe.sh`. Ce script doit démarrer picframe par
le lanceur du dépôt, et non par la commande `picframe` :
```bash
source /home/picadre/venv_picframe/bin/activate
python3 /home/picadre/picadre/picframe_launcher.py &
```

### Pourquoi un lanceur
picframe 2026.4.22 ne gère pas un fichier supprimé ou renommé pendant qu'il parcourt `~/Pictures`
(`remove-duplicates.py`, `check_resize.sh`, manipulation à la main) : le thread d'indexation meurt,
les nouvelles photos n'apparaissent plus et la base reste verrouillée jusqu'au redémarrage.
`picframe_launcher.py` corrige cela en mémoire, sans modifier le paquet installé :
- un fichier disparu est ignoré et le scan continue ;
- quand le dossier change, picframe retire de sa base les entrées sans fichier. Aucun autre script
  n'écrit dans la base.

Le correctif ne vaut que pour picframe **2026.4.22**. Avec une autre version, picframe démarre sans
lui et le journal contient `Correctif non appliqué`. Avant de mettre picframe à jour, revérifier
`image_cache.py`, puis adapter `VERSION_CORRIGEE` et la copie de `tests/fixtures/`.

### Mise en place du lanceur (une seule fois, sur le Pi)
L'écran devient noir pendant le redémarrage.

1. Vérifier que le code est arrivé et que la version est la bonne :
```bash
ls ~/picadre/picframe_launcher.py && ~/venv_picframe/bin/pip show picframe | grep Version
```
2. Noter si l'écran est allumé (`Enabled: yes`) ou éteint :
```bash
WAYLAND_DISPLAY=wayland-0 wlr-randr | grep Enabled
```
3. Arrêter picframe (jusqu'à 90 s) :
```bash
systemctl --user stop picframe.service
```
4. Sauvegarder la base. Ne pas la copier avec `cp` et ne jamais supprimer le fichier `-journal` :
```bash
python3 -c "import sqlite3,os; os.chdir(os.path.expanduser('~/picframe_data/data')); s=sqlite3.connect('pictureframe.db3'); d=sqlite3.connect('pictureframe.db3.avant-lanceur'); s.backup(d); d.close(); s.close()"
```
5. Conserver l'ancien script (`cp -n` n'écrase pas une sauvegarde déjà faite), puis passer au lanceur :
```bash
cp -n ~/start_picframe.sh ~/start_picframe.sh.sans-lanceur
```
```bash
sed -i 's|^picframe &|python3 /home/picadre/picadre/picframe_launcher.py \&|' ~/start_picframe.sh && cat ~/start_picframe.sh
```
6. Redémarrer :
```bash
systemctl --user start picframe.service
```
7. Si l'écran était éteint à l'étape 2, attendre que la commande de cette étape réponde de nouveau
   (le compositeur a redémarré), puis l'éteindre :
```bash
WAYLAND_DISPLAY=wayland-0 ~/picadre/screen_off.sh
```
8. Vérifier que le journal contient `Correctif appliqué` :
```bash
journalctl --user -u picframe.service --since "-5 min" | grep -i correctif
```
9. Après quelques minutes, vérifier qu'aucune entrée n'est sans fichier (`sans fichier : 0`) et que
   les photos récentes finissent par s'afficher. Le nombre d'entrées peut rester inférieur à celui de
   `ls ~/Pictures` : picframe n'indexe ni les `.gif`, `.bmp`, `.webp`, ni les fichiers cachés.
```bash
python3 -c "import sqlite3,os; c=sqlite3.connect('file:'+os.path.expanduser('~/picframe_data/data/pictureframe.db3')+'?mode=ro',uri=True); r=c.execute('select fname from all_data').fetchall(); print('entrées :',len(r),'sans fichier :',sum(not os.path.exists(f) for f, in r))"
```

Retour en arrière :
```bash
mv ~/start_picframe.sh.sans-lanceur ~/start_picframe.sh && systemctl --user restart picframe.service
```

Les mises à jour suivantes de `picframe_launcher.py` prennent effet au prochain redémarrage de
`picframe.service`.

## démarage automatique de upload_server
ajout du service : cp upload_server.service ~/.config/systemd/user/upload_server.service
activation du service :
systemctl --user daemon-reload
systemctl --user enable upload_server.service

pour ajouter des images depuis son téléphone, se connecter à http://cadrephoto:8000
Les photos HEIC/HEIF sont converties dans le navigateur en JPEG redimensionné (2560 px max) quand le navigateur sait les lire. La date et le GPS EXIF sont conservés lorsque disponibles. Si la conversion échoue, le fichier d'origine est envoyé et le serveur doit pouvoir lire le HEIC/HEIF.

pour voir les logs : journalctl --user -u upload_server -f

## redimensionnement des images 
quotidien par crontab

Avant réduction, l'original est copié dans `~/Pictures_original_backup`. Ces copies sont **supprimées définitivement au bout de 30 jours** (`BACKUP_RETENTION_DAYS` dans `check_resize.sh`) : conserver les originaux sur l'appareil qui envoie les photos.

## supression des doublons
quotidien par crontab. Avec `picframe_launcher.py`, picframe met lui-même sa base à jour.
`picframe_cache.py`, appelé par le script, cherche une base `picframe.db` qui n'existe pas sur le
cadre 2026.4.22 : il n'y fait rien. Il est conservé tel quel pour ne rien changer aux autres cadres.

## un autre cadre tire ce dépôt
Un second cadre (Pi Zero 2W, version de picframe probablement plus ancienne, sans accès à distance)
récupère `main` par cron. Tout ce qui est fusionné s'y exécute sans contrôle possible :
- les scripts lancés par cron et `upload_server` doivent continuer à marcher avec une version plus
  ancienne de picframe ;
- ne rien supposer de sa configuration, et rendre toute nouveauté liée à picframe activable à la main
  (comme le lanceur, inactif tant que `~/start_picframe.sh` ne l'appelle pas).

## tests
```bash
python3 -m unittest discover -s tests
```
Ils rejouent des suppressions et des renommages pendant un scan, sur la copie du `image_cache.py`
de picframe 2026.4.22. Seul Pillow est nécessaire.

## mise à jour du code
Un seul mécanisme par cadre : le timer systemd. La ligne cron qui fait `git pull` doit être retirée.

- `update_code.timer` exécute `update_code.service` chaque matin à 05:00.
- `update_code.service` lance `update_code.sh`, qui exécute d'abord `setup.sh`, puis fait un `git fetch`/`git pull` et redémarre `upload_server` uniquement si du nouveau code est disponible.
- `setup.sh` copie les unités `upload_server.service`, `update_code.service` et `update_code.timer` dans `~/.config/systemd/user` quand elles manquent ou diffèrent du dépôt, et les active. Une mise à jour est donc aussi tentée à chaque démarrage du Pi.
- Les messages sont dans `update_code.log` et `setup.log` (`journalctl --user -u update_code.service` pour systemd).

`update_code.sh` n'est pas exécutable dans git : sans le drop-in ci-dessous, le service échoue (`status=203/EXEC`).

Ne pas contourner cela autrement :
- `chmod +x` sur le Pi : git y voit une modification locale, qui bloque le `git pull` dès que le script change ;
- modifier l'unité installée : `setup.sh` la remplace par celle du dépôt ;
- rendre le script exécutable dans git : il pourrait se mettre à tourner, avec `setup.sh`, sur le second cadre.

Garder la ligne cron en plus du timer ne convient pas non plus : si cron tire le code en premier, le script le juge à jour et ne redémarre pas `upload_server`. Et un `systemctl --user` lancé par cron échoue sans `XDG_RUNTIME_DIR`.

### Mise en place (une seule fois, sur le Pi)
1. Installer les unités et le drop-in :
```bash
mkdir -p ~/.config/systemd/user/update_code.service.d
cp ~/picadre/update_code.service ~/picadre/update_code.timer ~/picadre/upload_server.service ~/.config/systemd/user/
printf '[Service]\nExecStart=\nExecStart=/usr/bin/bash %%h/picadre/update_code.sh\n' > ~/.config/systemd/user/update_code.service.d/override.conf
systemctl --user daemon-reload
systemctl --user enable --now update_code.timer
```
La ligne `ExecStart=` vide est nécessaire : elle annule celle de l'unité.

2. Lancer une mise à jour et vérifier qu'elle réussit (`status=0/SUCCESS`) :
```bash
systemctl --user start update_code.service; systemctl --user status update_code.service --no-pager; tail ~/picadre/update_code.log ~/picadre/setup.log
```
3. Seulement après ce succès, retirer la ligne cron :
```bash
[ -e ~/crontab.avant-timer ] || crontab -l > ~/crontab.avant-timer
```
```bash
crontab -l | grep -v 'git pull origin main' | crontab -
```
4. Après la prochaine mise à jour qui apporte du code, vérifier que `upload_server` a redémarré (date `Active:` récente) :
```bash
systemctl --user status upload_server --no-pager
```

Retour en arrière (l'ancienne ligne cron tire le code mais ne redémarre pas `upload_server`) :
```bash
systemctl --user disable --now update_code.timer update_code.service
```
puis remettre la seule ligne `git pull` avec `crontab -e`, en la reprenant dans `~/crontab.avant-timer`.
Ne pas réinstaller ce fichier en entier : il effacerait les tâches ajoutées depuis.

## Fonctionnement sur une Pi Zero 2W
Du fait de la mémoire limitée à 512Mo, il faut éviter les crash par memory error
- limiterla taille des images (check_resize quotidien)
- utiliser un swap compressé en mémoire pour augmenter la ram disponible 
```
sudo apt update
sudo apt install zram-tools

# Configurer zram
echo "ALGO=lz4" | sudo tee -a /etc/default/zramswap
echo "PERCENT=50" | sudo tee -a /etc/default/zramswap

# Redémarrer le service
sudo systemctl restart zramswap
```

========
controle à distance mqtt

installation du broker mqtt et des outils de test: 

````
sudo apt install mosquitto mosquitto-clients
sudo systemctl enable --now mosquitto
````

le client (picframe) se configure dans la section mqtt: de picframe_data/config/
````
mqtt:
  use_mqtt: True                          # default=False. Set True true, to enable mqtt
  server: "localhost"                     # No defaults for server
  port: 1883                              # default=8883 for tls, 1883 else (tls must be "" then !!!!!)
  login: "picadre"                        # your mqtt user
  password: ""                            # password for mqtt user
  tls: ""                                 # filename including path to your ca.crt. If not used, must be set to "" !!!!
  device_id: "picframe"                   # default="picframe" unique id of device. change if there is more than one PictureFrame
  device_url: ""   
  ````
upload_server sera aussi un client connecté au broker, la communication antre upload_server et picframe se fait à travers le broker mqtt

pour tester, il faut sudo apt install mosquitto-clients pour avoir les commandes mosquitto_pub et mosquitto_sub
````
export BROKER=localhost
export DEVICE=picframe
mosquitto_pub -h $BROKER -t "homeassistant/sensor/picframe_image/attributes" -m '{"filename":"IMG_001.jpg"}' -r
mosquitto_sub -h $BROKER -C 1 -t "homeassistant/sensor/${DEVICE}_image/attributes" -v
# doit retourner homeassistant/sensor/picframe_image/attributes {"filename":"IMG_001.jpg"}
````

## dépannage tailscale
`````
sudo systemctl stop tailscaled
sudo mv /var/lib/tailscale/tailscaled.state /var/lib/tailscale/tailscaled.state.backup 2>/dev/null
sudo systemctl start tailscaled
`````
