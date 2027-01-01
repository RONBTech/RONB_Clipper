"""Starts the RONB Clips server. This is the program PyInstaller packs into the desktop app."""

import multiprocessing
import os
import signal
import stat
import sys
import threading
import time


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


def _take_the_line() -> int:
    """The line to the app comes in as this program's normal input. Move it to a place of its own, and put nothing in
    its stead: ffmpeg and the other programs started from here would otherwise be handed the line too."""
    line = os.dup(0)
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.close(nothing)
    if sys.platform == "win32":  # a program without a window has to tell Windows about it as well
        import ctypes
        import msvcrt

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.SetStdHandle.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
        kernel.SetStdHandle(0xFFFFFFF6, msvcrt.get_osfhandle(0))  # 0xFFFFFFF6: "standard input"
    return line


def _something_to_read(line: int) -> bool:
    """Windows only: has anything come in on the line? An error (OSError) when it was cut.

    Never wait on the line with a plain read there. Windows lets only one thing at a time be done with it, and even
    asking what kind of thing it is has to wait for that read to end. Libraries ask exactly that while they load, so
    RONB Clips would hang at its start until the window is closed."""
    import ctypes
    import msvcrt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    nowhere, number = ctypes.c_void_p, ctypes.c_uint32
    kernel.PeekNamedPipe.argtypes = [nowhere, nowhere, number, nowhere, ctypes.POINTER(number), nowhere]
    waiting = number(0)
    if not kernel.PeekNamedPipe(msvcrt.get_osfhandle(line), None, 0, None, ctypes.byref(waiting), None):
        raise OSError("the line was cut")
    return waiting.value > 0


def _read(line: int) -> bytes:
    if sys.platform == "win32":
        while not _something_to_read(line):
            time.sleep(0.2)
    return os.read(line, 64)


def _close_with_the_app():
    """Stops the server when the desktop app goes away, even if it crashed: the app holds one end of a line to this
    program and says "desktop" on it; when the line is cut, the app is gone."""
    try:
        if not stat.S_ISFIFO(os.fstat(0).st_mode):
            return  # started by hand, without a line to an app
        line = _take_the_line()
    except OSError:
        return

    def watch():
        try:
            if not _read(line).startswith(b"desktop"):
                return
            while _read(line):
                pass
        except OSError:
            pass  # cut
        stops = signal.getsignal(signal.SIGINT)
        if stops is signal.default_int_handler or not callable(stops):
            # Still starting: nothing to finish, and Windows would show an error window for the interruption. (Not
            # callable: whoever started the app has this signal ignored, so raising it would do nothing at all.)
            os._exit(0)
        signal.raise_signal(signal.SIGINT)  # running: the server finishes what it is doing and closes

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
        from studio import editor, editor_ai, editor_commands, native, shapes

        ready = [{"do": "add_shape", "shape": name} for name in shapes.KINDS if name != "drawing"]
        timeline = editor_commands.run(editor.empty_timeline(), [], ready + [{"do": "add_text", "text": "Hello"}])
        if not shapes.picture(timeline["shapes"], 1, 540, 960)[..., 3].any() or not editor_ai.GUIDE:
            sys.exit("The editor's shapes could not be drawn.")
        if getattr(sys, "frozen", False) and not native.paint:
            sys.exit("The parts written in C were not packed.")
        print("The editor's shapes are packed and draw:", len(timeline["shapes"]))
        sys.exit(0)
    if os.environ.get("RONBCLIPS_DESKTOP_TOKEN"):
        _close_with_the_app()
    from studio.server import main

    main()
