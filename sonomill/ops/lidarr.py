r"""Hand albums and artists to Lidarr (roadmap item 54, step 1, 18 Dec 2026).

For people who already run Lidarr: instead of Sonomill downloading an album itself, it asks Lidarr to get it. This
step is the connection and a command line; step 2 lets the request queue and followed artists (item 53) use it, behind
a switch in Settings.

Settings > Services & keys:
  * "Lidarr address": where Lidarr answers, for example http://localhost:8686 or http://192.168.1.20:8686
  * "Lidarr API key": Lidarr > Settings > General > Security > API Key
Both stay on this server; the key goes only to that address, in the X-Api-Key header Lidarr asks for.

Albums and artists are named by their MusicBrainz ids, the same ids Lidarr uses. New artists go into Lidarr's first
root folder with that folder's default quality and metadata profiles, unless --root names another.

    python -m sonomill.ops.lidarr status                         is Lidarr reachable, which version, which root folders
    python -m sonomill.ops.lidarr add-artist <artist mbid> [--all] [--search]
                                                                 add an artist; by default only future albums are
                                                                 wanted (--all: every album), nothing searched now
    python -m sonomill.ops.lidarr request-album <release-group mbid>
                                                                 want one album and search for it now (adds its
                                                                 artist with no other albums wanted when needed)
"""
import argparse, json, re, sys, urllib.error, urllib.parse, urllib.request

MBID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
URL = re.compile(r"^https?://[^\s/?#@]+(:\d{1,5})?(/[^\s?#]*)?$")


class LidarrError(Exception):
    """A plain reason for the person: not set up, not reachable, key refused, not found."""


def settings():
    import sonokeys
    return (sonokeys.get("lidarr_url") or "").strip(), (sonokeys.get("lidarr_api_key") or "").strip()


def _http(method, url, key, body=None, timeout=30):            # replaced in tests
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"X-Api-Key": key, "Accept": "application/json", "Content-Type": "application/json",
                                          "User-Agent": "Sonomill (+https://github.com/1maginated/sonomill)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8")
            return r.status, (json.loads(raw) if raw.strip() else None)
    except urllib.error.HTTPError as e:
        try:
            raw = e.read().decode("utf-8", "replace")
            return e.code, (json.loads(raw) if raw.strip() else None)
        except ValueError:
            return e.code, None


class Lidarr:
    def __init__(self, url=None, key=None, http=None):
        if url is None or key is None:
            u, k = settings()
            url, key = url if url is not None else u, key if key is not None else k
        url = (url or "").strip().rstrip("/")
        if not url or not key:
            raise LidarrError("Lidarr isn't set up: add its address and API key under Settings > Services & keys.")
        if not URL.match(url):
            raise LidarrError("The Lidarr address should look like http://localhost:8686.")
        self.base, self.key, self.http = url, key, http or _http

    def _call(self, method, path, body=None, query=None):
        url = self.base + "/api/v1/" + path
        if query:
            url += "?" + urllib.parse.urlencode(query)
        try:
            status, data = self.http(method, url, self.key, body)
        except (OSError, urllib.error.URLError) as e:
            raise LidarrError("Lidarr didn't answer at %s (%s)." % (self.base, type(e).__name__))
        if status == 401:
            raise LidarrError("Lidarr refused the API key.")
        if status >= 400:
            msg = ""
            if isinstance(data, list) and data and isinstance(data[0], dict):
                msg = data[0].get("errorMessage") or ""
            elif isinstance(data, dict):
                msg = data.get("message") or data.get("errorMessage") or ""
            raise LidarrError("Lidarr answered %d%s." % (status, (": " + msg) if msg else ""))
        return data

    # ---------------------------------------------------------------------------------------------------- reading
    def status(self):
        s = self._call("GET", "system/status") or {}
        roots = self._call("GET", "rootfolder") or []
        return {"version": s.get("version") or "", "root_folders": [r.get("path") for r in roots if r.get("path")]}

    def _defaults(self, root=None):
        roots = self._call("GET", "rootfolder") or []
        if not roots:
            raise LidarrError("Lidarr has no root folder yet. Add one in Lidarr > Settings > Media Management.")
        pick = next((r for r in roots if root and r.get("path") == root), None)
        if root and pick is None:
            raise LidarrError("Lidarr has no root folder %s." % root)
        pick = pick or roots[0]
        q, m = pick.get("defaultQualityProfileId"), pick.get("defaultMetadataProfileId")
        if not q:
            q = ((self._call("GET", "qualityprofile") or [{}])[0]).get("id")
        if not m:
            m = ((self._call("GET", "metadataprofile") or [{}])[0]).get("id")
        if not q or not m:
            raise LidarrError("Lidarr has no quality or metadata profile to use.")
        return {"rootFolderPath": pick["path"], "qualityProfileId": q, "metadataProfileId": m}

    def find_artist(self, mbid):
        """The artist as Lidarr already has it, or None."""
        for a in self._call("GET", "artist", query={"mbId": mbid}) or []:
            if a.get("foreignArtistId") == mbid:
                return a
        return None

    # ---------------------------------------------------------------------------------------------------- writing
    def add_artist(self, mbid, every_album=False, search=False, root=None):
        """Add an artist to Lidarr. -> (artist, added: bool). An artist Lidarr already has is left as it is."""
        if not MBID.match(mbid or ""):
            raise LidarrError("That isn't a MusicBrainz artist id.")
        have = self.find_artist(mbid)
        if have:
            return have, False
        found = self._call("GET", "artist/lookup", query={"term": "lidarr:" + mbid}) or []
        art = next((a for a in found if a.get("foreignArtistId") == mbid), None)
        if not art:
            raise LidarrError("Lidarr can't find that artist.")
        monitor = "all" if every_album else "future"
        body = dict(art, **self._defaults(root), monitored=True, monitorNewItems="all",
                    addOptions={"monitor": monitor, "searchForMissingAlbums": bool(search)})
        return self._call("POST", "artist", body=body), True

    def request_album(self, rg_mbid, root=None):
        """Want one album (a MusicBrainz release group) and search for it now. Its artist is added first when Lidarr
        doesn't have them, with no other album wanted. -> a short line saying what happened."""
        if not MBID.match(rg_mbid or ""):
            raise LidarrError("That isn't a MusicBrainz release group id.")
        have = [a for a in (self._call("GET", "album", query={"foreignAlbumId": rg_mbid}) or [])
                if a.get("foreignAlbumId") == rg_mbid]
        if have:
            alb = have[0]
            if not alb.get("monitored"):
                self._call("PUT", "album/monitor", body={"albumIds": [alb["id"]], "monitored": True})
            self._call("POST", "command", body={"name": "AlbumSearch", "albumIds": [alb["id"]]})
            return "Lidarr already had %s; it's wanted now and Lidarr is searching for it." % (alb.get("title") or "it")
        found = self._call("GET", "album/lookup", query={"term": "lidarr:" + rg_mbid}) or []
        alb = next((a for a in found if a.get("foreignAlbumId") == rg_mbid), None)
        if not alb:
            raise LidarrError("Lidarr can't find that album.")
        art = alb.get("artist") or {}
        if not art.get("foreignArtistId"):
            raise LidarrError("Lidarr gave no artist for that album.")
        existing = self.find_artist(art["foreignArtistId"])
        if existing:
            artist = existing
        else:
            artist = dict(art, **self._defaults(root), monitored=True, monitorNewItems="none",
                          addOptions={"monitor": "none", "searchForMissingAlbums": False})
        body = dict(alb, monitored=True, artist=artist, addOptions={"searchForNewAlbum": True})
        self._call("POST", "album", body=body)
        return "Lidarr is getting %s by %s." % (alb.get("title") or "the album", art.get("artistName") or "the artist")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    a1 = sub.add_parser("add-artist")
    a1.add_argument("mbid")
    a1.add_argument("--all", action="store_true", help="want every album, not only future ones")
    a1.add_argument("--search", action="store_true", help="search for the wanted albums now")
    a1.add_argument("--root")
    a2 = sub.add_parser("request-album")
    a2.add_argument("mbid")
    a2.add_argument("--root")
    a = ap.parse_args(argv)
    try:
        lid = Lidarr()
        if a.cmd == "status":
            s = lid.status()
            print("Lidarr %s, root folders: %s" % (s["version"] or "?", ", ".join(s["root_folders"]) or "none"))
        elif a.cmd == "add-artist":
            art, added = lid.add_artist(a.mbid, every_album=a.all, search=a.search, root=a.root)
            print(("Added %s to Lidarr." if added else "Lidarr already has %s; nothing changed.") % (art.get("artistName") or a.mbid))
        else:
            print(lid.request_album(a.mbid, root=a.root))
    except LidarrError as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
