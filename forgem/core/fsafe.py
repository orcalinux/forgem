"""Confined, handle-relative file operations for ForgeM-owned folders inside a project (ADR 0011).

A path that was checked earlier is never trusted again.  :class:`SafeDir` holds an open
directory descriptor and creates, reads, replaces and removes children *relative to it*,
one component at a time with ``O_NOFOLLOW``.  Replacing a checked folder with a symbolic link
therefore cannot redirect a later write: the descriptor still names the original folder,
and a link met on the way is refused (``ELOOP``/``ENOTDIR``), never followed.

This needs the POSIX ``*at`` calls (``openat``, ``mkdirat``, ``renameat``, ``unlinkat``).
On Windows the equivalent handle-relative design (ADR 0011) is **not implemented or
verified**, so :func:`platform_problem` reports it and every caller fails closed: ForgeM
records nothing there and says why.  Network and remote filesystems are refused on every
system (:func:`filesystem_problem`).
"""

from __future__ import annotations

import errno
import os
import secrets
import stat
import sys

from forgem.core.paths import portable_component

_O_CLOEXEC = getattr(os, "O_CLOEXEC", 0)
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
#: record files hold raw bytes; Windows would otherwise translate line endings
O_BINARY = getattr(os, "O_BINARY", 0)

WINDOWS_PROBLEM = ("session recording is not available on Windows yet: ForgeM has not verified that it can "
                   "keep record files inside the project folder there when a folder is swapped for a "
                   "junction while it writes. Run without recording (--no-record); everything else works")

#: Linux ``statfs`` magic numbers and macOS ``f_fstypename`` values of network or remote filesystems.
REMOTE_TYPES = {"nfs", "nfs4", "cifs", "smb", "smb2", "smb3", "smbfs", "9p", "afpfs", "webdav", "fuse.sshfs",
                "sshfs", "ncpfs", "coda", "afs", "ceph", "glusterfs", "fuse.glusterfs", "lustre", "gpfs",
                "fuse.rclone", "davfs", "fuse.davfs2"}


class UnsafeStorage(OSError):
    """A ForgeM-owned folder or file is not where it must be, or is a link (the message says which)."""


def platform_problem() -> str:
    """Why records cannot be kept safely on this system ("" when they can)."""
    if os.name == "nt":
        return WINDOWS_PROBLEM
    # ``os.replace`` takes ``src_dir_fd``/``dst_dir_fd`` through the same ``renameat`` as
    # ``os.rename``, but CPython lists only ``os.rename`` in ``supports_dir_fd``.
    needed = (os.open, os.mkdir, os.unlink, os.rmdir, os.rename, os.stat)
    if not _O_NOFOLLOW or not _O_DIRECTORY or not all(f in os.supports_dir_fd for f in needed) \
            or os.listdir not in os.supports_fd:
        return "session recording needs openat/mkdirat/renameat/unlinkat, which this system does not offer"
    return ""


def _linux_fs_type(path: str) -> str:
    """The filesystem type of the mount holding ``path`` from ``/proc/self/mountinfo``."""
    real = os.path.realpath(path)
    best, kind = "", ""
    try:
        with open("/proc/self/mountinfo", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                left, _, right = line.partition(" - ")
                fields = left.split()
                if len(fields) < 5 or not right:
                    continue
                mount = fields[4].replace("\\040", " ").replace("\\011", "\t").replace("\\134", "\\")
                inside = real == mount or real.startswith(mount.rstrip("/") + "/")
                if inside and len(mount) >= len(best):
                    best, kind = mount, right.split()[0]
    except OSError:
        return ""
    return kind


def _darwin_fs_type(path: str) -> tuple[str, bool]:
    """(``f_fstypename``, ``MNT_LOCAL``) from ``statfs(2)`` on macOS."""
    import ctypes
    import ctypes.util

    class StatFs(ctypes.Structure):
        _fields_ = [("f_bsize", ctypes.c_uint32), ("f_iosize", ctypes.c_int32), ("f_blocks", ctypes.c_uint64),
                    ("f_bfree", ctypes.c_uint64), ("f_bavail", ctypes.c_uint64), ("f_files", ctypes.c_uint64),
                    ("f_ffree", ctypes.c_uint64), ("f_fsid", ctypes.c_int32 * 2), ("f_owner", ctypes.c_uint32),
                    ("f_type", ctypes.c_uint32), ("f_flags", ctypes.c_uint32), ("f_fssubtype", ctypes.c_uint32),
                    ("f_fstypename", ctypes.c_char * 16), ("f_mntonname", ctypes.c_char * 1024),
                    ("f_mntfromname", ctypes.c_char * 1024), ("f_flags_ext", ctypes.c_uint32),
                    ("f_reserved", ctypes.c_uint32 * 7)]

    libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
    try:
        call = libc["statfs$INODE64"]
    except AttributeError:
        call = libc.statfs
    call.argtypes = [ctypes.c_char_p, ctypes.POINTER(StatFs)]
    result = StatFs()
    if call(os.fsencode(path), ctypes.byref(result)) != 0:
        raise OSError(ctypes.get_errno(), "statfs failed", path)
    return result.f_fstypename.decode("ascii", "replace"), bool(result.f_flags & 0x1000)


def filesystem_problem(path: str) -> str:
    """Why ``path`` is not on a local filesystem ForgeM records on ("" when it is)."""
    if sys.platform.startswith("linux"):
        kind = _linux_fs_type(path)
        if not kind:
            return f"the filesystem of {path} could not be determined, so recording is refused"
        if kind.lower() in REMOTE_TYPES or kind.lower().startswith("fuse.") and "sshfs" in kind.lower():
            return f"{path} is on a network filesystem ({kind}); ForgeM records only on local storage"
        return ""
    if sys.platform == "darwin":
        try:
            kind, local = _darwin_fs_type(path)
        except (OSError, AttributeError) as exc:
            return f"the filesystem of {path} could not be determined ({exc}), so recording is refused"
        if not local or kind.lower() in REMOTE_TYPES:
            return f"{path} is on a network filesystem ({kind}); ForgeM records only on local storage"
        return ""
    return platform_problem() or f"recording is not supported on {sys.platform}"


class SafeDir:
    """An open directory; every operation is relative to its descriptor and never follows a link."""

    def __init__(self, fd: int, label: str) -> None:
        self.fd = fd
        #: a display path, only for messages (never used to reach the folder again)
        self.label = label

    # ------------------------------------------------------------ opening
    @classmethod
    def open_root(cls, path: str) -> "SafeDir":
        """Open a trusted root folder (the project folder the user chose)."""
        try:
            fd = os.open(path, os.O_RDONLY | _O_DIRECTORY | _O_CLOEXEC)
        except OSError as exc:
            raise UnsafeStorage(exc.errno or errno.EIO, f"cannot open {path}: {exc.strerror}") from exc
        return cls(fd, path)

    def child(self, name: str, create: bool = False, mode: int = 0o700) -> "SafeDir":
        """Open the sub-folder ``name``; with ``create`` make it first if it is missing."""
        portable_component(name)
        if create:
            try:
                os.mkdir(name, mode, dir_fd=self.fd)
            except FileExistsError:
                pass
        try:
            fd = os.open(name, os.O_RDONLY | _O_DIRECTORY | _O_NOFOLLOW | _O_CLOEXEC, dir_fd=self.fd)
        except OSError as exc:
            if exc.errno in (errno.ELOOP, errno.ENOTDIR, errno.EMLINK):
                raise UnsafeStorage(exc.errno, f"{self.label}/{name} is a link or not a folder; "
                                               "ForgeM does not follow it") from exc
            raise
        return SafeDir(fd, f"{self.label}/{name}")

    def make_child(self, name: str, mode: int = 0o700) -> "SafeDir":
        """Create ``name`` exclusively (``FileExistsError`` if anything has that name) and open it."""
        portable_component(name)
        os.mkdir(name, mode, dir_fd=self.fd)
        return self.child(name)

    # -------------------------------------------------------------- files
    def create(self, name: str, mode: int = 0o600) -> int:
        """A new file opened for writing; ``FileExistsError`` when the name is taken."""
        portable_component(name)
        return os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW | _O_CLOEXEC | O_BINARY,
                       mode, dir_fd=self.fd)

    def open_regular(self, name: str, flags: int = os.O_RDONLY) -> int:
        """Open an existing regular file without following a link."""
        portable_component(name)
        try:
            fd = os.open(name, flags | _O_NOFOLLOW | _O_CLOEXEC | O_BINARY | getattr(os, "O_NONBLOCK", 0),
                         dir_fd=self.fd)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise UnsafeStorage(exc.errno, f"{self.label}/{name} is a link; ForgeM does not follow it") from exc
            raise
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise UnsafeStorage(errno.EINVAL, f"{self.label}/{name} is not a regular file")
        return fd

    def read(self, name: str, limit: int) -> bytes:
        """The whole file, refusing one larger than ``limit`` bytes."""
        fd = self.open_regular(name)
        try:
            size = os.fstat(fd).st_size
            if size > limit:
                raise UnsafeStorage(errno.EFBIG, f"{self.label}/{name} is larger than {limit} bytes")
            chunks, left = [], size + 1
            while left > 0:
                chunk = os.read(fd, min(left, 1 << 20))
                if not chunk:
                    break
                chunks.append(chunk)
                left -= len(chunk)
            data = b"".join(chunks)
            if len(data) > limit:
                raise UnsafeStorage(errno.EFBIG, f"{self.label}/{name} grew past {limit} bytes while read")
            return data
        finally:
            os.close(fd)

    def write_atomic(self, name: str, data: bytes) -> None:
        """Write a temporary sibling, ``fsync`` it, replace ``name`` with it and ``fsync`` the folder."""
        temporary = f".{name}.{secrets.token_hex(4)}.tmp"
        fd = self.create(temporary)
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
            os.fsync(fd)
        except BaseException:
            os.close(fd)
            self.unlink(temporary, missing_ok=True)
            raise
        os.close(fd)
        try:
            os.replace(temporary, name, src_dir_fd=self.fd, dst_dir_fd=self.fd)
        except BaseException:
            self.unlink(temporary, missing_ok=True)
            raise
        self.fsync()

    # ------------------------------------------------------------ queries
    def names(self) -> list[str]:
        return sorted(os.listdir(self.fd))

    def lstat(self, name: str) -> os.stat_result:
        return os.stat(name, dir_fd=self.fd, follow_symlinks=False)

    def exists(self, name: str) -> bool:
        try:
            self.lstat(name)
        except FileNotFoundError:
            return False
        return True

    # ----------------------------------------------------------- removing
    def unlink(self, name: str, missing_ok: bool = False) -> None:
        """Remove a file or a link (a link is removed, its target never touched)."""
        try:
            os.unlink(name, dir_fd=self.fd)
        except FileNotFoundError:
            if not missing_ok:
                raise

    def rmdir(self, name: str) -> None:
        """Remove an *empty* sub-folder; a folder that still holds anything is left in place."""
        os.rmdir(name, dir_fd=self.fd)

    def fsync(self) -> None:
        try:
            os.fsync(self.fd)
        except OSError as exc:            # some filesystems refuse fsync on a directory
            if exc.errno not in (errno.EINVAL, errno.EBADF, errno.ENOTSUP):
                raise

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1

    def __enter__(self) -> "SafeDir":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()
