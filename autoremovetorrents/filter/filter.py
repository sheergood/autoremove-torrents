#-*- coding:utf-8 -*-

class Filter(object):
    def __init__(self, all_seeds, ac, re):
        self._all = all_seeds
        self._accept = ac
        self._reject = re

    # Categories and tracker hostnames are compared case-insensitively
    # (hostnames are case-insensitive, and Deluge labels are always lower case)
    @staticmethod
    def normalize(values):
        return set(str(value).strip().lower() for value in values if value is not None)
