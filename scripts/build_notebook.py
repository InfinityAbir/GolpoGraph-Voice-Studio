"""Regenerates notebooks/golpograph_kaggle_server.ipynb (run: python scripts/build_notebook.py)."""
import json
from pathlib import Path

UPSTREAM = json.loads((Path(__file__).resolve().parent.parent / "golpograph" / "upstream.json").read_text(encoding="utf-8"))
MAYA_SHA = UPSTREAM["maya_sha"]  # MayaResearch/maya2-native, pinned for reproducibility
NOTEBOOK_VERSION = UPSTREAM["notebook_version"]


def md(text):
    return {"cell_type": "markdown", "metadata": {}, "source": text.strip("\n").splitlines(keepends=True)}


def code(text):
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": text.strip("\n").splitlines(keepends=True)}


cells = [
    md("""
# GolpoGraph Voice Studio — Free GPU server (Kaggle T4 + Cloudflare Tunnel)

এই নোটবুক Kaggle-এর **GPU T4** মেশিনে [`maya-research/maya2-native`](https://huggingface.co/maya-research/maya2-native) (১২টি ভাষা: বাংলা, ইংরেজি, হিন্দি ইত্যাদি · ২০টি বিল্ট-ইন ভয়েস · Zero-shot Voice Cloning) চালায় এবং Cloudflare Tunnel দিয়ে একটি **অ্যাক্সেস-টোকেন সুরক্ষিত** টেম্পোরারি API তৈরি করে।

This notebook runs the open-source Maya2 Native TTS model on a free Kaggle T4 GPU and exposes it through a Cloudflare quick tunnel **protected by a random access token** (the raw model server has no authentication).

### Before you run (রান করার আগে)
1. **Accelerator → `GPU T4 x2`** (or `GPU T4`). Do **not** pick P100 — the PyTorch `cu128` build does not support it.
2. **Internet → On** (needed for model weights, the tunnel binary and this studio's helper code).
3. Run **Step 1 → Step 6** in order. Step 6 keeps running; leave it running while you work (a session lasts up to ~12 hours).
4. Copy the **URL** and the **access token** printed by Step 6 into GolpoGraph Voice Studio → *Settings / Connect*.

> Tip: to keep the same token every session, add a Kaggle *Secret* named `GOLPOGRAPH_TOKEN` (Add-ons → Secrets). Then only the URL changes.
> Kaggle's free GPU quota is weekly and limited — stop the notebook when you are done.
"""),
    code('''
# Step 1: Check GPU, driver, Python and disk space
import shutil, subprocess, sys

print("Python:", sys.version.split()[0])
smi = subprocess.run(["nvidia-smi"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
print(smi.stdout.strip())
if "Tesla P100" in smi.stdout:
    raise SystemExit("P100 detected: switch the accelerator to GPU T4 (cu128 PyTorch does not support P100).")

for path in ["/", "/kaggle/working", "/tmp"]:
    try:
        total, used, free = shutil.disk_usage(path)
        print(f"Disk {path:<16}: total={total/1e9:.1f} GB, free={free/1e9:.1f} GB")
    except FileNotFoundError:
        pass
'''),
    code(f'''
# Step 2: Fetch Maya2 Native + this studio's helper code, install into an isolated venv
import os, subprocess

# Pinned upstream commit = reproducible. Set to "main" to try the newest upstream code.
MAYA_REF = "{MAYA_SHA}"          # fallback only: the repo's golpograph/upstream.json decides
NOTEBOOK_VERSION = {NOTEBOOK_VERSION}
MAYA_REF_OVERRIDE = ""           # set to "main" (or a commit) to try a different upstream model version
STUDIO_REPO = "https://github.com/InfinityAbir/GolpoGraph-Voice-Studio"

os.environ["HF_HOME"] = "/tmp/hf_cache"
os.environ["TRITON_CACHE_DIR"] = "/tmp/triton_cache"
os.environ["PYTHONWARNINGS"] = "ignore"

bash_script = r\'\'\'
set -e
mkdir -p /tmp/hf_cache /tmp/triton_cache

# Always take the latest helper code from GitHub: this is how studio updates reach a notebook imported earlier.
echo "Fetching the latest GolpoGraph Voice Studio helper code..."
rm -rf /tmp/golpograph
git clone -q --depth 1 "$STUDIO_REPO" /tmp/golpograph

# The model version to install is pinned in the repo (golpograph/upstream.json); MAYA_REF_OVERRIDE wins if set.
REPO_REF=$(python3 -c "import json;print(json.load(open('/tmp/golpograph/golpograph/upstream.json'))['maya_sha'])" 2>/dev/null || true)
REPO_NB=$(python3 -c "import json;print(json.load(open('/tmp/golpograph/golpograph/upstream.json'))['notebook_version'])" 2>/dev/null || echo 0)
if [ -n "$MAYA_REF_OVERRIDE" ]; then MAYA_REF="$MAYA_REF_OVERRIDE"; elif [ -n "$REPO_REF" ]; then MAYA_REF="$REPO_REF"; fi
if [ "$REPO_NB" -gt "$NOTEBOOK_VERSION" ]; then
    echo "NOTE: a newer notebook (v$REPO_NB) exists on GitHub. This one (v$NOTEBOOK_VERSION) still works; re-import it from the repo for new steps."
fi

# A failed earlier run (e.g. Internet was Off) can leave an empty /tmp/maya3, so test for real files.
if [ ! -f /tmp/maya3/pyproject.toml ] || [ "$(git -C /tmp/maya3 rev-parse HEAD 2>/dev/null)" != "$MAYA_REF" ]; then
    echo "Fetching MayaResearch/maya2-native @ $MAYA_REF ..."
    rm -rf /tmp/maya3
    rm -rf /tmp/maya3
    mkdir -p /tmp/maya3 && cd /tmp/maya3
    git init -q
    git remote add origin https://github.com/MayaResearch/maya2-native
    git fetch -q --depth 1 origin "$MAYA_REF"
    git checkout -q FETCH_HEAD
else
    echo "/tmp/maya3 already exists."
fi

if [ ! -x /tmp/maya_venv/bin/python ]; then
    echo "Creating isolated virtual environment in /tmp/maya_venv..."
    if python3 -c "import ensurepip" >/dev/null 2>&1; then
        python3 -m venv /tmp/maya_venv
    else
        pip install -q --no-cache-dir virtualenv >/dev/null 2>&1
        python3 -m virtualenv -q /tmp/maya_venv
    fi
fi

echo "Installing base tools..."
/tmp/maya_venv/bin/pip install -q --no-cache-dir -U pip setuptools wheel wrapt

echo "Installing Maya3 + PyTorch cu128 (about 2-3 minutes)..."
cd /tmp/maya3
PYTHONWARNINGS=ignore /tmp/maya_venv/bin/pip install -q --no-cache-dir -e ".[server]" --extra-index-url https://download.pytorch.org/whl/cu128

PYTHONWARNINGS=ignore /tmp/maya_venv/bin/python -c "
import torch, triton, transformers, speechbrain
print('torch:', torch.__version__, '| cuda:', torch.version.cuda, '| available:', torch.cuda.is_available())
print('device:', torch.cuda.get_device_name(0), '| capability:', torch.cuda.get_device_capability(0))
print('triton:', triton.__version__, '| transformers:', transformers.__version__, '| speechbrain:', speechbrain.__version__)
print('Environment ready!')
"
\'\'\'

env = dict(os.environ, MAYA_REF=MAYA_REF, STUDIO_REPO=STUDIO_REPO, MAYA_REF_OVERRIDE=MAYA_REF_OVERRIDE, NOTEBOOK_VERSION=str(NOTEBOOK_VERSION))
proc = subprocess.run(["bash", "-lc", bash_script], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
print(proc.stdout.strip())
if proc.returncode != 0:
    raise RuntimeError(f"Setup failed with exit code {{proc.returncode}}")
'''),
    code('''
# Step 3: T4 (sm_75) Triton bfloat16 compatibility check, auto-patching if needed
import os, subprocess

env = dict(os.environ, PYTHONWARNINGS="ignore")

check_script = r\'\'\'
import pathlib, torch, triton, triton.language as tl

cap = torch.cuda.get_device_capability(0)
print(f"GPU: {torch.cuda.get_device_name(0)}, compute capability: {cap}")

a = torch.randn(64, 64, device="cuda", dtype=torch.bfloat16)
b = torch.randn(64, 64, device="cuda", dtype=torch.bfloat16)
c = a @ b
torch.cuda.synchronize()
print("PyTorch bfloat16 matmul: OK")

triton_bf16_ok = False
try:
    @triton.jit
    def _bf16_test(X, Y, N: tl.constexpr):
        idx = tl.arange(0, N)
        x = tl.load(X + idx).to(tl.float32)
        tl.store(Y + idx, x.to(tl.bfloat16))

    x_t = torch.randn(128, device="cuda", dtype=torch.bfloat16)
    y_t = torch.empty_like(x_t)
    _bf16_test[(1,)](x_t, y_t, N=128)
    torch.cuda.synchronize()
    triton_bf16_ok = True
    print("Triton tl.bfloat16 kernel: OK")
except Exception as exc:
    print(f"Triton tl.bfloat16 kernel skipped on {cap}: {type(exc).__name__}")

engine_path = pathlib.Path("/tmp/maya3/maya3/engine.py")
src = engine_path.read_text()

if not triton_bf16_ok:
    print("Applying T4 compatibility patch: fuse_rope=False, attention='gather'...")
    patched = src.replace("fuse_rope: bool = True", "fuse_rope: bool = False")
    patched = patched.replace('attention="triton"', 'attention="gather"')
    if patched == src:
        print("WARNING: patch targets not found - upstream engine.py changed. "
              "Set MAYA_REF to the pinned commit in Step 2, or adjust this patch.")
    else:
        engine_path.write_text(patched)
        print("Patched /tmp/maya3/maya3/engine.py successfully.")
else:
    print("No patch needed; the default Triton fast kernels work on this GPU.")
\'\'\'

proc = subprocess.run(["/tmp/maya_venv/bin/python", "-c", check_script], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
print(proc.stdout.strip())
if proc.returncode != 0:
    raise RuntimeError(f"Compatibility check failed with exit code {proc.returncode}")
'''),
    code('''
# Step 4: Download model weights (~6 GB on first run) and render a quick Bengali test clip
import os, subprocess
from IPython.display import Audio, display

env = dict(os.environ, CUDA_VISIBLE_DEVICES="0", HF_HOME="/tmp/hf_cache", TRITON_CACHE_DIR="/tmp/triton_cache",
           PYTHONWARNINGS="ignore", HF_HUB_DISABLE_PROGRESS_BARS="1", TQDM_DISABLE="1")

test_script = r\'\'\'
import logging, time, warnings
warnings.filterwarnings("ignore")
logging.getLogger("huggingface_hub").setLevel(logging.ERROR)

import soundfile as sf
from maya3 import Maya3TTS

t0 = time.perf_counter()
print("Downloading/loading maya-research/maya2-native (~6 GB on first run)...")
tts = Maya3TTS.from_pretrained("maya-research/maya2-native", max_seats=1)
print(f"Model ready in {time.perf_counter() - t0:.1f}s")

sample_text = "হ্যালো বন্ধুরা! আজকের ভিডিওতে আমরা AI এবং টেকনোলজি নিয়ে দারুণ কিছু শিখবো।"
t1 = time.perf_counter()
wav = tts.generate(sample_text, lang="bn", voice="Anirban", normalize=True)
gen_s = time.perf_counter() - t1
audio_s = len(wav) / 24000
print(f"Generated {audio_s:.2f}s audio in {gen_s:.2f}s (RTF={gen_s/audio_s:.2f})")

sf.write("/tmp/test_bn_en.wav", wav, 24000)
tts.close()
\'\'\'

proc = subprocess.run(["/tmp/maya_venv/bin/python", "-c", test_script], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
print(proc.stdout.strip())
if proc.returncode != 0:
    raise RuntimeError(f"Audio test failed with exit code {proc.returncode}")

display(Audio("/tmp/test_bn_en.wav", rate=24000))
'''),
    code('''
# Step 5: Download Cloudflare Tunnel (cloudflared)
import subprocess

proc = subprocess.run(
    ["bash", "-lc",
     "curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 "
     "-o /tmp/cloudflared && chmod +x /tmp/cloudflared && /tmp/cloudflared --version"],
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
)
print(proc.stdout.strip())
if proc.returncode != 0:
    raise RuntimeError(f"cloudflared download failed with exit code {proc.returncode}")
'''),
    code('''
# Step 6: Start the TTS server + token-protected proxy + tunnel (KEEP THIS CELL RUNNING)
import os, re, secrets, subprocess, time, urllib.error, urllib.request

ENGINE_PORT = 8080      # maya3.server (private, 127.0.0.1 only)
PROXY_PORT = 8081       # auth proxy (this is what the tunnel exposes)
MAX_SEATS = 4           # safe for a 16 GB T4 (~8.5-9.5 GB peak); try 8 if you need more parallel jobs
CAPACITY = 2048
QUEUE_DEADLINE_MS = 30000

# Access token: from the Kaggle secret GOLPOGRAPH_TOKEN if present, otherwise random per session.
try:
    from kaggle_secrets import UserSecretsClient
    TOKEN = UserSecretsClient().get_secret("GOLPOGRAPH_TOKEN")
except Exception:
    TOKEN = ""
TOKEN = TOKEN or secrets.token_urlsafe(24)

env = dict(os.environ, CUDA_VISIBLE_DEVICES="0", HF_HOME="/tmp/hf_cache", TRITON_CACHE_DIR="/tmp/triton_cache",
           PYTHONUNBUFFERED="1", PYTHONWARNINGS="ignore", HF_HUB_DISABLE_PROGRESS_BARS="1", TQDM_DISABLE="1")

server_cmd = [
    "/tmp/maya_venv/bin/python", "-m", "maya3.server",
    "--ckpt", "maya-research/maya2-native",
    "--host", "127.0.0.1", "--port", str(ENGINE_PORT),
    "--max-seats", str(MAX_SEATS), "--capacity", str(CAPACITY),
    "--queue-deadline-ms", str(QUEUE_DEADLINE_MS), "--http-max-lag-s", "300",
]
proxy_cmd = ["python3", "-m", "golpograph.auth_proxy", "--listen-port", str(PROXY_PORT),
             "--upstream", f"127.0.0.1:{ENGINE_PORT}"]

server_log = open("/tmp/maya3_server.log", "w", buffering=1)
tunnel_log = open("/tmp/cloudflared.log", "w", buffering=1)
server_proc = proxy_proc = tunnel_proc = None


def http_status(url, token=None):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception:
        return None


try:
    server_proc = subprocess.Popen(server_cmd, env=env, stdout=server_log, stderr=subprocess.STDOUT)
    print("Starting maya3.server and loading the model onto the GPU...")
    for attempt in range(180):
        if server_proc.poll() is not None:
            raise RuntimeError("maya3.server exited unexpectedly!")
        if http_status(f"http://127.0.0.1:{ENGINE_PORT}/health") == 200:
            break
        if attempt % 10 == 0:
            print(f"  Waiting for /health == 200... ({attempt * 2}s)")
        time.sleep(2)
    else:
        raise TimeoutError("Server did not become ready within 6 minutes.")

    # The token travels via the environment, not the command line.
    proxy_proc = subprocess.Popen(proxy_cmd, cwd="/tmp/golpograph", env=dict(env, GOLPOGRAPH_TOKEN=TOKEN),
                                  stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    time.sleep(1.5)
    assert http_status(f"http://127.0.0.1:{PROXY_PORT}/health") == 401, "auth proxy should reject requests without a token"
    assert http_status(f"http://127.0.0.1:{PROXY_PORT}/health", TOKEN) == 200, "auth proxy should accept the token"

    print("Server is READY. Starting Cloudflare Tunnel...")
    tunnel_proc = subprocess.Popen(
        ["/tmp/cloudflared", "tunnel", "--url", f"http://127.0.0.1:{PROXY_PORT}", "--no-autoupdate"],
        stdout=tunnel_log, stderr=subprocess.STDOUT,
    )

    public_url = None
    url_re = re.compile(r"https://[a-zA-Z0-9-]+\\.trycloudflare\\.com")
    for _ in range(90):
        if tunnel_proc.poll() is not None:
            break
        m = url_re.search(open("/tmp/cloudflared.log").read())
        if m:
            public_url = m.group(0)
            break
        time.sleep(1)
    if not public_url:
        raise RuntimeError("Could not obtain a trycloudflare.com URL (see /tmp/cloudflared.log).")

    print("=" * 72)
    print(f"SERVER URL   : {public_url}")
    print(f"ACCESS TOKEN : {TOKEN}")
    print("=" * 72)
    print("Paste both into GolpoGraph Voice Studio -> Settings / Connect.")
    print("Treat the token like a password: anyone with the URL AND token can use your GPU.")
    print("Keep this cell running! Interrupt (Stop) the cell to shut everything down.\\n")

    with open("/tmp/maya3_server.log", "r") as lf:
        while True:
            where = lf.tell()
            chunk = lf.read()
            if chunk:
                print(chunk, end="", flush=True)
            else:
                lf.seek(where)
                time.sleep(1)
            for name, proc in (("Server", server_proc), ("Auth proxy", proxy_proc), ("Tunnel", tunnel_proc)):
                if proc.poll() is not None:
                    print(f"\\n[WARN] {name} process stopped.")
                    raise SystemExit
except KeyboardInterrupt:
    print("\\nStopping server, proxy and tunnel...")
except SystemExit:
    pass
except Exception as exc:
    print(f"\\n[ERROR] {exc}")
    print("--- Last 50 lines of /tmp/maya3_server.log ---")
    with open("/tmp/maya3_server.log", "r") as lf:
        print("".join(lf.readlines()[-50:]))
finally:
    for proc in (tunnel_proc, proxy_proc, server_proc):
        if proc is not None and proc.poll() is None:
            proc.terminate()
    server_log.close()
    tunnel_log.close()
'''),
]

nb = {
    "cells": cells,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.11.0"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}
for i, c in enumerate(nb["cells"]):
    c["id"] = f"cell-{i}"

out = Path(__file__).resolve().parent.parent / "notebooks" / "golpograph_kaggle_server.ipynb"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(nb, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print("wrote", out)
