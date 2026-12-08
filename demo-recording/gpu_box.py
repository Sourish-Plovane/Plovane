"""A rented Vast.ai multi-GPU box for Blender (Cycles + OptiX), driven through a small token-protected shell server
behind a Cloudflare quick tunnel. Reuses cpu_render.py's server; the box also has bpy installed and open internet,
so it downloads the CC0 Poly Haven assets itself.
usage:
  VAST_API_KEY=... python3 gpu_box.py rent <offer_id>
  VAST_API_KEY=... python3 gpu_box.py url
  python3 gpu_box.py put <url> <local file> [remote name]
  python3 gpu_box.py run <url> '<shell command>'        # runs in /root/work in the background; output -> run.log
  python3 gpu_box.py log <url>
  python3 gpu_box.py pull <url> <remote dir> <local dir> # download new files
  VAST_API_KEY=... python3 gpu_box.py destroy
The box deletes itself after 40 idle minutes or 6 hours.
"""
import json, os, secrets, sys, time
import cpu_render as C

C.STATE = os.path.join(C.HERE, ".gpu_box.json")
SERVER = C.SERVER.replace('"pgrep", "-f", "film3.py"', '"pgrep", "-f", "render_|blender|bpy"').replace("> 1800", "> 2400")
ONSTART = (C.ONSTART.replace("plovane-film", "plovane-gpu").replace("timeout 14400", "timeout 21600")
           .replace("pip3 install -q numpy opencv-python-headless pillow global-land-mask",
                    "DEBIAN_FRONTEND=noninteractive apt-get install -y -qq libxrender1 libxi6 libxkbcommon0 libsm6 libgl1 libegl1 libxxf86vm1 libxfixes3 libxkbcommon-x11-0 unzip >/dev/null 2>&1; "
                    "curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1; /root/.local/bin/uv venv -q -p 3.11 /root/venv && "
                    "/root/.local/bin/uv pip install -q -p /root/venv/bin/python bpy==4.2.* numpy opencv-python-headless pillow"))

if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "rent":
        import base64
        token = secrets.token_urlsafe(24)
        res = C.vast("PUT", f"/asks/{int(sys.argv[2])}/", {
            "client_id": "me", "image": "nvidia/cuda:12.4.1-runtime-ubuntu22.04", "disk": 60, "runtype": "ssh",
            "label": "plovane-gpu starting", "onstart": ONSTART,
            "env": {"NVIDIA_DRIVER_CAPABILITIES": "all", "UPLOAD_TOKEN": token, "SERVER_B64": base64.b64encode(SERVER.encode()).decode()}})
        print({k: v for k, v in res.items() if k != "instance_api_key"})
        if res.get("new_contract"):
            json.dump({"instance": res["new_contract"], "token": token}, open(C.STATE, "w")); os.chmod(C.STATE, 0o600)
    elif cmd == "url":
        i = C.vast("GET", f"/instances/{json.load(open(C.STATE))['instance']}/")["instances"]
        print(i.get("actual_status"), i.get("label"), "$/h", round(i.get("dph_total") or 0, 3))
    elif cmd == "destroy":
        print(C.vast("DELETE", f"/instances/{json.load(open(C.STATE))['instance']}/"))
    elif cmd == "put":
        url, src = sys.argv[2], sys.argv[3]; name = sys.argv[4] if len(sys.argv) > 4 else os.path.basename(src)
        data = open(src, "rb").read(); parts = [data[i:i + C.PART] for i in range(0, len(data), C.PART)] or [b""]
        if len(parts) == 1: C.box(url, "PUT", f"/file/{name}", data)
        else:
            for k, p in enumerate(parts): C.box(url, "PUT", f"/file/{name}.part{k:03d}", p)
            C.box(url, "POST", "/run", json.dumps({"cmd": f"cat {name}.part* > {name} && rm {name}.part*"}).encode(), {"Content-Type": "application/json"})
        print("put", name, len(data) >> 10, "KB")
    elif cmd == "run":
        C.box(sys.argv[2], "POST", "/run", json.dumps({"cmd": sys.argv[3]}).encode(), {"Content-Type": "application/json"}); print("started")
    elif cmd == "log":
        print(C.box(sys.argv[2], "GET", "/log").decode(errors="replace"))
    elif cmd == "pull":
        url, rd, ld = sys.argv[2:5]; os.makedirs(ld, exist_ok=True); n = 0
        for f in json.loads(C.box(url, "GET", f"/ls/{rd}")):
            if not os.path.exists(os.path.join(ld, f)):
                open(os.path.join(ld, f), "wb").write(C.box(url, "GET", f"/get/{rd}/{f}")); n += 1
        print("pulled", n, "->", ld)
