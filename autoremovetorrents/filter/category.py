#-*- coding:utf-8 -*-

from .. import logger
from ..exception.unsupportedproperty import UnsupportedProperty
from .filter import Filter

class CategoryFilter(Filter):
    def __init__(self, all_category, ac, re):
        # 'keep/' means 'keep' (qBittorrent's category names can't end with /)
        names = lambda values: set(name.rstrip('/') or name for name in Filter.normalize(values))
        Filter.__init__(self, all_category, names(ac), names(re))

    # Is the category excluded? A subcategory (keep/movies) belongs to its parent category (keep).
    def _is_rejected(self, category):
        category = str(category).lower()
        return any(category == name or category.startswith(name + '/') for name in self._reject)

    def apply(self, torrents):
        # Deluge without its Label plugin: nobody knows which torrents have the category
        if any(getattr(torrent, 'category_unknown', False) for torrent in torrents):
            if len(self._reject) > 0:
                raise UnsupportedProperty("excluded_categories can't protect anything: Deluge doesn't report the "
                    "labels of the torrents. Enable the Label plugin in Deluge, or delete excluded_categories. "
                    "Nothing was removed.")
            if not self._all:
                logger.Logger.register(__name__).warning("The categories filter matches no torrent: Deluge doesn't "
                    "report the labels of the torrents. Enable the Label plugin in Deluge.")
        # Pick accepted torrents
        accepts = set()
        if self._all: # Accpet all torrents (all_categories)
            accepts = set(torrents)
        elif len(self._accept) > 0: # Accept specific category torrents (categories)
            for torrent in torrents:
                for category in torrent.category:
                    if str(category).lower() in self._accept:
                        accepts.add(torrent)
        # Pick rejected torrents
        rejects = set()
        if len(self._reject) > 0: # Reject specific category torrents (excluded_categories)
            for torrent in accepts:
                for category in torrent.category:
                    if self._is_rejected(category):
                        rejects.add(torrent)
        return accepts.difference(rejects) # Return their difference