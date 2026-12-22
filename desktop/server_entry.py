"""Starts the RONB Clips server. This is the program PyInstaller packs into the desktop app."""

import multiprocessing
import os
import signal
import sys
import threading


def _fix_packed_surroundings():
    """Three things a packed program needs put right before RONB Clips itself starts."""
    # It does not know where this computer keeps its list of trusted websites (on a Mac every secure download then
    # fails). Use the list that comes with the app, unless one was set on purpose.
    import certifi

    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    # On Linux it is started with its own libraries first in line. ffmpeg must not be handed those: it wants the
    # computer's own, above all the graphics card's.
    if sys.platform.startswith("linux"):
        before = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        os.environ.pop("LD_LIBRARY_PATH", None)
        if before:
            os.environ["LD_LIBRARY_PATH"] = before
    # On Windows a program without a window is given nowhere to print, so the log would stay empty.
    for number, name in ((1, "stdout"), (2, "stderr")):
        if getattr(sys, name) is None:
            try:
                setattr(sys, name, open(number, "w", encoding="utf-8", errors="replace", buffering=1, closefd=False))
            except OSError:
                pass


def _close_with_the_app():
    """Stops the server when the desktop app goes away, even if it crashed: the app holds one end of a line to this
    program and says "desktop" on it; when the line is cut, the app is gone."""

    def watch():
        try:
            if not os.read(0, 64).startswith(b"desktop"):
                return
            while os.read(0, 64):
                pass
        except OSError:
            return
        signal.raise_signal(signal.SIGINT)

    threading.Thread(target=watch, daemon=True).start()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if getattr(sys, "frozen", False):
        _fix_packed_surroundings()
    if "--check-https" in sys.argv:  # used by the build: can the packed server download securely?
        import urllib.request

        from studio.fetch_model import URL

        with urllib.request.urlopen(urllib.request.Request(URL, method="HEAD"), timeout=60) as r:  # nosec B310
            print("HTTPS works:", r.status, os.environ.get("SSL_CERT_FILE", ""))
        sys.exit(0)
    if "--check-speech" in sys.argv:  # used by the build: did both speech engines get packed, and do they load?
        import ctranslate2
        import sherpa_onnx

        from studio import speaker

        if not speaker.available():
            sys.exit("The face finder was not packed.")
        print("Speech engines and the face finder load:", ctranslate2.__version__, sherpa_onnx.__version__)
        sys.exit(0)
    if "--check-editor" in sys.argv:  # used by the build: did the editor's own parts get packed, and can it draw?
        from studio import editor, editor_ai, editor_commands, shapes

        ready = [{"do": "add_shape", "shape": name} for name in shapes.KINDS if name != "drawing"]
        timeline = editor_commands.run(editor.empty_timeline(), [], ready + [{"do": "add_text", "text": "Hello"}])
        if not shapes.picture(timeline["shapes"], 1, 540, 960)[..., 3].any() or not editor_ai.GUIDE:
            sys.exit("The editor's shapes could not be drawn.")
        print("The editor's shapes are packed and draw:", len(timeline["shapes"]))
        sys.exit(0)
    if os.environ.get("RONBCLIPS_DESKTOP_TOKEN"):
        _close_with_the_app()
    from studio.server import main

    main()
