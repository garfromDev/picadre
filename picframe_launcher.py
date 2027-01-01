#!/usr/bin/env python3
"""Lance picframe en protégeant son thread d'indexation.

picframe 2026.4.22 ne gère pas un fichier supprimé ou renommé pendant qu'il
parcourt le dossier des photos : le thread d'indexation meurt et plus aucune
nouvelle photo n'apparaît jusqu'au redémarrage. Ce lanceur corrige la classe
ImageCache en mémoire, sans toucher au paquet installé, puis démarre picframe.

Il fait aussi retirer par picframe, dans sa propre base, les entrées dont le
fichier n'existe plus : aucun autre programme ne doit écrire dans cette base.

Usage (depuis ~/start_picframe.sh) : python3 picframe_launcher.py
"""

import logging
import os
from importlib import metadata

logger = logging.getLogger("picframe_launcher")

# version installée pour laquelle le correctif est écrit et testé
VERSION_CORRIGEE = "2026.4.22"

METHODES_ATTENDUES = (
    "_ImageCache__get_modified_folders",
    "_ImageCache__get_modified_files",
    "_ImageCache__insert_file",
    "update_cache",
    "purge_files",
)


def appliquer_correctif(image_cache, version):
    """Corrige ImageCache. Renvoie False, sans rien modifier, si elle n'est pas celle attendue."""
    if version != VERSION_CORRIGEE:
        logger.error("Correctif non appliqué : picframe %s installé, %s attendu", version, VERSION_CORRIGEE)
        return False
    classe = image_cache.ImageCache
    absentes = [nom for nom in METHODES_ATTENDUES if not hasattr(classe, nom)]
    if absentes:
        logger.error("Correctif non appliqué : méthodes introuvables %s", ", ".join(absentes))
        return False

    dossiers_modifies = classe._ImageCache__get_modified_folders
    inserer = classe._ImageCache__insert_file
    mettre_a_jour = classe.update_cache

    def get_modified_folders(self):
        dossiers = dossiers_modifies(self)
        if dossiers:
            # un dossier modifié a pu perdre des fichiers
            self.purge_files()
        return dossiers

    def get_modified_files(self, modified_folders):
        # reprise de l'original, qui abandonne tout le scan au premier fichier disparu
        a_indexer = []
        requete = """
            SELECT 1 FROM file INNER JOIN folder ON folder.folder_id = file.folder_id
            WHERE file.basename = ? AND file.extension = ? AND folder.name = ? AND file.last_modified >= ?
        """
        extensions = classe.EXTENSIONS + image_cache.VIDEO_EXTENSIONS
        for dossier, _date in modified_folders:
            for fichier in os.listdir(dossier):
                base, extension = os.path.splitext(fichier)
                if extension.lower() not in extensions or ".AppleDouble" in dossier or fichier.startswith("."):
                    continue
                chemin = os.path.join(dossier, fichier)
                try:
                    date = os.path.getmtime(chemin)
                except OSError as erreur:
                    logger.warning("Fichier ignoré : %s", erreur)
                    continue
                valeurs = (base, extension.lstrip("."), dossier, date)
                if not self._ImageCache__db.execute(requete, valeurs).fetchone():
                    a_indexer.append(chemin)
        return a_indexer

    def insert_file(self, file, file_id=None):
        # les erreurs de fichier surviennent avant la prise du verrou d'écriture
        try:
            inserer(self, file, file_id)
        except OSError as erreur:
            logger.warning("Fichier ignoré : %s", erreur)

    def update_cache(self):
        try:
            mettre_a_jour(self)
        except OSError as erreur:
            logger.warning("Scan interrompu, repris au prochain passage : %s", erreur)

    classe._ImageCache__get_modified_folders = get_modified_folders
    classe._ImageCache__get_modified_files = get_modified_files
    classe._ImageCache__insert_file = insert_file
    classe.update_cache = update_cache
    # niveau warning : seul affiché avant que picframe configure les journaux
    logger.warning("Correctif appliqué à picframe %s", version)
    return True


def main():
    # quoi qu'il arrive au correctif, le cadre doit afficher ses photos
    try:
        from picframe import image_cache

        appliquer_correctif(image_cache, metadata.version("picframe"))
    except Exception:
        logger.exception("Correctif non appliqué, picframe démarre tel quel")

    from picframe.start import main as demarrer_picframe

    demarrer_picframe()


if __name__ == "__main__":
    main()
