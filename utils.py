import math
import bpy

def ensure_single_user_and_apply_scale(obj):
    if obj.data.users > 1:
        obj.data = obj.data.copy()

    sx, sy, sz = obj.scale
    if abs(sx - 1.0) > 1e-6 or abs(sy - 1.0) > 1e-6 or abs(sz - 1.0) > 1e-6:
        for v in obj.data.vertices:
            v.co.x *= sx
            v.co.y *= sy
            v.co.z *= sz
        obj.scale = (1.0, 1.0, 1.0)
        obj.data.update()

def force_visible_shading(context, obj):
    for poly in obj.data.polygons:
        poly.use_smooth = True
    if hasattr(obj.data, "use_auto_smooth"):
        obj.data.use_auto_smooth = True
        obj.data.auto_smooth_angle = math.radians(22.0)
    obj.data.update()

    for area in context.screen.areas:
        if area.type == 'VIEW_3D':
            for space in area.spaces:
                if space.type == 'VIEW_3D':
                    space.shading.type = 'SOLID'
                    space.shading.show_cavity = True
                    space.shading.cavity_type = 'BOTH'
                    space.shading.cavity_ridge_factor = 1.5
                    space.shading.cavity_valley_factor = 1.5

def frame_object_in_viewport(context, obj):
    for area in context.screen.areas:
        if area.type == 'VIEW_3D':
            for region in area.regions:
                if region.type == 'WINDOW':
                    with context.temp_override(area=area, region=region):
                        bpy.ops.view3d.view_selected(use_all_regions=False)
                    break

def update_ui_progress(context, wm, message, step_fraction):
    """Updates both the panel status message and the Blender cursor progress bar."""
    context.scene.ai3d_sharpen_settings.status_msg = message
    wm.progress_update(step_fraction)
    bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1)
