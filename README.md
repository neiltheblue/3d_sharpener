# 3D Sharpener (Blender 4.0+ Add-on)

AI-generated STL mesh sharpener, plate smoother, and customizable facial feature builder for Blender 4.0+.

## Features
- **Detail-Preserving Edge Sharpening**: Bilateral normal filtering and continuous-crease pinching to restore crisp edges on soft AI-generated STL models without flattening fine surface details.
- **Large Plate Smoothing**: Angle-protected Taubin smoothing to remove bumpy scan/AI artifacts across armor plates and flat surfaces while keeping sharp bevels intact.
- **Customizable 3D Mouth Tool**:
  - **Three Mouth Styles**: Raised Lips (Sculpted), Carved Mouth (Boolean Cutout), and Open Mouth + Teeth.
  - **Interactive Placement**: Click directly on the figure surface in the 3D Viewport, snap to the 3D Cursor, or position via percentage sliders.
  - **Real-Time Live Sliders**: Adjust Expression (Frown/Smile), Mouth Openness, Width/Height/Depth (mm), Teeth Count, and Face Wrap Curvature with instant viewport updates.
  - **Mesh Merging & Seam Blending**: Non-destructive preview with one-click merge/carve into the figure mesh for watertight STL export.

## Installation
1. Download `sharpener_3d.zip` from the Releases page.
2. In Blender, open **Edit > Preferences > Add-ons > Install...** (or **Get Extensions > Install from Disk** in 4.2+), select the zip file, and enable it.
3. Open the **3D Viewport Sidebar (`N`) > 3D Sharpener**.

## Usage
1. Import or select your STL mesh in the **Scene & File** section.
2. Run **Sharpen Edges** or **Smooth Large Plates** to refine the base sculpt.
3. Open **3. Customizable Mouth**, click **Click Figure to Place** (or **At 3D Cursor**), fine-tune the expression and dimensions live, and click **Apply Mouth to Mesh** before exporting your STL.
