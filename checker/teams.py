"""Groups share sections, or all member fingerprints for legacy groups.

Job ownership and access to HTML reports are independent of membership.
The catalog and archive enforce the group policy in checker.sections.
"""
import uuid
from datetime import datetime
from pathlib import Path

from checker import db, jsonstore

STORE_PATH = Path(__file__).parent.parent / 'memory' / 'teams.json'
_lock = jsonstore.lock

NAME_MAX = 80


def _read_all() -> dict:
    return jsonstore.read_json(STORE_PATH, {})


def load_teams() -> dict:
    """Load groups and keep the original sharing policy for pre-section records."""
    if db.DB_ENABLED:
        return db.teams_load_all()
    groups = _read_all()
    for group in groups.values():
        group.setdefault('sharing', 'all')
        group.setdefault('managers', [])
    return groups


def get_team(team_id: str):
    if not team_id:
        return None
    return load_teams().get(team_id)


def save_team(team: dict) -> None:
    if db.DB_ENABLED:
        db.teams_save(team)
        return
    with _lock:
        teams = _read_all()
        teams[team['team_id']] = team
        jsonstore.write_json(STORE_PATH, teams)


def delete_team(team_id: str) -> bool:
    if db.DB_ENABLED:
        return db.teams_delete(team_id)
    with _lock:
        teams = _read_all()
        if team_id not in teams:
            return False
        del teams[team_id]
        jsonstore.write_json(STORE_PATH, teams)
    return True


def create_team(name: str, members=(), *, sharing='sections', managers=()) -> dict:
    if sharing not in ('sections', 'all'):
        raise ValueError('Неизвестный режим обмена отпечатками.')
    members = _clean_members(members)
    team = {
        'team_id':    uuid.uuid4().hex[:12],
        'name':       name.strip()[:NAME_MAX],
        'members':    members,
        'sharing':    sharing,
        'managers':   [m for m in _clean_members(managers) if m in members],
        'created_at': datetime.now().strftime('%d.%m.%Y %H:%M'),
    }
    save_team(team)
    return team


def drop_member(login: str) -> int:
    """Убрать логин из всех групп. Возвращает число затронутых групп.

    Нужно удалению учётной записи: логин без записи оставлял бы в составе
    строку, которую нельзя ни открыть, ни убрать иначе как правкой хранилища,
    а после заведения тёзки с тем же логином она молча вернула бы человеку
    доступ к чужой базе.
    """
    touched = 0
    for team in load_teams().values():
        if login in (team.get('members') or []):
            team['members'] = [m for m in team['members'] if m != login]
            team['managers'] = [m for m in team['managers'] if m != login]
            save_team(team)
            touched += 1
    return touched


def _clean_members(members) -> list:
    """Логины без повторов, в исходном порядке."""
    seen, out = set(), []
    for login in members or []:
        login = (login or '').strip()
        if login and login not in seen:
            seen.add(login)
            out.append(login)
    return out


# Кто кого видит

def teams_of(login: str) -> list:
    """Группы, в которых состоит учётная запись, по алфавиту."""
    if not login:
        return []
    mine = [t for t in load_teams().values() if login in (t.get('members') or [])]
    return sorted(mine, key=lambda t: t.get('name', ''))


def visible_owners(login: str) -> list:
    """Potential owners only. Access to individual records depends on their section."""
    owners = {login}
    for team in teams_of(login):
        owners.update(team.get('members') or [])
    return sorted(owners)


def colleagues(login: str) -> list:
    """Соучастники по группам, без самого логина."""
    return [o for o in visible_owners(login) if o != login]
