import httpx

MISS_TTL = 86400


class KeyServiceDown(Exception):
    pass


class Keys:
    """Key of a track: a manual correction if there is one, otherwise ReccoBeats."""

    def __init__(self, store, http, clock):
        self._store, self._http, self._clock = store, http, clock

    async def get(self, track_id):
        manual = self._store.get(f"manual:{track_id}")
        try:
            auto = await self._auto(track_id)
        except KeyServiceDown:
            if not manual:
                raise
            auto = {"tempo": None}
        if manual:
            return {**manual, "tempo": auto["tempo"], "source": "manual"}
        return {**auto, "source": "reccobeats"}

    def set_manual(self, track_id, tonic, mode):
        self._store.set(f"manual:{track_id}", {"tonic": tonic, "mode": mode})

    def clear_manual(self, track_id):
        self._store.delete(f"manual:{track_id}")

    async def _auto(self, track_id):
        cached = self._store.get(f"auto:{track_id}")
        if cached and (cached["key"]["tonic"] is not None or self._clock() - cached["at"] < MISS_TTL):
            return cached["key"]
        try:
            r = await self._http.get("https://api.reccobeats.com/v1/audio-features", params={"ids": track_id})
            r.raise_for_status()
            found = r.json()["content"]
        except (httpx.HTTPError, ValueError, KeyError) as e:
            raise KeyServiceDown from e
        f = found[0] if found else {}
        known = f.get("key") in range(12) and f.get("mode") in (0, 1)
        key = {
            "tonic": f["key"] if known else None,
            "mode": ("minor", "major")[f["mode"]] if known else None,
            "tempo": f.get("tempo"),
        }
        self._store.set(f"auto:{track_id}", {"key": key, "at": self._clock()})
        return key
