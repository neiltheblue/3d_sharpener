import math
import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty, EnumProperty, StringProperty

def _refresh_existing_mouth(context):
    if not context or not getattr(context, "scene", None):
        return
    settings = getattr(context.scene, "ai3d_sharpen_settings", None)
    if settings is None or getattr(settings, "_updating_mouth", False):
        return
    obj = getattr(context, "active_object", None)
    if obj is None or obj.type != 'MESH':
        return
    figure = obj.parent if obj.get("is_ai3d_mouth") else obj
    if figure is None or not any(c.get("is_ai3d_mouth") for c in figure.children):
        return

    settings._updating_mouth = True
    try:
        from .geometry import build_or_update_mouth_object
        from .utils import force_visible_shading
        mouth_obj = build_or_update_mouth_object(context, figure, settings)
        force_visible_shading(context, mouth_obj)
        for o in context.selected_objects:
            o.select_set(False)
        mouth_obj.select_set(True)
        context.view_layer.objects.active = mouth_obj
    finally:
        settings._updating_mouth = False

def _on_mouth_prop_update(self, context):
    _refresh_existing_mouth(context)

def _on_mouth_slider_pos_change(self, context):
    self.mouth_use_custom_pos = False
    _refresh_existing_mouth(context)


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
    mouth_style: EnumProperty(
        name="Mouth Style",
        description="Choose how the customizable mouth is formed on the figure",
        items=[
            ('RAISED', "Raised Lips (Sculpted)", "Adds sculpted upper and lower lips onto the face surface"),
            ('CARVE', "Carved Mouth (Recessed)", "Carves an indented mouth groove or open cavity into the face"),
            ('OPEN_TEETH', "Open Mouth + Teeth", "Sculpts an open expressive mouth with lips and upper/lower teeth"),
        ],
        default='RAISED',
        update=_on_mouth_prop_update,
    )
    mouth_expression: FloatProperty(
        name="Expression (Frown / Smile)",
        description="Curve of the mouth corners (-1.0 = deep frown, 0.0 = neutral, +1.0 = wide smile)",
        default=0.35,
        min=-1.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_mouth_prop_update,
    )
    mouth_openness: FloatProperty(
        name="Mouth Openness",
        description="How wide the mouth is open vertically (0.0 = closed line, 1.0 = wide open)",
        default=0.35,
        min=0.0,
        max=1.0,
        subtype='FACTOR',
        update=_on_mouth_prop_update,
    )
    mouth_width_mm: FloatProperty(
        name="Mouth Width (mm)",
        description="Horizontal width of the mouth in millimeters",
        default=3.0,
        min=0.5,
        max=100.0,
        update=_on_mouth_prop_update,
    )
    mouth_height_mm: FloatProperty(
        name="Mouth Height (mm)",
        description="Vertical thickness/height of the mouth in millimeters",
        default=1.1,
        min=0.2,
        max=60.0,
        update=_on_mouth_prop_update,
    )
    mouth_depth_mm: FloatProperty(
        name="Mouth Depth (mm)",
        description="Protrusion or recess depth of the mouth in millimeters",
        default=0.6,
        min=0.1,
        max=30.0,
        update=_on_mouth_prop_update,
    )
    mouth_curvature: FloatProperty(
        name="Face Wrap Curvature",
        description="Fine-tune corner wrap into the cheeks (-0.5 to 0.1; 0.0 = natural cheek tuck)",
        default=0.0,
        min=-0.5,
        max=0.1,
        step=0.5,
        precision=3,
        update=_on_mouth_prop_update,
    )
    mouth_use_custom_pos: BoolProperty(
        name="Use Custom Click/Cursor Placement",
        description="Keep the position chosen by Click Figure to Place or At 3D Cursor when updating the mouth",
        default=False,
    )
    mouth_pos_z: FloatProperty(
        name="Vertical Position (%)",
        description="Vertical placement along the figure height (0% = bottom, 85% = typical head/face height)",
        default=82.0,
        min=0.0,
        max=100.0,
        subtype='PERCENTAGE',
        update=_on_mouth_slider_pos_change,
    )
    mouth_pos_x: FloatProperty(
        name="Horizontal Offset (%)",
        description="Left/right offset across the figure width",
        default=0.0,
        min=-50.0,
        max=50.0,
        subtype='PERCENTAGE',
        update=_on_mouth_slider_pos_change,
    )
    mouth_facing: EnumProperty(
        name="Facing Axis",
        description="Which side of the figure is the front of the face",
        items=[
            ('-Y', "Front (-Y)", "Standard Blender front view (-Y)"),
            ('+Y', "Back (+Y)", "Opposite (+Y) axis"),
            ('+X', "Right (+X)", "Positive X axis"),
            ('-X', "Left (-X)", "Negative X axis"),
        ],
        default='-Y',
        update=_on_mouth_prop_update,
    )
    mouth_teeth_count: IntProperty(
        name="Teeth / Fangs",
        description="Number of teeth along the upper/lower jaw (for Open Mouth + Teeth)",
        default=6,
        min=2,
        max=12,
        update=_on_mouth_prop_update,
    )

def register():
    bpy.utils.register_class(AI3D_PG_SharpenSettings)
    bpy.types.Scene.ai3d_sharpen_settings = bpy.props.PointerProperty(type=AI3D_PG_SharpenSettings)

def unregister():
    del bpy.types.Scene.ai3d_sharpen_settings
    bpy.utils.unregister_class(AI3D_PG_SharpenSettings)
