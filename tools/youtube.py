"""Upload outbox/<slug>.mp4 to YouTube. Standard library only. Always writes result.json and never prints a secret.
meta.json: slug, title, description, tags[], publish_at (ISO time with offset, optional), youtube (true/false), check_only (true = only test the login)."""
import datetime as dt, json, os, sys, time, urllib.error, urllib.parse, urllib.request
CHANNEL = "UCBQ9SiMiLPkIfpqUDqvPhbQ"  # Snowie Clips
API = "https://www.googleapis.com"
meta = json.load(open("outbox/meta.json", encoding="utf-8"))
slug, path = meta["slug"], f"outbox/{meta['slug']}.mp4"
repo = os.environ.get("GITHUB_REPOSITORY", "")
res = {"slug": slug, "push_id": meta.get("push_id"), "time": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
       "video_url": f"https://github.com/{repo}/releases/download/{slug}/{slug}.mp4" if os.path.exists(path) else None}

def done(status, **k):
    res.update(youtube=status, **k)
    json.dump(res, open("result.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(json.dumps(res, ensure_ascii=False)); sys.exit(0)

def call(req):
    with urllib.request.urlopen(req, timeout=600) as r:
        return r.headers, r.read()

def why(e):
    if isinstance(e, urllib.error.HTTPError):
        try:
            b = json.loads(e.read()); x = b.get("error")
            return f"HTTP {e.code}: " + (x.get("message", "") if isinstance(x, dict) else f"{x} {b.get('error_description', '')}")[:300]
        except Exception: return f"HTTP {e.code}"
    return type(e).__name__

try: prev = json.load(open("prev/result.json", encoding="utf-8"))
except Exception: prev = {}
if prev.get("youtube") in ("uploaded", "scheduled", "unknown"):  # never upload the same video twice
    keep = {k: prev[k] for k in ("youtube_url", "publish_at", "note") if k in prev}
    done(prev["youtube"], **keep)
if not meta.get("youtube", True): done("skipped")
cid, sec, tok = (os.environ.get(k, "").strip() for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))
if not (cid and sec and tok): done("not_configured")
try:
    form = urllib.parse.urlencode({"client_id": cid, "client_secret": sec, "refresh_token": tok, "grant_type": "refresh_token"}).encode()
    auth = {"Authorization": "Bearer " + json.loads(call(urllib.request.Request("https://oauth2.googleapis.com/token", form))[1])["access_token"]}
    items = json.loads(call(urllib.request.Request(API + "/youtube/v3/channels?part=snippet&mine=true", headers=auth))[1]).get("items", [])
except Exception as e: done("login_failed", note=why(e))
if not any(i["id"] == CHANNEL for i in items):
    done("wrong_channel", note="Signed in to: " + ", ".join(i["snippet"]["title"] for i in items))
if meta.get("check_only"): done("login_ok", note=items[0]["snippet"]["title"])

status = {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "embeddable": True}
pub = meta.get("publish_at")
if pub:
    when = dt.datetime.fromisoformat(pub).astimezone(dt.timezone.utc)
    if when > dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=10):
        status.update(privacyStatus="private", publishAt=when.strftime("%Y-%m-%dT%H:%M:%SZ"))
body = {"snippet": {"title": meta["title"][:100], "description": meta.get("description", ""), "tags": meta.get("tags", []),
                    "categoryId": "24", "defaultLanguage": "en", "defaultAudioLanguage": "en"}, "status": status}
data = open(path, "rb").read()
try:
    h, _ = call(urllib.request.Request(API + "/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status", json.dumps(body).encode(),
        {**auth, "Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(len(data))}))
    url = h["Location"]
except Exception as e: done("failed", note=why(e))
def finish(raw):
    v = json.loads(raw)
    s = v.get("status", {})
    done("scheduled" if s.get("publishAt") else "uploaded", youtube_url="https://www.youtube.com/watch?v=" + v["id"], publish_at=s.get("publishAt"), privacy=s.get("privacyStatus"))
# One upload session is resumed after a drop, so a retry can never make a second video.
start, err = 0, ""
for n in range(5):
    try:
        hd = {**auth, "Content-Type": "video/mp4"}
        if start: hd["Content-Range"] = f"bytes {start}-{len(data)-1}/{len(data)}"
        finish(call(urllib.request.Request(url, data[start:], hd, method="PUT"))[1])
    except Exception as e:
        err = why(e)
        if isinstance(e, urllib.error.HTTPError) and 400 <= e.code < 500: done("failed", note=err)
    time.sleep(5 * (n + 1))
    try: finish(call(urllib.request.Request(url, b"", {**auth, "Content-Range": f"bytes */{len(data)}"}, method="PUT"))[1])
    except urllib.error.HTTPError as e:
        if e.code == 308: start = int(e.headers["Range"].split("-")[1]) + 1 if e.headers.get("Range") else 0
    except Exception: pass
done("unknown", note="Upload was interrupted; check the channel before uploading by hand. " + err)
