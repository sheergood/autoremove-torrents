.. _intro:

Introduction
==================

This program is a tool that can help you remove torrents automatically. Now, you don't need to worry about your disk space anymore - according to your strategies, the program will check each torrent if it satisfies the remove condition; If so, delete it automatically.

Let's start here. By reading this documentation, we can learn how to install, config and run this tool.

Supported Clients
------------------

This program supports qBittorrent and Deluge. Support for Transmission and μTorrent has been removed.

.. list-table::
   :header-rows: 1

   * - Client
     - Supported versions
   * - qBittorrent
     - 4.1 to 5.x (WebUI API v2). The legacy API of qBittorrent 3.x still works but is no longer tested.
   * - Deluge
     - 2.x (tested with 2.2.0) and 1.3.x, through the Deluge daemon RPC.

Supported Properties
---------------------

✓ = Supported
✗ = Unsupported

.. list-table::
   :header-rows: 1

   * - Properties/Clients
     - Deluge
     - qBittorrent
   * - Average Download Speed
     - ✓ :superscript:`2.0 or later`
     - ✓
   * - Average Upload Speed
     - ✓
     - ✓
   * - Category
     - ✓ :superscript:`Requires Label plugin`
     - ✓
   * - Connected Leecher
     - ✓
     - ✓
   * - Connected Seeder
     - ✓
     - ✓
   * - Create Time
     - ✓
     - ✓
   * - Download Speed
     - ✓
     - ✓
   * - Downloaded Size
     - ✓
     - ✓
   * - Downloading Time
     - ✓
     - ✓
   * - Free Space
     - ✓
     - ✓
   * - Last Activity
     - ✓ :superscript:`2.0 or later`
     - ✓ :superscript:`v3.0 or later; "Never" can't be detected`
   * - Leecher
     - ✓
     - ✓
   * - Progress
     - ✓
     - ✓
   * - Ratio
     - ✓
     - ✓
   * - Seeder
     - ✓
     - ✓
   * - Seeding Time
     - ✓
     - ✓
   * - Size
     - ✓
     - ✓
   * - Stall Status
     - ✗
     - ✓
   * - Status
     - ✓
     - ✓
   * - Tracker
     - ✓
     - ✓
   * - Upload Ratio
     - ✓
     - ✓
   * - Upload Speed
     - ✓
     - ✓
   * - Uploaded Size
     - ✓
     - ✓
