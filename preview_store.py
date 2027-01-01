"""Private per-boot previews. Never operate on a user import destination."""
import fcntl
import functools
import json
import os
import re
import subprocess
from contextlib import contextmanager
from pathlib import Path

KEY = re.compile(r'[0-9a-f]{64}')
MEDIA = re.compile(r'([0-9a-f]{64})\.(mov|mp4|m4v|mxf|part)')
BOOT = re.compile(r'[0-9a-fA-F-]{36}')


@functools.lru_cache
def session(state):
    if state.resolve() != Path(__file__).resolve().parent / 'state':
        # Keep isolated test profiles independent of the user's temp files.
        return state / 'mock-cache' / ('0'*36)
    temp = subprocess.check_output(['/usr/bin/getconf','DARWIN_USER_TEMP_DIR'],text=True).strip()
    boot = subprocess.check_output(['/usr/sbin/sysctl','-n','kern.bootsessionuuid'],text=True).strip()
    if not Path(temp).is_absolute() or not BOOT.fullmatch(boot):
        raise ValueError('Unavailable system temporary directory')
    return Path(temp)/'com.danial.takeport.previews'/boot


def private(folder):
    folder.mkdir(mode=0o700,exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
        raise PermissionError('Unsafe preview directory')


@contextmanager
def locked(state):
    folder = session(state)
    private(folder.parent)
    private(folder)
    with (folder.parent/'store.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        yield folder


def filename(key, path):
    name = key + Path(path).suffix.lower()
    if not MEDIA.fullmatch(name) or name.endswith('.part'):
        raise ValueError('Invalid preview name')
    return name


def ready(state, key, path, size):
    target = session(state)/filename(key,path)
    try:
        if (not target.parent.is_symlink() and not target.parent.parent.is_symlink()
                and not target.is_symlink() and target.is_file() and target.stat().st_size == size):
            return target
    except OSError:
        pass
    return None


def prune(folder, keep):
    for item in folder.iterdir():
        m = MEDIA.fullmatch(item.name)
        if m and m[1] not in keep and not item.is_symlink() and item.is_file():
            item.unlink(missing_ok=True)


def sweep(state, keep=None):
    with locked(state) as folder:
        for old in folder.parent.iterdir():
            if old != folder and BOOT.fullmatch(old.name) and not old.is_symlink() and old.is_dir():
                prune(old,set())
                if not any(old.iterdir()):
                    old.rmdir()
        if keep is not None:
            prune(folder,keep)


def discard(state, key):
    if not KEY.fullmatch(key):
        raise ValueError('Invalid preview ID')
    with locked(state) as folder:
        for ext in ('.part','.mov','.mp4','.m4v','.mxf'):
            path = folder/(key+ext)
            if not path.is_symlink():
                path.unlink(missing_ok=True)


def catalog(state):
    return json.loads((state/'clips.json').read_text())


def require_current(state, key):
    if not any(row['id']==key for row in catalog(state)):
        raise FileNotFoundError('Preview no longer in catalog')
