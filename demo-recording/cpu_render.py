"""Render the film (ad/v2/film3.py) on a rented many-core Vast.ai machine instead of this 4-core box.
The film renderer is CPU code (numpy, OpenCV, Pillow), so what matters is cores and memory, not the GPU.
The box runs a small token-protected file server behind a Cloudflare quick tunnel: we upload the code and the
frames it reads, start the render in parallel chunks, and download the finished chunks.
env for go: CHUNKS=720,768 (render only these start frames), PAR (chunks at once), PROCS (workers per chunk), STEP
usage:
  VAST_API_KEY=... python3 cpu_render.py rent <offer_id>
  VAST_API_KEY=... python3 cpu_render.py url                 # status and tunnel URL once it is up
  python3 cpu_render.py go <url>                             # upload, render, download to ad/v2/render/fbchunks/
  VAST_API_KEY=... python3 cpu_render.py destroy
The box deletes itself after 30 idle minutes or 4 hours, whichever comes first.
"""
import io, json, os, secrets, sys, tarfile, time, urllib.request

API = "https://console.vast.ai/api/v0"
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
STATE = os.path.join(HERE, ".cpu_render.json")                 # instance id + upload token (gitignored)
PART = 80 << 20                                               # upload part size (the tunnel caps request bodies)

SERVER = r'''
import http.server, json, os, subprocess, threading, time, urllib.parse
TOKEN = os.environ["UPLOAD_TOKEN"]; ROOT = "/root/work"; os.makedirs(ROOT, exist_ok=True)
last = [time.time()]
class H(http.server.BaseHTTPRequestHandler):
    def ok(self):
        if self.headers.get("X-Token") != TOKEN: self.send_response(403); self.end_headers(); return False
        last[0] = time.time(); return True
    def send(self, body):
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_PUT(self):                       # PUT /file/<name>: save the body
        if not self.ok(): return
        name = os.path.basename(self.path.split("/file/", 1)[1]); n = int(self.headers["Content-Length"])
        with open(os.path.join(ROOT, name), "wb") as f:
            while n: chunk = self.rfile.read(min(n, 1 << 20)); f.write(chunk); n -= len(chunk)
        self.send(b"ok")
    def do_POST(self):                      # POST /run {"cmd": ...}: run a shell command in the background
        if not self.ok(): return
        a = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        subprocess.Popen(["bash", "-c", a["cmd"]], stdout=open(os.path.join(ROOT, "run.log"), "a"), stderr=subprocess.STDOUT, cwd=ROOT)
        self.send(b"ok")
    def do_GET(self):                       # GET /log ; GET /ls/<dir> ; GET /get/<path>
        if not self.ok(): return
        p = urllib.parse.unquote(self.path).strip("/"); kind, _, rest = p.partition("/")
        full = os.path.normpath(os.path.join(ROOT, rest))
        if not full.startswith(ROOT): self.send_response(403); self.end_headers(); return
        if kind == "log": self.send(open(os.path.join(ROOT, "run.log"), "rb").read()[-3000:] if os.path.exists(os.path.join(ROOT, "run.log")) else b"")
        elif kind == "ls": self.send(json.dumps(sorted(os.listdir(full)) if os.path.isdir(full) else []).encode())
        else: self.send(open(full, "rb").read())
def idle():
    while time.sleep(60) or True:
        if subprocess.run(["pgrep", "-f", "film3.py"], capture_output=True).returncode == 0: last[0] = time.time()
        if time.time() - last[0] > 1800: os._exit(0)
threading.Thread(target=idle, daemon=True).start()
http.server.ThreadingHTTPServer(("0.0.0.0", 8000), H).serve_forever()
'''

ONSTART = r'''#!/bin/bash
exec > /root/onstart.log 2>&1
cd /root
label() { curl -s -X PUT -H "Authorization: Bearer ${CONTAINER_API_KEY}" -H "Content-Type: application/json" -d "{\"label\": \"plovane-film $1\"}" "https://console.vast.ai/api/v0/instances/${CONTAINER_ID}/" >/dev/null || true; }
label installing
apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-pip curl ffmpeg >/dev/null 2>&1
pip3 install -q numpy opencv-python-headless pillow global-land-mask 2>&1 | tail -1
for t in 1 2 3 4 5; do curl -fsSL -o /usr/local/bin/cloudflared https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 && break; sleep 10; done; chmod +x /usr/local/bin/cloudflared
echo "$SERVER_B64" | base64 -d > /root/server.py
timeout 14400 python3 /root/server.py > /root/server.log 2>&1 &
SRV=$!
cloudflared tunnel --no-autoupdate --url http://localhost:8000 > /root/tunnel.log 2>&1 &
for i in $(seq 1 120); do U=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' /root/tunnel.log | head -1); [ -n "$U" ] && break; sleep 5; done
label "$U"
wait $SRV
curl -s -X DELETE -H "Authorization: Bearer ${CONTAINER_API_KEY}" "https://console.vast.ai/api/v0/instances/${CONTAINER_ID}/" || true
'''

# what the renderer reads, as (local path, path inside the bundle)
FILES = [("ad/v2/film2.py", None), ("ad/v2/film3.py", None), ("ad/v2/assets", None), ("ad/v2/render/v1open", None),
         ("ad/assets/plovane_logo.png", None), ("shots/room_b", None),
         ("/usr/share/fonts/opentype/inter", "fonts/opentype/inter"), ("/usr/share/fonts/truetype/jetbrains-mono", "fonts/truetype/jetbrains-mono")]


def vast(method, path, body=None):
    r = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body else None,
                               headers={"Authorization": "Bearer " + os.environ["VAST_API_KEY"], "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=60).read())


def box(url, method, path, data=None, headers=None, tries=4):
    st = json.load(open(STATE))
    for k in range(tries):
        try:
            r = urllib.request.Request(url.rstrip("/") + path, method=method, data=data, headers={"X-Token": st["token"], **(headers or {})})
            return urllib.request.urlopen(r, timeout=600).read()
        except Exception as e:
            if k == tries - 1: raise
            print("retry", path, e); time.sleep(3 * (k + 1))


def bundle():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for src, arc in FILES:
            tar.add(src if src.startswith("/") else os.path.join(REPO, src), arcname=arc or os.path.join("Plovane", src))
    return buf.getvalue()


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "rent":
        import base64
        token = secrets.token_urlsafe(24)
        res = vast("PUT", f"/asks/{int(sys.argv[2])}/", {
            "client_id": "me", "image": "nvidia/cuda:12.4.1-runtime-ubuntu22.04", "disk": 30, "runtype": "ssh",
            "label": "plovane-film starting", "onstart": ONSTART,
            "env": {"UPLOAD_TOKEN": token, "SERVER_B64": base64.b64encode(SERVER.encode()).decode()}})
        print({k: v for k, v in res.items() if k != "instance_api_key"})
        if res.get("new_contract"):
            json.dump({"instance": res["new_contract"], "token": token}, open(STATE, "w")); os.chmod(STATE, 0o600)
    elif cmd == "url":
        i = vast("GET", f"/instances/{json.load(open(STATE))['instance']}/")["instances"]
        print(i.get("actual_status"), i.get("label"), "$/h", round(i.get("dph_total") or 0, 3), "cores", i.get("cpu_cores_effective"))
    elif cmd == "destroy":
        print(vast("DELETE", f"/instances/{json.load(open(STATE))['instance']}/"))
    elif cmd == "go":
        url = sys.argv[2]; n = int(os.environ.get("FRAMES", "1872")); step = int(os.environ.get("STEP", "48")); par = int(os.environ.get("PAR", "16"))
        data = bundle(); parts = [data[i:i + PART] for i in range(0, len(data), PART)]
        print(f"uploading {len(data) >> 20} MB in {len(parts)} parts", flush=True)
        for i, p in enumerate(parts): box(url, "PUT", f"/file/part_{i:03d}", p); print("  part", i, flush=True)
        starts = os.environ.get("CHUNKS", "").replace(",", " ") or " ".join(str(a) for a in range(0, n, step)); procs = os.environ.get("PROCS", "4")
        run = ("cat part_* > b.tar && rm part_* && tar xf b.tar && rm b.tar && cp -r fonts/* /usr/share/fonts/ && "
               "cd Plovane/ad/v2 && mkdir -p out && "
               f"printf '%s\\n' {starts} | xargs -P {par} -I{{}} bash -c 'a={{}}; b=$((a+{step})); [ $b -gt {n} ] && b={n}; "
               f"SS=2 PROCS={procs} FROM=$a TO=$b python3 film3.py out/c_$(printf %04d $a).mp4 > out/log_$a.txt 2>&1 && echo chunk $a ok || echo chunk $a FAILED'; echo ALLDONE")
        box(url, "POST", "/run", json.dumps({"cmd": run}).encode(), {"Content-Type": "application/json"})
        out = os.path.join(REPO, "ad", "v2", "render", "fbchunks_remote"); os.makedirs(out, exist_ok=True); got = set()
        total = len(starts.split())
        while True:
            time.sleep(15)
            log = box(url, "GET", "/log").decode(errors="replace")
            for f in json.loads(box(url, "GET", "/ls/Plovane/ad/v2/out")):
                a = f[2:6] if f.startswith("c_") else None
                if a and f not in got and f"chunk {int(a)} ok" in log:
                    open(os.path.join(out, f), "wb").write(box(url, "GET", f"/get/Plovane/ad/v2/out/{f}")); got.add(f)
            print(f"{len(got)}/{total} chunks", (log.strip().splitlines() or [''])[-1][:120], flush=True)
            if "FAILED" in log or "Error" in log[-600:]: print(log[-1500:]); sys.exit(1)
            if len(got) >= total and "ALLDONE" in log: print("done", out); break
