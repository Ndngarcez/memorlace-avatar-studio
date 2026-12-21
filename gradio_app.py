import argparse
import os
import tempfile

import gradio as gr
import numpy as np
import rembg
import torch
import trimesh
from PIL import Image
from functools import partial

from tsr.cartoon import cartoonize, find_front_face, prepare_photo, restore_shoulders
from tsr.portrait_texture import align_reference, apply_portrait_texture, refine_lower_face, round_bust_base
from tsr.system import TSR
from tsr.utils import remove_background, resize_foreground, to_gradio_3d_orientation

if torch.cuda.is_available():
    device = "cuda:0"
else:
    device = "cpu"

model = TSR.from_pretrained(
    "stabilityai/TripoSR",
    config_name="config.yaml",
    weight_name="model.ckpt",
)

# adjust the chunk size to balance between speed and memory usage
model.renderer.set_chunk_size(4096)
model.to(device)

rembg_session = rembg.new_session(providers=["CPUExecutionProvider"])


def check_input_image(input_image):
    if input_image is None:
        raise gr.Error("Carrega primeiro uma fotografia ou ilustração.")


def isolate_subject(image):
    subject = remove_background(image.convert("RGBA"), rembg_session)
    bounds = subject.getchannel("A").getbbox()
    if bounds is None or min(bounds[2] - bounds[0], bounds[3] - bounds[1]) < 2:
        raise gr.Error("Não consegui separar a pessoa do fundo. Experimenta outra fotografia ou desativa a remoção de fundo.")
    return subject


def prepare_reconstruction(image, do_remove_background, foreground_ratio):
    if do_remove_background:
        image = resize_foreground(image, foreground_ratio)
    if image.mode != "RGBA":
        return image.convert("RGB")
    gray = Image.new("RGBA", image.size, (128, 128, 128, 255))
    return Image.alpha_composite(gray, image).convert("RGB")


def preprocess(input_image, do_remove_background, foreground_ratio):
    if not do_remove_background:
        check_input_image(input_image)
        return input_image
    return resize_foreground(prepare_portrait(input_image, True), foreground_ratio)


def prepare_portrait(input_image, do_remove_background):
    check_input_image(input_image)
    image = prepare_photo(input_image)
    if do_remove_background:
        image = restore_shoulders(image, isolate_subject(image))
    return image


def create_cartoon(input_image, do_remove_background):
    return cartoonize(prepare_portrait(input_image, do_remove_background))


def preprocess_cartoon(input_image, do_remove_background, foreground_ratio):
    portrait = prepare_portrait(input_image, do_remove_background)
    cartoon = cartoonize(portrait)
    if not do_remove_background:
        return cartoon, cartoon, portrait
    return cartoon, resize_foreground(cartoon, foreground_ratio), resize_foreground(portrait, foreground_ratio)


def set_glb_material(tree):
    tree["materials"] = [{"pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 0.9}}]
    for model in tree["meshes"]:
        for primitive in model["primitives"]:
            primitive["material"] = 0


@torch.inference_mode()
def generate(image, mc_resolution, formats=("obj", "glb"), portrait_texture=None):
    prepared = prepare_reconstruction(image, False, 1)
    scene_codes = model(prepared, device=device)
    mesh = model.extract_mesh(scene_codes, True, resolution=mc_resolution)[0]
    textured = None
    if portrait_texture is not None:
        parts = mesh.split(only_watertight=False)
        substantial = [part for part in parts if len(part.faces) >= max(12, len(mesh.faces) // 4000)]
        if substantial:
            mesh = trimesh.util.concatenate(substantial)
        trimesh.smoothing.filter_taubin(mesh, lamb=0.45, nu=0.48, iterations=8)
        alignment = align_reference(mesh, portrait_texture)
        if alignment is not None:
            refine_lower_face(mesh, alignment)
            if alignment[3] is not None:
                round_bust_base(mesh)
            if "glb" in formats:
                textured = apply_portrait_texture(mesh, alignment, source_image=portrait_texture)
    if textured is not None:
        textured = to_gradio_3d_orientation(textured)
    mesh = to_gradio_3d_orientation(mesh)
    rv = []
    for format in formats:
        with tempfile.NamedTemporaryFile(suffix=f".{format}", delete=False) as mesh_path:
            path = mesh_path.name
        if format == "glb":
            if textured is not None:
                textured.export(path, include_normals=True)
            else:
                mesh.export(path, include_normals=True, tree_postprocessor=set_glb_material)
        else:
            mesh.export(path)
        rv.append(path)
    return rv


def generate_cartoon(reference, mc_resolution, photo):
    use_photo = photo is not None and photo.getchannel("A").getextrema()[0] < 128
    return generate(photo if use_photo else reference, mc_resolution, portrait_texture=reference)


def generate_original(image, mc_resolution):
    reference = None
    if image.mode == "RGBA" and image.getchannel("A").getextrema()[0] < 128:
        composite = prepare_reconstruction(image, False, 1)
        if find_front_face(np.asarray(composite)) is not None:
            reference = image
    return generate(image, mc_resolution, portrait_texture=reference)


def run_example(image_pil):
    preprocessed = preprocess(image_pil, False, 0.9)
    mesh_name_obj, mesh_name_glb = generate(preprocessed, 256, ["obj", "glb"])
    return preprocessed, mesh_name_obj, mesh_name_glb


with gr.Blocks(
    title="Retratos 3D — Memorlace",
    analytics_enabled=False,
) as interface:
    gr.Markdown(
        """
    # Estúdio de Avatares
    Carrega uma fotografia frontal e escolhe **Criar cartoon e modelo 3D**.
    Podes guardar o retrato em PNG e o busto em GLB ou OBJ. Arrasta no visor para rodar o busto.
    """
    )
    with gr.Row(variant="panel"):
        with gr.Column():
            with gr.Row():
                input_image = gr.Image(
                    label="Fotografia ou ilustração frontal",
                    image_mode="RGBA",
                    sources="upload",
                    type="pil",
                    elem_id="content_image",
                )
                cartoon_image = gr.Image(
                    label="Retrato cartoon",
                    image_mode="RGBA",
                    format="png",
                    interactive=False,
                    show_download_button=True,
                )
            with gr.Accordion("Imagem usada para a forma 3D", open=False):
                processed_image = gr.Image(
                    label="Referência 3D", type="pil", image_mode="RGBA", format="png", interactive=False
                )
            cartoon_reference = gr.State()
            with gr.Row():
                with gr.Group():
                    do_remove_background = gr.Checkbox(
                        label="Remover fundo", value=True
                    )
                    foreground_ratio = gr.Slider(
                        label="Ocupação da figura",
                        minimum=0.5,
                        maximum=1.0,
                        value=0.85,
                        step=0.05,
                    )
                    mc_resolution = gr.Slider(
                        label="Resolução da malha",
                        minimum=32,
                        maximum=320,
                        value=192 if device.startswith("cuda") else 128,
                        step=32
                    )
            with gr.Row():
                preview_cartoon = gr.Button("Pré-visualizar cartoon")
                submit_cartoon = gr.Button("Criar cartoon e modelo 3D", variant="primary")
                submit = gr.Button("Gerar 3D da imagem original", elem_id="generate")
        with gr.Column():
            with gr.Tab("GLB"):
                output_model_glb = gr.Model3D(
                    label="Modelo 3D em GLB",
                    camera_position=(-90, 90, None),
                    height=320,
                    interactive=False,
                )
            with gr.Tab("OBJ"):
                output_model_obj = gr.Model3D(
                    label="Modelo 3D em OBJ",
                    camera_position=(-90, 90, None),
                    height=320,
                    interactive=False,
                )
    with gr.Row(variant="panel"):
        gr.Examples(
            examples=[
                "examples/hamburger.png",
                "examples/poly_fox.png",
                "examples/robot.png",
                "examples/teapot.png",
                "examples/tiger_girl.png",
                "examples/horse.png",
                "examples/flamingo.png",
                "examples/unicorn.png",
                "examples/chair.png",
                "examples/iso_house.png",
                "examples/marble.png",
                "examples/police_woman.png",
                "examples/captured.jpeg",
            ],
            inputs=[input_image],
            outputs=[processed_image, output_model_obj, output_model_glb],
            cache_examples=False,
            fn=partial(run_example),
            label="Exemplos de reconstrução 3D",
            examples_per_page=20,
        )
    preview_cartoon.click(
        fn=create_cartoon,
        inputs=[input_image, do_remove_background],
        outputs=[cartoon_image],
    )
    submit_cartoon.click(
        fn=preprocess_cartoon,
        inputs=[input_image, do_remove_background, foreground_ratio],
        outputs=[cartoon_image, cartoon_reference, processed_image],
    ).success(
        fn=generate_cartoon,
        inputs=[cartoon_reference, mc_resolution, processed_image],
        outputs=[output_model_obj, output_model_glb],
    )
    submit.click(
        fn=preprocess,
        inputs=[input_image, do_remove_background, foreground_ratio],
        outputs=[processed_image],
    ).success(
        fn=generate_original,
        inputs=[processed_image, mc_resolution],
        outputs=[output_model_obj, output_model_glb],
    )



if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--username', type=str, default=None, help='Username for authentication')
    parser.add_argument('--password', type=str, default=None, help='Password for authentication')
    parser.add_argument('--port', type=int, default=7860, help='Port to run the server listener on (0 selects a free port)')
    parser.add_argument('--open-browser', action='store_true', help='Open the local studio after startup')
    parser.add_argument("--listen", action='store_true', help="launch gradio with 0.0.0.0 as server name, allowing to respond to network requests")
    parser.add_argument("--share", action='store_true', help="use share=True for gradio and make the UI accessible through their site")
    parser.add_argument("--queuesize", type=int, default=1, help="launch gradio queue max_size")
    args = parser.parse_args()
    interface.queue(max_size=args.queuesize)
    ready_file = os.environ.get("MEMORLACE_STUDIO_READY_FILE")
    _, local_url, _ = interface.launch(
        auth=(args.username, args.password) if (args.username and args.password) else None,
        share=args.share,
        server_name="0.0.0.0" if args.listen else "127.0.0.1",
        inbrowser=args.open_browser,
        server_port=args.port or None,
        prevent_thread_lock=bool(ready_file),
    )
    if ready_file:
        with open(ready_file, "w", encoding="utf-8") as file:
            file.write(local_url)
        interface.block_thread()
