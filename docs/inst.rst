.. _inst:

Install and Run
===============

Install
-------

On Debian 12+, Ubuntu 23.04+ and other recent distributions, ``pip install`` outside a virtual
environment is blocked (PEP 668, "externally-managed-environment"). Use ``pipx`` instead; it installs
the program in its own virtual environment and puts the command on your ``PATH``.

Install with pipx (recommended)
+++++++++++++++++++++++++++++++

.. code-block:: bash

   sudo apt install pipx
   pipx ensurepath
   pipx install git+https://github.com/sheergood/autoremove-torrents.git

Install in a virtual environment
++++++++++++++++++++++++++++++++

.. code-block:: bash

   sudo apt install python3-venv
   python3 -m venv ~/autoremove-venv
   ~/autoremove-venv/bin/pip install git+https://github.com/sheergood/autoremove-torrents.git
   # The command is ~/autoremove-venv/bin/autoremove-torrents

Install from a local clone
++++++++++++++++++++++++++

.. code-block:: bash

   git clone https://github.com/sheergood/autoremove-torrents.git
   cd autoremove-torrents
   pipx install .

Run
---

Just type the following command line in your terminal:

.. code-block:: bash

   autoremove-torrents

``autoremove-torrents`` will look for the ``config.yml`` in the current working directory. For more command line arguments, please see the table below.

Arguments List
++++++++++++++

.. note::

   When you are using the full name of the arguments, you need to lead the values of the arguments with a equal sign. But if you are using the abbreviation, you only need a space to lead the argument values.

.. list-table::
   :header-rows: 1

   * - Arugments
     - Argument Abbreviations
     - Description
   * - `--view`
     - `-v`
     - Run and see which torrents will be removed, but don't really remove them.
   * - `--conf`
     - `-c`
     - Specify the path of the configuration file.
   * - `--task`
     - `-t`
     - Run a specific task only. The argument value is the task name.
   * - `--log`
     - `-l`
     - Sepcify the path of the log file.
   * - `--debug`
     - `-d`
     - Enable debug mode and output more logs.
   * - `--help`
     - `-h`
     - Show the options and exit.

Options can be given in any order. Anything that isn't an option is an error and nothing runs, so a mistyped
argument can never turn a preview (``--view``) into a real removal.

Exit codes: ``0`` when every task succeeded, ``1`` when a task failed (including torrents or files the client
couldn't remove), ``2`` for an invalid command line (nothing was run).

For example:

.. code-block:: bash

   autoremove-torrents --view --conf=/home/myserver/autoremove-torrents/config.yml

Also, it equals to:

.. code-block:: bash

   autoremove-torrents -v -c /home/myserver/autoremove-torrents/config.yml


Uninstall
---------

Uninstall from pip
++++++++++++++++++

If your autoremove-torrents was installed via pipx or pip, you can simply uninstall it:

.. code-block:: bash

    pipx uninstall autoremove-torrents
    # or, inside the virtual environment
    pip uninstall autoremove-torrents


Uninstall manually
++++++++++++++++++

However, if it was installed by ``setup.py``, you need to remove all the files manually.

Step1
#####

.. code-block:: bash

    cd autoremove-torrents


Step2
#####

Reinstall the program and record which files were copied:

.. code-block:: bash

    python3 setup.py install --record files.txt


Step3
#####

Use ``xargs`` to remove each file:

.. code-block:: bash

    cat files.txt | xargs rm -rf


Or if you're running Windows, use Powershell:

.. code-block:: ps1

    Get-Content files.txt | ForEach-Object {Remove-Item $_ -Recurse -Force}


Reference: `https://stackoverflow.com/questions/1550226/python-setup-py-uninstall <https://stackoverflow.com/questions/1550226/python-setup-py-uninstall>`_