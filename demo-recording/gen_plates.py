"""Generate photographic background plates for the film on a rented Vast.ai GPU, with RealVisXL v4.0 (an SDXL model, OpenRAIL++, from Hugging Face).
The instance runs diffusers and a small token-protected file server behind a Cloudflare quick tunnel: we send a list of prompts,
it renders each one at several seeds, we download the PNGs to ad/v2/assets/plates/.
usage:
  VAST_API_KEY=... python3 gen_plates.py rent <offer_id>
  VAST_API_KEY=... python3 gen_plates.py url
  python3 gen_plates.py gen <url> plates.json      # [{"name":..., "prompt":..., "seeds":[...]}, ...]
  VAST_API_KEY=... python3 gen_plates.py destroy
The box deletes itself after 30 idle minutes or 4 hours, whichever comes first.
"""
import json, os, secrets, sys, time, urllib.request

API = "https://console.vast.ai/api/v0"
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".gen_plates.json")   # instance id + upload token (gitignored)
HERE = os.path.dirname(os.path.abspath(__file__))

SERVER = r'''
import http.server, json, os, subprocess, threading, time, urllib.parse
TOKEN = os.environ["UPLOAD_TOKEN"]; ROOT = "/root/work"; os.makedirs(ROOT, exist_ok=True)
last = [time.time()]
class H(http.server.BaseHTTPRequestHandler):
    def ok(self):
        if self.headers.get("X-Token") != TOKEN: self.send_response(403); self.end_headers(); return False
        last[0] = time.time(); return True
    def do_PUT(self):                       # PUT /file/<name>  (body = bytes)
        if not self.ok(): return
        name = os.path.basename(self.path.split("/file/", 1)[1]); n = int(self.headers["Content-Length"])
        with open(os.path.join(ROOT, name), "wb") as f:
            while n: chunk = self.rfile.read(min(n, 1 << 20)); f.write(chunk); n -= len(chunk)
        self.send_response(200); self.end_headers()
    def do_POST(self):                      # POST /gen  (body = the prompt list as JSON)
        if not self.ok(): return
        open(os.path.join(ROOT, "plates.json"), "wb").write(self.rfile.read(int(self.headers["Content-Length"])))
        os.makedirs(os.path.join(ROOT, "out_plates"), exist_ok=True)
        subprocess.Popen(["/root/venv/bin/python", os.path.join(ROOT, "gen.py")], stdout=open(os.path.join(ROOT, "plates.log"), "w"), stderr=subprocess.STDOUT, cwd=ROOT)
        self.send_response(200); self.end_headers()
    def do_GET(self):                       # GET /status/<name> -> frames done ; GET /get/<name>/<file>
        if not self.ok(): return
        parts = urllib.parse.unquote(self.path).strip("/").split("/")
        if parts[0] == "status":
            out = os.path.join(ROOT, "out_" + parts[1]); files = sorted(os.listdir(out)) if os.path.isdir(out) else []
            tail = open(os.path.join(ROOT, parts[1] + ".log")).read()[-400:] if os.path.exists(os.path.join(ROOT, parts[1] + ".log")) else ""
            body = json.dumps({"frames": files, "log": tail}).encode()
        else:
            body = open(os.path.join(ROOT, "out_" + parts[1], os.path.basename(parts[2])), "rb").read()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
def idle():
    while time.sleep(60) or True:
        busy = subprocess.run(["pgrep", "-f", "gen.py"], capture_output=True).returncode == 0
        if busy: last[0] = time.time()
        if time.time() - last[0] > 1800: os._exit(0)
threading.Thread(target=idle, daemon=True).start()
http.server.ThreadingHTTPServer(("0.0.0.0", 8000), H).serve_forever()
'''

ONSTART = r'''#!/bin/bash
exec > /root/onstart.log 2>&1
cd /root
label() { curl -s -X PUT -H "Authorization: Bearer ${CONTAINER_API_KEY}" -H "Content-Type: application/json" -d "{\"label\": \"plovane-plates $1\"}" "https://console.vast.ai/api/v0/instances/${CONTAINER_ID}/" >/dev/null || true; }
label installing
apt-get update -qq && apt-get install -y -qq python3-pip curl libxrender1 libxi6 libxkbcommon0 libsm6 libgl1 libegl1 libxxf86vm1 libxfixes3 libxkbcommon-x11-0 >/dev/null 2>&1
curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1; /root/.local/bin/uv venv -q -p 3.13 /root/venv && /root/.local/bin/uv pip install -q -p /root/venv/bin/python torch diffusers transformers accelerate sentencepiece protobuf pillow 2>&1 | tail -1; /root/venv/bin/python -c "import torch;print(torch.cuda.is_available())"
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

GEN = r'''
import json, os, torch
from diffusers import StableDiffusionXLPipeline, DPMSolverMultistepScheduler
spec = json.load(open("/root/work/plates.json"))
pipe = StableDiffusionXLPipeline.from_pretrained("SG161222/RealVisXL_V4.0", torch_dtype=torch.float16).to("cuda")
pipe.scheduler = DPMSolverMultistepScheduler.from_config(pipe.scheduler.config, use_karras_sigmas=True)
NEG = "text, watermark, logo, letters, words, cartoon, illustration, painting, 3d render, cgi, blurry face, deformed, low quality"
for p in spec:
    for sd in p["seeds"]:
        im = pipe(p["prompt"], negative_prompt=NEG, height=768, width=1344, guidance_scale=5.0, num_inference_steps=30,
                  generator=torch.Generator("cuda").manual_seed(sd)).images[0]
        im.save(f"/root/work/out_plates/{p['name']}_{sd}.png"); print("saved", p["name"], sd, flush=True)
'''


def vast(method, path, body=None):
    r = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body else None,
                               headers={"Authorization": "Bearer " + os.environ["VAST_API_KEY"], "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=60).read())


def box(url, method, path, data=None, headers=None):
    st = json.load(open(STATE))
    r = urllib.request.Request(url.rstrip("/") + path, method=method, data=data, headers={"X-Token": st["token"], **(headers or {})})
    return urllib.request.urlopen(r, timeout=600).read()


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "rent":
        import base64
        token = secrets.token_urlsafe(24)
        res = vast("PUT", f"/asks/{int(sys.argv[2])}/", {
            "client_id": "me", "image": "nvidia/cuda:12.4.1-runtime-ubuntu22.04", "disk": 80, "runtype": "ssh",
            "label": "plovane-plates starting", "onstart": ONSTART,
            "env": {"NVIDIA_DRIVER_CAPABILITIES": "all", "UPLOAD_TOKEN": token, "SERVER_B64": base64.b64encode(SERVER.encode()).decode()}})
        print({k: v for k, v in res.items() if k != "instance_api_key"})
        if res.get("new_contract"):
            json.dump({"instance": res["new_contract"], "token": token}, open(STATE, "w")); os.chmod(STATE, 0o600)
    elif cmd == "url":
        i = vast("GET", f"/instances/{json.load(open(STATE))['instance']}/")["instances"]
        print(i.get("actual_status"), i.get("label"), "$/h", round(i.get("dph_total") or 0, 3))
    elif cmd == "destroy":
        print(vast("DELETE", f"/instances/{json.load(open(STATE))['instance']}/"))
    elif cmd == "gen":
        url, spec = sys.argv[2], json.load(open(sys.argv[3]))
        box(url, "PUT", "/file/gen.py", GEN.encode())
        box(url, "POST", "/gen", json.dumps(spec).encode(), {"Content-Type": "application/json"})
        want = sum(len(p["seeds"]) for p in spec); out = os.path.join(HERE, "..", "ad", "v2", "assets", "plates"); os.makedirs(out, exist_ok=True); got = set()
        while len(got) < want:
            time.sleep(15)
            st = json.loads(box(url, "GET", "/status/plates"))
            for f in st["frames"]:
                if f not in got: open(os.path.join(out, f), "wb").write(box(url, "GET", f"/get/plates/{f}")); got.add(f)
            print(f"{len(got)}/{want}", st["log"].strip().splitlines()[-1:] if st["log"] else "", flush=True)
        print("done", out)
