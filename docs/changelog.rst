.. _changelog:

ChangeLog
==========

Version 1.6.10 (sheergood fork)
-------------------------------

*Release Date: Wednesday, 23 December 2026*

* Cross-seed protection compares the exact files that would be deleted with the files that the kept torrents need.
  Before, a kept torrent could lose files in some setups with symbolic links or bind mounts (a mount inside the
  folder of a torrent without its own folder, two different links to the same folder, a link file that is reached
  through two folder names).
* If the client fails to remove a torrent, its files are not deleted with a cross-seed that is removed in the same run.
* With ``delete_data: false`` in one strategy and ``true`` in another: the files of a torrent that is removed without
  its data are no longer deleted with a cross-seed, and free space conditions don't count them as freed.
* ``trackers`` and ``excluded_trackers``: a port in a URL without a path (``http://tracker.example.org:9999/``) and the
  query of a value without a scheme are compared too. Before, they were ignored. **Check your configuration if it uses
  such a value in** ``excluded_trackers``: it may protect fewer torrents now.

Version 1.6.9 (sheergood fork)
------------------------------

*Release Date: Wednesday, 23 December 2026*

* Cross-seed protection recognises bind mounts on Linux (one folder mounted in two places). Before, the files of the
  kept torrent were deleted.
* Cross-seed protection: a kept torrent that contains a link to a folder around the removed torrent's files is
  recognised.
* Deluge: ``free_space`` is no longer skipped as "not mounted" because of torrents with a custom name (since 1.6.8).
* ``trackers`` and ``excluded_trackers`` accept a port (``tracker.example.org:2710``) and a path without a scheme.
  Before, such a value matched nothing. **Check your configuration if it uses one in** ``trackers``: that strategy now
  selects torrents.
* A trailing ``/`` in ``categories`` and ``excluded_categories`` is ignored.
* Deluge: ``StalledUpload`` and ``StalledDownload`` in ``excluded_status`` stop the task with an error. Before, they
  protected nothing.
* Free space conditions: a torrent without its own folder whose files are used by another torrent through links is not
  counted as freeing space.

Version 1.6.8 (sheergood fork)
------------------------------

*Release Date: Wednesday, 23 December 2026*

* Cross-seed protection follows symbolic links on this machine (save paths that are links to the same folder, and
  torrents made of links to another torrent's files). Before, the files of the kept torrent were deleted.
* The torrent list is read again just before data is deleted, so a cross-seed added during the run is protected.
* ``excluded_categories`` also excludes the subcategories. ``categories`` is unchanged (exact names).
* ``Stopped`` in ``status`` and ``excluded_status`` means the same as ``Paused``. Before, it matched no torrent.
  **Check your configuration if it uses** ``status: Stopped``: that strategy now selects paused torrents.
* Deluge: ``excluded_categories`` stops the task with an error when the Label plugin is off. Before, it was ignored.
* ``free_space`` is skipped with a warning when the drive of ``path`` doesn't seem to be mounted.
* Torrents that are equal in the removal order are removed oldest first instead of in a random order.

Version 1.6.7 (sheergood fork)
------------------------------

*Release Date: Wednesday, 23 December 2026*

* Cross-seed protection: when the client fails to return a file list needed to check whether a kept torrent uses the
  same files (timeout, HTTP error), the torrent is not removed in that run and the next run tries again. Before, the
  check was skipped and the data was deleted. This affected torrents without their own folder, and Deluge torrents with
  a custom name.
* Cross-seed protection: a kept torrent without its own folder, saved inside the folder of a removed torrent (or in a
  nested save folder), is recognised. Before, its files were deleted.

Version 1.6.6 (sheergood fork)
------------------------------

*Release Date: Friday, 11 December 2026*

* Cross-seeds: a torrent without its own folder that overlaps several other torrents forms one group with all of them,
  whichever torrent is looked at first. Before, the group could be incomplete and the space of a file still used by a
  kept torrent could be counted as freed.
* qBittorrent on Windows checked from another system: the save path is compared as a normalized path (trailing
  backslash, separators, letter case) when detecting torrents without their own folder.

Version 1.6.5 (sheergood fork)
------------------------------

*Release Date: Friday, 11 December 2026*

* Inside a strategy, the space and count limits (``free_space``, ``remote_free_space``, ``seed_size``,
  ``maximum_number``) run after the other conditions, wherever they are written. Written above ``seeding_time`` or
  ``ratio``, they used to remove more than needed.
* Configuration checks: ``last_activity: never`` with surrounding spaces (crashed at run time), ``last_activity < never``
  (operator ignored), empty ``path``, names YAML reads as booleans (``no``, ``on``), unknown status names (now at read
  time) and unset ``$(NAME)`` environment variables (also expanded in free space paths).
* qBittorrent: HTTP 502/503/504 and web pages (login portals, wrong addresses) are connection errors instead of a
  successful or failed login; no path is invented for magnet links without metadata.
* Cross-seeds: space is counted when one copy is removed without data and the other with it; torrents without their own
  folder are grouped on demand; Windows-style paths are compared correctly.
* Unit tests for the 1.6.x fixes (``pytest/test_fixes``); ``setup.py`` no longer lists Python 2 dependencies.

Version 1.6.4 (sheergood fork)
------------------------------

*Release Date: Sunday, 6 December 2026*

* Cross-seeded torrents removed together free their space once (it counted as nothing, so later free-space rules
  removed extra torrents); the ``--view`` preview counts it the same way.
* Deluge: a lost connection, timeout or wrong port (WebUI 8112) is a connection error with a hint; after it, the
  daemon is reconnected before removals are confirmed.
* qBittorrent: removal confirmation in batches of 100 hashes (avoids HTTP 414 behind reverse proxies); a ``host``
  without ``http://`` or ``https://`` is a configuration error.
* ``nan`` and ``inf`` are rejected in the configuration; torrents with the same name no longer hide each other's
  deletion errors; logging works without ``Logger.init()``; Sphinx builds without warnings.

Version 1.6.3 (sheergood fork)
------------------------------

*Release Date: Sunday, 6 December 2026*

* Free space conditions only measure torrents while space is still missing. In 1.6.2 they measured every torrent
  (one client request each when the files are visible locally), even when the disk had enough free space.
* qBittorrent 3.x/4.1: guard the swarm counts from the properties endpoint against -1.

Version 1.6.2 (sheergood fork)
------------------------------

*Release Date: Saturday, 5 December 2026*

* Deluge cross-seed protection reads the real files of kept torrents too (a kept torrent with a custom name could lose
  its files).
* Data removal is verified on the torrent's own files; extra files in its folder are reported separately; qBittorrent
  4.x "Directory not empty" is a warning when the torrent's files are gone.
* Freed space is measured on the torrent's own files (allocated size, without hard links, missing files, other disks
  and cross-seeds).
* ``remote_free_space`` is skipped when qBittorrent cannot check the path, instead of using the default save folder.
* qBittorrent log messages are matched with whole quote pairs (as in all translations).

Version 1.6.1 (sheergood fork)
------------------------------

*Release Date: Saturday, 5 December 2026*

* ``remove`` expressions are validated when the configuration is read (a word where a number belongs could allocate
  gigabytes of memory).
* ``free_space``, ``remote_free_space``, ``seed_size`` and ``maximum_number`` take into account torrents that other
  strategies and earlier conditions already remove; hard-linked torrents are not removed to free space.
* Cross-seed protection for torrents without their own folder and Deluge torrents with a custom name; leftover check
  uses the torrent's top folder.
* ``excluded_trackers`` accepts site addresses; deletion errors are matched to the right torrent; Deluge -1 swarm counts
  and ratio handled.
* ``--view`` shows the removal plan; qBittorrent 5.3+ checks the ``remote_free_space`` path; lighter qBittorrent
  status requests; logout/disconnect after each run; ``--debug`` no longer fetches every torrent's trackers.

Version 1.6.0 (sheergood fork)
------------------------------

*Release Date: Wednesday, 2 December 2026*

* Fix login on qBittorrent 5.2 and later (HTTP 204 on success, 401 on wrong credentials).
* Add the ``api_key`` option for qBittorrent 5.2+ WebUI API keys.
* Map qBittorrent 5.x states (``stoppedUP``/``stoppedDL``, ``forcedUP``, ``forcedDL``, ``metaDL``,
  ``forcedMetaDL``, ``missingFiles``, ``checkingResumeData``).
* Skip torrents that are removed while the program is scanning (qBittorrent and Deluge).
* Never remove torrents based on an unknown free space (Deluge returns -1 for a missing path).
* Fix strategies shared between tasks through YAML anchors.
* ``downloading_time`` now works for qBittorrent and Deluge.
* Deluge: fix ``last_activity`` for torrents active right now, unknown states, stalled filters,
  IPv6 hosts.
* 60-second timeout on every request; exit code 1 when a task fails; warnings for unknown strategy keys;
  passwords masked in debug logs; the log directory is created if needed.
* Packaging: don't install ``enum34`` on Python 3; install with pipx on Debian/Ubuntu.
* Check that removed data is really deleted: report leftover files, qBittorrent's deletion errors (e.g. permission
  denied), qBittorrent 5.x "move to trash" mode and hard-linked files.
* ``delete_data`` per strategy; invalid ``delete_data`` values are rejected.
* Warn about ``progress`` values between 0 and 1 (it is a percentage) and ``free_space`` paths on a different disk
  than the torrents.
* Safety: anything on the command line that isn't an option stops the run (``other.yml --view`` used to ignore
  ``--view`` and remove for real); the configuration is validated before anything runs (unknown keys, duplicate keys,
  invalid numbers, unknown ``action`` values that used to remove arbitrary torrents, unknown status names, quoted
  booleans).
* Cross-seed protection: a torrent sharing its files with a kept torrent is removed without its data.
* Removals are confirmed with the client; failures give exit code 1. Deluge removals are no longer sent twice after a
  timeout.
* qBittorrent: one request for all torrent values instead of two per torrent; trackers fetched only when needed;
  deletion errors detected in old and translated log messages; network errors reported clearly.
* Case-insensitive category and tracker names, ``$(VAR)`` anywhere in a value, multi-line ``remove`` expressions,
  ``--help``, no parser cache files written at run time.
* Remove Transmission and μTorrent support.

Version 1.5.5
--------------

*Release Date: Saturday, 27 April 2024*

* Fix the compatibility issues in qBittorrent 4.5 and later. (#157) (#173) (#174) (#182) (#186) Thanks to @Siriussee!
    - See the API changes in qbittorrent/qBittorrent#17563.

We also fix the unittest workflow for the lastest qBittorrent. Thanks to @amefs!

Version 1.5.4
--------------

*Release Date: Sunday, 19 June 2022*

Changes
++++++++

* Remove outgoing port status info. (#101) (#135)
    - We have confirmed a bug, which is, the outgoing port status checker will fail and report 'portTested: http error 400: Bad Request' when we are using Transmission and check the outgoing port status in IPv6 network.
    - Since there are no configurations relying on this status, we remove it.

* Change ``last_activity``'s behaviour. (#93) (#98) (#109)
    - By default, it won't remove those torrents that have never been active anymore.
    - These torrents that have never been active can be removed by the following configuration:
        + ``last_activity: never`` or ``last_activity: none`` for ``last_activity`` condition.
        + ``last_activity = never`` or ``last_activity = none`` for ``remove`` expression.

Features
+++++++++

* Add ``remove-slow-upload-seeds`` and ``remove-fast-upload-seeds`` actions to keyword ``action``. (#127) Thanks to @vincent806!
* Support equality (``=``) comparison in ``remove`` expression.
* Add ``downloading_time`` condition. (#88) Thanks to @dantebarba!

Fix
++++

* Fix a bug that Downloaded/Uploaded Size conditions and ``free_space``/``remote_free_space`` cannot handle decimals correctly. (#133) Thanks to @sfwn!
* Fix a bug that ``last_activity`` condition doesn't work in Deluge 2.0.3 and above. (#119)

Version 1.5.3
--------------

*Release Date: Thursday, 27 August 2020*

Features
+++++++++

* Enable to output debug logs by specifying ``--debug`` or ``-d`` argument. (#76)
* Add uploaded size and downloaded size conditions. (#79)

Fix
++++

* Fix psutil's compatibility in Synology (use to check the free spaces). (#61)
* Fix API imcompatibility issue caused by the trailing ``/`` in host URL. (#81)

Version 1.5.2
--------------

*Release Date: Friday, 27 March 2020*

Change
+++++++

* Set the client names to be case-insensitive.

Features
+++++++++

* Support Deluge. (#8)
* Use batch delete to improve efficiency.

Fix
++++

* Fix multi-language support in config file. (#69)

Version 1.5.1
--------------

*Release Date: Saturday, 29 February 2020*

Fix
++++

* Fix missing status ``StalledUpload`` and ``StalledDownload`` in version 1.5.0. (#66)

Version 1.5.0
--------------

*Release Date: Friday, 28 February 2020*

Features
+++++++++

* Add new status ``Error`` to filter ``status``.
* Add support for Transmission labels. (#24)
* Add removing conditions: Maximum Download Speed ``max_downloadspeed`` and Minimum Upload Speed ``min_uploadspeed``.
* Add removing conditions: Maximum Average Download Speed ``max_average_downloadspeed`` and Minimum Average Upload Speed ``min_average_uploadspeed``. (#49)
* Add removing conditions: Maximum Torrent Size ``max_size``. (#21)
* Add removing conditions: Maximum Number of Seeders ``max_seeder`` and Minimum Number of Leechers ``min_leecher``. (#62)
* Add removing conditions: Maximum Number of Connected Seeders ``max_connected_seeder`` and Minimum Number of Connected Leechers ``min_connected_leecher``.
* Add a removing condition: Last Activity ``last_activity``, which removes torrents without upload or download speed for a period of time. (#1) (#9)
* Add a removing condition: Maximum Download Progress ``max_progress``.
* Add actions: add ``remove-active-seeds`` and ``remove-inactive-seeds`` to ``free_space``, ``maximum_number`` and ``seed_size`` in order to try to remove active or inactive torrents based on the last active time. (#9)
* Add a removing condition: Upload Ratio ``upload_ratio``, which can remove torrents based on the ratio of uploaded size to torrent size. (#55)

Fix
++++

* Fix a problem: cannot login to client with numeric username or password. (#64)
* Fix a problem: tasks could not be executed in a Transmission without label properties.
* Fix a problem: removing conditions may not work for unlabeled and trackerless torrents.
* Fix a problem: missing status ``Queued`` in μTorrent.

Documents Migration
--------------------

*Date: Monday, 3 February 2020*

* Migrate documents to Read the Docs.

Version 1.4.9
--------------

*Release Date: Sunday, 26 January 2020*

Feature
++++++++

* Add `free_space` condition. Thanks to @drawwon!

Version 1.4.8
--------------

*Release Date: Tuesday, 7 January 2020*

Fix
++++

* Fix bug that cannot delete torrents in qBittorrent v4.2.1+. Sorry for any inconvenience. (#53)

Version 1.4.7
--------------

*Release Date: Monday, 6 January 2020*

Feature
++++++++

* Add support for new API in qBittorrent 4.2.1. (#46)

.. note::

   Note: This version has a bug. Please upgrade to v1.4.8 or higher.

Version 1.4.6
--------------

*Release Date: Tuesday, 17 September 2019*

Fix
++++

* Fix problem that the tracker filter needs to specific ports when the tracker URL includes port number. (#38)

Version 1.4.5
--------------

*Release Date: Thursday, 6 June 2019*

Feature
++++++++

* Added status `StalledUpload` and `StalledDownload`. (#34)

Version 1.4.4
--------------

*Release Date: Wednesday, 22 May 2019*

Feature
++++++++

* New feature: if the content of `filter` has only one line, now it is allowed to write down directly without using list.

Fix
++++

* Fixed a bug that when condition `seed_size` / `maximum_number` is used together with condtion `ratio` / `create_time` / `seeding_time`, the task will fail. (#33)

Version 1.4.3
--------------

*Release Date: Sunday, 19 May 2019*

Changes
++++++++

* Supported Python 2.7. (#29)
* Stopped supporting Python 3.4. (kennethreitz/requests#5092)

Version 1.4.2
--------------

*Release Date: Monday, 13 May 2019*

Fix
++++

* Fixed missing parser files. (#32)
* Fixed association of operators. (#32) Now the operator `and` and `or` are guaranteed to be left-associative.

Version 1.4.1
--------------

*Release Date: Monday, 6 May 2019*

Fix
++++

* Fixed missing dependency: `ply`.
* Fixed the warning of duplicate definition in condition `remove`.

Wiki Update
------------

*Date: Monday, 6 May 2019*

* Added the description of `remove` condition into Simplified-Chinese Wiki.

Version 1.4.0
--------------

*Release Date: Wednesday, 1 May 2019*

Changes
++++++++

* Removed torrent status restriction in ``seeding_time`` and ``ratio`` condition (#19).
    - Before this version, ``seeding_time`` and ``ratio`` condition will only remove those torrents whose status are seeding. We set this restriction to provide a method for users to avoid a torrent being removed by changing its status (e.g. pause seeding).
    - But now we have a ``status`` filter, this restriction becomes unnecessary, and its behavior may be different from users expectation.

Features
+++++++++

* Supported custom remove expressions (#15).
    - Now we can write the condition that we want directly and clearly, e.g. ``remove: ratio > 1``.
    - Composite condition expressions are also supported, e.g. ``remove: (seeding_time < 86400 and ratio > 1) or (seeding_time > 86400 and ratio > 3)``. Visit Wiki to learn more.
    - The old remove conditions are still available.

Version 1.3.0
--------------

*Release Date: Wednesday, 17 April 2019*

Changes
++++++++

* Log system was updated:
    - Log path can be specified (Use ``--log`` argument, e.g. ``--log=/home/jerrymakesjelly/logs``) (#23).
    - Logs are stored in different files by day (Format: ``autoremove.%Y-%m-%d.log``).
* Changed the word ``seed`` to ``torrent`` (#25).
* Removed uncessary debug messages.

Fix
++++

* Fixed bug: Program gets stuck when there are a lot of torrents in qBittorrent client (#22).
* Fixed bug: Duplicated logging in status filter.

Version 1.2.5
--------------

*Release Date: Monday, 10 January 2019*

Fix
++++

* Fixed bug: Incorrect number of torrents in multiple strategies (#10). Thanks to @momokoo!
* Fixed bug: Incorrect number of torrents in qBittorrent (#13).

Version 1.2.4
--------------

*Release Date: Thursday, 31 May 2018*

Fix
++++

* Fixed startup failure.

Version 1.2.3
--------------

*Release Date: Wednesday, 30 May 2018*

Change
+++++++

* Now the program won't quit directly when a task goes failed.

Features
+++++++++

* Allowed to use environment variables to specify *host*, *username* and *password*.
* Allowed *username* and *password* to be empty (or one of them is empty) to log in a WebUI without username and/or password.

Version 1.2.2
--------------

*Release Date: Sunday, 27 May 2018*

Features
+++++++++

* Added new filter: Torrent Status
* Added new condition: Maximum number of torrents

Version 1.2.1
--------------

*Release Date: Saturday, 26 May 2018*

Fix
++++

* Fixed issue in *setup.py*.

Version 1.2.0
--------------

*Release Date: Saturday, 26 May 2018*

* Published to PyPI!
* Refactoring was completed.
    - New features will be added soon.
    - Now we can install it via *pip*.

Version 1.1.0
--------------

*Release Date: Monday, 14 May 2018*

* Created *setup.py*.
    - You can now use the *autoremove-torrents* command directly instead of *python3 main.py*.

Correct Document
-----------------

*Date: Wednesday, 28 March 2018*

* The *delete_data* field shouldn't be indented.

FIRST VERSION
--------------

*Release Date: Thursday, 22 March 2018*

* First version :bowtie:
