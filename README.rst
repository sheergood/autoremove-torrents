Auto Remove Torrents
====================

|MIT|

Automatically remove torrents from **qBittorrent** and **Deluge** according to your own rules
(ratio, seeding time, free disk space, tracker, category, status and more), with or without their data.
It's built for seedboxes such as swizzin and QuickBox, but works anywhere the client's API can be reached.

This is a maintained fork of `jerrymakesjelly/autoremove-torrents`_ (1.5.5). It fixes login on current
qBittorrent releases, supports qBittorrent 5.x torrent states and API keys, fixes several bugs that could
remove the wrong torrents or crash a run, and drops Transmission and μTorrent. See `Changes in this fork`_.

.. _jerrymakesjelly/autoremove-torrents: https://github.com/jerrymakesjelly/autoremove-torrents

.. |MIT| image:: https://img.shields.io/badge/license-MIT-blue.svg
   :target: https://github.com/sheergood/autoremove-torrents/blob/master/LICENSE

.. contents:: Contents
   :local:
   :depth: 2


Supported clients and systems
-----------------------------

.. list-table::
   :header-rows: 1

   * - Client
     - Supported versions
     - How it connects
   * - qBittorrent
     - 4.1 to 5.x (WebUI API v2). Tested with **5.3.1** and **4.6.7**.
       The legacy API of qBittorrent 3.x still works but is no longer tested.
     - WebUI API over HTTP(S): username/password, or an API key on 5.2+
   * - Deluge
     - 2.x and 1.3.x. Tested with **2.2.0**.
     - Deluge daemon RPC (port 58846 by default), not the Deluge WebUI

**Transmission and μTorrent are no longer supported.** If you need them, use the original project's
1.5.5 release (``pipx install autoremove-torrents==1.5.5``).

Operating systems and Python:

* Tested on **Debian 12 (bookworm)**, **Debian 13 (trixie)**, **Ubuntu 22.04 LTS** and **Ubuntu 24.04 LTS**,
  installed with ``pipx`` and with a virtual environment, against all three clients above.
* Python 3.9 or newer. Tested with Python 3.10, 3.11, 3.12 and 3.13.
  (The Debian 12 and 13 tests used the official Docker ``python`` images, which are Debian with the same
  Python version Debian ships.)


How it works
------------

Each time you run ``autoremove-torrents``, it:

1. Reads ``config.yml``. The file holds one or more **tasks**; a task is one torrent client.
2. Logs in to the client and reads every torrent and its properties.
3. Runs each **strategy** of the task. A strategy first **filters** torrents (by category, tracker
   or status), then applies **conditions** (ratio, seeding time, free space...). Torrents that meet a
   condition are marked for removal.
4. Removes the marked torrents (and their data, if ``delete_data: true``), unless you used ``--view``.

It runs once and exits. Use cron or a systemd timer to run it on a schedule
(see `Running on a schedule`_).


Installation
------------

On Debian 12+, Ubuntu 23.04+ and other recent distributions, ``pip install`` outside a virtual environment
is blocked with an ``externally-managed-environment`` error (PEP 668). Use **pipx** (recommended) or a
virtual environment instead. Don't use ``sudo pip``.

.. note::

   The ``autoremove-torrents`` package on PyPI is the original project's 1.5.5, **without** the fixes in
   this fork (for example, it can't log in to qBittorrent 5.2 or newer). Install from this repository.

With pipx (recommended)
+++++++++++++++++++++++

pipx installs the program into its own virtual environment and puts the command in ``~/.local/bin``.

::

    sudo apt update
    sudo apt install pipx
    pipx ensurepath
    pipx install git+https://github.com/sheergood/autoremove-torrents.git

Open a new shell (so ``~/.local/bin`` is on your ``PATH``), then check it works::

    autoremove-torrents --help

``git+https://...`` needs ``git``; install it with ``sudo apt install git`` if it's missing.

Upgrade or uninstall::

    pipx upgrade autoremove-torrents
    pipx uninstall autoremove-torrents

With a virtual environment
++++++++++++++++++++++++++

::

    sudo apt install python3-venv git
    python3 -m venv ~/autoremove-venv
    ~/autoremove-venv/bin/pip install git+https://github.com/sheergood/autoremove-torrents.git

The command is ``~/autoremove-venv/bin/autoremove-torrents``. Upgrade with
``~/autoremove-venv/bin/pip install --upgrade git+https://github.com/sheergood/autoremove-torrents.git``.

From a local clone
++++++++++++++++++

::

    git clone https://github.com/sheergood/autoremove-torrents.git
    cd autoremove-torrents
    pipx install .

Dependencies (installed automatically): ``requests``, ``PyYAML``, ``ply`` and ``deluge-client``.


Quick start
-----------

1. Create a folder and a configuration file::

       mkdir -p ~/autoremove-torrents
       nano ~/autoremove-torrents/config.yml

2. Paste a task and change the login details:

   .. code-block:: yaml

      my_seedbox:
        client: qbittorrent
        host: http://127.0.0.1:8080
        username: admin
        password: your-webui-password
        strategies:
          old_or_seeded:
            remove: seeding_time > 1209600 or ratio > 2
        delete_data: true

   This removes every torrent that has seeded for more than 14 days (1209600 seconds) **or** has a ratio
   above 2, together with its downloaded data.

3. Preview what would be removed. ``--view`` never removes anything::

       autoremove-torrents --view --conf=$HOME/autoremove-torrents/config.yml

4. When the list looks right, run it for real::

       autoremove-torrents --conf=$HOME/autoremove-torrents/config.yml

.. warning::

   Always run with ``--view`` after changing the configuration. With ``delete_data: true``, removed
   data is gone for good.


Configuration
-------------

The configuration file is YAML. By default ``autoremove-torrents`` reads ``config.yml`` in the current
directory; use ``--conf`` to point to another file. Indentation matters: use spaces, not tabs.

File layout
+++++++++++

.. code-block:: yaml

   task_name:                  # 1. A task: one torrent client. Must start at column 0.
     client: qbittorrent       # 2. Login information
     host: http://127.0.0.1:8080
     username: admin
     password: adminadmin
     strategies:               # 3. One or more strategies
       strategy_name:
         categories: tv        #    Filters: which torrents this strategy looks at
         seeding_time: 604800  #    Conditions: which of those torrents get removed
       another_strategy:
         # ...
     delete_data: false        # 4. Also delete the downloaded data? (default: false)

   another_task:
     # ... a second client

Login: qBittorrent
++++++++++++++++++

.. list-table::
   :header-rows: 1

   * - Key
     - Description
   * - ``client``
     - ``qbittorrent`` (case-insensitive)
   * - ``host``
     - WebUI URL including the scheme, for example ``http://127.0.0.1:8080``. A path is allowed if the
       WebUI is behind a reverse proxy, for example ``https://example.com/qbittorrent``.
   * - ``username``
     - WebUI username
   * - ``password``
     - WebUI password
   * - ``api_key``
     - Optional. A WebUI API key (qBittorrent 5.2 and newer). When set, ``username`` and ``password``
       are not used.

Find the WebUI port in qBittorrent under **Tools → Options → WebUI**, or in
``~/.config/qBittorrent/qBittorrent.conf`` (the ``WebUI\Port`` line) of the user that runs qBittorrent.

Login: Deluge
+++++++++++++

.. list-table::
   :header-rows: 1

   * - Key
     - Description
   * - ``client``
     - ``deluge``
   * - ``host``
     - Address and port of the **Deluge daemon**, for example ``127.0.0.1:58846``.
       Without a port, 58846 is used. Use an IPv4 address or a host name (the Deluge library can't
       connect over IPv6).
   * - ``username``
     - A user from the daemon's ``auth`` file
   * - ``password``
     - That user's password

Notes for Deluge:

* Use the daemon port (``daemon_port`` in ``~/.config/deluge/core.conf``), not the WebUI port (8112).
* Usernames and passwords are in ``~/.config/deluge/auth`` of the user running ``deluged``, one per line as
  ``username:password:level``. You can add your own line there (level ``10`` is admin) and restart the daemon.
* If autoremove-torrents runs on a different machine, enable **Preferences → Daemon → Allow Remote
  Connections** in Deluge.
* Categories come from the **Label** plugin. Enable it if you want to filter by category.

Using environment variables
+++++++++++++++++++++++++++

``host``, ``username``, ``password`` and ``api_key`` can be read from environment variables, so you don't
have to keep secrets in the file. Write ``$(VARIABLE_NAME)`` anywhere in the value, for example
``host: http://$(QBT_HOST):8080``:

.. code-block:: yaml

   my_seedbox:
     client: qbittorrent
     host: http://127.0.0.1:8080
     username: $(QBT_USER)
     password: $(QBT_PASS)

If a variable isn't set, the task stops with an error naming it (sending the literal text as a password on
every run would get your IP banned by qBittorrent). ``$(NAME)`` also works in the ``path`` of ``free_space``
and ``remote_free_space``.

Filters
+++++++

Filters choose which torrents a strategy works on. Without any filter, a strategy looks at all torrents.

.. list-table::
   :header-rows: 1

   * - Key
     - Description
   * - ``categories``
     - Only torrents in these categories (qBittorrent category, Deluge label). Exact names: list subcategories
       (``TL/movies``) themselves.
   * - ``excluded_categories``
     - Skip torrents in these categories, including their subcategories (``keep`` also skips ``keep/movies``)
   * - ``trackers``
     - Only torrents announcing to these trackers. Use the hostname (``tracker.example.org``; add ``:port`` to
       match only that port), the site address (``https://tracker.example.org/``), the full announce URL, or the start of it.
   * - ``excluded_trackers``
     - Skip torrents announcing to these trackers
   * - ``status``
     - Only torrents in these states (see the table below)
   * - ``excluded_status``
     - Skip torrents in these states
   * - ``all_categories`` / ``all_trackers`` / ``all_status``
     - ``true`` to choose everything for that filter, usually combined with an ``excluded_...`` filter

Each value can be a single item or a list:

.. code-block:: yaml

   categories: tv
   trackers:
     - tracker.one.example
     - tracker.two.example

When several filters are used, a torrent must pass all of them. For example, ``categories: tv`` together with
``status: Uploading`` selects only seeding TV torrents.

Category and tracker names are compared without regard to upper/lower case (``TV`` matches ``tv``).

Status values
+++++++++++++

Status names are case-insensitive. Use the names in the first column. ``Seeding`` is accepted for
``Uploading``, and ``StalledUp``/``StalledDown`` for ``StalledUpload``/``StalledDownload``. An unknown status
name stops the task with an error. In ``excluded_status``, a misspelled name would otherwise exclude nothing.

.. list-table::
   :header-rows: 1

   * - Status
     - qBittorrent states
     - Deluge states
   * - ``Downloading``
     - downloading, stalledDL, forcedDL, metaDL, forcedMetaDL
     - Downloading
   * - ``Uploading``
     - uploading, stalledUP, forcedUP
     - Seeding
   * - ``StalledUpload``
     - stalledUP (seeding, no peers connected)
     - (not available)
   * - ``StalledDownload``
     - stalledDL (downloading, no peers connected)
     - (not available)
   * - ``Paused``
     - pausedUP, pausedDL (before 5.0); stoppedUP, stoppedDL (5.0 and newer)
     - Paused
   * - ``Queued``
     - queuedUP, queuedDL
     - Queued
   * - ``Checking``
     - checkingUP, checkingDL, checkingResumeData
     - Checking
   * - ``Error``
     - error, missingFiles
     - Error
   * - ``Unknown``
     - allocating, moving, unknown
     - Allocating, Moving

``Uploading`` already includes stalled uploads, and ``Downloading`` includes stalled downloads.
``Stopped`` (qBittorrent 5's name for it) means the same as ``Paused``.

Conditions
++++++++++

Conditions decide which of the filtered torrents are removed. **A torrent is removed if it meets any one of
the conditions in the strategy.** Times are in seconds, sizes in GiB, speeds in KiB/s.

.. list-table::
   :header-rows: 1

   * - Key
     - Removes torrents whose...
     - Unit
   * - ``ratio``
     - share ratio is greater than the value
     -
   * - ``seeding_time``
     - seeding time is greater than the value
     - seconds
   * - ``downloading_time``
     - time spent downloading is greater than the value
     - seconds
   * - ``create_time``
     - time since being added is greater than the value (in any state)
     - seconds
   * - ``last_activity``
     - time since the last upload or download is greater than the value. Torrents that were never active are
       kept. Use ``last_activity: Never`` to remove torrents that were never active (Deluge only, see
       `Client-specific notes`_).
     - seconds
   * - ``max_size``
     - size is greater than the value
     - GiB
   * - ``max_upload``
     - total uploaded amount is greater than the value
     - GiB
   * - ``max_download``
     - total downloaded amount is greater than the value
     - GiB
   * - ``upload_ratio``
     - uploaded amount divided by torrent size is greater than the value (torrents without metadata yet are
       skipped)
     -
   * - ``max_progress``
     - download progress is greater than the value (``98`` = 98 %, not ``0.98``)
     - percent (0-100)
   * - ``max_seeder``
     - number of seeders in the swarm is greater than the value
     -
   * - ``min_leecher``
     - number of leechers in the swarm is less than the value
     -
   * - ``max_connected_seeder``
     - number of connected seeders is greater than the value (downloading or seeding torrents only)
     -
   * - ``min_connected_leecher``
     - number of connected leechers is less than the value (downloading or seeding torrents only)
     -
   * - ``max_downloadspeed``
     - download speed is greater than the value (downloading torrents only)
     - KiB/s
   * - ``min_uploadspeed``
     - upload speed is less than the value (downloading or seeding torrents only)
     - KiB/s
   * - ``max_average_downloadspeed``
     - average download speed is greater than the value
     - KiB/s
   * - ``min_average_uploadspeed``
     - average upload speed is less than the value
     - KiB/s

Handy time values: 1 day = ``86400``, 7 days = ``604800``, 14 days = ``1209600``, 30 days = ``2592000``.

Space and count limits
++++++++++++++++++++++

These conditions remove torrents in the order given by ``action`` until the limit is met (``seed_size``
keeps as many as fit, see below). All their settings are required, and an unknown ``action`` stops the task
with an error. Otherwise the removed torrents would be arbitrary.

.. list-table::
   :header-rows: 1

   * - Key
     - Settings
     - Removes torrents until...
   * - ``free_space``
     - ``min`` (GiB), ``path``, ``action``
     - the free space of ``path`` **on the machine running autoremove-torrents** is at least ``min``
   * - ``remote_free_space``
     - ``min`` (GiB), ``path``, ``action``
     - the free space reported **by the client** is at least ``min``. Deluge and qBittorrent 5.3+ check
       ``path`` (a missing path counts as its nearest existing parent folder on qBittorrent; if qBittorrent
       can't check it, e.g. an unmounted drive, the rule is skipped); older qBittorrent reports its default
       save folder.
   * - ``seed_size``
     - ``limit`` (GiB), ``action``
     - the total size of the selected torrents is below ``limit``. It keeps as many torrents as fit: it goes
       through them from the last to be removed (per ``action``) to the first, keeps each one that still fits
       under ``limit`` and removes the rest. So a small torrent early in the order may be kept.
   * - ``maximum_number``
     - ``limit``, ``action``
     - at most ``limit`` selected torrents remain

``action`` values:

.. list-table::
   :header-rows: 1

   * - Action
     - Removes first
   * - ``remove-old-seeds``
     - the oldest torrents (added first)
   * - ``remove-new-seeds``
     - the newest torrents
   * - ``remove-big-seeds``
     - the largest torrents
   * - ``remove-small-seeds``
     - the smallest torrents
   * - ``remove-active-seeds``
     - the most recently active torrents
   * - ``remove-inactive-seeds``
     - the longest inactive torrents
   * - ``remove-fast-upload-seeds``
     - the torrents uploading fastest right now
   * - ``remove-slow-upload-seeds``
     - the torrents uploading slowest right now

Example: keep at least 50 GiB free, removing the oldest finished torrents first.

.. code-block:: yaml

   strategies:
     keep_disk_free:
       status: Uploading            # only finished torrents; never cut running downloads
       remote_free_space:
         min: 50
         path: /home/user/torrents
         action: remove-old-seeds

Getting free-space rules right:

* ``path`` must be on the **same disk/partition as your torrents**. Don't use ``/`` unless the torrents are
  stored on the root partition: many servers keep the data on a separate ``/home`` disk, and then ``/`` never
  fills up while the data disk does. Use your download folder, for example ``/home/user/torrents``.
  If they differ, autoremove-torrents warns you. Check with ``df -h /home/user/torrents``.
* If the drive isn't mounted (the torrents in ``path`` don't exist there), ``free_space`` is skipped with a
  warning and removes nothing.
* With qBittorrent, ``remote_free_space`` is the simplest choice: the free space is measured by qBittorrent
  itself (for ``path`` on qBittorrent 5.3+, for its default save folder on older versions).
* Add a ``status`` filter (usually ``Uploading``). Without one, *every* matching torrent is a candidate,
  including downloads that started a minute ago.
* ``min`` must be reachable. If ``min`` is more than the disk can ever have free, every matching torrent is removed on every run.
* Space that other strategies (or earlier conditions of the same strategy) already free by deleting torrents
  with their data is counted first, so the rule only removes what is still missing.
* When autoremove-torrents runs on the same machine as the client, the space a torrent frees is measured on its
  own files: the space they really use on disk, without files that are hard-linked elsewhere (e.g. a
  Sonarr/Radarr library), files that are missing, and files on another disk than ``free_space``'s ``path``.
  Torrents that share their files (cross-seeding) free that space once, when the last of them is removed; a
  free-space rule never removes one copy of a cross-seed on its own, since that frees nothing. A torrent that
  would free nothing is never removed *to free space*. Otherwise the torrent's size is used. Space isn't freed
  either when the client moves files to the trash (see `Files stay on disk after removal`_).

If the client can't report the free space (for example Deluge with a path that doesn't exist on the
server), the condition is skipped with a warning and **nothing is removed**.

The ``remove`` expression
+++++++++++++++++++++++++

For combined rules, use ``remove`` with an expression:

.. code-block:: yaml

   remove: (ratio > 1 and seeding_time > 604800) or create_time > 2592000

* Comparisons: ``<parameter> <operator> <number>``, where the operator is ``<``, ``>`` or ``=``.
* Combine with ``and`` / ``or``. Use parentheses to group. ``and`` and ``or`` have the **same** priority
  and are read left to right, so always add parentheses when you mix them.
* Numbers must be zero or positive (no minus sign). Decimals are allowed, for example ``ratio > 1.5``.
  The only word allowed in place of a number is ``never``/``none`` in ``last_activity = never``.
* The expression is checked when the configuration is read: a syntax error, an unknown parameter or a word
  where a number belongs stops the task before anything is removed.

Parameters for ``remove``:

.. list-table::
   :header-rows: 1

   * - Parameter
     - Unit
     - Notes
   * - ``ratio``
     -
     -
   * - ``seeding_time``, ``downloading_time``, ``create_time``, ``last_activity``
     - seconds
     -
   * - ``size``, ``upload``, ``download``
     - GiB
     -
   * - ``upload_ratio``
     -
     - uploaded / size
   * - ``progress``
     - percent
     - **0 to 100**: ``progress > 98`` means more than 98 %. ``0.98`` would mean 0.98 % (you get a warning).
   * - ``seeder``, ``leecher``
     -
     - in the swarm
   * - ``connected_seeder``, ``connected_leecher``
     -
     - downloading or seeding torrents only
   * - ``download_speed``
     - KiB/s
     - downloading torrents only
   * - ``upload_speed``
     - KiB/s
     - downloading or seeding torrents only
   * - ``average_downloadspeed``, ``average_uploadspeed``
     - KiB/s
     -

How strategies combine
++++++++++++++++++++++

* Inside a strategy, the simple conditions (``ratio``, ``seeding_time``, ``remove``...) are applied first, then
  the space and count limits (``free_space``, ``remote_free_space``, ``seed_size``, ``maximum_number``),
  wherever they are written. Each one only looks at the torrents the previous ones kept. A torrent is removed
  if **any** condition matches.
* A strategy with filters but no condition removes nothing.
* With several strategies, the removed torrents are all strategies' results added together.
* Each strategy sees **all** torrents. The space and count conditions (``free_space``, ``remote_free_space``,
  ``seed_size``, ``maximum_number``) take into account the torrents that earlier strategies, and earlier
  conditions of the same strategy, already remove, so they don't remove more than needed.
* The whole configuration is checked before anything is removed. An unknown key (a typo such as
  ``seeding_tme`` or ``exclude_categories``), a key that appears twice, a quoted number (``"50"``), a negative
  number or an empty filter stops the task with an error that names the problem. Nothing is removed for that
  task. An ignored typo in a filter could otherwise make the strategy apply to every torrent.

Deleting data
+++++++++++++

``delete_data: true`` removes the downloaded files together with the torrent. The default ``false`` only
removes the torrent from the client and keeps the files.

* Put ``delete_data`` at the **task** level (same indentation as ``strategies``) to apply it to every strategy.
* A strategy can override it with its own ``delete_data``. If several strategies remove the same torrent,
  its data is deleted when any of them says ``true``. If a strategy with ``false`` removes one torrent and a
  strategy with ``true`` removes a cross-seed of it (another torrent with the same files), the files are kept.
* The value must be ``true`` or ``false`` (``yes``/``no`` also work). Anything else stops the task with an
  error, so a typo can never silently keep or delete files.
* **Cross-seeding is protected.** If a torrent being removed uses the same files (or folder) as a torrent
  that is kept, it is removed *without* deleting its data, with a warning. The other torrent keeps working.
  Torrents without a folder of their own (qBittorrent's "Don't create subfolder" layout) are compared file by
  file, and for Deluge the real file list is read when the torrent has a custom name. If the client doesn't
  return a file list that is needed for this check, the torrent is left alone in that run (with a warning and
  exit code 1) and the next run tries again.
  When autoremove-torrents runs on the same machine as the client, symbolic links and (on Linux) bind mounts are
  followed: a folder with two names, and cross-seeds made of links to another torrent's files, are recognised.
  The files that would be deleted are compared with the files that the kept torrents need. A torrent that the
  client refuses to remove counts as kept.
  Just before deleting data, the torrent list is read again, so a cross-seed added during the run is protected.
* **Not protected:** files that are also used by *another* torrent client (or a second instance of the same
  client). Each task only knows the torrents of its own client. Don't use ``delete_data: true`` on files that two
  clients share, unless they are hard-linked copies.
* **Not protected either:** a folder with two names that this machine can't recognise as one. This happens when the
  client runs in a container that has the same folder mounted twice (e.g. as ``/downloads`` and ``/data``), on a
  different machine, or with pooled disks (mergerfs) when torrents are saved both in the pool and directly on one of
  its disks. Use one path per folder in the client. The user running autoremove-torrents must also be able to read
  the download folders.

.. code-block:: yaml

   my_seedbox:
     client: qbittorrent
     host: http://127.0.0.1:8080
     username: admin
     password: $(QBT_PASS)
     delete_data: true            # default for all strategies
     strategies:
       dead_downloads:
         status: StalledDownload
         remove: progress = 0 and create_time > 900
       remove_but_keep_files:
         categories: archive
         seeding_time: 604800
         delete_data: false       # only this strategy keeps the files

The client deletes the files, not autoremove-torrents, and it does so in the background. So after removing
torrents with their data, autoremove-torrents waits up to 30 seconds and **checks that the files are really
gone**. It reports anything left behind, and why. See `Files stay on disk after removal`_.

Sharing a strategy between tasks
++++++++++++++++++++++++++++++++

YAML anchors (``&name``) and aliases (``*name``) let several tasks, for example one per user on a shared
seedbox, use the same strategy:

.. code-block:: yaml

   alice:
     client: qbittorrent
     host: http://127.0.0.1:8080
     username: alice
     password: $(ALICE_PASS)
     strategies:
       cleanup: &cleanup
         excluded_categories: keep
         remove: ratio > 2 or seeding_time > 1209600
     delete_data: true

   bob:
     client: qbittorrent
     host: http://127.0.0.1:8081
     username: bob
     password: $(BOB_PASS)
     strategies:
       cleanup: *cleanup
     delete_data: true


Examples
--------

**Private tracker rules.** Seed torrents from ``tracker.private.example`` for at least 10 days *and* to a ratio of
1, and clean up everything else after 2 days of seeding:

.. code-block:: yaml

   seedbox:
     client: qbittorrent
     host: http://127.0.0.1:8080
     username: admin
     password: $(QBT_PASS)
     strategies:
       private_tracker:
         trackers: tracker.private.example
         remove: seeding_time > 864000 and ratio > 1
       everything_else:
         all_trackers: true
         excluded_trackers: tracker.private.example
         seeding_time: 172800
     delete_data: true

**Private tracker racing box.** Clean up dead and slow downloads, seed finished torrents for 3 hours, and keep
250 GiB free on the data disk:

.. code-block:: yaml

   racing:
     client: qbittorrent
     host: http://127.0.0.1:10105
     username: $(QBT_USER)
     password: $(QBT_PASS)
     delete_data: true
     strategies:
       dead:                      # nothing downloaded after 15 minutes
         categories: [IPT, TL]
         status: Downloading
         remove: progress = 0 and create_time > 900
       stuck_near_end:            # over 98 % but not finished after 30 minutes
         categories: [IPT, TL]
         status: Downloading
         remove: progress > 98 and create_time > 1800
       slow:                      # under 10 % after 30 minutes
         categories: [IPT, TL]
         status: Downloading
         remove: progress < 10 and create_time > 1800
       seeded:                    # finished torrents, after 3 hours of seeding
         categories: [IPT, TL]
         status:
           - Uploading            # includes stalled seeds
           - Paused               # seeds stopped by qBittorrent's own share limits
         remove: seeding_time > 10800
       disk_space:                # free space on the disk qBittorrent saves to
         categories: [IPT, TL]
         status: [Uploading, Paused]
         remote_free_space:
           min: 250
           path: /home/user/torrents
           action: remove-inactive-seeds

``Downloading`` already includes ``StalledDownload`` (and qBittorrent's forced and metadata states), so
listing both isn't needed.

**Sonarr / Radarr categories.** Remove finished ``tv-sonarr`` and ``radarr`` torrents after 7 days of seeding,
never touch the ``keep`` category:

.. code-block:: yaml

   seedbox:
     client: qbittorrent
     host: http://127.0.0.1:8080
     username: admin
     password: $(QBT_PASS)
     strategies:
       arr_cleanup:
         categories:
           - tv-sonarr
           - radarr
         excluded_categories: keep
         seeding_time: 604800
     delete_data: true

**Dead downloads.** Remove stalled downloads (no peers) that were added more than a day ago:

.. code-block:: yaml

   strategies:
     dead_downloads:
       status: StalledDownload
       remove: create_time > 86400 and progress < 100

**Paused and errored torrents.** Remove torrents that are stopped or in an error state and were added more
than an hour ago (qBittorrent 5.x's ``stoppedUP``/``stoppedDL`` count as ``Paused``):

.. code-block:: yaml

   strategies:
     stopped:
       status:
         - Paused
         - Error
       create_time: 3600

**Deluge with labels and a disk limit.**

.. code-block:: yaml

   deluge_box:
     client: deluge
     host: 127.0.0.1:58846
     username: localclient
     password: $(DELUGE_PASS)
     strategies:
       movies:
         categories: movies
         ratio: 2
       disk:
         remote_free_space:
           min: 100
           path: /home/user/downloads
           action: remove-old-seeds
     delete_data: true


Command-line options
--------------------

.. list-table::
   :header-rows: 1

   * - Option
     - Short
     - Description
   * - ``--view``
     - ``-v``
     - Preview only: show what would be removed, and whether with or without its data (cross-seeds
       protected, space freed). Removes nothing.
   * - ``--conf=PATH``
     - ``-c PATH``
     - Configuration file (default: ``config.yml`` in the current directory)
   * - ``--task=NAME``
     - ``-t NAME``
     - Run only this task
   * - ``--log=DIR``
     - ``-l DIR``
     - Folder for log files (created if missing; default: current directory)
   * - ``--debug``
     - ``-d``
     - Write detailed debug logs (passwords are masked)
   * - ``--help``
     - ``-h``
     - Show the options and exit

Options can be given in any order. Anything that isn't one of these options (a stray word, a mistyped
``—view`` pasted with a long dash) is an error and **nothing runs**, so a typo can't turn a preview into a real
removal.

Logs are written to ``autoremove.YYYY-MM-DD.log`` in the log folder and printed to the terminal.

**Exit codes:**

* ``0``: every task succeeded.
* ``1``: a task failed. For example a wrong password, an unreachable client, an invalid configuration, a
  torrent the client refused to remove, or a file deletion error reported by the client.
* ``2``: invalid command line; nothing was run.

cron and systemd can use this to detect failures.


Running on a schedule
---------------------

With cron
+++++++++

Run ``crontab -e`` as the user that owns the configuration and add a line. This runs every 15 minutes:

::

    */15 * * * * $HOME/.local/bin/autoremove-torrents --conf=$HOME/autoremove-torrents/config.yml --log=$HOME/autoremove-torrents/logs

cron has a minimal ``PATH``, so use the full path to the command: ``~/.local/bin/autoremove-torrents``
for pipx, or ``~/autoremove-venv/bin/autoremove-torrents`` for a virtual environment. Check it with
``command -v autoremove-torrents``.

If the configuration uses ``$(VARIABLE)`` values, define the variables at the top of the crontab
(``QBT_PASS=...``) or call a small wrapper script that exports them.

With a systemd timer
++++++++++++++++++++

``~/.config/systemd/user/autoremove-torrents.service``:

.. code-block:: ini

   [Unit]
   Description=Remove torrents with autoremove-torrents

   [Service]
   Type=oneshot
   ExecStart=%h/.local/bin/autoremove-torrents --conf=%h/autoremove-torrents/config.yml --log=%h/autoremove-torrents/logs

``~/.config/systemd/user/autoremove-torrents.timer``:

.. code-block:: ini

   [Unit]
   Description=Run autoremove-torrents every 15 minutes

   [Timer]
   OnBootSec=5min
   OnUnitActiveSec=15min

   [Install]
   WantedBy=timers.target

Enable it (and let user timers run while you're logged out)::

    systemctl --user daemon-reload
    systemctl --user enable --now autoremove-torrents.timer
    sudo loginctl enable-linger "$USER"

Check results with ``systemctl --user status autoremove-torrents.service`` and
``journalctl --user -u autoremove-torrents.service``.


Seedbox guide: swizzin and QuickBox
-----------------------------------

* Install as the seedbox user (not root) with ``pipx`` as shown above, and keep the configuration in that
  user's home folder.
* Point ``host`` at the client running on the box itself, for example ``http://127.0.0.1:<port>`` for
  qBittorrent or ``127.0.0.1:<daemon port>`` for Deluge, rather than the public HTTPS address behind the web
  server. It's faster, and avoids certificate and reverse-proxy problems.
* Each user usually has their own qBittorrent or Deluge instance with its own port. Look it up in that
  user's ``~/.config/qBittorrent/qBittorrent.conf`` (``WebUI\Port``) or ``~/.config/deluge/core.conf``
  (``daemon_port``), and make one task per instance.
* If torrents are managed by Sonarr/Radarr, a torrent can disappear while autoremove-torrents is reading the
  list. That is handled: the torrent is skipped with a warning.
* Start with ``--view`` and ``delete_data: false``. Switch to ``delete_data: true`` once the preview is right.


Client-specific notes
---------------------

qBittorrent
+++++++++++

* qBittorrent 5.0 renamed ``pausedUP``/``pausedDL`` to ``stoppedUP``/``stoppedDL``. Both are treated as
  ``Paused``, so the same configuration works on 4.x and 5.x.
* ``remote_free_space`` checks ``path`` on qBittorrent 5.3+; older versions report their default save folder.
* Each run logs out of the WebUI at the end (with a username/password), so runs don't leave sessions open.
* ``last_activity: Never`` can't detect never-active torrents on qBittorrent, because qBittorrent reports
  the time the torrent was added instead of "never". Instead, remove torrents that have uploaded nothing since
  they were added, for example ``remove: create_time > 86400 and upload = 0``.
* Categories are supported; qBittorrent *tags* are not.
* The tracker list includes the special ``** [DHT] **``, ``** [PeX] **`` and ``** [LSD] **`` entries.
  They never match a real tracker hostname.
* API keys (qBittorrent 5.2+): create one in the WebUI settings if your version shows the option, or with
  the ``/api/v2/app/rotateAPIKey`` API endpoint, and set ``api_key`` in the task.

Deluge
++++++

* Categories require the **Label** plugin. Torrents without a label have no category. If the plugin is off and a
  strategy uses ``excluded_categories``, the task stops with an error, since nothing would be protected.
* ``StalledUpload`` and ``StalledDownload`` are qBittorrent-only. On Deluge they match nothing in ``status``, and
  the task stops with an error if they are used in ``excluded_status``, since nothing would be protected.
* When the tracker doesn't report the swarm (Deluge shows -1 seeds/peers), the connected seeds/peers are used,
  as qBittorrent does. A torrent with nothing downloaded yet has ratio 0 (Deluge reports -1).
* ``last_activity`` needs Deluge 2.x. ``last_activity: Never`` works on Deluge.
* ``remote_free_space`` checks the ``path`` you give on the Deluge server. If the path doesn't exist, the
  condition is skipped.


Troubleshooting
---------------

Run with ``--view --debug`` to see every torrent, which filter or condition kept or removed it, and the full
error. Common problems:

.. list-table::
   :header-rows: 1

   * - Message
     - Cause and fix
   * - ``Wrong username or password``
     - Check the WebUI (qBittorrent) or ``auth`` file (Deluge) credentials. Put passwords with special
       characters in quotes: ``password: "p@ss: #word"``.
   * - ``Wrong username or password (HTTP 401)`` although the password is right
     - qBittorrent rejected the request because of **Host header validation** or CSRF protection, usually
       behind a reverse proxy. Use ``http://127.0.0.1:<port>`` instead, or add the host name under
       **Options → WebUI → Server domains**.
   * - ``Your IP address is banned ... (HTTP 403)``
     - Too many failed logins. Wait for the ban to expire (or restart qBittorrent), then fix the password.
   * - ``ConnectionFailure`` / ``Connection refused``
     - Wrong host or port, the client isn't running, or (Deluge) remote connections aren't allowed. For Deluge,
       use the daemon port (``daemon_port`` in ``core.conf``, default 58846), not the WebUI port 8112.
   * - ``answered with a web page, not the qBittorrent API`` or ``HTTP 502/503/504``
     - The address points at a reverse proxy, a login portal or another web application, or the proxy is up
       while qBittorrent is down. Use the direct address ``http://127.0.0.1:<port>``.
   * - ``The environment variable ... is not set``
     - The config uses ``$(NAME)`` but the variable doesn't exist where the tool runs (cron and systemd
       don't read your shell profile). Set it in the unit (``Environment=`` / ``EnvironmentFile=``) or
       write the value in the config.
   * - ``qBittorrent host must be the WebUI address with http:// or https://``
     - Write ``host: http://127.0.0.1:8080``, not ``127.0.0.1:8080`` (that form is only for Deluge).
   * - ``SSLError`` / ``CERTIFICATE_VERIFY_FAILED``
     - The HTTPS address uses a self-signed certificate. Connect to the local ``http://127.0.0.1:<port>``
       address instead.
   * - ``Incompatible qbittorrent client``
     - ``host`` doesn't point at a qBittorrent WebUI (check the port and any path).
   * - ``The client ... is not supported``
     - ``client`` must be ``qbittorrent`` or ``deluge``. Transmission and μTorrent were removed.
   * - ``Unknown option '...'``
     - A misspelled key in a task or strategy. The task stops without removing anything until it's fixed.
   * - ``Unknown action ...`` / ``Unknown status ...``
     - A misspelled ``action`` or status name. The message lists the valid values.
   * - ``duplicate key '...'``
     - The same key appears twice at the same level (YAML would silently keep only the last one).
   * - ``... must be a number of 0 or more, got '50'``
     - Remove the quotes around numbers.
   * - ``Invalid arguments: unexpected ...``
     - A word on the command line that isn't an option (see `Command-line options`_). Nothing was run.
   * - ``Illegal character '-'``
     - Negative numbers aren't allowed in ``remove`` expressions.
   * - ``Torrent ... disappeared during scanning; skipped``
     - Harmless: another program removed the torrent during the run.
   * - ``externally-managed-environment`` during install
     - Install with ``pipx`` or a virtual environment (see `Installation`_).
   * - ``progress is a percentage from 0 to 100``
     - Write ``progress > 98`` for 98 %. ``0.98`` means 0.98 %.
   * - ``free_space checks ..., but the torrents are on a different disk``
     - ``path`` is on another partition than the torrents. Point it at the download folder or use
       ``remote_free_space``.
   * - Torrent removed but the disk is still full
     - See `Files stay on disk after removal`_.
   * - Nothing is removed
     - Check that the strategy has at least one condition, that the filters match (status and category
       names), and run with ``--view --debug``.


Files stay on disk after removal
++++++++++++++++++++++++++++++++

The torrent is gone from the client, but the disk is still full. After each removal with ``delete_data``,
autoremove-torrents checks this and logs the reason. Possible causes, all reproduced on real qBittorrent
4.6 and 5.3 servers:

.. list-table::
   :header-rows: 1

   * - What you see in the log
     - Cause
     - Fix
   * - ``qBittorrent is set to MOVE removed files TO THE TRASH``
     - qBittorrent 5.x **Options → Advanced → Torrent content removing mode** is "Move files to trash". The
       files end up in the trash folder (for example ``~/.local/share/Trash``) and keep using space.
     - Set it to "Delete files permanently", and empty the trash folder.
   * - ``The client failed to delete the files of ...: ... "Permission denied"``
     - qBittorrent runs as a user that may not delete those files, for example files created or changed by
       another user or service.
     - Make the download folder and its files owned by (or writable for) the user running the client.
   * - ``... other file(s) were left in the folder of the removed torrent ...``
       (qBittorrent 4.x also logs ``Directory not empty``; it's reported as a warning when the torrent's own
       files are gone)
     - The folder contains extra files that aren't part of the torrent, typically archives extracted by
       unpackerr or Sonarr/Radarr, or added subtitles. Clients never delete files they didn't download.
     - Extract to a different folder, or clean those files up separately.
   * - ``... have other hard links, e.g. in a Sonarr/Radarr library``
     - Sonarr/Radarr imported the download as a hard link. Both names point to the same data, so the space is
       only freed when the library copy is deleted too.
     - Expected when you keep the media. If you don't, delete the library copy too.
   * - No message, files remain
     - ``delete_data`` isn't ``true`` for that torrent. Older versions silently ignored it when it was placed
       inside a strategy or misspelled. This version supports it per strategy and stops on invalid values.
     - Check the indentation and spelling (see `Deleting data`_).

The local file check only works when autoremove-torrents runs on the same machine as the client and sees
the same paths (the usual seedbox setup). The trash warning and the client's own error messages are reported
either way (qBittorrent).

Changes in this fork
--------------------

Compared with the original project's 1.5.5:

* **qBittorrent 5.2+ login.** Newer qBittorrent answers a successful login with HTTP 204 and a wrong
  password with HTTP 401. Version 1.5.5 treated 204 as a failure and couldn't log in at all.
* **qBittorrent API keys.** New ``api_key`` option for qBittorrent 5.2+.
* **qBittorrent 5.x states.** ``stoppedUP``/``stoppedDL`` count as ``Paused``, ``forcedUP`` as
  ``Uploading``, ``forcedDL``/``metaDL``/``forcedMetaDL`` as ``Downloading``, ``missingFiles`` as ``Error``
  and ``checkingResumeData`` as ``Checking``. They used to be ``Unknown``, so ``status`` filters missed them.
* **Torrents removed during a run** (by Sonarr/Radarr or the client's share limits) are skipped instead
  of failing the whole task. Applies to qBittorrent and Deluge.
* **Free space safety.** Deluge returns ``-1`` for a path that doesn't exist. That used to look like a full
  disk and torrents were removed; the condition is now skipped.
* **Shared strategies (YAML anchors).** The program changed the strategy settings in memory, so the second
  task using the same anchored strategy silently removed nothing. Fixed.
* **``downloading_time``** now works for qBittorrent and Deluge (it was never set before).
* **Deluge.** ``last_activity`` treated "active right now" as "never active"; unknown states crashed the run;
  ``StalledUpload``/``StalledDownload`` filters crashed; ``host`` accepts a ``scheme://`` prefix. A removal is
  no longer sent twice after a timeout, and what was really removed is confirmed afterwards.
* **Timeouts.** Every request to qBittorrent and Deluge times out after 60 seconds, so a hung client can't
  block cron forever.
* **``upload_ratio``** no longer crashes on magnet links still fetching metadata (size 0).
* **Exit code** is now ``1`` when a task fails. Clear errors for an empty configuration, an unknown task
  name and an unsupported client. The log folder is created if it doesn't exist.
* **Mistakes can't widen what gets removed.**

  - Anything on the command line that isn't an option stops the run: previously ``other.yml --view`` or
    ``—view`` silently ignored ``--view`` and removed for real.
  - The configuration is checked before anything runs: unknown keys, duplicate keys, invalid numbers,
    unknown ``action`` values (which used to remove arbitrary torrents), unknown status names (which made
    ``excluded_status`` exclude nothing) and quoted ``all_status: "false"`` (which counted as true).

* **Cross-seed protection.** A torrent whose files are shared with a kept torrent is removed without its data.
* **Confirmed removals.** After asking the client to remove torrents, the program checks which ones are really
  gone. Failures and deletion errors give exit code ``1``.
* **Faster qBittorrent scans.** All values come from one torrent list request instead of two requests per
  torrent. Trackers are only fetched when a tracker filter needs them.
* **Fixes:** case-insensitive category and tracker names; ``$(VAR)`` anywhere in a value; multi-line ``remove``
  expressions; ``--help``; numeric task and strategy names; no parser cache files written at run time (they
  caused a warning on every run for read-only installs).
* **Passwords are masked** in ``--debug`` logs.
* **Installation.** No more ``enum34`` (a Python 2 backport) installed on Python 3; installs cleanly with
  pipx on Debian 12/13 and Ubuntu 22.04/24.04.
* **Checks that removed data is really gone.** After removing torrents with ``delete_data``, the program
  waits for the client to delete the files and reports leftovers. It reports qBittorrent's own deletion
  errors (e.g. "Permission denied"), the qBittorrent 5.x "move to trash" setting, files kept because they
  aren't part of the torrent, and hard-linked files that won't free space.
* **``delete_data`` per strategy**, and invalid values (e.g. ``"sure"``) are rejected instead of guessed.
* **Warnings for common mistakes**: a ``progress`` value between 0 and 1 (it's a percentage), and a
  ``free_space`` path on a different disk than the torrents.
* **Exact cross-seed check (1.6.10):**

  - The files that a removal would delete are now compared with the files that every kept torrent needs, with all
    links and mounts resolved. Before, some combinations were missed and the kept torrent lost files: a mount inside
    the folder of a torrent without its own folder, two torrents that use different links to the same folder, and a
    link file that is reached through two folder names. Thousands of random folder layouts are tested with the unit
    tests.
  - If the client fails to remove a torrent, the files it still needs are no longer deleted with a cross-seed.
  - Files kept by a strategy with ``delete_data: false`` are no longer deleted by another strategy that removes a
    cross-seed, and free-space rules don't count them as freed.
  - ``trackers``: the port in ``http://tracker.example.org:9999/`` and the part after ``?`` in an address without
    ``http://`` are no longer ignored.

* **Second checklist review (1.6.9):**

  - Bind mounts: with a folder mounted in two places, cross-seeds saved under both names weren't recognised, so
    removing one deleted the files of the other.
  - A kept torrent that contains a link to a folder around the removed torrent's files is recognised.
  - Deluge: torrents with a custom name no longer make ``free_space`` think that the drive isn't mounted.
  - ``trackers`` / ``excluded_trackers`` accept a port (``tracker.example.org:2710``), and ``excluded_categories``
    accepts ``keep/``. Before, both silently matched nothing.
  - Deluge: ``StalledUpload`` / ``StalledDownload`` in ``excluded_status`` stop the task instead of protecting nothing.
  - Free-space rules no longer count the space of a torrent whose files are still used through links.

* **Checklist review (1.6.8):**

  - Cross-seeds behind symbolic links weren't recognised: with one torrent saved in ``/data/real`` and the other in
    ``/data/alias`` (a link to it), removing one deleted the files of the other.
  - A cross-seed added to the client while a run is in progress is now protected: the torrent list is read again
    just before data is deleted.
  - ``excluded_categories: keep`` also protects the subcategories (``keep/movies``). ``categories`` stays exact.
  - ``Stopped`` in ``status`` / ``excluded_status`` means ``Paused``; before, it matched nothing.
  - Deluge without the Label plugin: ``excluded_categories`` stops the task instead of protecting nothing.
  - ``free_space`` on a drive that isn't mounted is skipped instead of measuring the system disk.
  - Torrents that are equal in the removal order are removed oldest first, not in a random order, so a preview
    and the real run choose the same ones.

* **Cross-seed protection fixes (1.6.7):**

  - When the client failed to return a file list (timeout, HTTP error), the check for shared files was skipped
    and the data was deleted, even if a kept torrent used it. The torrent is now left for the next run. This
    affected torrents without their own folder, and Deluge torrents with a custom name.
  - Nested folders: a kept torrent without its own folder, saved *inside* the folder of a removed torrent
    (e.g. saved in ``/data/Show/S1`` next to a torrent ``/data/Show``), wasn't recognised as a cross-seed, so
    its files were deleted.

* **Fifth audit (1.6.5, 1.6.6):**

  - Space and count limits always run after the simple conditions of a strategy, so their position in the
    YAML no longer changes what is removed.
  - Config checks: ``last_activity: "never "`` with spaces and ``last_activity < never`` (crash / ignored
    operator), empty ``path``, names that YAML reads as true/false (``no``, ``on``), unknown status names at
    read time, and unset ``$(NAME)`` variables are all reported before anything runs.
  - qBittorrent behind a reverse proxy: a 502/503/504 or a web page (login portal, wrong address) is reported
    as a connection problem, not as a successful or failed login.
  - Cross-seeds: a copy removed without its data no longer blocks the space count; torrents without their
    own folder are grouped on demand; Windows-style paths are compared correctly.
  - 197 unit tests for the 1.6.x fixes were added to the repository.
  - 1.6.6: a pack of loose files that overlaps several other torrents is always one cross-seed group,
    whichever torrent is looked at first (its space could be counted while one of them was still kept);
    a Windows qBittorrent checked from Linux recognises "Don't create subfolder" torrents when the save
    path ends with a backslash or differs in letter case.

* **Fourth audit (1.6.3, 1.6.4):**

  - Free-space rules only measure torrents while space is still missing (1.6.2 made one client request per
    torrent on every run).
  - Cross-seeds removed together free their space once instead of nothing, so later free-space rules don't
    remove extra torrents.
  - Deluge: a dropped connection is a connection error (reconnect, then confirm removals); the WebUI port by
    mistake gives a clear hint.
  - qBittorrent: removal check in batches of 100 hashes (no HTTP 414 behind reverse proxies); a host without
    ``http://`` is a clear configuration error.
  - ``nan``/``inf`` numbers are rejected; same-named torrents don't hide each other's deletion errors; the
    logger works without ``init()``; docs build without warnings.

* **Third audit (1.6.2):**

  - Deluge cross-seed protection also reads the real files of the torrents that are *kept* (a kept torrent
    with a custom name lost its files in 1.6.1).
  - Removals are checked against the torrent's own files: extra files left in its folder are reported
    separately, and qBittorrent 4.x's "Directory not empty" is a warning when the own files are gone.
  - Freed space is measured on the torrent's own files (hard links, missing files, other disks, cross-seeds).
  - ``remote_free_space`` is skipped when qBittorrent can't check ``path`` instead of using another disk.
  - Deletion errors are matched with whole quote pairs, as used by every qBittorrent translation.

* **Second audit (1.6.1):**

  - ``remove`` expressions are checked when the configuration is read; a word where a number belongs
    (``size > big``) used to build a multi-GiB string in memory.
  - Space and count conditions count what other strategies and conditions already remove (your
    ``disk_guard`` no longer removes extra seeds after ``seed_window``); hard-linked torrents aren't removed
    to free space.
  - Cross-seed protection for torrents without their own folder (compared file by file) and for Deluge
    torrents with a custom name; leftover check uses the torrent's top folder (qBittorrent ``root_path``).
  - ``excluded_trackers`` accepts a site address (``https://tracker.example.org/``); deletion errors are no
    longer blamed on a torrent with a similar name; Deluge's unknown swarm counts (-1) and -1 ratio fixed.
  - ``--view`` shows the removal plan; qBittorrent 5.3+ checks ``remote_free_space`` ``path``; lighter
    status requests; logout / disconnect after each run; clearer API key and Deluge host errors;
    ``--debug`` no longer fetches every torrent's trackers.

* **Removed Transmission and μTorrent support.**

How these were verified: unit tests, plus real qBittorrent 5.3.1, qBittorrent 4.6.7 and Deluge 2.2.0
servers with torrents in seeding, stopped/paused, stalled, missing-data and fetching-metadata states, including
real removal with data. Installation was tested on Debian 12, Debian 13, Ubuntu 22.04 and Ubuntu 24.04.

Earlier changes are in the original `changelog`_.

.. _changelog: https://autoremove-torrents.readthedocs.io/en/latest/changelog.html


Credits and license
-------------------

Originally written by `jerrymakesjelly`_ and contributors. Released under the MIT License; see ``LICENSE``.

.. _jerrymakesjelly: https://github.com/jerrymakesjelly/autoremove-torrents
