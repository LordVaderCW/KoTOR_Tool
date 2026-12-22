"""Local file queue; only fixed data requests, never execute request scripts."""
import atexit
import json
import os
from pathlib import Path
import re
import time
import winreg
import unreal as ue

_handle = None
_last_poll = 0
_root = None
_lock = None


def publish(path, text):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def application_root():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\KotOR Tool\UnrealFX", 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            folder, _ = winreg.QueryValueEx(key, "ApplicationDirectory")
        return Path(folder).resolve() / "working" / "UnrealFX"
    except FileNotFoundError:
        return None


def process_job(job):
    ready = job / "request.ready"
    if ready.is_symlink() or job.is_symlink() or not re.fullmatch(r"[0-9a-f]{32}", job.name):
        return
    try:
        ready.rename(job / "request.working")
    except FileNotFoundError:
        return
    try:
        request_file = job / "request.working"
        if not 0 <= time.time()-request_file.stat().st_mtime <= 120:
            raise ValueError("Expired request; send again")
        if request_file.stat().st_size > 4096:
            raise ValueError("Request too large")
        request = json.loads(request_file.read_text(encoding="utf-8-sig"))
        if set(request) != {"protocol","game","resref"} or request["protocol"] != "KotorFX/1" or type(request["game"]) is not int or request["game"] not in (1,2) or not isinstance(request["resref"],str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",request["resref"]):
            raise ValueError("Invalid KotorFX/1 request")
        publish(job/"progress.txt", "Creating Niagara system in " + ue.Paths.get_project_file_path())
        from kotor_fx_import import convert
        report = convert(job, request)
        ue.EditorAssetLibrary.sync_browser_to_objects([report["asset"]])
        publish(job/"result.txt", "OK\n"+report["asset"]+"\n"+"\n".join(report["warnings"]))
    except Exception as error:
        ue.log_error("KotOR FX: " + str(error))
        publish(job/"result.txt", "ERROR\n"+str(error)+"\nAny partial assets are retained for inspection; this job will not replay.")


def release():
    global _lock, _root
    if _lock:
        try:
            (_root/"listener.alive").unlink(missing_ok=True)
        finally:
            _lock.close()
            _lock = None
    _root = None


def tick(delta):
    global _last_poll, _root, _lock
    if time.monotonic()-_last_poll < 1:
        return
    _last_poll = time.monotonic()
    try:
        root = application_root()
        if root != _root:
            release()
        if root is None or not root.is_dir():
            return
        if _lock is None:
            # OS lock prevents two projects advertising/consuming the same queue.
            import msvcrt
            handle = open(root/"listener.lock","a+b")
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:
                handle.close()
                return
            _lock, _root = handle, root
        publish(root/"listener.alive", "KotorFX/1\n"+ue.Paths.get_project_file_path())
        for job in sorted((root/"jobs").glob("*")):
            if (job/"request.ready").is_file():
                process_job(job)
                break
    except Exception as error:
        ue.log_warning("KotOR FX listener: " + str(error))


def start():
    global _handle
    if not ue.SystemLibrary.get_engine_version().startswith("5.6.1-"):
        ue.log_warning("KotOR FX listener supports Unreal Engine 5.6.1 only")
        return
    if _handle is None:
        _handle = ue.register_slate_post_tick_callback(tick)
        ue.log("KotOR FX listener started; waiting for KoTOR Tool")


def stop():
    global _handle
    if _handle is not None:
        ue.unregister_slate_post_tick_callback(_handle)
        _handle = None
    release()


atexit.register(stop)
