# Memorlace Avatar Studio

Turn one front-facing photo into a cartoon portrait and a rotatable 3D bust on your Windows PC. Export the portrait as PNG or save the bust as GLB or OBJ for use in Blender and other 3D tools.

## Install on Windows

1. Download [Memorlace-Avatar-Studio-Setup-x64.exe](https://github.com/Ndngarcez/memorlace-avatar-studio/releases/latest/download/Memorlace-Avatar-Studio-Setup-x64.exe) and run it on Windows x64.
2. Open **Estúdio de Avatares** from the Start menu or desktop. The first launch needs an internet connection to install dependencies and download public model files.
3. Use a well-lit photo taken straight on. Select **Criar cartoon e modelo 3D** in the Portuguese interface. The download controls on each preview save the results.

After setup, generation runs locally and can work offline. The installer opens the interface in your browser on a loopback address and selects an available port. Photos are processed on your PC. The studio supports CPU inference and CUDA acceleration on compatible NVIDIA graphics cards.

## How it works

- The portrait filter simplifies colors and contours. Background removal and shoulder recovery help prepare the image for reconstruction.
- TripoSR reconstructs the bust. The combined workflow uses the prepared photo for geometry and the cartoon portrait for the front texture.
- You can inspect the bust from any angle. Geometry and texture on the sides and back are estimates from the single input image. The exported mesh is static.

## Run from source

From the repository folder on Windows, run:

```powershell
.\Setup-Estudio.cmd
.\Abrir-TripoSR.cmd
```

Use `Setup-Estudio.cmd -Cpu` to install CPU-only dependencies. Run `.\Start-TripoSR.ps1 -OpenBrowser -Port 0` to select an available port when launching from source.

## Build the Windows installer

Install [NSIS](https://nsis.sourceforge.io/) and obtain the Windows x64 [uv](https://github.com/astral-sh/uv/releases) executable and the accompanying `LICENSE-MIT` and `LICENSE-APACHE` files. The build uses the .NET Framework C# compiler on Windows.

```powershell
.\installer\Build-Estudio.ps1 -Nsis 'C:\path\to\makensis.exe' -UvFiles 'C:\path\to\uv-files'
```

The setup executable is written to `output/instalador/`. The GitHub release installer is unsigned.

## Credits and license

The reconstruction engine and bundled examples come from [TripoSR](https://github.com/VAST-AI-Research/TripoSR) by Tripo AI and Stability AI, based on [upstream commit `107cefd`](https://github.com/VAST-AI-Research/TripoSR/commit/107cefdc244c39106fa830359024f6a2f1c78871). Memorlace adds the local portrait workflow, mesh refinements, and Windows launcher and installer. See the [MIT license](LICENSE).
