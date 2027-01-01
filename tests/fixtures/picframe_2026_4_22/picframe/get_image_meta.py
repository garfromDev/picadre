"""Doublure : comme l'original, ne lève rien si le fichier a disparu."""


class GetImageMeta:
    size = (10, 10)

    def __init__(self, filename):
        pass

    def get_orientation(self):
        return 1

    def get_exif(self, key):
        return None

    def get_location(self):
        return {"latitude": None, "longitude": None}
