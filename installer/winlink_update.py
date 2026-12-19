"""Verify a signed K4-Winlink installer in memory before reading its app files."""
import ctypes as ct
import io
import os
import re
import zipfile
import zlib
import hashlib

VERSION = 'v0.1.3-beta'
PUBLIC_KEY = bytes.fromhex('845f961e8ea47e8549c0edbbb68c29b4cbc6bfee9a512ebf63b53365725c5911')
MAX_ZIP = 32 * 1024 * 1024
MAX_PROGRAM = 80 * 1024 * 1024

# The ordinary ZIP ends with an EOCD record and a fixed 192-byte comment.
# Sign DOMAIN + every byte through the padded version, including the final
# comment length field. Only the last 128 lowercase hex characters are omitted.
DOMAIN = b"K4-Winlink front USB update v1\0"
PREFIX = b"K4-Winlink Ed25519 v1 "
HEADER = 64
HEX = 128
COMMENT = HEADER + HEX
EOCD = b"PK\x05\x06"
BAD = "Unsigned or damaged update. Use the original K4-Winlink installer ZIP."
INCOMPATIBLE = "Incompatible K4-Winlink update. Use the boot USB installer."
UNAVAILABLE = "This K4 cannot verify updates. Use the boot USB installer."


def _order(version):
    match = re.fullmatch(r"v([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})(-beta)?", version)
    if not match or any(str(int(n)) != n for n in match.groups()[:3]):
        raise RuntimeError(INCOMPATIBLE)
    return tuple(map(int, match.groups()[:3])) + (match[4] is None,)


def _header(version):
    _order(version)
    return (PREFIX + version.encode("ascii")).ljust(HEADER, b" ")


def prepare(archive, version=VERSION):
    """Convert a comment-free installer to the exact bytes awaiting signature."""
    if (len(archive) + COMMENT > MAX_ZIP or archive[-22:-18] != EOCD
            or archive[-2:] != b"\0\0"):
        raise RuntimeError(BAD)
    return archive[:-2] + COMMENT.to_bytes(2, "little") + _header(version)


def _crypto():
    # Use the OpenSSL already loaded by the system Python. The K4 does not
    # need the openssl command-line tools, pip or an internet connection.
    for module in ("_hashlib", "_ssl"):
        try:
            path = __import__(module).__file__
            if os.name == "nt":  # Local developer builds with CPython 3.
                path = os.path.join(os.path.dirname(path), "libcrypto-3.dll")
            lib = ct.CDLL(path)
            lib.EVP_PKEY_new_raw_public_key
            return lib
        except (ImportError, AttributeError, OSError):
            continue
    raise RuntimeError(UNAVAILABLE)


def _authenticate(message, signature):
    if len(PUBLIC_KEY) != 32 or not any(PUBLIC_KEY):
        raise RuntimeError(UNAVAILABLE)
    lib = _crypto()
    ptr, buf, size, integer = ct.c_void_p, ct.c_char_p, ct.c_size_t, ct.c_int

    def bind(name, result, *args):
        func = getattr(lib, name)
        func.argtypes = args
        func.restype = result
        return func

    try:
        nid = bind("OBJ_sn2nid", integer, buf)(b"ED25519")
        new_key = bind("EVP_PKEY_new_raw_public_key", ptr, integer, ptr, buf, size)
        free_key = bind("EVP_PKEY_free", None, ptr)
        new_ctx = bind("EVP_MD_CTX_new", ptr)
        free_ctx = bind("EVP_MD_CTX_free", None, ptr)
        init = bind("EVP_DigestVerifyInit", integer, ptr, ptr, ptr, ptr, ptr)
        verify = bind("EVP_DigestVerify", integer, ptr, buf, size, buf, size)
    except AttributeError as error:
        raise RuntimeError(UNAVAILABLE) from error
    key = new_key(nid, None, PUBLIC_KEY, len(PUBLIC_KEY)) if nid else None
    if not key:
        raise RuntimeError(UNAVAILABLE)
    ctx = new_ctx()
    try:
        if not ctx or init(ctx, None, None, None, key) != 1:
            raise RuntimeError(UNAVAILABLE)
        if verify(ctx, signature, len(signature), message, len(message)) != 1:
            raise RuntimeError(BAD)
    finally:
        free_ctx(ctx)
        free_key(key)


def read_payload(raw):
    """The signed payload is data. Never execute a setup script from the USB."""
    import winlink_layout as layout
    files = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as payload:
        names = payload.namelist()
        if set(names) != layout.assets | {"SHA256SUMS"} or len(names) != len(set(names)):
            raise RuntimeError(INCOMPATIBLE)
        if sum(f.file_size for f in payload.infolist()) > MAX_PROGRAM:
            raise RuntimeError(INCOMPATIBLE)
        for f in payload.infolist():
            if (f.external_attr >> 16) & 0o170000 != 0o100000 or not 0 < f.file_size <= MAX_ZIP:
                raise RuntimeError(INCOMPATIBLE)
            files[f.filename] = payload.read(f)
    manifest = files.pop("SHA256SUMS")
    if manifest != layout.manifest(files) or files["20-pat.app"] != layout.ENTRY:
        raise RuntimeError(BAD)
    if re.findall(rb"^PUBLIC_KEY = (.*)$", files["winlink_update.py"], re.M) != [
            ("bytes.fromhex(" + repr(PUBLIC_KEY.hex()) + ")").encode("ascii")]:
        raise RuntimeError(INCOMPATIBLE)
    return files


def _payload(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        if len(names) > 32 or len(names) != len(set(names)):
            raise RuntimeError(BAD)
        info = z.getinfo("K4-Winlink/payload.zip")
        if not 0 < info.file_size <= MAX_ZIP or info.compress_type != zipfile.ZIP_STORED:
            raise RuntimeError(BAD)
        return read_payload(z.read(info))


def verify(data, current=VERSION):
    """Return the authenticated new version and files, or an operator-facing error."""
    if not isinstance(data, bytes) or not 22 + COMMENT <= len(data) <= MAX_ZIP:
        raise RuntimeError(BAD)
    end = data[-22 - COMMENT:]
    if (end[:4] != EOCD or int.from_bytes(end[20:22], "little") != COMMENT
            or not re.fullmatch(rb"[0-9a-f]{128}", end[-HEX:])):
        raise RuntimeError(BAD)
    _authenticate(DOMAIN + data[:-HEX], bytes.fromhex(end[-HEX:].decode("ascii")))
    try:
        header = end[22:-HEX]
        version = header[len(PREFIX):].rstrip(b" ").decode("ascii")
        if header != _header(version):
            raise RuntimeError(INCOMPATIBLE)
        if version == current:
            raise RuntimeError("K4-Winlink " + version + " is already installed.")
        if _order(version) < _order(current):
            raise RuntimeError("K4-Winlink " + version + " is older than the installed version.")
        files = _payload(data)
        # A future update must also report this version as the installed one.
        if re.findall(rb"^VERSION = (.*)$", files["winlink_update.py"], re.M) != [repr(version).encode("ascii")]:
            raise RuntimeError(INCOMPATIBLE)
    except (EOFError, KeyError, OSError, ValueError, zipfile.BadZipFile,
            zlib.error) as error:
        raise RuntimeError(BAD) from error
    return version, files

