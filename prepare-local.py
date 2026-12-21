"""Download public model files once, into this installation's cache."""
import os
from pathlib import Path

root = Path(__file__).resolve().parent
os.environ['HF_HOME'] = str(root / '.cache' / 'huggingface')
os.environ['U2NET_HOME'] = str(root / '.cache' / 'rembg')
os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
from huggingface_hub import hf_hub_download
for repo, filename in [('stabilityai/TripoSR', 'config.yaml'), ('stabilityai/TripoSR', 'model.ckpt'), ('facebook/dino-vitb16', 'config.json')]:
    print(f'Downloading {repo}/{filename}', flush=True)
    hf_hub_download(repo_id=repo, filename=filename)
import rembg
rembg.new_session(providers=['CPUExecutionProvider'])
print('Local models ready.', flush=True)
