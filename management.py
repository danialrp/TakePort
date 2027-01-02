"""Private Mac preferences, safe relative naming and confirmed content matches."""
import hashlib
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

DEFAULTS = dict(version=1, limit=0, count=-1, paused=False, priority='',
                folders='{app}', filename='{name}', project='Project', reuse=False)
TOKEN = re.compile(r'\{(app|date|project|take|name)\}')


def component(text):
    if (not text or text.startswith('.') or text.strip() != text or len(text.encode()) > 255
            or any(c in '/\\:' or ord(c) < 32 or ord(c) == 127 for c in text)):
        raise ValueError('Unsafe import name')
    return text


def validate(value):
    if not isinstance(value, dict) or set(value) - DEFAULTS.keys():
        raise ValueError('Unknown preferences')
    result = DEFAULTS | value
    if (any(type(result[k]) is not type(v) for k,v in DEFAULTS.items()) or result['version'] != 1
            or result['limit'] not in (0,10,25,50,100) or not -1 <= result['count'] <= 999
            or not re.fullmatch(r'(?:[a-f0-9]{64})?',result['priority'])):
        raise ValueError('Invalid preferences')
    component(result['project'])
    if '{' in result['project'] or '}' in result['project']:
        raise ValueError('Invalid project name')
    parts = result['folders'].split('/') if result['folders'] else []
    if len(parts) > 5:
        raise ValueError('Too many nested folders')
    for template in [*parts,result['filename']]:
        plain = TOKEN.sub('x',template)
        if '{' in plain or '}' in plain:
            raise ValueError('Unknown template token')
        component(plain)
    return result


def settings(state):
    try:
        return validate(json.loads((state/'management.json').read_text()))
    except FileNotFoundError:
        return DEFAULTS.copy()


def location(root, options, app, original, birth, number):
    parts = options['folders'].split('/') if options['folders'] else []
    fields = dict(app=app, date=datetime.fromtimestamp(birth).strftime('%Y-%m-%d'),
                  project=options['project'], name=Path(original).stem, take=f'{number:03d}')
    def render(template):
        return TOKEN.sub(lambda match: fields[match[1]],template)
    name = render(options['filename']) + Path(original).suffix
    # Keep the original legal camera filename intact in default mode.
    if options['filename'] == '{name}':
        if not original or original.startswith('.') or '/' in original or '\0' in original:
            raise ValueError('Invalid camera filename')
        name = original
    else:
        component(name)
    folder = root
    for template in parts:
        folder = folder / component(render(template))
        folder.mkdir(exist_ok=True)
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError('Unsafe import folder')
    return folder, name


def verified_copy(db, size, digest, checksum):
    rows = db.execute('''SELECT d.path FROM imports i JOIN destinations d USING(source)
                         WHERE i.bytes=? AND i.sha256=? ORDER BY i.imported DESC''',(size,digest))
    for (name,) in rows:
        path = Path(name)
        try:
            if (path.is_absolute() and not path.is_symlink() and path.is_file()
                    and path.stat().st_size == size and checksum(path) == digest):
                return path
        except OSError:
            continue
    return None


class Receipts:
    """Only matching successful iPhone acknowledgements count toward deduplication."""
    def __init__(self, base):
        self.base = base

    def connection(self):
        db = sqlite3.connect(self.base/'state/sent.sqlite')
        db.execute('''CREATE TABLE IF NOT EXISTS sends (
            job TEXT PRIMARY KEY, destination TEXT, digest TEXT, saved INTEGER)''')
        return db

    def prepare(self, job, digest):
        destination = json.loads((self.base/'device.json').read_text())['serial']
        if not destination:
            raise ValueError('Missing destination')
        scope = hashlib.sha256(destination.encode()).hexdigest()
        db = self.connection()
        try:
            with db:
                duplicate = db.execute('SELECT 1 FROM sends WHERE destination=? AND digest=? AND saved=1 LIMIT 1',
                                       (scope,digest)).fetchone()
                if duplicate and job.get('allowDuplicate') is not True:
                    return False
                db.execute('INSERT OR REPLACE INTO sends VALUES(?,?,?,0)',(job['id'],scope,digest))
                return True
        finally:
            db.close()

    def confirm(self, key):
        db = self.connection()
        try:
            with db:
                db.execute('UPDATE sends SET saved=1 WHERE job=?',(key,))
        finally:
            db.close()
