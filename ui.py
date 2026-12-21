"""Publish the verified release at a versioned asset path on a running dashboard.
Run from project checkout. With no args only validate. Use apply for publication
or restore to revert the two links. Unrelated index content is preserved.
"""
import json
import subprocess
import sys

REV = 'd22340a00f5b8307d22743e42af01553e76f1a4e'
EXPECTED = {n:h[1] for n,h in json.loads('''{"contracts.js": ["8081bc89be9e4e114e90d703b0f5fcada251d5aae3544b3e4e8efab06f1831a1", "d4b170f2f8b12ca4a8db48ce87cc6c6f8da11f28bbfa13d6264eea2477439240"], "hermesGatewayAdapter.js": ["6a0db5b3a9d51c8bb6d47834d27cd17382f3241ddf6f5967d4f59166fc488579", "4ffabe166ed013d1cd2978f042b02ad539b5a8310da33305d49a4f3b831443ad"], "conversationService.js": ["a288f027fc0e149248ad80ce55470ef270eac76a172fe47844fcc20a358207af", "d8afeaa170fb49874b2cb3c799def06bac21817aa357c3153583d11715681cb6"], "friendlyChatView.js": ["da12f180f4f9f977e1fa42bc83718ee9c339879ea26b101e8555410012528b95", "3473ebac3b77bf6546e1f04abdb4d3c9a37bb4e1aefec6982ddd44d87575c82a"], "styles.css": ["cfcc18fe5c43782f47348d7acb9aeb5613511fd8235ffab6852d873361e35e59", "7a565aae7e19eacaf0f089a6ef7ed052f4894bc1c8a277dc10e02b29b35b5a37"]}''').items()}
EXPECTED['main.js'] = '0111eb75c460965b2e85c3f9cf2b38dcdb2b55c26b6b4be5cac100835a4f069e'
CODE = r'''
from pathlib import Path
import os, json, tempfile, sys, hashlib, shutil, stat

version, expected, action = json.load(sys.stdin)
root = Path('/opt/hermes/hermes_cli/web_dist')
ui = root / 'friendly-chat'
index = root / 'index.html'
release = ui / version
if ui.resolve(strict=True)!=ui or index.is_symlink() or release.is_symlink():
    raise SystemExit('Unexpected path')


def check(directory):
    for name, sha in expected.items():
        f = directory / name
        if f.is_symlink() or hashlib.sha256(f.read_bytes()).hexdigest()!=sha:
            raise SystemExit('Different file: '+name)


def patched(html, old, new):
    for name in [b'main.js',b'styles.css']:
        if html.count(old+name)!=1:
            raise SystemExit('Unexpected link '+name.decode())
        html = html.replace(old+name,new+name)
    return html


check(ui)
if release.exists():
    check(release)
html = index.read_bytes()
base = b'/friendly-chat/'
target = base + version.encode() + b'/'
if action=='restore':
    base, target = target, base
updated = patched(html,base,target)
if not action:
    print('Verified assets and both links. No changes.')
    sys.exit()
if action=='apply' and not release.exists():
    with tempfile.TemporaryDirectory(dir=ui) as temp:
        staging = Path(temp)/version
        staging.mkdir()
        staging.chmod(0o755)
        for name in expected:
            shutil.copyfile(ui/name, staging/name)
            (staging/name).chmod(0o644)
        check(staging)
        staging.rename(release)
if action=='apply':
    check(release)
info = index.stat()
def write(data):
    fd, filename = tempfile.mkstemp(dir=root)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data)
            f.flush()
            os.fchown(fd,info.st_uid,info.st_gid)
            os.fchmod(fd,stat.S_IMODE(info.st_mode)&0o777)
            os.fsync(fd)
        os.replace(filename,index)
    finally:
        Path(filename).unlink(missing_ok=True)

if index.read_bytes()!=html:
    raise SystemExit('Concurrent change')
write(updated)
if index.read_bytes()!=updated:
    write(html)
    raise SystemExit('Restored original links')
print('Verified two links:',target.decode())
'''

def run(action):
    subprocess.run(['docker','exec','-i','--user','0','hermes-app-1','python3','-I','-c',CODE],
                   input=json.dumps([REV[:12],EXPECTED,action]).encode(),check=True)

if __name__=='__main__':
    if sys.argv[1:] not in ([],['apply'],['restore']):
        raise SystemExit('expected no arguments, apply or restore')
    run(sys.argv[1] if len(sys.argv)==2 else '')
