#-*- coding:UTF-8 -*-

from setuptools import setup, find_packages
from autoremovetorrents.version import __version__
from autoremovetorrents.compatibility.open_ import open_

setup(name = 'autoremove-torrents',
    version = __version__,
    description = 'Automatically remove torrents according to your strategies.',
    long_description = open_('README.rst', 'r', encoding='utf-8').read(),
    long_description_content_type = 'text/x-rst',
    classifiers = [
        'Environment :: Console',
        'License :: OSI Approved :: MIT License',
        'Programming Language :: Python',
        'Programming Language :: Python :: 3',
        'Topic :: Utilities'
    ], # Get classifiers from https://pypi.org/pypi?%3Aaction=list_classifiers
    keywords = 'python autoremove torrent',
    author = 'jerrymakesjelly',
    author_email = 'ganzhaoyu037@gmail.com',
    url = 'https://github.com/sheergood/autoremove-torrents',
    python_requires = '>=3.9',
    license = 'MIT',
    packages = find_packages(),
    include_package_data = True,
    zip_safe = True,
    # Environment markers are evaluated on the machine that installs the package.
    # (enum34 must never be installed on Python 3: it shadows the built-in enum module.)
    install_requires = [
        'deluge-client',
        'enum34; python_version < "3.4"',
        'ply',
        'psutil; python_version < "3.3"',
        'pyyaml; python_version >= "3.6"',
        'pyyaml==5.3; python_version < "3.6"',
        'requests',
    ],
    entry_points = {
        'console_scripts':[
            'autoremove-torrents = autoremovetorrents.main:main'
        ]
    }
)