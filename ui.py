import bpy

class AI3D_PT_ArmorSharpenerPanel(bpy.types.Panel):
    bl_label = "3D Sharpener"
    bl_idname = "AI3D_PT_armor_sharpener"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "3D Sharpener"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.ai3d_sharpen_settings
        obj = context.active_object
        working = settings.is_working

        if working:
            status_box = layout.box()
            status_box.alert = True
            status_box.label(
                text=settings.status_msg or "Working...",
                icon='SORTTIME',
            )

        box_scene = layout.box()
        box_scene.label(text="Scene & File", icon='FILE_3D')
        row_file = box_scene.row(align=True)
        row_file.operator(
            "scene.ai3d_delete_scene",
            text="Working..." if working else "Delete Scene",
            icon='TRASH',
        )
        row_file.operator(
            "import_mesh.ai3d_load_stl",
            text="Working..." if working else "Load STL",
            icon='IMPORT',
        )
        row_file.operator(
            "export_mesh.ai3d_export_stl",
            text="Working..." if working else "Export STL",
            icon='EXPORT',
        )

        row_view = box_scene.row(align=True)
        row_view.operator("view3d.ai3d_zoom_to_figure", icon='VIEWZOOM')
        row_view.operator("scene.ai3d_reset_defaults", icon='LOOP_BACK')

        if not obj or obj.type != 'MESH':
            layout.label(text="Load or select a mesh figure.", icon='INFO')
            return

        layout.separator()

        box = layout.box()
        box.label(text="1. Sharpen Edges", icon='MOD_BEVEL')
        box.prop(settings, "mode", text="")

        if settings.mode == 'UNSHARP':
            box.prop(settings, "blur_radius")
        else:
            box.prop(settings, "angle_threshold")
            box.operator(
                "mesh.ai3d_select_sharp_edges",
                text="Working..." if working else "Preview Detected Edges",
                icon='EDGESEL',
            )

        box.prop(settings, "subdivide_first")
        box.prop(settings, "sharpen_amount", slider=True)
        box.prop(settings, "iterations")

        row = box.row(align=True)
        row.scale_y = 1.4
        row.operator(
            "mesh.ai3d_sharpen_armor",
            text="Working..." if working else "Sharpen Armor Edges",
            icon='PLAY',
        )

        layout.separator()

        box_plate = layout.box()
        box_plate.label(text="2. Smooth Large Plates", icon='MOD_SMOOTH')
        box_plate.prop(settings, "plate_protect_angle")
        box_plate.prop(settings, "plate_smooth_strength", slider=True)
        box_plate.prop(settings, "plate_smooth_passes")

        row_plate = box_plate.row(align=True)
        row_plate.scale_y = 1.4
        row_plate.operator(
            "mesh.ai3d_smooth_large_plates",
            text="Working..." if working else "Smooth Large Plates",
            icon='MATSPHERE',
        )

def register():
    bpy.utils.register_class(AI3D_PT_ArmorSharpenerPanel)

def unregister():
    bpy.utils.unregister_class(AI3D_PT_ArmorSharpenerPanel)
