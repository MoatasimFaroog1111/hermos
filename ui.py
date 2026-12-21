"""Check or apply the static Friendly Chat files from PR 70.
Run from the project checkout with python3 -I. No service restart.
Use 'apply' to install, or 'restore /var/backups/... ' to roll back.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

REV = 'd22340a00f5b8307d22743e42af01553e76f1a4e'
SOURCE = Path("web/public/friendly-chat")
STATIC = Path("/opt/hermes/hermes_cli/web_dist/friendly-chat")
CONTAINER = "hermes-app-1"
MAIN = "0111eb75c460965b2e85c3f9cf2b38dcdb2b55c26b6b4be5cac100835a4f069e"
HASHES = {
    "contracts.js": [
        "8081bc89be9e4e114e90d703b0f5fcada251d5aae3544b3e4e8efab06f1831a1",
        "d4b170f2f8b12ca4a8db48ce87cc6c6f8da11f28bbfa13d6264eea2477439240"
    ],
    "hermesGatewayAdapter.js": [
        "6a0db5b3a9d51c8bb6d47834d27cd17382f3241ddf6f5967d4f59166fc488579",
        "4ffabe166ed013d1cd2978f042b02ad539b5a8310da33305d49a4f3b831443ad"
    ],
    "conversationService.js": [
        "a288f027fc0e149248ad80ce55470ef270eac76a172fe47844fcc20a358207af",
        "d8afeaa170fb49874b2cb3c799def06bac21817aa357c3153583d11715681cb6"
    ],
    "friendlyChatView.js": [
        "da12f180f4f9f977e1fa42bc83718ee9c339879ea26b101e8555410012528b95",
        "3473ebac3b77bf6546e1f04abdb4d3c9a37bb4e1aefec6982ddd44d87575c82a"
    ],
    "styles.css": [
        "cfcc18fe5c43782f47348d7acb9aeb5613511fd8235ffab6852d873361e35e59",
        "7a565aae7e19eacaf0f089a6ef7ed052f4894bc1c8a277dc10e02b29b35b5a37"
    ]
}

# Use the same verification and replacement logic for the checkout and web_dist.
WORKER = r'''
import base64, hashlib, json, os, stat, tempfile
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(folder, names):
    if folder.resolve(strict=True) != folder.absolute():
        raise RuntimeError("unexpected path: " + str(folder))
    result = {}
    for name in names:
        path = folder / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 250000:
            raise RuntimeError("unexpected file: " + str(path))
        result[name] = path.read_bytes()
    return result


def replace(path, data):
    info = path.stat()
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fchown(fd, info.st_uid, info.st_gid)
            os.fchmod(fd, stat.S_IMODE(info.st_mode) & 0o777)
            os.fsync(fd)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def process(folder, names, before, payload):
    original = read(folder, names)
    if payload:
        if before != {n: digest(b) for n, b in original.items()}:
            raise RuntimeError("files changed during deploy")
        changed = []
        try:
            for name, data in payload.items():
                if data == original[name]:
                    continue
                path = folder / name
                if path.is_symlink() or path.read_bytes() != original[name]:
                    raise RuntimeError("concurrent edit: " + name)
                replace(path, data)
                changed.append(name)
                if path.read_bytes() != data:
                    raise RuntimeError("write verification failed: " + name)
        except BaseException:
            for name in reversed(changed):
                replace(folder / name, original[name])
            raise
    return read(folder, names)
'''
exec(WORKER)
BRIDGE = WORKER + r'''
import sys
folder, names, before, payload = json.load(sys.stdin)
files = process(Path(folder), names, before, {n: base64.b64decode(b) for n,b in payload.items()})
print(json.dumps({n: base64.b64encode(b).decode() for n,b in files.items()}))
'''
NAMES = [*HASHES, 'main.js']


def hashes(files):
    return {n: digest(b) for n, b in files.items()}


def access(target, old=None, data=None):
    before = hashes(old or {})
    if target == 'source':
        return process(SOURCE, NAMES, before, data)
    encoded = {n: base64.b64encode(b).decode() for n,b in (data or {}).items()}
    raw = subprocess.check_output(
        ['docker', 'exec', '-i', '--user', '0', CONTAINER, 'python3', '-I', '-c', BRIDGE],
        input=json.dumps([str(STATIC), NAMES, before, encoded]).encode())
    return {n: base64.b64decode(b) for n,b in json.loads(raw).items()}


def main(args):
    if args not in ([], ['apply']) and not (len(args)==2 and args[0]=='restore'):
        raise SystemExit('expected no arguments, apply or restore <backup>')
    desired = {n: subprocess.check_output(['git','show',f'{REV}:{SOURCE}/{n}']) for n in NAMES}
    if hashes(desired) != {**{n:h[1] for n,h in HASHES.items()},'main.js':MAIN}:
        raise SystemExit('Unexpected release')
    current = {}
    mismatch = False
    for target in ('source', 'runtime'):
        print(target, flush=True)
        current[target] = access(target)
        for name, sha in hashes(current[target]).items():
            status = 'merged' if sha==digest(desired[name]) else 'base' if sha==HASHES.get(name,[''])[0] else 'unknown'
            mismatch |= status=='unknown'
            print(name, status, sha[:14], len(current[target][name]))
    if mismatch:
        raise SystemExit('STOP: local differences, no files changed')
    if not args:
        print('Validated. No files changed.')
        return
    if args[0]=='restore':
        backup = Path(args[1]).resolve(strict=True)
        if backup.parent != Path('/var/backups') or not backup.name.startswith('friendly-chat-'):
            raise SystemExit('Invalid backup path')
        planned = {t:read(backup/t, NAMES) for t in current}
        for files in planned.values():
            if any(h not in HASHES.get(n,[MAIN]) for n,h in hashes(files).items()):
                raise SystemExit('Unexpected backup')
    else:
        planned = {t:desired for t in current}
    if planned==current:
        print('Already up to date')
        return
    backup = Path(tempfile.mkdtemp(prefix='friendly-chat-',dir='/var/backups'))
    print('Backup:', backup, flush=True)
    for t,files in current.items():
        (backup/t).mkdir()
        for n,b in files.items():
            (backup/t/n).write_bytes(b)
        if read(backup/t,NAMES)!=files:
            raise RuntimeError('Backup failed')
    try:
        for t in current:
            if access(t)==planned[t]:
                continue
            if access(t,current[t],planned[t])!=planned[t]:
                raise RuntimeError('Install failed: '+t)
        if any(access(t)!=planned[t] for t in current):
            raise RuntimeError('Final verification failed')
    except BaseException:
        for t in reversed(current):
            if access(t)==planned[t] and planned[t]!=current[t]:
                access(t,planned[t],current[t])
        raise
    print('Verified source + runtime', REV[:10] if args[0]=='apply' else 'restored')


if __name__ == '__main__':
    main(sys.argv[1:])
