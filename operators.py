import math
import bpy
import bmesh
from bpy.props import StringProperty
from bpy_extras import view3d_utils
from mathutils import Vector
from bpy_extras.io_utils import ExportHelper, ImportHelper

from .geometry import (
    auto_size_mouth_to_figure,
    _eval_lip_centerlines,
    build_mouth_cavity_bmesh,
    build_or_update_mouth_object,
    place_mouth_at_world_hit,
    run_curvature_pinch,
    run_smooth_large_plates,
    run_unsharp_mask,
)
from .utils import (
    ensure_single_user_and_apply_scale,
    force_visible_shading,
    frame_object_in_viewport,
    update_ui_progress,
)

class AI3D_OT_DeleteScene(bpy.types.Operator):
    bl_idname = "scene.ai3d_delete_scene"
    bl_label = "Delete Scene"
    bl_description = "Delete all objects and meshes in the current scene"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return not context.scene.ai3d_sharpen_settings.is_working

    def execute(self, context):
        settings = context.scene.ai3d_sharpen_settings
        wm = context.window_manager
        settings.is_working = True
        wm.progress_begin(0.0, 1.0)

        try:
            update_ui_progress(context, wm, "Clearing scene...", 0.35)
            if context.active_object and context.active_object.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')

            for obj in list(bpy.data.objects):
                bpy.data.objects.remove(obj, do_unlink=True)

            update_ui_progress(context, wm, "Purging unused meshes...", 0.80)
            for mesh in list(bpy.data.meshes):
                if mesh.users == 0:
                    bpy.data.meshes.remove(mesh)

            self.report({'INFO'}, "Scene cleared.")
            return {'FINISHED'}
        finally:
            wm.progress_end()
            settings.is_working = False
            settings.status_msg = ""

class AI3D_OT_LoadSTL(bpy.types.Operator, ImportHelper):
    bl_idname = "import_mesh.ai3d_load_stl"
    bl_label = "Load STL"
    bl_description = "Import an STL figure, center it, and frame it in the viewport"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".stl"
    filter_glob: StringProperty(default="*.stl;*.STL", options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return not context.scene.ai3d_sharpen_settings.is_working

    def execute(self, context):
        settings = context.scene.ai3d_sharpen_settings
        wm = context.window_manager
        settings.is_working = True
        wm.progress_begin(0.0, 1.0)

        try:
            update_ui_progress(context, wm, "Importing STL mesh...", 0.25)
            if context.active_object and context.active_object.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')

            bpy.ops.object.select_all(action='DESELECT')

            if hasattr(bpy.ops.wm, "stl_import"):
                bpy.ops.wm.stl_import(filepath=self.filepath)
            else:
                bpy.ops.import_mesh.stl(filepath=self.filepath)

            imported = context.selected_objects
            if not imported:
                self.report({'WARNING'}, "No mesh found in STL file.")
                return {'CANCELLED'}

            update_ui_progress(context, wm, "Centering & framing figure...", 0.75)
            obj = imported[0]
            context.view_layer.objects.active = obj
            ensure_single_user_and_apply_scale(obj)

            bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')
            obj.location = (0.0, 0.0, 0.0)

            force_visible_shading(context, obj)
            auto_size_mouth_to_figure(obj, settings)
            frame_object_in_viewport(context, obj)

            self.report({'INFO'}, f"Loaded '{obj.name}' ({len(obj.data.polygons):,} faces)")
            return {'FINISHED'}
        finally:
            wm.progress_end()
            settings.is_working = False
            settings.status_msg = ""

class AI3D_OT_SharpenArmorEdges(bpy.types.Operator):
    bl_idname = "mesh.ai3d_sharpen_armor"
    bl_label = "Sharpen Armor Edges"
    bl_description = "Visibly sharpen soft AI armor edges, ridges, and grooves"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return (
            obj is not None
            and obj.type == 'MESH'
            and not context.scene.ai3d_sharpen_settings.is_working
        )

    def execute(self, context):
        obj = context.active_object
        settings = context.scene.ai3d_sharpen_settings
        wm = context.window_manager

        settings.is_working = True
        wm.progress_begin(0.0, 1.0)

        try:
            update_ui_progress(context, wm, "Preparing mesh...", 0.15)
            if obj.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')

            ensure_single_user_and_apply_scale(obj)

            if settings.mode == 'UNSHARP':
                update_ui_progress(context, wm, "Sharpening edges (Detail-Preserving)...", 0.45)
                run_unsharp_mask(
                    obj,
                    amount=settings.sharpen_amount,
                    blur_steps=settings.blur_radius,
                    iterations=settings.iterations,
                    subdivide_first=settings.subdivide_first,
                )
            else:
                update_ui_progress(context, wm, "Pinching creases & ridges...", 0.45)
                run_curvature_pinch(
                    obj,
                    angle_rad=settings.angle_threshold,
                    amount=settings.sharpen_amount,
                    iterations=settings.iterations,
                    subdivide_first=settings.subdivide_first,
                )

            if settings.subdivide_first:
                settings.subdivide_first = False

            update_ui_progress(context, wm, "Updating viewport shading...", 0.90)
            force_visible_shading(context, obj)

            self.report({'INFO'}, f"Sharpening complete! ({len(obj.data.polygons):,} faces)")
            return {'FINISHED'}
        finally:
            wm.progress_end()
            settings.is_working = False
            settings.status_msg = ""

class AI3D_OT_SmoothLargePlates(bpy.types.Operator):
    bl_idname = "mesh.ai3d_smooth_large_plates"
    bl_label = "Smooth Large Plates"
    bl_description = "Flatten bumpy AI noise across broad armor plates while keeping sharp edges locked"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return (
            obj is not None
            and obj.type == 'MESH'
            and not context.scene.ai3d_sharpen_settings.is_working
        )

    def execute(self, context):
        obj = context.active_object
        settings = context.scene.ai3d_sharpen_settings
        wm = context.window_manager

        settings.is_working = True
        wm.progress_begin(0.0, 1.0)

        try:
            update_ui_progress(context, wm, "Preparing mesh...", 0.15)
            if obj.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')

            ensure_single_user_and_apply_scale(obj)

            update_ui_progress(context, wm, "Smoothing large plates...", 0.50)
            run_smooth_large_plates(
                obj,
                protect_angle_rad=settings.plate_protect_angle,
                strength=settings.plate_smooth_strength,
                passes=settings.plate_smooth_passes,
            )

            update_ui_progress(context, wm, "Updating viewport shading...", 0.90)
            force_visible_shading(context, obj)

            self.report({'INFO'}, "Large armor plates smoothed!")
            return {'FINISHED'}
        finally:
            wm.progress_end()
            settings.is_working = False
            settings.status_msg = ""

class AI3D_OT_ZoomToFigure(bpy.types.Operator):
    bl_idname = "view3d.ai3d_zoom_to_figure"
    bl_label = "Zoom to Figure"
    bl_description = "Frame and center the active figure in the 3D Viewport"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return (
            context.active_object is not None
            and not context.scene.ai3d_sharpen_settings.is_working
        )

    def execute(self, context):
        obj = context.active_object
        obj.select_set(True)
        frame_object_in_viewport(context, obj)
        return {'FINISHED'}

class AI3D_OT_ResetDefaults(bpy.types.Operator):
    bl_idname = "scene.ai3d_reset_defaults"
    bl_label = "Reset Defaults"
    bl_description = "Reset all 3D Sharpener settings back to default values"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return not context.scene.ai3d_sharpen_settings.is_working

    def execute(self, context):
        settings = context.scene.ai3d_sharpen_settings
        settings.mode = 'UNSHARP'
        settings.blur_radius = 8
        settings.angle_threshold = math.radians(22.0)
        settings.subdivide_first = False
        settings.sharpen_amount = 0.85
        settings.iterations = 1
        settings.plate_protect_angle = math.radians(14.0)
        settings.plate_smooth_strength = 0.6
        settings.plate_smooth_passes = 6
        self.report({'INFO'}, "3D Sharpener settings reset to defaults.")
        return {'FINISHED'}

class AI3D_OT_SelectSharpArmorEdges(bpy.types.Operator):
    bl_idname = "mesh.ai3d_select_sharp_edges"
    bl_label = "Preview Detected Edges"
    bl_description = "Highlight edges detected by the Angle Threshold in Edit Mode"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return (
            obj is not None
            and obj.type == 'MESH'
            and not context.scene.ai3d_sharpen_settings.is_working
        )

    def execute(self, context):
        settings = context.scene.ai3d_sharpen_settings
        wm = context.window_manager
        settings.is_working = True
        wm.progress_begin(0.0, 1.0)

        try:
            update_ui_progress(context, wm, "Detecting sharp edges...", 0.50)
            if context.active_object.mode != 'EDIT':
                bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_mode(type='EDGE')
            bpy.ops.mesh.select_all(action='DESELECT')
            bpy.ops.mesh.edges_select_sharp(sharpness=settings.angle_threshold)
            return {'FINISHED'}
        finally:
            wm.progress_end()
            settings.is_working = False
            settings.status_msg = ""

class AI3D_OT_ExportSTL(bpy.types.Operator, ExportHelper):
    bl_idname = "export_mesh.ai3d_export_stl"
    bl_label = "Export STL"
    bl_description = "Export the active sharpened mesh as a binary STL file"
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = ".stl"
    filter_glob: StringProperty(default="*.stl;*.STL", options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return (
            obj is not None
            and obj.type == 'MESH'
            and not context.scene.ai3d_sharpen_settings.is_working
        )

    def invoke(self, context, event):
        obj = context.active_object
        if obj:
            safe_name = "".join(c if c.isalnum() or c in ("_", "-", ".") else "_" for c in obj.name)
            self.filepath = f"{safe_name}.stl"
        return super().invoke(context, event)

    def execute(self, context):
        obj = context.active_object
        settings = context.scene.ai3d_sharpen_settings
        wm = context.window_manager

        settings.is_working = True
        wm.progress_begin(0.0, 1.0)

        try:
            update_ui_progress(context, wm, f"Preparing '{obj.name}' for STL export...", 0.30)
            if obj.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')

            ensure_single_user_and_apply_scale(obj)

            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            context.view_layer.objects.active = obj

            update_ui_progress(context, wm, "Writing STL file...", 0.70)
            if hasattr(bpy.ops.wm, "stl_export"):
                bpy.ops.wm.stl_export(
                    filepath=self.filepath,
                    export_selected_objects=True,
                    ascii_format=False,
                )
            else:
                bpy.ops.export_mesh.stl(
                    filepath=self.filepath,
                    use_selection=True,
                    ascii=False,
                )

            self.report({'INFO'}, f"Exported STL to '{self.filepath}'")
            return {'FINISHED'}
        finally:
            wm.progress_end()
            settings.is_working = False
            settings.status_msg = ""

class AI3D_OT_ClickPlaceMouth(bpy.types.Operator):
    bl_idname = "view3d.ai3d_click_place_mouth"
    bl_label = "Place Mouth by Click"
    bl_description = "Left-click anywhere on the figure in the 3D Viewport to place the mouth there (Esc/Right-Click to cancel)"
    bl_options = {'REGISTER', 'UNDO'}

    _figure_obj = None

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return (
            obj is not None
            and obj.type == 'MESH'
            and context.area is not None
            and context.area.type == 'VIEW_3D'
            and not context.scene.ai3d_sharpen_settings.is_working
        )

    def invoke(self, context, event):
        obj = context.active_object
        if obj.get("is_ai3d_mouth") and obj.parent and obj.parent.type == 'MESH':
            obj = obj.parent
        self._figure_obj = obj
        if self._figure_obj.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        ensure_single_user_and_apply_scale(self._figure_obj)
        context.window.cursor_set('CROSSHAIR')
        context.workspace.status_text_set("Left-click on the figure surface to place the mouth (Right-Click / Esc to cancel)")
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _cleanup(self, context):
        context.window.cursor_set('DEFAULT')
        context.workspace.status_text_set(None)

    def modal(self, context, event):
        if event.type in {'RIGHTMOUSE', 'ESC'}:
            self._cleanup(context)
            self.report({'INFO'}, "Mouth placement cancelled.")
            return {'CANCELLED'}

        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            region = context.region
            rv3d = context.region_data
            if region is None or rv3d is None:
                self._cleanup(context)
                return {'CANCELLED'}

            coord = (event.mouse_region_x, event.mouse_region_y)
            ray_origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, coord)
            ray_vector = view3d_utils.region_2d_to_vector_3d(region, rv3d, coord)

            depsgraph = context.evaluated_depsgraph_get()
            eval_obj = self._figure_obj.evaluated_get(depsgraph)
            world_mat = self._figure_obj.matrix_world
            inv_world = world_mat.inverted()
            normal_mat = world_mat.to_3x3().inverted().transposed()

            local_origin = inv_world @ ray_origin
            local_target = inv_world @ (ray_origin + ray_vector * 1000.0)
            local_dir = (local_target - local_origin).normalized()

            hit, local_loc, local_norm, _ = eval_obj.ray_cast(local_origin, local_dir)
            if not hit:
                self.report({'WARNING'}, "Missed figure mesh—click directly on the figure surface.")
                return {'RUNNING_MODAL'}

            world_loc = world_mat @ local_loc
            world_norm = (normal_mat @ local_norm).normalized()

            settings = context.scene.ai3d_sharpen_settings
            mouth_obj = place_mouth_at_world_hit(context, self._figure_obj, settings, world_loc, world_norm)
            force_visible_shading(context, mouth_obj)

            bpy.ops.object.select_all(action='DESELECT')
            mouth_obj.select_set(True)
            context.view_layer.objects.active = mouth_obj

            self._cleanup(context)
            self.report({'INFO'}, "Placed mouth at clicked surface point!")
            return {'FINISHED'}

        return {'PASS_THROUGH'}

class AI3D_OT_PlaceMouthAtCursor(bpy.types.Operator):
    bl_idname = "mesh.ai3d_place_mouth_at_cursor"
    bl_label = "Place at 3D Cursor"
    bl_description = "Snap the customizable mouth onto the figure surface closest to the 3D Cursor"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return (
            obj is not None
            and obj.type == 'MESH'
            and not context.scene.ai3d_sharpen_settings.is_working
        )

    def execute(self, context):
        obj = context.active_object
        if obj.get("is_ai3d_mouth") and obj.parent and obj.parent.type == 'MESH':
            obj = obj.parent
        if obj.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        ensure_single_user_and_apply_scale(obj)
        depsgraph = context.evaluated_depsgraph_get()
        eval_obj = obj.evaluated_get(depsgraph)
        world_mat = obj.matrix_world
        inv_world = world_mat.inverted()
        normal_mat = world_mat.to_3x3().inverted().transposed()

        cursor_local = inv_world @ context.scene.cursor.location
        hit, local_loc, local_norm, _ = eval_obj.closest_point_on_mesh(cursor_local)
        if not hit:
            self.report({'WARNING'}, "Could not find surface point near 3D Cursor.")
            return {'CANCELLED'}

        world_loc = world_mat @ local_loc
        world_norm = (normal_mat @ local_norm).normalized()

        settings = context.scene.ai3d_sharpen_settings
        mouth_obj = place_mouth_at_world_hit(context, obj, settings, world_loc, world_norm)
        force_visible_shading(context, mouth_obj)

        bpy.ops.object.select_all(action='DESELECT')
        mouth_obj.select_set(True)
        context.view_layer.objects.active = mouth_obj

        self.report({'INFO'}, "Snapped mouth to figure surface at 3D Cursor.")
        return {'FINISHED'}

class AI3D_OT_AddOrUpdateMouth(bpy.types.Operator):
    bl_idname = "mesh.ai3d_add_update_mouth"
    bl_label = "Add / Update Mouth"
    bl_description = "Place or update a customizable 3D mouth onto the active figure"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return (
            obj is not None
            and obj.type == 'MESH'
            and not context.scene.ai3d_sharpen_settings.is_working
        )

    def execute(self, context):
        obj = context.active_object
        if obj.get("is_ai3d_mouth") and obj.parent and obj.parent.type == 'MESH':
            obj = obj.parent
            context.view_layer.objects.active = obj

        settings = context.scene.ai3d_sharpen_settings
        if obj.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')

        ensure_single_user_and_apply_scale(obj)
        mouth_obj = build_or_update_mouth_object(context, obj, settings)
        force_visible_shading(context, mouth_obj)

        bpy.ops.object.select_all(action='DESELECT')
        mouth_obj.select_set(True)
        context.view_layer.objects.active = mouth_obj
        frame_object_in_viewport(context, mouth_obj)

        self.report({'INFO'}, f"Updated customizable mouth on '{obj.name}' (width: {mouth_obj.dimensions.x:.4f})")
        return {'FINISHED'}

def _blend_mouth_seam_on_figure(figure_obj, mouth_center_local, blend_radius):
    """
    Runs a localized Taubin smoothing pass around the mouth join zone so the lips
    merge organically into the figure's skin without a sharp seam or square ridge.
    """
    bm = bmesh.new()
    bm.from_mesh(figure_obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()

    # Select vertices within `blend_radius` of the mouth center
    active_indices = [
        v.index for v in bm.verts
        if (v.co - mouth_center_local).length <= blend_radius
    ]
    if not active_indices:
        bm.free()
        return

    neighbors = {
        vi: [e.other_vert(bm.verts[vi]).index for e in bm.verts[vi].link_edges]
        for vi in active_indices
    }

    lam = 0.42
    mu = -0.43
    for _ in range(4):
        coords_1 = {vi: bm.verts[vi].co.copy() for vi in active_indices}
        for vi in active_indices:
            nbrs = neighbors[vi]
            if not nbrs:
                continue
            dist_w = max(0.0, 1.0 - ((bm.verts[vi].co - mouth_center_local).length / blend_radius))
            avg = sum((bm.verts[ni].co for ni in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
            coords_1[vi] = bm.verts[vi].co.lerp(avg, lam * (dist_w ** 0.7))
        for vi, co in coords_1.items():
            bm.verts[vi].co = co

        coords_2 = {vi: bm.verts[vi].co.copy() for vi in active_indices}
        for vi in active_indices:
            nbrs = neighbors[vi]
            if not nbrs:
                continue
            dist_w = max(0.0, 1.0 - ((bm.verts[vi].co - mouth_center_local).length / blend_radius))
            avg = sum((bm.verts[ni].co for ni in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
            delta = avg - bm.verts[vi].co
            coords_2[vi] = bm.verts[vi].co + delta * (mu * (dist_w ** 0.7))
        for vi, co in coords_2.items():
            bm.verts[vi].co = co

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        if (f.calc_center_median() - mouth_center_local).length <= blend_radius:
            f.smooth = True
    bm.normal_update()
    bm.to_mesh(figure_obj.data)
    bm.free()
    figure_obj.data.update()

def _blend_mouth_seam_on_figure(figure_obj, mouth_center_local, blend_radius):
    """
    Runs a localized Taubin smoothing pass around the mouth join zone so the lips
    merge organically into the figure's skin without a sharp seam or square ridge.
    """
    bm = bmesh.new()
    bm.from_mesh(figure_obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()

    # Select vertices within `blend_radius` of the mouth center
    active_indices = [
        v.index for v in bm.verts
        if (v.co - mouth_center_local).length <= blend_radius
    ]
    if not active_indices:
        bm.free()
        return

    neighbors = {
        vi: [e.other_vert(bm.verts[vi]).index for e in bm.verts[vi].link_edges]
        for vi in active_indices
    }

    lam = 0.42
    mu = -0.43
    for _ in range(4):
        coords_1 = {vi: bm.verts[vi].co.copy() for vi in active_indices}
        for vi in active_indices:
            nbrs = neighbors[vi]
            if not nbrs:
                continue
            dist_w = max(0.0, 1.0 - ((bm.verts[vi].co - mouth_center_local).length / blend_radius))
            avg = sum((bm.verts[ni].co for ni in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
            coords_1[vi] = bm.verts[vi].co.lerp(avg, lam * (dist_w ** 0.7))
        for vi, co in coords_1.items():
            bm.verts[vi].co = co

        coords_2 = {vi: bm.verts[vi].co.copy() for vi in active_indices}
        for vi in active_indices:
            nbrs = neighbors[vi]
            if not nbrs:
                continue
            dist_w = max(0.0, 1.0 - ((bm.verts[vi].co - mouth_center_local).length / blend_radius))
            avg = sum((bm.verts[ni].co for ni in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
            delta = avg - bm.verts[vi].co
            coords_2[vi] = bm.verts[vi].co + delta * (mu * (dist_w ** 0.7))
        for vi, co in coords_2.items():
            bm.verts[vi].co = co

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        if (f.calc_center_median() - mouth_center_local).length <= blend_radius:
            f.smooth = True
    bm.normal_update()
    bm.to_mesh(figure_obj.data)
    bm.free()
    figure_obj.data.update()

def _subdivide_mouth_zone(figure_obj, mouth_center_local, zone_radius, target_edge_len):
    """Locally increases polygon density around the mouth area so Boolean cuts are smooth."""
    bm = bmesh.new()
    bm.from_mesh(figure_obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()

    for _ in range(3):
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        edges_to_split = [
            e for e in bm.edges
            if e.calc_length() > target_edge_len
            and (((e.verts[0].co + e.verts[1].co) * 0.5) - mouth_center_local).length <= zone_radius
        ]
        if not edges_to_split:
            break
        bmesh.ops.subdivide_edges(bm, edges=edges_to_split, cuts=1, use_grid_fill=False)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    bm.to_mesh(figure_obj.data)
    bm.free()
    figure_obj.data.update()

def _sculpt_recessed_mouth_on_figure(figure_obj, mouth_obj, settings):
    """
    Locally subdivides the mouth area on `figure_obj` for high face density,
    then carves a high-resolution (64x32) smooth capsule pocket via Boolean Difference.
    """
    unit_scale = getattr(settings, "_unit_scale", 0.001)
    w = max(settings.mouth_width_mm * unit_scale, 1e-4)
    h = max(settings.mouth_height_mm * unit_scale, 1e-4)
    d = max(settings.mouth_depth_mm * unit_scale, 1e-4)
    expr = max(-1.0, min(1.0, settings.mouth_expression))
    openness = max(0.15, min(1.0, settings.mouth_openness))
    curvature = getattr(settings, "mouth_curvature", 0.0)

    half_w = w * 0.46
    segs = 64
    ring_segs = 32

    # 1. Heal mesh and increase local face density around the mouth before cutting
    _heal_mesh_for_boolean(figure_obj)
    mouth_local_center = figure_obj.matrix_world.inverted() @ mouth_obj.matrix_world.translation
    zone_radius = max(w * 0.85, h * 1.35)
    target_edge_len = max(min(w / 48.0, h / 28.0), 1e-5)
    _subdivide_mouth_zone(figure_obj, mouth_local_center, zone_radius, target_edge_len)

    # 2. Build a high-resolution 64x32 smooth capsule cutter solid
    cutter_bm = bmesh.new()
    rings = []
    for i in range(segs + 1):
        t = (i / segs) * 2.0 - 1.0
        x, y_wrap, z_up, z_lo, env = _eval_lip_centerlines(t, half_w, h, d, expr, openness, curvature)
        mid_z = (z_up + z_lo) * 0.5
        taper = max(0.015, env ** 0.85)
        rz = max((z_up - z_lo) * 0.5, h * 0.14) * taper
        ry = d * 1.15 * taper

        ring = []
        for k in range(ring_segs):
            ang = (2.0 * math.pi * k) / ring_segs
            vy = y_wrap + (d * 0.25) + math.cos(ang) * ry
            vz = mid_z + math.sin(ang) * rz
            ring.append(cutter_bm.verts.new((x, vy, vz)))
        rings.append(ring)

    x_l, y_l, zu_l, zl_l, _ = _eval_lip_centerlines(-1.0, half_w, h, d, expr, openness, curvature)
    x_r, y_r, zu_r, zl_r, _ = _eval_lip_centerlines(1.0, half_w, h, d, expr, openness, curvature)
    tip_left = cutter_bm.verts.new((x_l, y_l + d * 0.15, (zu_l + zl_l) * 0.5))
    tip_right = cutter_bm.verts.new((x_r, y_r + d * 0.15, (zu_r + zl_r) * 0.5))

    for k in range(ring_segs):
        kn = (k + 1) % ring_segs
        cutter_bm.faces.new((tip_left, rings[0][kn], rings[0][k]))
        cutter_bm.faces.new((tip_right, rings[-1][k], rings[-1][kn]))

    for i in range(segs):
        r0, r1 = rings[i], rings[i + 1]
        for k in range(ring_segs):
            kn = (k + 1) % ring_segs
            cutter_bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))

    bmesh.ops.recalc_face_normals(cutter_bm, faces=cutter_bm.faces)
    for f in cutter_bm.faces:
        f.smooth = True
    cutter_mesh = bpy.data.meshes.new("_SmoothRecessCutter")
    cutter_bm.to_mesh(cutter_mesh)
    cutter_bm.free()

    cutter_obj = bpy.data.objects.new("_SmoothRecessCutter", cutter_mesh)
    bpy.context.collection.objects.link(cutter_obj)
    cutter_obj.matrix_world = mouth_obj.matrix_world.copy()

    try:
        for solver_name in ('EXACT', 'FAST'):
            backup_mesh = figure_obj.data.copy()
            orig_polys = len(figure_obj.data.polygons)
            orig_verts = len(figure_obj.data.vertices)

            bpy.ops.object.select_all(action='DESELECT')
            figure_obj.select_set(True)
            bpy.context.view_layer.objects.active = figure_obj

            bool_mod = figure_obj.modifiers.new(name="Smooth_Mouth_Recess", type='BOOLEAN')
            bool_mod.object = cutter_obj
            bool_mod.solver = solver_name
            if hasattr(bool_mod, "use_hole_tolerant"):
                bool_mod.use_hole_tolerant = True
            bool_mod.operation = 'DIFFERENCE'
            bpy.ops.object.modifier_apply(modifier=bool_mod.name)

            new_polys = len(figure_obj.data.polygons)
            new_verts = len(figure_obj.data.vertices)
            if new_polys > 0 and (new_polys != orig_polys or new_verts != orig_verts):
                bpy.data.meshes.remove(backup_mesh)
                # Smoothly shade the newly carved pocket faces without collapsing the recess
                bm_post = bmesh.new()
                bm_post.from_mesh(figure_obj.data)
                bmesh.ops.recalc_face_normals(bm_post, faces=bm_post.faces)
                for f in bm_post.faces:
                    if (f.calc_center_median() - mouth_local_center).length <= zone_radius:
                        f.smooth = True
                bm_post.normal_update()
                bm_post.to_mesh(figure_obj.data)
                bm_post.free()
                figure_obj.data.update()
                return

            failed_mesh = figure_obj.data
            figure_obj.data = backup_mesh
            bpy.data.meshes.remove(failed_mesh)
    finally:
        bpy.data.objects.remove(cutter_obj, do_unlink=True)
        if cutter_mesh.users == 0:
            bpy.data.meshes.remove(cutter_mesh)

def _blend_mouth_seam_on_figure(figure_obj, mouth_center_local, blend_radius):
    """
    Runs a localized Taubin smoothing pass around the mouth join zone so the lips
    merge organically into the figure's skin without a sharp seam or square ridge.
    """
    bm = bmesh.new()
    bm.from_mesh(figure_obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()

    # Select vertices within `blend_radius` of the mouth center
    active_indices = [
        v.index for v in bm.verts
        if (v.co - mouth_center_local).length <= blend_radius
    ]
    if not active_indices:
        bm.free()
        return

    neighbors = {
        vi: [e.other_vert(bm.verts[vi]).index for e in bm.verts[vi].link_edges]
        for vi in active_indices
    }

    lam = 0.42
    mu = -0.43
    for _ in range(4):
        coords_1 = {vi: bm.verts[vi].co.copy() for vi in active_indices}
        for vi in active_indices:
            nbrs = neighbors[vi]
            if not nbrs:
                continue
            dist_w = max(0.0, 1.0 - ((bm.verts[vi].co - mouth_center_local).length / blend_radius))
            avg = sum((bm.verts[ni].co for ni in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
            coords_1[vi] = bm.verts[vi].co.lerp(avg, lam * (dist_w ** 0.7))
        for vi, co in coords_1.items():
            bm.verts[vi].co = co

        coords_2 = {vi: bm.verts[vi].co.copy() for vi in active_indices}
        for vi in active_indices:
            nbrs = neighbors[vi]
            if not nbrs:
                continue
            dist_w = max(0.0, 1.0 - ((bm.verts[vi].co - mouth_center_local).length / blend_radius))
            avg = sum((bm.verts[ni].co for ni in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
            delta = avg - bm.verts[vi].co
            coords_2[vi] = bm.verts[vi].co + delta * (mu * (dist_w ** 0.7))
        for vi, co in coords_2.items():
            bm.verts[vi].co = co

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        if (f.calc_center_median() - mouth_center_local).length <= blend_radius:
            f.smooth = True
    bm.normal_update()
    bm.to_mesh(figure_obj.data)
    bm.free()
    figure_obj.data.update()

def _sculpt_recessed_mouth_on_figure(figure_obj, mouth_obj, settings):
    """
    Carves a smooth, rounded, watertight recessed mouth pocket into `figure_obj`
    using a subdivided, smooth-capped capsule cutter and Boolean Difference,
    followed by localized seam smoothing—leaving zero holes and zero jagged edges.
    """
    unit_scale = getattr(settings, "_unit_scale", 0.001)
    w = max(settings.mouth_width_mm * unit_scale, 1e-4)
    h = max(settings.mouth_height_mm * unit_scale, 1e-4)
    d = max(settings.mouth_depth_mm * unit_scale, 1e-4)
    expr = max(-1.0, min(1.0, settings.mouth_expression))
    openness = max(0.15, min(1.0, settings.mouth_openness))
    curvature = getattr(settings, "mouth_curvature", 0.0)

    half_w = w * 0.46
    segs = 32
    ring_segs = 18

    # Build a smooth, closed, capsule-ended cutter solid (protruding +Y and recessed -Y)
    cutter_bm = bmesh.new()
    rings = []
    for i in range(segs + 1):
        t = (i / segs) * 2.0 - 1.0  # -1..1
        x, y_wrap, z_up, z_lo, env = _eval_lip_centerlines(t, half_w, h, d, expr, openness, curvature)
        mid_z = (z_up + z_lo) * 0.5
        # Smooth rounded capsule profile that tapers cleanly to 0 radius at the corners
        taper = max(0.02, env ** 0.85)
        rz = max((z_up - z_lo) * 0.5, h * 0.14) * taper
        ry = d * 1.15 * taper

        ring = []
        for k in range(ring_segs):
            ang = (2.0 * math.pi * k) / ring_segs
            # Shift slightly outward (+0.25 * d) so the cutter cleanly intersects the face skin
            vy = y_wrap + (d * 0.25) + math.cos(ang) * ry
            vz = mid_z + math.sin(ang) * rz
            ring.append(cutter_bm.verts.new((x, vy, vz)))
        rings.append(ring)

    # Cap ends cleanly at single corner tip vertices for a 100% manifold solid
    x_l, y_l, zu_l, zl_l, _ = _eval_lip_centerlines(-1.0, half_w, h, d, expr, openness, curvature)
    x_r, y_r, zu_r, zl_r, _ = _eval_lip_centerlines(1.0, half_w, h, d, expr, openness, curvature)
    tip_left = cutter_bm.verts.new((x_l, y_l + d * 0.15, (zu_l + zl_l) * 0.5))
    tip_right = cutter_bm.verts.new((x_r, y_r + d * 0.15, (zu_r + zl_r) * 0.5))

    for k in range(ring_segs):
        kn = (k + 1) % ring_segs
        cutter_bm.faces.new((tip_left, rings[0][kn], rings[0][k]))
        cutter_bm.faces.new((tip_right, rings[-1][k], rings[-1][kn]))

    for i in range(segs):
        r0, r1 = rings[i], rings[i + 1]
        for k in range(ring_segs):
            kn = (k + 1) % ring_segs
            cutter_bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))

    bmesh.ops.recalc_face_normals(cutter_bm, faces=cutter_bm.faces)
    cutter_mesh = bpy.data.meshes.new("_SmoothRecessCutter")
    cutter_bm.to_mesh(cutter_mesh)
    cutter_bm.free()

    cutter_obj = bpy.data.objects.new("_SmoothRecessCutter", cutter_mesh)
    bpy.context.collection.objects.link(cutter_obj)
    cutter_obj.matrix_world = mouth_obj.matrix_world.copy()

    try:
        # Heal figure mesh normals/doubles before Boolean Difference
        _heal_mesh_for_boolean(figure_obj)

        for solver_name in ('EXACT', 'FAST'):
            backup_mesh = figure_obj.data.copy()
            orig_polys = len(figure_obj.data.polygons)
            orig_verts = len(figure_obj.data.vertices)

            bpy.ops.object.select_all(action='DESELECT')
            figure_obj.select_set(True)
            bpy.context.view_layer.objects.active = figure_obj

            bool_mod = figure_obj.modifiers.new(name="Smooth_Mouth_Recess", type='BOOLEAN')
            bool_mod.object = cutter_obj
            bool_mod.solver = solver_name
            if hasattr(bool_mod, "use_hole_tolerant"):
                bool_mod.use_hole_tolerant = True
            bool_mod.operation = 'DIFFERENCE'
            bpy.ops.object.modifier_apply(modifier=bool_mod.name)

            new_polys = len(figure_obj.data.polygons)
            new_verts = len(figure_obj.data.vertices)
            if new_polys > 0 and (new_polys != orig_polys or new_verts != orig_verts):
                bpy.data.meshes.remove(backup_mesh)
                # Blend the outer rim of the recessed pocket smoothly into the surrounding skin
                mouth_local_center = figure_obj.matrix_world.inverted() @ mouth_obj.matrix_world.translation
                _blend_mouth_seam_on_figure(figure_obj, mouth_local_center, max(w * 0.72, h * 1.1))
                return

            failed_mesh = figure_obj.data
            figure_obj.data = backup_mesh
            bpy.data.meshes.remove(failed_mesh)
    finally:
        bpy.data.objects.remove(cutter_obj, do_unlink=True)
        if cutter_mesh.users == 0:
            bpy.data.meshes.remove(cutter_mesh)

def _blend_mouth_seam_on_figure(figure_obj, mouth_center_local, blend_radius):
    """
    Runs a localized Taubin smoothing pass around the mouth join zone so the lips
    merge organically into the figure's skin without a sharp seam or square ridge.
    """
    bm = bmesh.new()
    bm.from_mesh(figure_obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()

    # Select vertices within `blend_radius` of the mouth center
    active_indices = [
        v.index for v in bm.verts
        if (v.co - mouth_center_local).length <= blend_radius
    ]
    if not active_indices:
        bm.free()
        return

    neighbors = {
        vi: [e.other_vert(bm.verts[vi]).index for e in bm.verts[vi].link_edges]
        for vi in active_indices
    }

    lam = 0.42
    mu = -0.43
    for _ in range(4):
        coords_1 = {vi: bm.verts[vi].co.copy() for vi in active_indices}
        for vi in active_indices:
            nbrs = neighbors[vi]
            if not nbrs:
                continue
            dist_w = max(0.0, 1.0 - ((bm.verts[vi].co - mouth_center_local).length / blend_radius))
            avg = sum((bm.verts[ni].co for ni in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
            coords_1[vi] = bm.verts[vi].co.lerp(avg, lam * (dist_w ** 0.7))
        for vi, co in coords_1.items():
            bm.verts[vi].co = co

        coords_2 = {vi: bm.verts[vi].co.copy() for vi in active_indices}
        for vi in active_indices:
            nbrs = neighbors[vi]
            if not nbrs:
                continue
            dist_w = max(0.0, 1.0 - ((bm.verts[vi].co - mouth_center_local).length / blend_radius))
            avg = sum((bm.verts[ni].co for ni in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
            delta = avg - bm.verts[vi].co
            coords_2[vi] = bm.verts[vi].co + delta * (mu * (dist_w ** 0.7))
        for vi, co in coords_2.items():
            bm.verts[vi].co = co

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        if (f.calc_center_median() - mouth_center_local).length <= blend_radius:
            f.smooth = True
    bm.normal_update()
    bm.to_mesh(figure_obj.data)
    bm.free()
    figure_obj.data.update()

def _sculpt_recessed_mouth_on_figure(figure_obj, mouth_obj, settings):
    """
    Replaces the jagged STL triangles inside the mouth footprint with a dense,
    smooth, watertight quad-grid pocket that conforms seamlessly to the surrounding
    face surface—eliminating all diagonal STL triangle stair-stepping.
    """
    unit_scale = getattr(settings, "_unit_scale", 0.001)
    w = max(settings.mouth_width_mm * unit_scale, 1e-4)
    h = max(settings.mouth_height_mm * unit_scale, 1e-4)
    d = max(settings.mouth_depth_mm * unit_scale, 1e-4)
    expr = max(-1.0, min(1.0, settings.mouth_expression))
    openness = max(0.15, min(1.0, settings.mouth_openness))
    curvature = getattr(settings, "mouth_curvature", 0.0)

    half_w = w * 0.5
    skirt_x = half_w * 1.32
    skirt_z = h * 1.35

    fig_world = figure_obj.matrix_world
    fig_inv = fig_world.inverted()
    mouth_world = mouth_obj.matrix_world
    to_mouth_local = mouth_world.inverted() @ fig_world
    to_fig_local = fig_inv @ mouth_world

    # 1. Remove coarse STL faces strictly inside the inner mouth opening so the new pocket sits cleanly inside
    bm = bmesh.new()
    bm.from_mesh(figure_obj.data)
    bm.faces.ensure_lookup_table()
    faces_to_delete = []
    for f in bm.faces:
        mc = to_mouth_local @ f.calc_center_median()
        if abs(mc.y) > max(half_w, h) * 1.5 or abs(mc.x) > half_w * 0.96:
            continue
        t = max(-1.0, min(1.0, mc.x / max(half_w, 1e-5)))
        _, _, z_up, z_lo, env = _eval_lip_centerlines(t, half_w, h, d, expr, openness, curvature)
        min_g = h * 0.20 * env
        if (z_up - z_lo) < min_g:
            mid_z = (z_up + z_lo) * 0.5
            z_up = mid_z + min_g * 0.5
            z_lo = mid_z - min_g * 0.5
        if z_lo <= mc.z <= z_up:
            faces_to_delete.append(f)

    if faces_to_delete:
        bmesh.ops.delete(bm, geom=faces_to_delete, context='FACES')
    bm.to_mesh(figure_obj.data)
    bm.free()
    figure_obj.data.update()

    # 2. Build a dense, silky-smooth 36x24 quad grid pocket projected onto the face surface
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_fig = figure_obj.evaluated_get(depsgraph)

    nx, nz = 36, 24
    pocket_bm = bmesh.new()
    grid_verts = []
    ray_span = max(w, h) * 1.6

    for iz in range(nz + 1):
        vz = (iz / nz) * 2.0 - 1.0  # -1..1
        row = []
        for ix in range(nx + 1):
            ux = (ix / nx) * 2.0 - 1.0  # -1..1
            mx = ux * skirt_x
            mz = vz * skirt_z

            # Project onto the original skin surface along local -Y
            p_start_fig = to_fig_local @ Vector((mx, ray_span, mz))
            p_end_fig = to_fig_local @ Vector((mx, -ray_span, mz))
            ray_dir = (p_end_fig - p_start_fig).normalized()
            hit, hit_loc_fig, _, _ = eval_fig.ray_cast(p_start_fig, ray_dir, distance=ray_span * 2.5)
            if hit:
                surf_m = to_mouth_local @ hit_loc_fig
                base_y = surf_m.y
            else:
                base_y = 0.0

            # Compute smooth pocket indentation inside the lip boundary
            t = max(-1.0, min(1.0, mx / max(half_w, 1e-5)))
            _, _, z_up, z_lo, env = _eval_lip_centerlines(t, half_w, h, d, expr, openness, curvature)
            min_g = h * 0.20 * env
            if (z_up - z_lo) < min_g:
                mid_z = (z_up + z_lo) * 0.5
                z_up = mid_z + min_g * 0.5
                z_lo = mid_z - min_g * 0.5

            if abs(mx) < half_w and z_lo < mz < z_up:
                u_z = ((mz - z_lo) / max(z_up - z_lo, 1e-5)) * 2.0 - 1.0
                bowl = (math.cos(u_z * math.pi * 0.5) ** 1.25) * (env ** 1.1)
                my = base_y - (d * bowl)
            else:
                # Feather outer skirt slightly behind skin so there is zero step or gap
                edge_t = max(abs(ux), abs(vz))
                feather = max(0.0, (edge_t - 0.72) / 0.28)
                my = base_y - (d * 0.08 * feather)

            row.append(pocket_bm.verts.new(to_fig_local @ Vector((mx, my, mz))))
        grid_verts.append(row)

    for iz in range(nz):
        for ix in range(nx):
            v00 = grid_verts[iz][ix]
            v10 = grid_verts[iz][ix + 1]
            v11 = grid_verts[iz + 1][ix + 1]
            v01 = grid_verts[iz + 1][ix]
            pocket_bm.faces.new((v00, v10, v11, v01))

    bmesh.ops.recalc_face_normals(pocket_bm, faces=pocket_bm.faces)
    for f in pocket_bm.faces:
        f.smooth = True

    pocket_mesh = bpy.data.meshes.new("_SmoothMouthPocket")
    pocket_bm.to_mesh(pocket_mesh)
    pocket_bm.free()

    pocket_obj = bpy.data.objects.new("_SmoothMouthPocket", pocket_mesh)
    bpy.context.collection.objects.link(pocket_obj)
    pocket_obj.matrix_world = fig_world.copy()

    bpy.ops.object.select_all(action='DESELECT')
    figure_obj.select_set(True)
    pocket_obj.select_set(True)
    bpy.context.view_layer.objects.active = figure_obj
    bpy.ops.object.join()

    if pocket_mesh.users == 0:
        bpy.data.meshes.remove(pocket_mesh)

def _blend_mouth_seam_on_figure(figure_obj, mouth_center_local, blend_radius):
    """
    Runs a localized Taubin smoothing pass around the mouth join zone so the lips
    merge organically into the figure's skin without a sharp seam or square ridge.
    """
    bm = bmesh.new()
    bm.from_mesh(figure_obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()

    # Select vertices within `blend_radius` of the mouth center
    active_indices = [
        v.index for v in bm.verts
        if (v.co - mouth_center_local).length <= blend_radius
    ]
    if not active_indices:
        bm.free()
        return

    neighbors = {
        vi: [e.other_vert(bm.verts[vi]).index for e in bm.verts[vi].link_edges]
        for vi in active_indices
    }

    lam = 0.42
    mu = -0.43
    for _ in range(4):
        coords_1 = {vi: bm.verts[vi].co.copy() for vi in active_indices}
        for vi in active_indices:
            nbrs = neighbors[vi]
            if not nbrs:
                continue
            dist_w = max(0.0, 1.0 - ((bm.verts[vi].co - mouth_center_local).length / blend_radius))
            avg = sum((bm.verts[ni].co for ni in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
            coords_1[vi] = bm.verts[vi].co.lerp(avg, lam * (dist_w ** 0.7))
        for vi, co in coords_1.items():
            bm.verts[vi].co = co

        coords_2 = {vi: bm.verts[vi].co.copy() for vi in active_indices}
        for vi in active_indices:
            nbrs = neighbors[vi]
            if not nbrs:
                continue
            dist_w = max(0.0, 1.0 - ((bm.verts[vi].co - mouth_center_local).length / blend_radius))
            avg = sum((bm.verts[ni].co for ni in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
            delta = avg - bm.verts[vi].co
            coords_2[vi] = bm.verts[vi].co + delta * (mu * (dist_w ** 0.7))
        for vi, co in coords_2.items():
            bm.verts[vi].co = co

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        if (f.calc_center_median() - mouth_center_local).length <= blend_radius:
            f.smooth = True
    bm.normal_update()
    bm.to_mesh(figure_obj.data)
    bm.free()
    figure_obj.data.update()

def _sculpt_recessed_mouth_on_figure(figure_obj, mouth_obj, settings):
    """
    Smoothly indents the figure's skin mesh into a clean, watertight recessed mouth pocket
    using isotropic triangle refinement and interleaved Laplacian smoothing so there is
    never any stair-stepping or jagged polygon artifacts.
    """
    unit_scale = getattr(settings, "_unit_scale", 0.001)
    w = max(settings.mouth_width_mm * unit_scale, 1e-4)
    h = max(settings.mouth_height_mm * unit_scale, 1e-4)
    d = max(settings.mouth_depth_mm * unit_scale, 1e-4)
    expr = max(-1.0, min(1.0, settings.mouth_expression))
    openness = max(0.15, min(1.0, settings.mouth_openness))
    curvature = getattr(settings, "mouth_curvature", 0.0)

    half_w = w * 0.5
    zone_radius = max(half_w * 1.6, h * 1.8)

    fig_world = figure_obj.matrix_world
    fig_inv = fig_world.inverted()
    mouth_world = mouth_obj.matrix_world
    mouth_inv = mouth_world.inverted()
    to_mouth_local = mouth_inv @ fig_world
    to_fig_local = fig_inv @ mouth_world

    bm = bmesh.new()
    bm.from_mesh(figure_obj.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)

    # Isotropic subdivision (use_grid_fill=False avoids long sliver triangles)
    target_edge_len = max(min(w / 24.0, h / 14.0), 1e-5)
    for _ in range(3):
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        long_edges = []
        for e in bm.edges:
            if e.calc_length() <= target_edge_len:
                continue
            mid = to_mouth_local @ ((e.verts[0].co + e.verts[1].co) * 0.5)
            if abs(mid.x) <= half_w * 1.45 and abs(mid.z) <= h * 1.6 and abs(mid.y) <= zone_radius:
                long_edges.append(e)
        if not long_edges:
            break
        bmesh.ops.subdivide_edges(bm, edges=long_edges, cuts=1, use_grid_fill=False)

    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    inward_dir_fig = (to_fig_local.to_3x3() @ Vector((0.0, -1.0, 0.0))).normalized()

    # Collect vertices in the local mouth patch for fast smoothing
    patch_indices = []
    for v in bm.verts:
        m_co = to_mouth_local @ v.co
        if abs(m_co.x) <= half_w * 1.55 and abs(m_co.z) <= h * 1.75 and abs(m_co.y) <= zone_radius:
            patch_indices.append(v.index)

    patch_set = set(patch_indices)
    neighbors = {
        vi: [e.other_vert(bm.verts[vi]).index for e in bm.verts[vi].link_edges]
        for vi in patch_indices
    }

    # Pre-smooth the local patch slightly before sculpting to equalize irregular AI STL triangle sizes
    for _ in range(3):
        new_pos = {}
        for vi in patch_indices:
            nbrs = neighbors[vi]
            if nbrs:
                avg = sum((bm.verts[ni].co for ni in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
                new_pos[vi] = bm.verts[vi].co.lerp(avg, 0.45)
        for vi, co in new_pos.items():
            bm.verts[vi].co = co

    # Apply inward recess in 4 progressive passes interleaved with smoothing so edges stay silky smooth
    steps = 4
    step_d = d / steps
    for _ in range(steps):
        for vi in patch_indices:
            v = bm.verts[vi]
            m_co = to_mouth_local @ v.co
            if abs(m_co.x) > half_w:
                continue

            t = max(-1.0, min(1.0, m_co.x / max(half_w, 1e-5)))
            _, _, z_up, z_lo, env = _eval_lip_centerlines(t, half_w, h, d, expr, openness, curvature)
            min_groove = h * 0.22 * env
            if (z_up - z_lo) < min_groove:
                mid_z = (z_up + z_lo) * 0.5
                z_up = mid_z + min_groove * 0.5
                z_lo = mid_z - min_groove * 0.5

            if z_lo <= m_co.z <= z_up:
                span_z = max(z_up - z_lo, 1e-5)
                u_z = ((m_co.z - z_lo) / span_z) * 2.0 - 1.0
                # Smooth bell falloff (0 at lip edge, 1 in center) eliminates any sharp step
                z_profile = (math.cos(u_z * math.pi * 0.5)) ** 1.35
                x_profile = (env) ** 1.15
                v.co += inward_dir_fig * (step_d * z_profile * x_profile)

        # Relax vertices slightly after each indentation step to eliminate triangle stair-stepping
        relax_pos = {}
        for vi in patch_indices:
            nbrs = neighbors[vi]
            if nbrs:
                avg = sum((bm.verts[ni].co for ni in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
                relax_pos[vi] = bm.verts[vi].co.lerp(avg, 0.30)
        for vi, co in relax_pos.items():
            bm.verts[vi].co = co

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        if any(v.index in patch_set for v in f.verts):
            f.smooth = True
    bm.normal_update()
    bm.to_mesh(figure_obj.data)
    bm.free()
    figure_obj.data.update()

def _blend_mouth_seam_on_figure(figure_obj, mouth_center_local, blend_radius):
    """
    Runs a localized Taubin smoothing pass around the mouth join zone so the lips
    merge organically into the figure's skin without a sharp seam or square ridge.
    """
    bm = bmesh.new()
    bm.from_mesh(figure_obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()

    # Select vertices within `blend_radius` of the mouth center
    active_indices = [
        v.index for v in bm.verts
        if (v.co - mouth_center_local).length <= blend_radius
    ]
    if not active_indices:
        bm.free()
        return

    neighbors = {
        vi: [e.other_vert(bm.verts[vi]).index for e in bm.verts[vi].link_edges]
        for vi in active_indices
    }

    lam = 0.42
    mu = -0.43
    for _ in range(4):
        coords_1 = {vi: bm.verts[vi].co.copy() for vi in active_indices}
        for vi in active_indices:
            nbrs = neighbors[vi]
            if not nbrs:
                continue
            dist_w = max(0.0, 1.0 - ((bm.verts[vi].co - mouth_center_local).length / blend_radius))
            avg = sum((bm.verts[ni].co for ni in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
            coords_1[vi] = bm.verts[vi].co.lerp(avg, lam * (dist_w ** 0.7))
        for vi, co in coords_1.items():
            bm.verts[vi].co = co

        coords_2 = {vi: bm.verts[vi].co.copy() for vi in active_indices}
        for vi in active_indices:
            nbrs = neighbors[vi]
            if not nbrs:
                continue
            dist_w = max(0.0, 1.0 - ((bm.verts[vi].co - mouth_center_local).length / blend_radius))
            avg = sum((bm.verts[ni].co for ni in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
            delta = avg - bm.verts[vi].co
            coords_2[vi] = bm.verts[vi].co + delta * (mu * (dist_w ** 0.7))
        for vi, co in coords_2.items():
            bm.verts[vi].co = co

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        if (f.calc_center_median() - mouth_center_local).length <= blend_radius:
            f.smooth = True
    bm.normal_update()
    bm.to_mesh(figure_obj.data)
    bm.free()
    figure_obj.data.update()

def _sculpt_recessed_mouth_on_figure(figure_obj, mouth_obj, settings):
    """
    Forms the figure's actual skin mesh inward into a watertight recessed mouth pocket
    (subdividing the local face zone if needed) so Carved Mouth never leaves an open hole.
    """
    unit_scale = getattr(settings, "_unit_scale", 0.001)
    w = max(settings.mouth_width_mm * unit_scale, 1e-4)
    h = max(settings.mouth_height_mm * unit_scale, 1e-4)
    d = max(settings.mouth_depth_mm * unit_scale, 1e-4)
    expr = max(-1.0, min(1.0, settings.mouth_expression))
    openness = max(0.12, min(1.0, settings.mouth_openness))
    curvature = getattr(settings, "mouth_curvature", 0.0)

    half_w = w * 0.5
    zone_radius = max(half_w * 1.45, h * 1.6)

    fig_world = figure_obj.matrix_world
    fig_inv = fig_world.inverted()
    mouth_world = mouth_obj.matrix_world
    mouth_inv = mouth_world.inverted()
    to_mouth_local = mouth_inv @ fig_world
    to_fig_local = fig_inv @ mouth_world

    bm = bmesh.new()
    bm.from_mesh(figure_obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()

    # Subdivide local face edges inside the mouth footprint so low-poly faces indent cleanly
    target_edge_len = max(min(w / 18.0, h / 10.0), 1e-5)
    for _ in range(3):
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        long_local_edges = []
        for e in bm.edges:
            if e.calc_length() <= target_edge_len:
                continue
            m0 = to_mouth_local @ e.verts[0].co
            m1 = to_mouth_local @ e.verts[1].co
            mid = (m0 + m1) * 0.5
            if abs(mid.x) <= half_w * 1.35 and abs(mid.z) <= h * 1.5 and abs(mid.y) <= zone_radius:
                long_local_edges.append(e)
        if not long_local_edges:
            break
        bmesh.ops.subdivide_edges(bm, edges=long_local_edges, cuts=1, use_grid_fill=True)

    bm.verts.ensure_lookup_table()
    inward_dir_fig = (to_fig_local.to_3x3() @ Vector((0.0, -1.0, 0.0))).normalized()
    rim_margin_z = h * 0.28
    rim_margin_x = half_w * 0.14

    for v in bm.verts:
        m_co = to_mouth_local @ v.co
        if abs(m_co.y) > zone_radius or abs(m_co.x) > (half_w + rim_margin_x):
            continue

        t = max(-1.0, min(1.0, m_co.x / max(half_w, 1e-5)))
        _, _, z_up, z_lo, env = _eval_lip_centerlines(t, half_w, h, d, expr, openness, curvature)

        # Ensure a minimum vertical groove height even when openness is low
        min_groove = h * 0.16 * env
        if (z_up - z_lo) < min_groove:
            mid_z = (z_up + z_lo) * 0.5
            z_up = mid_z + min_groove * 0.5
            z_lo = mid_z - min_groove * 0.5

        if abs(m_co.x) <= half_w and z_lo <= m_co.z <= z_up:
            # Inside the mouth opening: smooth bowl recess deepest at center
            span_z = max(z_up - z_lo, 1e-5)
            u_z = ((m_co.z - z_lo) / span_z) * 2.0 - 1.0  # -1..1
            z_profile = math.cos(u_z * math.pi * 0.5) ** 0.65
            x_profile = env ** 0.65
            recess = d * z_profile * x_profile
            v.co += inward_dir_fig * recess
        else:
            # Smooth transition bevel immediately outside the mouth opening
            dx = max(0.0, abs(m_co.x) - half_w) / max(rim_margin_x, 1e-5)
            dz = 0.0
            if m_co.z > z_up:
                dz = (m_co.z - z_up) / max(rim_margin_z, 1e-5)
            elif m_co.z < z_lo:
                dz = (z_lo - m_co.z) / max(rim_margin_z, 1e-5)
            dist = math.hypot(dx, dz)
            if dist < 1.0:
                # Subtle outer lip puff right along the rim before blending flat into skin
                puff = math.sin((1.0 - dist) * math.pi) * (d * 0.16) * (env ** 0.7)
                v.co -= inward_dir_fig * puff

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        m_c = to_mouth_local @ f.calc_center_median()
        if abs(m_c.x) <= half_w * 1.4 and abs(m_c.z) <= h * 1.6 and abs(m_c.y) <= zone_radius:
            f.smooth = True
    bm.normal_update()
    bm.to_mesh(figure_obj.data)
    bm.free()
    figure_obj.data.update()

class AI3D_OT_ApplyMouthToFigure(bpy.types.Operator):
    bl_idname = "mesh.ai3d_apply_mouth"
    bl_label = "Apply Mouth to Mesh"
    bl_description = "Merge or Boolean-carve the customizable mouth permanently into the figure mesh for STL export"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        if obj is None or obj.type != 'MESH' or context.scene.ai3d_sharpen_settings.is_working:
            return False
        figure = obj.parent if obj.get("is_ai3d_mouth") else obj
        return figure is not None and any(c.get("is_ai3d_mouth") for c in figure.children)

    def execute(self, context):
        obj = context.active_object
        figure = obj.parent if obj.get("is_ai3d_mouth") else obj
        mouth_obj = next((c for c in figure.children if c.get("is_ai3d_mouth")), None)
        if mouth_obj is None:
            return {'CANCELLED'}

        settings = context.scene.ai3d_sharpen_settings
        wm = context.window_manager
        settings.is_working = True
        wm.progress_begin(0.0, 1.0)

        try:
            update_ui_progress(context, wm, "Merging mouth into figure mesh...", 0.45)
            if figure.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')

            orig_poly_count = len(figure.data.polygons)

            cavity_obj = None
            if settings.mouth_style in {'OPEN_TEETH', 'RAISED'} and settings.mouth_openness > 0.12:
                cav_bm = build_mouth_cavity_bmesh(settings)
                cav_mesh = bpy.data.meshes.new("_TempMouthCavity")
                cav_bm.to_mesh(cav_mesh)
                cav_bm.free()
                cavity_obj = bpy.data.objects.new("_TempMouthCavity", cav_mesh)
                context.collection.objects.link(cavity_obj)
                cavity_obj.matrix_world = mouth_obj.matrix_world.copy()

            def _heal_mesh_for_boolean(mesh_obj):
                bm = bmesh.new()
                bm.from_mesh(mesh_obj.data)
                bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
                bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
                bm.normal_update()
                bm.to_mesh(mesh_obj.data)
                bm.free()
                mesh_obj.data.update()

            def _safe_boolean_carve(target_mesh_obj, cutter_obj):
                _heal_mesh_for_boolean(target_mesh_obj)
                orig_vert_count = len(target_mesh_obj.data.vertices)
                orig_poly_count = len(target_mesh_obj.data.polygons)

                for solver_name in ('EXACT', 'FAST'):
                    backup_mesh = target_mesh_obj.data.copy()
                    bpy.ops.object.select_all(action='DESELECT')
                    target_mesh_obj.select_set(True)
                    context.view_layer.objects.active = target_mesh_obj

                    bool_mod = target_mesh_obj.modifiers.new(name="Mouth_Cavity_Cut", type='BOOLEAN')
                    bool_mod.object = cutter_obj
                    bool_mod.solver = solver_name
                    if hasattr(bool_mod, "use_self"):
                        bool_mod.use_self = True
                    if hasattr(bool_mod, "use_hole_tolerant"):
                        bool_mod.use_hole_tolerant = True
                    bool_mod.operation = 'DIFFERENCE'
                    bpy.ops.object.modifier_apply(modifier=bool_mod.name)

                    new_polys = len(target_mesh_obj.data.polygons)
                    new_verts = len(target_mesh_obj.data.vertices)
                    if new_polys > 0 and (new_polys != orig_poly_count or new_verts != orig_vert_count):
                        bpy.data.meshes.remove(backup_mesh)
                        return True

                    # Restore backup and try next solver
                    failed_mesh = target_mesh_obj.data
                    target_mesh_obj.data = backup_mesh
                    bpy.data.meshes.remove(failed_mesh)

                return False

            if settings.mouth_style == 'CARVE':
                if not _safe_boolean_carve(figure, mouth_obj):
                    self.report({'WARNING'}, "Boolean carve skipped due to non-manifold AI mesh; figure preserved.")
                    return {'CANCELLED'}
            else:
                # 1. Cut out the inside of the mouth from the figure first
                carved_ok = True
                if cavity_obj is not None:
                    carved_ok = _safe_boolean_carve(figure, cavity_obj)

                # 2. Remove the temporary cavity cutter object
                if cavity_obj is not None and cavity_obj.name in bpy.data.objects:
                    cm = cavity_obj.data
                    bpy.data.objects.remove(cavity_obj, do_unlink=True)
                    if cm and cm.users == 0:
                        bpy.data.meshes.remove(cm)

                # 3. Join the sculpted lips and teeth onto the carved mouth opening
                mouth_obj_name = mouth_obj.name
                mouth_mesh_ref = mouth_obj.data
                mouth_local_center = figure.matrix_world.inverted() @ mouth_obj.matrix_world.translation
                unit_scale = getattr(settings, "_unit_scale", 0.001)
                blend_rad = max(settings.mouth_width_mm * unit_scale * 0.75, 1e-4)

                bpy.ops.object.select_all(action='DESELECT')
                saved_world = mouth_obj.matrix_world.copy()
                mouth_obj.parent = None
                mouth_obj.matrix_world = saved_world
                figure.select_set(True)
                mouth_obj.select_set(True)
                context.view_layer.objects.active = figure
                bpy.ops.object.join()

                # Smoothly blend the lip transition seam into the surrounding face skin
                _blend_mouth_seam_on_figure(figure, mouth_local_center, blend_rad)

                # Clean up orphaned mouth object/mesh if join didn't consume it
                leftover_mouth = bpy.data.objects.get(mouth_obj_name)
                if leftover_mouth is not None:
                    bpy.data.objects.remove(leftover_mouth, do_unlink=True)
                if mouth_mesh_ref is not None and mouth_mesh_ref.users == 0:
                    bpy.data.meshes.remove(mouth_mesh_ref)

                if not carved_ok:
                    self.report({'WARNING'}, "Joined lips/teeth, though inner cavity cut was skipped due to non-manifold STL.")

            # Clean up any leftover child mouth or cavity objects
            for leftover in list(figure.children_recursive):
                if leftover.get("is_ai3d_mouth") or leftover.get("is_ai3d_mouth_cavity"):
                    lm = leftover.data
                    bpy.data.objects.remove(leftover, do_unlink=True)
                    if lm and lm.users == 0:
                        bpy.data.meshes.remove(lm)

            force_visible_shading(context, figure)
            self.report({'INFO'}, f"Applied mouth into '{figure.name}'!")
            return {'FINISHED'}
        except Exception as e:
            self.report({'ERROR'}, f"Failed to apply mouth: {e}")
            return {'CANCELLED'}
        finally:
            wm.progress_end()
            settings.is_working = False
            settings.status_msg = ""

class AI3D_OT_ZoomToMouth(bpy.types.Operator):
    bl_idname = "view3d.ai3d_zoom_to_mouth"
    bl_label = "Zoom to Mouth"
    bl_description = "Frame and center the 3D Viewport closely on the customizable mouth"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        if obj is None or obj.type != 'MESH':
            return False
        figure = obj.parent if obj.get("is_ai3d_mouth") else obj
        return figure is not None and any(c.get("is_ai3d_mouth") for c in figure.children)

    def execute(self, context):
        obj = context.active_object
        figure = obj.parent if obj.get("is_ai3d_mouth") else obj
        mouth_obj = next((c for c in figure.children if c.get("is_ai3d_mouth")), None)
        if mouth_obj is None:
            return {'CANCELLED'}

        bpy.ops.object.select_all(action='DESELECT')
        mouth_obj.select_set(True)
        context.view_layer.objects.active = mouth_obj
        frame_object_in_viewport(context, mouth_obj)
        return {'FINISHED'}

class AI3D_OT_ResetMouthDefaults(bpy.types.Operator):
    bl_idname = "mesh.ai3d_reset_mouth_defaults"
    bl_label = "Reset Mouth Defaults"
    bl_description = "Reset all customizable mouth settings back to their default values"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return not context.scene.ai3d_sharpen_settings.is_working

    def execute(self, context):
        settings = context.scene.ai3d_sharpen_settings
        settings.mouth_style = 'RAISED'
        settings.mouth_facing = '-Y'
        settings.mouth_expression = 0.35
        settings.mouth_openness = 0.35
        settings.mouth_curvature = 0.0
        settings.mouth_teeth_count = 6
        settings.mouth_pos_z = 82.0
        settings.mouth_pos_x = 0.0
        settings.mouth_use_custom_pos = False

        obj = context.active_object
        figure = None
        if obj is not None and obj.type == 'MESH':
            figure = obj.parent if obj.get("is_ai3d_mouth") else obj
        if figure is not None and figure.type == 'MESH':
            auto_size_mouth_to_figure(figure, settings)
        else:
            settings.mouth_width_mm = 3.0
            settings.mouth_height_mm = 1.1
            settings.mouth_depth_mm = 0.6

        if figure is not None and any(c.get("is_ai3d_mouth") for c in figure.children):
                mouth_obj = build_or_update_mouth_object(context, figure, settings)
                force_visible_shading(context, mouth_obj)

        self.report({'INFO'}, "Mouth settings reset to defaults.")
        return {'FINISHED'}

class AI3D_OT_RemoveMouth(bpy.types.Operator):
    bl_idname = "mesh.ai3d_remove_mouth"
    bl_label = "Remove Mouth"
    bl_description = "Delete the unapplied customizable mouth preview from the active figure"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        if obj is None or obj.type != 'MESH':
            return False
        figure = obj.parent if obj.get("is_ai3d_mouth") else obj
        return figure is not None and any(c.get("is_ai3d_mouth") for c in figure.children)

    def execute(self, context):
        obj = context.active_object
        figure = obj.parent if obj.get("is_ai3d_mouth") else obj
        removed = 0
        for child in list(figure.children_recursive):
            if child.get("is_ai3d_mouth") or child.get("is_ai3d_mouth_cavity"):
                m = child.data
                bpy.data.objects.remove(child, do_unlink=True)
                if m and m.users == 0:
                    bpy.data.meshes.remove(m)
                removed += 1
        context.view_layer.objects.active = figure
        figure.select_set(True)
        self.report({'INFO'}, f"Removed {removed} mouth object(s).")
        return {'FINISHED'}

classes = (
    AI3D_OT_ClickPlaceMouth,
    AI3D_OT_PlaceMouthAtCursor,
    AI3D_OT_AddOrUpdateMouth,
    AI3D_OT_ApplyMouthToFigure,
    AI3D_OT_ZoomToMouth,
    AI3D_OT_ResetMouthDefaults,
    AI3D_OT_RemoveMouth,
    AI3D_OT_DeleteScene,
    AI3D_OT_LoadSTL,
    AI3D_OT_ExportSTL,
    AI3D_OT_SharpenArmorEdges,
    AI3D_OT_SmoothLargePlates,
    AI3D_OT_ZoomToFigure,
    AI3D_OT_ResetDefaults,
    AI3D_OT_SelectSharpArmorEdges,
)

def register():
    for cls in classes:
        bpy.utils.register_class(cls)

def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
