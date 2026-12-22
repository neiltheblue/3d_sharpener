import math
import bpy
from bpy.props import StringProperty
from bpy_extras.io_utils import ExportHelper, ImportHelper

from .geometry import (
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

classes = (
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
