import math
import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty, EnumProperty, StringProperty

class AI3D_PG_SharpenSettings(bpy.types.PropertyGroup):
    mode: EnumProperty(
        name="Method",
        description="Algorithm used to physically sharpen armor edges",
        items=[
            ('UNSHARP', "3D Unsharp Mask (Detail & Plate Pop)", "Pushes armor plates, bevels, and panel recesses outward/inward relative to smoothed surface"),
            ('CURVATURE', "Crease & Ridge Pinch (Hard Corners)", "Pinches vertices into ridges and grooves to turn rounded AI bevels into sharp corners"),
        ],
        default='UNSHARP',
    )
    blur_radius: IntProperty(
        name="Edge Band Width",
        description="How wide the transition zone is around each armor edge (higher = catches softer AI bevels)",
        default=8,
        min=2,
        max=30,
    )
    angle_threshold: FloatProperty(
        name="Edge Angle Threshold",
        description="Minimum angle between faces to detect as an edge (used in Crease & Ridge Pinch)",
        default=math.radians(22.0),
        min=math.radians(1.0),
        max=math.radians(60.0),
        subtype='ANGLE',
    )
    subdivide_first: BoolProperty(
        name="Subdivide Before Sharpening",
        description="Adds extra triangles so sharpened edges look crisp instead of jagged",
        default=False,
    )
    sharpen_amount: FloatProperty(
        name="Sharpen Strength",
        description="Intensity of the physical geometry change (2.2 = clearly visible, 3.5+ = dramatic)",
        default=0.85,
        min=0.1,
        max=5.0,
        subtype='FACTOR',
    )
    iterations: IntProperty(
        name="Passes",
        description="Number of times to repeat the sharpening pass",
        default=1,
        min=1,
        max=5,
    )
    plate_protect_angle: FloatProperty(
        name="Edge Protection Angle",
        description="Edges sharper than this angle are locked in place while large plates are smoothed",
        default=math.radians(14.0),
        min=math.radians(2.0),
        max=math.radians(60.0),
        subtype='ANGLE',
    )
    plate_smooth_strength: FloatProperty(
        name="Plate Smooth Strength",
        description="How strongly bumpy noise on large armor plates is flattened",
        default=0.6,
        min=0.05,
        max=1.0,
        subtype='FACTOR',
    )
    is_working: BoolProperty(
        name="Is Working",
        default=False,
    )
    status_msg: StringProperty(
        name="Status Message",
        default="",
    )
    plate_smooth_passes: IntProperty(
        name="Plate Smooth Passes",
        description="Number of smoothing passes across large armor plates",
        default=6,
        min=1,
        max=25,
    )

def register():
    bpy.utils.register_class(AI3D_PG_SharpenSettings)
    bpy.types.Scene.ai3d_sharpen_settings = bpy.props.PointerProperty(type=AI3D_PG_SharpenSettings)

def unregister():
    del bpy.types.Scene.ai3d_sharpen_settings
    bpy.utils.unregister_class(AI3D_PG_SharpenSettings)
