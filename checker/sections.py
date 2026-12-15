"""Личные разделы проверок. В разделе верхнего уровня можно завести задания."""

import re
import uuid

from checker import db, job_store, jsonstore

ID_RE = re.compile('[0-9a-f]{32}')
NAME_MAX = 100


def _path():
    return job_store.STORE_PATH.with_name('sections.json')


def load(owner=None) -> dict:
    if db.DB_ENABLED:
        return db.sections_load_all(owner)
    rows = jsonstore.read_json(_path(), {})
    if owner is None:
        return rows
    return {key: row for key, row in rows.items() if row['owner'] == owner}


def label(catalog, section_id) -> str:
    row = catalog[section_id]
    parent = catalog.get(row['parent_id'])
    return f"{parent['name']} / {row['name']}" if parent else row['name']


def options(catalog) -> list:
    """Дисциплины по алфавиту, сразу за каждой — её задания."""
    rows = [dict(row, label=label(catalog, key)) for key, row in catalog.items()]
    return sorted(rows, key=lambda row: (
        catalog[row['parent_id'] or row['section_id']]['name'].casefold(),
        bool(row['parent_id']), row['name'].casefold()))


def scope(catalog, section_id) -> set:
    """Один и тот же отбор для истории и поиска по архиву."""
    if section_id not in catalog:
        raise ValueError('Раздел не найден. Обновите список разделов.')
    return {section_id} | {key for key, row in catalog.items() if row['parent_id'] == section_id}


def validate(catalog):
    """Проверяется и при правке, и при восстановлении из резервной копии."""
    seen = set()
    for key, row in catalog.items():
        name, owner, parent_id = row.get('name'), row.get('owner'), row.get('parent_id')
        if not (ID_RE.fullmatch(key) and isinstance(owner, str) and owner
                and isinstance(parent_id, str)):
            raise ValueError('Некорректный идентификатор или владелец раздела.')
        if not (isinstance(name, str) and 0 < len(name) <= NAME_MAX
                and name == ' '.join(name.split()) and name.isprintable()):
            raise ValueError(f'Введите название раздела длиной от 1 до {NAME_MAX} символов.')
        if parent_id:
            parent = catalog.get(parent_id)
            if not parent or parent.get('owner') != owner or parent.get('parent_id'):
                raise ValueError('Выберите один из своих разделов верхнего уровня.')
        identity = (owner, parent_id, name.casefold())
        if identity in seen:
            raise ValueError('Раздел с таким названием уже есть на этом уровне.')
        seen.add(identity)


def save(records, *, replace=False):
    if db.DB_ENABLED:
        db.sections_save(records, replace=replace)
    else:
        with jsonstore.lock:
            rows = {} if replace else load()
            rows.update({row['section_id']: row for row in records})
            jsonstore.write_json(_path(), rows)


def edit(catalog, owner, name, parent_id='', section_id=None):
    """Caller holds jobs_lock from the catalog lookup through the write."""
    if not isinstance(name, str):
        raise ValueError('Введите название раздела.')
    if section_id:
        parent_id = catalog[section_id]['parent_id']
    else:
        section_id = uuid.uuid4().hex
    row = dict(section_id=section_id, name=' '.join(name.split()), owner=owner, parent_id=parent_id)
    catalog[section_id] = row
    validate(catalog)
    save([row])
    return dict(row, label=label(catalog, section_id))


def delete(section_id):
    if db.DB_ENABLED:
        db.sections_delete(section_id)
    else:
        with jsonstore.lock:
            rows = load()
            del rows[section_id]
            jsonstore.write_json(_path(), rows)
