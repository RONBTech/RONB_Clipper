"""Starts the RONB Clips server. This is the program PyInstaller packs into the desktop app."""

import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from studio.server import main

    main()
