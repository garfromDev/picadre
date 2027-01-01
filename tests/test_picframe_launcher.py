"""Suppressions et renommages pendant le scan de picframe.

Le code testé est le vrai image_cache.py de picframe 2026.4.22 (tests/fixtures).
Lancer : python3 -m unittest discover -s tests
"""

import importlib
import importlib.util
import logging
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

DEPOT = Path(__file__).resolve().parent.parent
FIXTURE = DEPOT / "tests" / "fixtures" / "picframe_2026_4_22"
sys.path[:0] = [str(FIXTURE), str(DEPOT)]

import picframe_launcher  # noqa: E402

VERSION = "2026.4.22"


def charger_image_cache():
    """Module neuf à chaque test : le correctif modifie la classe."""
    sys.modules.pop("picframe.image_cache", None)
    return importlib.import_module("picframe.image_cache")


class CacheTestCase(unittest.TestCase):
    corrige = True

    def setUp(self):
        temporaire = tempfile.TemporaryDirectory()
        self.addCleanup(temporaire.cleanup)
        self.racine = Path(temporaire.name)
        self.photos = self.racine / "Pictures"
        self.photos.mkdir()
        self.db = str(self.racine / "cache.db3")
        self.horloge = time.time()
        self.module = charger_image_cache()
        if self.corrige:
            with self.assertLogs("picframe_launcher"):
                self.assertTrue(picframe_launcher.appliquer_correctif(self.module, VERSION))

    def ecrire(self, nom, contenu=None):
        chemin = self.photos / nom
        chemin.write_bytes(contenu if contenu is not None else nom.encode())
        self.marquer_modifie()
        return chemin

    def marquer_modifie(self, dossier=None):
        # picframe compare les dates de dossier à la seconde : on les avance franchement
        self.horloge += 10
        os.utime(dossier or self.photos, (self.horloge, self.horloge))

    def creer_cache(self):
        """Cache sans son thread : le test appelle update_cache() lui-même."""
        with mock.patch.object(self.module.threading, "Thread"):
            cache = self.module.ImageCache(str(self.photos), False, self.db, None, 0)
        self.addCleanup(cache._ImageCache__db.close)
        return cache

    def lire(self, requete):
        connexion = sqlite3.connect(self.db)
        try:
            return connexion.execute(requete).fetchall()
        finally:
            connexion.close()

    def en_base(self):
        return sorted(nom + "." + ext for nom, ext in self.lire("SELECT basename, extension FROM file"))

    def pendant_getmtime(self, nom, action, appel=1):
        """Exécute `action` juste avant le n-ième getmtime du fichier `nom`."""
        reel = os.path.getmtime
        appels = []

        def getmtime(chemin):
            if os.path.basename(chemin) == nom:
                appels.append(chemin)
                if len(appels) == appel:
                    action()
            return reel(chemin)

        return mock.patch.object(self.module.os.path, "getmtime", getmtime)


class SansCorrectif(CacheTestCase):
    """Vérifie que la reproduction du plantage est fidèle."""

    corrige = False

    def test_une_suppression_pendant_le_scan_plante(self):
        cible = self.ecrire("a.jpg")
        cache = self.creer_cache()

        with self.pendant_getmtime("a.jpg", cible.unlink), self.assertRaises(FileNotFoundError):
            cache.update_cache()


class ScanProtege(CacheTestCase):
    def test_un_fichier_supprime_pendant_le_scan_est_ignore(self):
        cible = self.ecrire("a.jpg")
        self.ecrire("b.jpg")
        cache = self.creer_cache()

        with self.pendant_getmtime("a.jpg", cible.unlink), self.assertLogs("picframe_launcher"):
            cache.update_cache()

        self.assertEqual(self.en_base(), ["b.jpg"])

    def test_un_fichier_supprime_entre_le_scan_et_l_insertion_est_ignore(self):
        cible = self.ecrire("a.jpg")
        self.ecrire("b.jpg")
        cache = self.creer_cache()

        with self.pendant_getmtime("a.jpg", cible.unlink, appel=2), self.assertLogs("picframe_launcher"):
            cache.update_cache()

        self.assertEqual(self.en_base(), ["b.jpg"])

    def test_un_fichier_renomme_pendant_le_scan_est_indexe_sous_son_nouveau_nom(self):
        ancien = self.ecrire("photo 1.jpg")
        cache = self.creer_cache()

        def renommer():
            ancien.rename(self.photos / "photo_1.jpg")

        with self.pendant_getmtime("photo 1.jpg", renommer), self.assertLogs("picframe_launcher"):
            cache.update_cache()
        self.marquer_modifie()
        cache.update_cache()

        self.assertEqual(self.en_base(), ["photo_1.jpg"])

    def test_un_lien_casse_ne_bloque_pas_les_autres_photos(self):
        (self.photos / "casse.jpg").symlink_to(self.racine / "absent.jpg")
        self.ecrire("b.jpg")
        cache = self.creer_cache()

        with self.assertLogs("picframe_launcher"):
            cache.update_cache()

        self.assertEqual(self.en_base(), ["b.jpg"])

    def test_un_sous_dossier_supprime_pendant_le_scan_ne_fait_rien_planter(self):
        sous_dossier = self.photos / "vacances"
        sous_dossier.mkdir()
        self.ecrire("b.jpg")
        cache = self.creer_cache()
        reel = os.stat

        def stat(chemin, *args, **kwargs):
            if chemin == str(sous_dossier) and sous_dossier.exists():
                shutil.rmtree(sous_dossier)
            return reel(chemin, *args, **kwargs)

        with mock.patch.object(self.module.os, "stat", stat), self.assertLogs("picframe_launcher"):
            cache.update_cache()
        cache.update_cache()

        self.assertEqual(self.en_base(), ["b.jpg"])

    def test_les_fichiers_caches_et_les_non_images_restent_ignores(self):
        for nom in (".cache.jpg", "notes.txt", "a.JPG"):
            self.ecrire(nom)
        cache = self.creer_cache()

        cache.update_cache()

        self.assertEqual(self.en_base(), ["a.JPG"])

    def test_une_photo_inchangee_n_est_pas_reinseree(self):
        self.ecrire("a.jpg")
        cache = self.creer_cache()
        cache.update_cache()
        avant = self.lire("SELECT file_id FROM file")

        self.ecrire("b.jpg")
        cache.update_cache()

        self.assertIn(avant[0], self.lire("SELECT file_id FROM file WHERE basename = 'a'"))


class Purge(CacheTestCase):
    def test_un_fichier_supprime_disparait_de_la_base(self):
        cible = self.ecrire("a.jpg")
        self.ecrire("b.jpg")
        cache = self.creer_cache()
        cache.update_cache()

        cible.unlink()
        self.marquer_modifie()
        cache.update_cache()

        self.assertEqual(self.en_base(), ["b.jpg"])
        self.assertEqual(len(self.lire("SELECT * FROM meta")), 1)

    def test_au_redemarrage_les_entrees_sans_fichier_sont_purgees(self):
        cible = self.ecrire("a.jpg")
        self.ecrire("b.jpg")
        self.creer_cache().update_cache()

        cible.unlink()
        self.ecrire("c.jpg")
        self.creer_cache().update_cache()

        self.assertEqual(self.en_base(), ["b.jpg", "c.jpg"])

    def test_la_base_est_conservee_si_le_dossier_des_photos_est_absent(self):
        self.ecrire("a.jpg")
        self.creer_cache().update_cache()

        self.photos.rename(self.racine / "deplace")
        self.creer_cache().update_cache()

        self.assertEqual(self.en_base(), ["a.jpg"])


class ThreadReel(CacheTestCase):
    def attendre(self, condition):
        limite = time.time() + 5
        while not condition():
            self.assertLess(time.time(), limite, "condition jamais remplie")
            time.sleep(0.02)

    def test_le_thread_survit_et_s_arrete_proprement(self):
        cible = self.ecrire("a.jpg")
        morts = []
        with mock.patch.object(threading, "excepthook", morts.append), self.assertLogs("picframe_launcher"):
            with self.pendant_getmtime("a.jpg", cible.unlink):
                cache = self.module.ImageCache(str(self.photos), False, self.db, None, 0.01)
                self.attendre(lambda: not cible.exists())
                self.ecrire("nouvelle.jpg")
                self.attendre(lambda: self.en_base() == ["nouvelle.jpg"])
                arret = threading.Thread(target=cache.stop, daemon=True)
                arret.start()
                arret.join(5)

        self.assertFalse(arret.is_alive(), "stop() ne rend pas la main")
        self.assertEqual(morts, [])


class NettoyageDesDoublons(CacheTestCase):
    def test_remove_duplicates_pendant_un_scan(self):
        for nom in ("a.jpg", "b.jpg", "c.jpg"):
            self.ecrire(nom, b"meme contenu")
        self.ecrire("autre.jpg")
        cache = self.creer_cache()
        arguments = ["remove-duplicates.py", "--photo-dir", str(self.photos), "--mode", "md5"]

        def nettoyer():
            spec = importlib.util.spec_from_file_location("remove_duplicates", DEPOT / "remove-duplicates.py")
            script = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(script)
            with mock.patch.object(sys, "argv", arguments):
                script.main()

        with self.assertLogs(level=logging.INFO), self.pendant_getmtime("autre.jpg", nettoyer):
            cache.update_cache()
        self.marquer_modifie()
        cache.update_cache()

        restants = sorted(os.listdir(self.photos))
        self.assertEqual(len(restants), 2)
        self.assertEqual(self.en_base(), restants)


class Lanceur(unittest.TestCase):
    def test_une_autre_version_de_picframe_n_est_pas_modifiee(self):
        module = charger_image_cache()
        original = module.ImageCache.update_cache

        with self.assertLogs("picframe_launcher", logging.ERROR):
            self.assertFalse(picframe_launcher.appliquer_correctif(module, "2027.1.1"))

        self.assertIs(module.ImageCache.update_cache, original)

    def test_une_methode_absente_empeche_toute_modification(self):
        module = charger_image_cache()
        original = module.ImageCache.update_cache
        del module.ImageCache._ImageCache__insert_file

        with self.assertLogs("picframe_launcher", logging.ERROR):
            self.assertFalse(picframe_launcher.appliquer_correctif(module, VERSION))

        self.assertIs(module.ImageCache.update_cache, original)

    def lancer(self, version):
        """Lance le lanceur avec un faux picframe.start ; renvoie (module, démarrages)."""
        module = charger_image_cache()
        demarrages = []
        start = types.ModuleType("picframe.start")
        start.main = lambda: demarrages.append(True)
        with mock.patch.dict(sys.modules, {"picframe.start": start}), \
                mock.patch.object(sys.modules["picframe"], "image_cache", module, create=True), \
                mock.patch.object(picframe_launcher.metadata, "version", version):
            picframe_launcher.main()
        return module, demarrages

    def test_le_lanceur_corrige_puis_demarre_picframe(self):
        original = charger_image_cache().ImageCache.update_cache

        # la confirmation doit apparaître dans le journal : le déploiement la vérifie
        with self.assertLogs("picframe_launcher", logging.WARNING) as journal:
            module, demarrages = self.lancer(mock.Mock(return_value=VERSION))

        self.assertIn("Correctif appliqué", journal.output[0])
        self.assertEqual(demarrages, [True])
        self.assertNotEqual(module.ImageCache.update_cache.__qualname__, original.__qualname__)

    def test_picframe_demarre_meme_si_le_correctif_echoue(self):
        with self.assertLogs("picframe_launcher", logging.ERROR):
            _, demarrages = self.lancer(mock.Mock(side_effect=RuntimeError("métadonnées illisibles")))

        self.assertEqual(demarrages, [True])


if __name__ == "__main__":
    unittest.main()
