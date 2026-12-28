"""Resolve one member per host without inferring a host from roster order."""
import json

HOSTS = ('Dots', 'Codex', 'Gemini', 'Antigravity')
HOST_FILE = '00_成员宿主.json'
QUOTA_SOURCES = {'Codex': 'codex-app-server', 'Antigravity': 'antigravity-cli'}


def default_hosts(names):
    return {host: host for host in HOSTS if host in names}


def validate_hosts(bindings, names):
    if not isinstance(bindings, dict) or any(
        host not in HOSTS or not isinstance(name, str) or name not in names
        for host, name in bindings.items()
    ):
        raise ValueError('宿主映射必须使用四种宿主名称及已登记的成员名')
    if len(set(bindings.values())) != len(bindings):
        raise ValueError('同一成员只能绑定一个宿主')
    return bindings


def load_hosts(root, names, issues):
    path = root / HOST_FILE
    try:
        if path.is_symlink():
            raise ValueError('宿主映射不可为符号链接')
        return validate_hosts(json.loads(path.read_text('utf-8-sig')), names)
    except FileNotFoundError:
        return default_hosts(names)
    except (OSError, ValueError) as error:
        issues.append(f'{HOST_FILE} 无法读取或核验（{error}）')
        return {}


def host_for(doc, name):
    return next((host for host, member in doc.get('host_members', {}).items() if member == name), '')
