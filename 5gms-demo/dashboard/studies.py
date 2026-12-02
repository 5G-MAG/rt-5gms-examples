# Rig measurements for the Studies section of the load page: stored studies of how a policy behaves under load. They are measurements of the rig, read only, not data of the Media AF.
# A studies folder holds one folder per study (the folder name is the id); a study folder has study.json (format 1: id, title, date, origin, rig, unit, notes, sets) and the CSV file
# of each set (set.file, a plain file name in the same folder):
#   shape "timeseries": condition,run,second,mbit_per_s[,note]
#   shape "phases":     condition,run,phase,mbit_per_s[,note]
# A row whose note starts with "measurement failed" is a flagged run (failed true); the view shows it and leaves it out of the means. Every other note (for example "repeat of run 5")
# is kept as text. A missing folder, a corrupt study.json or a corrupt CSV gives one line of error for that study or set; the other studies are still listed. Sizes are capped. The id is a
# folder directly under the studies folder (no path, not a symbolic link), and a set file stays inside its study folder.
# Same format and rules as events/studies.py of rt-media-application-provider, where the view was before it moved here.

import csv
import io
import json
import math
import os
import re

ID_PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$')
SHAPES = ('timeseries', 'phases')
FORMAT = 1
MAX_STUDIES = 200
MAX_JSON_BYTES = 200 * 1024
MAX_CSV_BYTES = 2 * 1024 * 1024
MAX_ROWS = 50000
MAX_SETS = 20
MAX_CONDITIONS = 20
MAX_LIST = 50
MAX_TEXT = 1000
FAILED_PREFIX = 'measurement failed'


class StudyError(Exception):
    """A problem with a study or a set, in one line; `status` is the HTTP status that the route gives it (404 not there, 400 an id that is not a folder name, 422 a file that cannot be used)."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def default_folder(rig_dir: str) -> str:
    """<rig folder>/studies."""
    return os.path.join(rig_dir, 'studies')


def valid_id(study_id) -> bool:
    return isinstance(study_id, str) and bool(ID_PATTERN.match(study_id)) and study_id not in ('.', '..')


def _real_root(folder: str) -> str:
    if not folder:
        raise StudyError('No studies folder set', 404)
    root = os.path.realpath(folder)
    if not os.path.isdir(root):
        raise StudyError('Studies folder not found', 404)
    return root


def study_dir(folder: str, study_id: str) -> str:
    """The real path of the folder of a study; the id is a folder name directly under the studies folder (StudyError: 'Invalid study id', 'Study not found')."""
    if not valid_id(study_id):
        raise StudyError('Invalid study id', 400)
    root = _real_root(folder)
    path = os.path.realpath(os.path.join(root, study_id))
    if path != os.path.join(root, study_id) or not os.path.isdir(path):
        raise StudyError('Study not found', 404)
    return path


def _read(path: str, limit: int, what: str) -> bytes:
    try:
        with open(path, 'rb') as fh:
            data = fh.read(limit + 1)
    except OSError:
        raise StudyError(f'{what} cannot be read')
    if len(data) > limit:
        raise StudyError(f'{what} is larger than {limit // 1024} KB')
    return data


def _text(value, limit: int = MAX_TEXT) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ''


def _strings(value) -> list:
    return [_text(v) for v in value[:MAX_LIST] if isinstance(v, str) and v.strip()] if isinstance(value, list) else []


def _load_manifest(directory: str) -> dict:
    path = os.path.realpath(os.path.join(directory, 'study.json'))
    if os.path.dirname(path) != directory or not os.path.isfile(path):
        raise StudyError('study.json not found')
    try:
        manifest = json.loads(_read(path, MAX_JSON_BYTES, 'study.json').decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        raise StudyError('study.json is not valid JSON')
    if not isinstance(manifest, dict):
        raise StudyError('study.json is not a JSON object')
    if manifest.get('format') != FORMAT:
        raise StudyError(f'study.json format {manifest.get("format")!r} is not supported (format {FORMAT})')
    if not isinstance(manifest.get('sets'), list):
        raise StudyError('study.json has no sets list')
    return manifest


def _number(text: str, line: int, name: str) -> float:
    try:
        value = float(text)
    except (TypeError, ValueError):
        raise StudyError(f'line {line}: {name} is not a number')
    if not math.isfinite(value):
        raise StudyError(f'line {line}: {name} is not a finite number')
    return value


def _whole(text: str, line: int, name: str) -> int:
    try:
        return int(text)
    except (TypeError, ValueError):
        raise StudyError(f'line {line}: {name} is not a whole number')


def parse_rows(content: str, shape: str, conditions: set, phases: list) -> list:
    """The rows of the CSV of a set: [{condition, run, second | phase, value, failed, note?}]. StudyError (one line) for a missing column, a value that is not a number, a condition or phase that
    the set does not declare, or more than MAX_ROWS rows."""
    axis = 'second' if shape == 'timeseries' else 'phase'
    required = ['condition', 'run', axis, 'mbit_per_s']
    reader = csv.DictReader(io.StringIO(content, newline=''))
    try:
        names = reader.fieldnames or []
    except csv.Error:
        raise StudyError('the CSV file is not readable')
    missing = [c for c in required if c not in names]
    if missing:
        raise StudyError(f'the CSV file has no column {", ".join(missing)}')
    rows = []
    try:
        for record in reader:
            line = reader.line_num
            if len(rows) >= MAX_ROWS:
                raise StudyError(f'more than {MAX_ROWS} rows')
            if any(v is None for v in record.values()) or None in record:
                raise StudyError(f'line {line}: wrong number of columns')
            condition = record['condition'].strip()
            if condition not in conditions:
                raise StudyError(f'line {line}: condition {condition[:40]!r} is not declared in the set')
            row = {'condition': condition, 'run': _whole(record['run'], line, 'run')}
            if shape == 'timeseries':
                row['second'] = _number(record['second'], line, 'second')
            else:
                phase = record['phase'].strip()
                if phase not in phases:
                    raise StudyError(f'line {line}: phase {phase[:40]!r} is not declared in the set')
                row['phase'] = phase
            row['value'] = _number(record['mbit_per_s'], line, 'mbit_per_s')
            note = _text(record.get('note'), 200)
            row['failed'] = note.lower().startswith(FAILED_PREFIX)
            if note:
                row['note'] = note
            rows.append(row)
    except csv.Error as e:
        raise StudyError(f'the CSV file is not readable ({str(e)[:60]})')
    return rows


def _set(directory: str, raw, with_rows: bool) -> dict:
    """One set of the manifest as the view takes it; a problem with its CSV is the line `error` of the set (rows empty), a set that is not valid at all is StudyError."""
    if not isinstance(raw, dict) or not _text(raw.get('id')) or raw.get('shape') not in SHAPES:
        raise StudyError('a set needs an id and a shape (timeseries or phases)')
    conditions = []
    for c in (raw.get('conditions') if isinstance(raw.get('conditions'), list) else [])[:MAX_CONDITIONS]:
        if isinstance(c, dict) and _text(c.get('id')):
            conditions.append({'id': _text(c['id'], 100), 'label': _text(c.get('label'), 200) or _text(c['id'], 100)})
    shape = raw['shape']
    phases = _strings(raw.get('phases')) if shape == 'phases' else []
    out = {'id': _text(raw['id'], 100), 'title': _text(raw.get('title'), 300) or _text(raw['id'], 100), 'shape': shape, 'xLabel': _text(raw.get('xLabel'), 100), 'conditions': conditions, 'phases': phases,
           'runsPerCondition': raw['runsPerCondition'] if isinstance(raw.get('runsPerCondition'), int) and not isinstance(raw.get('runsPerCondition'), bool) else None,
           'warmUpSeconds': raw['warmUpSeconds'] if shape == 'timeseries' and isinstance(raw.get('warmUpSeconds'), (int, float)) and not isinstance(raw.get('warmUpSeconds'), bool) and raw['warmUpSeconds'] > 0 else 0,
           'findings': _strings(raw.get('findings')), 'rows': [], 'error': None}
    if shape == 'phases' and not phases:
        out['error'] = 'the set has no phases'
        return out
    if not conditions:
        out['error'] = 'the set has no conditions'
        return out
    name = raw.get('file')
    if not isinstance(name, str) or not name or name != os.path.basename(name) or name.startswith('.') or '\x00' in name:
        out['error'] = 'the file of the set is not a plain file name'
        return out
    path = os.path.realpath(os.path.join(directory, name))
    if os.path.dirname(path) != directory or not os.path.isfile(path):
        out['error'] = f'{name[:60]} not found in the study folder'
        return out
    if not with_rows:
        return out
    try:
        out['rows'] = parse_rows(_read(path, MAX_CSV_BYTES, name[:60]).decode('utf-8-sig'), shape, {c['id'] for c in conditions}, phases)
    except UnicodeDecodeError:
        out['error'] = f'{name[:60]} is not UTF-8 text'
    except StudyError as e:
        out['error'] = f'{name[:60]}: {e}'
    return out


def load(folder: str, study_id: str) -> dict:
    """the manifest (id = the folder name) with the parsed rows of every set. StudyError for an invalid or unknown id and for a study.json that cannot be used."""
    directory = study_dir(folder, study_id)
    manifest = _load_manifest(directory)
    sets = []
    for raw in manifest['sets'][:MAX_SETS]:
        try:
            sets.append(_set(directory, raw, True))
        except StudyError as e:
            sets.append({'id': f'set-{len(sets) + 1}', 'title': 'Set', 'shape': 'timeseries', 'xLabel': '', 'conditions': [], 'phases': [], 'runsPerCondition': None, 'warmUpSeconds': 0, 'findings': [],
                         'rows': [], 'error': str(e)})
    rig = manifest.get('rig') if isinstance(manifest.get('rig'), dict) else {}
    return {'id': study_id, 'title': _text(manifest.get('title'), 300) or study_id, 'date': _text(manifest.get('date'), 40), 'origin': _text(manifest.get('origin')),
            'rig': {_text(k, 60): _text(v) for k, v in list(rig.items())[:MAX_LIST] if isinstance(v, (str, int, float))}, 'unit': _text(manifest.get('unit'), 20) or 'Mbit/s',
            'notes': _strings(manifest.get('notes')), 'sets': sets}


def listing(folder: str) -> dict:
    """{folder, error, studies: [{id, title, date, sets, error}]}. A missing folder is `error` with no studies; a study that cannot be read is listed with its one line of
    error and the others are still listed. A folder that is a symbolic link is not listed."""
    answer = {'folder': folder, 'error': None, 'studies': []}
    try:
        root = _real_root(folder)
        names = sorted(n for n in os.listdir(root) if valid_id(n))[:MAX_STUDIES]
    except StudyError as e:
        answer['error'] = str(e)
        return answer
    except OSError:
        answer['error'] = 'Studies folder cannot be read'
        return answer
    for name in names:
        path = os.path.realpath(os.path.join(root, name))
        if path != os.path.join(root, name) or not os.path.isdir(path):
            continue
        entry = {'id': name, 'title': name, 'date': '', 'sets': 0, 'error': None}
        try:
            manifest = _load_manifest(path)
            entry.update(title=_text(manifest.get('title'), 300) or name, date=_text(manifest.get('date'), 40), sets=min(len(manifest['sets']), MAX_SETS))
        except StudyError as e:
            entry['error'] = str(e)
        answer['studies'].append(entry)
    return answer
