"""Static contest configuration (contest.json).

Every contest the judge knows is a directory CONTESTS_DIR/<id>/ (the
repository's contests/ directory, mounted read-only) holding contest.json,
problems.pdf and the judge data in data/<label>/ (problems.pdf and data/ are
fetched by `./icpc fetch`).  The special judges are compiled at start-up into
CHECKER_DIR/<id>/<label> (see checkers.py).  The server runs one contest at a
time (see server.py).
"""
import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

CONTESTS_DIR = os.environ.get('CONTESTS_DIR', '/srv/judge/contests')
CHECKER_DIR = os.environ.get('JUDGE_CHECKER_DIR', '/var/lib/judge/checkers')
DEFAULT_CONTEST = os.environ.get('DEFAULT_CONTEST', 'rehearsal')


@dataclass
class Language:
    id: str
    name: str
    extensions: List[str]
    entry_point_required: bool


@dataclass
class Problem:
    label: str
    name: str
    time_limit: float
    samples: int
    page: int
    color: str
    validator: dict
    ordinal: int = 0
    data_dir: str = ''          # directory with the test cases (*.in / *.ans)
    checker: str = ''           # compiled output checker / interactor, if any

    @property
    def id(self) -> str:
        return self.label

    @property
    def interactive(self) -> bool:
        return self.validator.get('type') == 'interactive'


@dataclass
class Contest:
    id: str
    shortname: str
    name: str
    duration: int                # seconds
    penalty_minutes: int
    judge_after_end: bool
    team: dict
    memory_bytes: int
    output_bytes: int
    compile_seconds: int
    source_bytes: int
    processes: int
    languages: List[Language]
    problems: List[Problem]
    dir: str = ''               # directory of contest.json (and problems.pdf)
    brand: str = ''             # short title for the top bar of the web pages
    brand_sub: str = ''
    notice: str = ''            # shown on the team page
    sample_zips_in_home: bool = False   # also put samples-<label>.zip in the team's home
    credits: str = ''           # where the problems come from (shown on the web pages)
    _prob_by_key: Dict[str, Problem] = field(default_factory=dict, repr=False)

    @classmethod
    def load(cls, path: str) -> 'Contest':
        with open(path, encoding='utf-8') as f:
            raw = json.load(f)
        limits = raw.get('limits', {})
        cid = raw['id']
        data_root = os.path.join(os.path.dirname(os.path.abspath(path)), 'data')
        problems = [
            Problem(label=p['label'], name=p['name'], time_limit=float(p['time_limit']),
                    samples=int(p.get('samples', 0)), page=int(p.get('page', 1)),
                    color=p.get('color', '#888888'), validator=p.get('validator', {'type': 'default'}),
                    ordinal=i, data_dir=os.path.join(data_root, p['label']),
                    checker=os.path.join(CHECKER_DIR, cid, p['label']))
            for i, p in enumerate(raw['problems'])
        ]
        c = cls(
            id=raw['id'], shortname=raw.get('shortname', raw['id']), name=raw['name'],
            duration=int(raw.get('duration_minutes', 300)) * 60,
            penalty_minutes=int(raw.get('penalty_minutes', 20)),
            judge_after_end=bool(raw.get('judge_after_end', True)),
            team=raw.get('team', {'id': 'team', 'name': 'team', 'login': 'team', 'password': 'team'}),
            memory_bytes=int(limits.get('memory_mb', 2048)) * 1024 * 1024,
            output_bytes=int(limits.get('output_mb', 8)) * 1024 * 1024,
            compile_seconds=int(limits.get('compile_seconds', 30)),
            source_bytes=int(limits.get('source_kb', 256)) * 1024,
            processes=int(limits.get('processes', 64)),
            languages=[Language(id=l['id'], name=l['name'], extensions=list(l['extensions']),
                                entry_point_required=bool(l.get('entry_point_required', False)))
                       for l in raw['languages']],
            problems=problems,
            dir=os.path.dirname(os.path.abspath(path)),
            brand=raw.get('brand', raw['name']),
            brand_sub=raw.get('brand_sub', ''),
            notice=raw.get('notice', ''),
            sample_zips_in_home=bool(raw.get('sample_zips_in_home', False)),
            credits=raw.get('credits', ''),
        )
        c._prob_by_key = {p.label.lower(): p for p in problems}
        return c

    @property
    def problems_pdf(self) -> str:
        return os.path.join(self.dir, 'problems.pdf')

    @property
    def data_root(self) -> str:
        return os.path.join(self.dir, 'data')

    def missing(self) -> List[str]:
        """What `./icpc fetch` still has to provide ([] when ready)."""
        out = []
        if not os.path.isfile(self.problems_pdf):
            out.append('problems.pdf')
        for p in self.problems:
            try:
                if not any(f.endswith('.in') for f in os.listdir(p.data_dir)):
                    raise FileNotFoundError
            except OSError:
                out.append(f'data/{p.label}')
        return out

    def problem(self, key: Optional[str]) -> Optional[Problem]:
        if not key:
            return None
        return self._prob_by_key.get(str(key).lower())

    def language(self, key: Optional[str]) -> Optional[Language]:
        if not key:
            return None
        key = str(key).lower()
        for lang in self.languages:
            if lang.id.lower() == key or key in (e.lower() for e in lang.extensions):
                return lang
        return None


def available() -> Dict[str, str]:
    """{contest id: path of its contest.json} for the installed contests."""
    found = {}
    if os.path.isdir(CONTESTS_DIR):
        for cid in sorted(os.listdir(CONTESTS_DIR)):
            path = os.path.join(CONTESTS_DIR, cid, 'contest.json')
            if os.path.isfile(path):
                found[cid] = path
    return found
