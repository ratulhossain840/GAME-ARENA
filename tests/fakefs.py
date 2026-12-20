# tests/fakefs.py
"""A tiny in-memory stand-in for Firestore, only for tests (no network, no firebase_admin needed)."""
import copy
import sys
import types
from datetime import datetime, timezone

SERVER_TS = object()


class Increment:
    def __init__(self, n):
        self.n = n


class Snap:
    def __init__(self, ref, data):
        self.reference, self.id, self._d = ref, ref.id, data

    @property
    def exists(self):
        return self._d is not None

    def to_dict(self):
        return copy.deepcopy(self._d) if self._d is not None else None

    def get(self, field):
        return (self._d or {}).get(field)


class Ref:
    def __init__(self, fs, col, id_):
        self.fs, self.col, self.id = fs, col, id_

    def get(self, transaction=None):
        if transaction is not None and getattr(transaction, "wrote", False):
            raise AssertionError("Firestore transactions must do ALL reads before any write")
        return Snap(self, self.fs.data.get(self.col, {}).get(self.id))

    def _put(self, data, merge=False):
        col = self.fs.data.setdefault(self.col, {})
        old = col.get(self.id, {})
        data = {k: (datetime.now(timezone.utc) if v is SERVER_TS else
                    (old.get(k, 0) + v.n if isinstance(v, Increment) else v)) for k, v in data.items()}
        col[self.id] = {**col.get(self.id, {}), **data} if merge else copy.deepcopy(data)

    def set(self, data, merge=False):
        self._put(data, merge)

    def update(self, data):
        if self.id not in self.fs.data.get(self.col, {}):
            raise KeyError(f"update of missing doc {self.col}/{self.id}")
        self._put(data, merge=True)

    def delete(self):
        self.fs.data.get(self.col, {}).pop(self.id, None)


class Query:
    def __init__(self, fs, col, filters=(), order=None, lim=None, start=None):
        self.fs, self.col, self.filters, self.order, self.lim, self.start = fs, col, list(filters), order, lim, start

    def where(self, field, op=None, value=None, **kw):
        return Query(self.fs, self.col, self.filters + [(field, op, value)], self.order, self.lim, self.start)

    def order_by(self, field, direction="ASCENDING"):
        return Query(self.fs, self.col, self.filters, (field, str(direction).upper().startswith("DESC")), self.lim, self.start)

    def limit(self, n):
        return Query(self.fs, self.col, self.filters, self.order, n, self.start)

    def start_after(self, snap):
        return Query(self.fs, self.col, self.filters, self.order, self.lim, snap)

    def stream(self):
        ops = {"==": lambda a, b: a == b, ">": lambda a, b: a is not None and a > b, ">=": lambda a, b: a is not None and a >= b,
               "<": lambda a, b: a is not None and a < b, "<=": lambda a, b: a is not None and a <= b,
               "in": lambda a, b: a in b, "!=": lambda a, b: a != b}
        rows = [(i, d) for i, d in self.fs.data.get(self.col, {}).items()
                if all(ops[op](d.get(f), v) for f, op, v in self.filters)]
        if self.order:
            f, desc = self.order
            rows.sort(key=lambda r: (r[1].get(f) is None, r[1].get(f)), reverse=desc)
        if self.start is not None and self.order:
            ids = [i for i, _ in rows]
            rows = rows[ids.index(self.start.id) + 1:] if self.start.id in ids else rows
        if self.lim is not None:
            rows = rows[:self.lim]
        return [Snap(Ref(self.fs, self.col, i), d) for i, d in rows]

    def get(self):
        return self.stream()

    def count(self):
        n = len(self.stream())
        return types.SimpleNamespace(get=lambda: [[types.SimpleNamespace(value=n)]])


class Col(Query):
    def __init__(self, fs, col):
        super().__init__(fs, col)

    def document(self, id_=None):
        return Ref(self.fs, self.col, id_ or f"auto{len(self.fs.data.get(self.col, {})) + 1}")

    def add(self, data):
        r = self.document()
        r.set(data)
        return None, r


class Tx:
    def __init__(self, fs): self.fs = fs; self.wrote = False
    def set(self, ref, data, merge=False): self.wrote = True; ref.set(data, merge)
    def update(self, ref, data): self.wrote = True; ref.update(data)
    def delete(self, ref): self.wrote = True; ref.delete()


class Batch(Tx):
    def commit(self): pass


class FS:
    def __init__(self): self.data = {}
    def collection(self, name): return Col(self, name)
    def transaction(self): return Tx(self)
    def batch(self): return Batch(self)
    def get_all(self, refs): return [r.get() for r in refs]


def install(monkeypatch, T):
    """Replaces Firestore in app.db and firebase_admin with the fake; returns the FS."""
    fa = types.ModuleType("firebase_admin")
    fa.firestore = types.SimpleNamespace(SERVER_TIMESTAMP=SERVER_TS, Increment=Increment, transactional=lambda f: f, Query=types.SimpleNamespace(DESCENDING="DESCENDING"))
    monkeypatch.setitem(sys.modules, "firebase_admin", fa)
    fs, n = FS(), {}

    def seq(name):
        n[name] = n.get(name, 0) + 1
        return n[name]
    monkeypatch.setattr(T.db, "get_db", lambda: fs)
    monkeypatch.setattr(T.db, "next_sequence", seq)
    return fs
