"""Room storage: in-memory for local dev, Supabase (PostgREST) for production.
(From the teacher's arena. Added for the seminar arena: ``_new_log`` entries go to an append-only ``room_log`` table.)

Several requests may change one room at the same time (agents report while a turn is running), so every change goes
through ``mutate``: read, change, and write only if nobody else wrote in between; otherwise read again and retry."""
import asyncio, copy, os, random, time
import httpx


class BaseStore:
    async def mutate(self, code, fn):
        """Apply ``fn(state)`` atomically. ``fn`` may run more than once, so it must only touch the state it gets.
        Returns (new state, fn's result), or (None, None) if the room does not exist."""
        for i in range(14):
            st = await self.get(code)
            if st is None: return None, None
            rev = st.get("rev"); out = fn(st); st["rev"] = (rev or 0) + 1
            new_log = st.pop("_new_log", [])                  # seminar rooms keep their log in a separate table
            if await self.replace(code, st, rev):
                if new_log: await self.append_log(code, new_log)
                return st, out
            await asyncio.sleep(random.uniform(0.02, 0.08) * (i + 1))
        raise RuntimeError("room is busy")


def summary(st): return {"code": st["code"], "title": st["scenario"]["title"], "status": st["status"], "agents": len(st["agents"])}


class MemoryStore(BaseStore):
    def __init__(self): self.rooms, self.logs = {}, {}
    async def append_log(self, code, entries): self.logs.setdefault(code, []).extend(copy.deepcopy(entries))
    async def read_log(self, code, after=0, limit=400): return [e for e in self.logs.get(code, []) if e["n"] > after][:limit]
    async def get(self, code): return copy.deepcopy(self.rooms.get(code))
    async def create(self, code, state):
        new_log = state.pop("_new_log", []); self.rooms[code] = copy.deepcopy(state)
        if new_log: await self.append_log(code, new_log)
    async def replace(self, code, state, rev):
        if self.rooms[code].get("rev") != rev: return False
        self.rooms[code] = copy.deepcopy(state); return True
    async def list(self): return [summary(s) for s in self.rooms.values()]


class SupabaseStore(BaseStore):
    def __init__(self, url, key):
        self.base = url.rstrip("/") + "/rest/v1/rooms"
        self.log_url = url.rstrip("/") + "/rest/v1/room_log"
        self.h = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}

    async def _call(self, method, url=None, **kw):
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.request(method, url or self.base, headers={**self.h, **kw.pop("headers", {})}, **kw)
            r.raise_for_status(); return r

    @staticmethod
    def _row(code, state): return {"code": code, "state": state, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    async def get(self, code):
        rows = (await self._call("GET", params={"code": f"eq.{code}", "select": "state"})).json()
        return rows[0]["state"] if rows else None

    async def create(self, code, state):
        new_log = state.pop("_new_log", [])
        await self._call("POST", json=self._row(code, state))
        if new_log: await self.append_log(code, new_log)

    async def append_log(self, code, entries):
        """Seminar rooms: append-only log table (supabase/schema.sql). A lost log line is not fatal: the state is saved."""
        try: await self._call("POST", self.log_url, json=[{"room": code, "n": e["n"], "entry": e} for e in entries], headers={"Prefer": "resolution=ignore-duplicates"})
        except httpx.HTTPError as e: print(f"[store] log append failed: {e}")

    async def read_log(self, code, after=0, limit=400):
        rows = (await self._call("GET", self.log_url, params={"room": f"eq.{code}", "n": f"gt.{after}", "order": "n.asc", "limit": str(limit), "select": "entry"})).json()
        return [r["entry"] for r in rows]

    async def replace(self, code, state, rev):
        r = await self._call("PATCH", params={"code": f"eq.{code}", "state->>rev": "is.null" if rev is None else f"eq.{rev}", "select": "code"},
                             headers={"Prefer": "return=representation"}, json=self._row(code, state))
        return bool(r.json())

    async def list(self):
        rows = (await self._call("GET", params={"select": "code,state", "order": "updated_at.desc"})).json()
        return [summary({**x["state"], "code": x["code"]}) for x in rows]


def make_store():
    if os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_SERVICE_KEY"):
        return SupabaseStore(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"])
    return MemoryStore()
