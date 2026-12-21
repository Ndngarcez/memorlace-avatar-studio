"""Offline GPU inference and mesh-export smoke test using the bundled chair."""
import os
from pathlib import Path
root = Path(__file__).resolve().parent
os.environ['HF_HOME'] = str(root / '.cache' / 'huggingface')
os.environ['U2NET_HOME'] = str(root / '.cache' / 'rembg')
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['TRANSFORMERS_OFFLINE'] = '1'
import torch
from PIL import Image
from tsr.system import TSR
from tsr.models.isosurface import marching_cubes

assert torch.cuda.is_available(), 'CUDA unavailable'
print('GPU:', torch.cuda.get_device_name(0), flush=True)
# Verify the CPU extractor returns the XYZ convention expected by TripoSR.
field = torch.zeros(8, 10, 12)
field[1:4, 2:6, 3:8] = 1
verts, faces = marching_cubes(field, 0.5)
assert torch.allclose(verts.min(0).values, torch.tensor([2.5, 1.5, 0.5]))
assert len(faces) > 0
model = TSR.from_pretrained('stabilityai/TripoSR', config_name='config.yaml', weight_name='model.ckpt')
model.renderer.set_chunk_size(2048)
model.to('cuda:0')
with torch.no_grad():
    codes = model(Image.open(root / 'examples' / 'chair.png').convert('RGB'), device='cuda:0')
    mesh = model.extract_mesh(codes, True, resolution=128)[0]
assert len(mesh.vertices) > 0 and len(mesh.faces) > 0
output = root / 'output' / 'installation-test.glb'
output.parent.mkdir(exist_ok=True)
mesh.export(output)
print(f'OK: {output} ({len(mesh.vertices)} vertices, {len(mesh.faces)} faces)', flush=True)
