"""Два уровня разделов. Структура принадлежит преподавателю или группе."""

import re
import uuid
from collections import Counter

from checker import db, job_store, jsonstore, memory_store, teams

ID_RE = re.compile('[0-9a-f]{32}')
NAME_MAX = 100


def _path():
    return job_store.STORE_PATH.with_name('sections.json')


def load(owner=None, *, team_ids=()) -> dict:
    """Raw storage. A login selects personal sections plus the requested groups."""
    if db.DB_ENABLED:
        return db.sections_load_all(owner, team_ids)
    rows = jsonstore.read_json(_path(), {})
    for row in rows.values():
        row.setdefault('team_id', '')
    if owner is None:
        return rows
    return {key: row for key, row in rows.items()
            if row['owner'] == owner or row['team_id'] in team_ids}


def label(catalog, section_id) -> str:
    row = catalog[section_id]
    parent = catalog.get(row['parent_id'])
    return f"{parent['name']} / {row['name']}" if parent else row['name']


def scope(catalog, section_id) -> set:
    """A course includes assignments. A single assignment has no children."""
    if section_id not in catalog:
        raise ValueError('Раздел не найден. Обновите список разделов.')
    return {section_id} | {key for key, row in catalog.items() if row['parent_id'] == section_id}


class Access:
    """One view of memberships and sections. Broader rights are opt-in for reads only."""

    def __init__(self, login, *, manage_groups=False, see_all=False):
        self.login = login
        self.see_all = see_all
        groups = teams.load_teams()
        self.memberships = {tid for tid, group in groups.items() if login in group['members']}
        self.groups = {tid: group for tid, group in groups.items()
                       if see_all or manage_groups or tid in self.memberships}
        self.catalog = load() if see_all else load(login, team_ids=self.groups)

    def label(self, sid):
        text = label(self.catalog, sid)
        tid = self.catalog[sid]['team_id']
        return f"{self.groups[tid]['name']} / {text}" if tid else text

    def options(self):
        def order(row):
            course = self.catalog[row['parent_id'] or row['section_id']]
            group = self.groups.get(row['team_id'], {})
            return (group.get('name', '').casefold(), row['team_id'], course['name'].casefold(),
                    bool(row['parent_id']), row['name'].casefold())

        return [dict(row, label=self.label(row['section_id']))
                for row in sorted(self.catalog.values(), key=order)]

    def archive(self, sid='', *, course=False):
        """Apply the same per-group grants to comparisons, the base and its exports.

        A colleague may share all their work via one group but only selected
        sections via another. Never reveal unrelated section names or IDs.
        """
        if sid:
            row = self.catalog.get(sid)
            if not row or (row['team_id'] and row['team_id'] not in self.memberships):
                raise ValueError('Раздел больше недоступен.')
            root = (row['parent_id'] or sid) if course else sid
            tid = row['team_id']
            owners = self.groups[tid]['members'] if tid else [self.login]
            return memory_store.load_store(owners, section_ids=scope(self.catalog, root))
        if self.see_all:
            return memory_store.load_store()
        full = {self.login}
        for tid in self.memberships:
            group = self.groups[tid]
            if group['sharing'] == 'all':
                full.update(group['members'])
        shared_ids = {key for key, row in self.catalog.items()
                      if row['team_id'] in self.memberships}
        store = memory_store.load_store(full, include_sections=shared_ids)
        visible = {}
        for key, entry in store.items():
            owner = entry.get('owner')
            key_id = entry.get('section_id')
            shared = (key_id in shared_ids
                      and owner in self.groups[self.catalog[key_id]['team_id']]['members'])
            if owner in full or shared:
                if owner != self.login and not shared:
                    entry.pop('section_id', None)
                visible[key] = entry
        return visible

    def counts(self, team_id):
        """Counts for the chosen tab. Jobs are personal even on a group course."""
        ids = {sid for sid, row in self.catalog.items() if row['team_id'] == team_id}
        if not ids:
            return {}, {}
        if db.DB_ENABLED:
            checks, prints = db.section_counts(ids, self.login)
        else:
            checks = Counter(j['section_id'] for j in job_store.load_all(self.login, section_ids=ids).values())
            prints = Counter(e['section_id'] for e in memory_store.load_store(section_ids=ids).values())
        for sid in ids:
            parent = self.catalog[sid]['parent_id']
            if parent:
                for counts in (checks, prints):
                    counts[parent] = counts.get(parent, 0) + counts.get(sid, 0)
        return checks, prints


def validate(catalog):
    """Проверяется и при правке, и при восстановлении из резервной копии."""
    seen = set()
    for key, row in catalog.items():
        name, owner, parent_id = row.get('name'), row.get('owner'), row.get('parent_id')
        tid = row.get('team_id', '')
        if not (ID_RE.fullmatch(key) and isinstance(owner, str) and isinstance(tid, str)
                and bool(owner) != bool(tid) and isinstance(parent_id, str)):
            raise ValueError('Некорректный идентификатор или владелец раздела.')
        if not (isinstance(name, str) and 0 < len(name) <= NAME_MAX
                and name == ' '.join(name.split()) and name.isprintable()):
            raise ValueError(f'Введите название раздела длиной от 1 до {NAME_MAX} символов.')
        if parent_id:
            parent = catalog.get(parent_id)
            if (not parent or parent.get('owner') != owner
                    or parent.get('team_id', '') != tid or parent.get('parent_id')):
                raise ValueError('Выберите раздел верхнего уровня в той же категории и группе.')
        identity = (owner, tid, parent_id, name.casefold())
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


def edit(access, name, parent_id='', section_id=None, team_id=''):
    """Caller holds jobs_lock from the catalog lookup through the write."""
    if not isinstance(name, str):
        raise ValueError('Введите название раздела.')
    if section_id:
        parent_id = access.catalog[section_id]['parent_id']
    else:
        section_id = uuid.uuid4().hex
    row = dict(section_id=section_id, name=' '.join(name.split()), team_id=team_id,
               owner='' if team_id else access.login, parent_id=parent_id)
    access.catalog[section_id] = row
    validate(access.catalog)
    save([row])
    return dict(row, label=access.label(section_id))


def delete(section_id):
    if db.DB_ENABLED:
        db.sections_delete(section_id)
    else:
        with jsonstore.lock:
            rows = load()
            del rows[section_id]
            jsonstore.write_json(_path(), rows)
