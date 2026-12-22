# 3D Sharpener

A Blender 4.0+ add-on and 4.2+ extension for physically sharpening soft AI-generated STL edges and smoothing large armor plates.

## Features (View3D > Sidebar (N) > 3D Sharpener)

- **Scene & File:** Quick scene reset, STL import & binary STL export with bounds-centered origin and cavity shading, figure framing, and default settings reset.
- **1. Sharpen Edges:**
  - **3D Unsharp Mask:** Enhances armor plate bevels, panel lines, and surface relief relative to a multi-pass smoothed surface.
  - **Crease & Ridge Pinch:** Detects edges above a configurable angle threshold, accentuates ridges/valleys, and pinches surrounding vertices into crisp corners (with Edit Mode edge preview).
- **2. Smooth Large Plates:** Flattens bumpy surface noise across broad plates using volume-preserving Taubin smoothing while locking sharp edges in place.

## Installation

- **Blender 4.2+:** Open **Edit > Preferences > Get Extensions > Install from Disk...** and select `3d_sharpener.zip`.
- **Blender 4.0–4.1:** Open **Edit > Preferences > Add-ons > Install...**, select `3d_sharpener.zip`, and enable **3D Sharpener**.
- **Local Development:** Run `./update_and_reload.sh` to build and deploy into your local Blender config, then press `F3` -> **Reload Scripts** in Blender.
