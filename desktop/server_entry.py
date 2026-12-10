"""Starts the RONB Clips server. This is the program PyInstaller packs into the desktop app."""

import multiprocessing
import os
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if getattr(sys, "frozen", False):
        # The packed Python does not know where this computer keeps its list of trusted websites (on a Mac every
        # secure download then fails). Use the list that comes with the app, unless one was set on purpose.
        import certifi

        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    if "--check-https" in sys.argv:  # used by the build: can the packed server download the speech model?
        import urllib.request

        from studio.fetch_model import URL

        with urllib.request.urlopen(urllib.request.Request(URL, method="HEAD"), timeout=60) as r:  # nosec B310
            print("HTTPS works:", r.status, os.environ.get("SSL_CERT_FILE", ""))
        sys.exit(0)
    from studio.server import main

    main()
