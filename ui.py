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


        layout.separator()

        box_mouth = layout.box()
        row_m_hdr = box_mouth.row(align=True)
        row_m_hdr.label(text="3. Customizable Mouth", icon='MOD_SIMPLEDEFORM')
        row_m_hdr.operator("mesh.ai3d_reset_mouth_defaults", text="Reset", icon='LOOP_BACK')
        box_mouth.prop(settings, "mouth_style", text="")
        box_mouth.prop(settings, "mouth_facing")

        col_expr = box_mouth.column(align=True)
        col_expr.prop(settings, "mouth_expression", slider=True)
        col_expr.prop(settings, "mouth_openness", slider=True)
        if settings.mouth_style == 'OPEN_TEETH':
            col_expr.prop(settings, "mouth_teeth_count")

        col_dim = box_mouth.column(align=True)
        col_dim.prop(settings, "mouth_width_mm")
        col_dim.prop(settings, "mouth_height_mm")
        col_dim.prop(settings, "mouth_depth_mm")
        col_dim.prop(settings, "mouth_curvature", slider=True)

        row_pick = box_mouth.row(align=True)
        row_pick.scale_y = 1.3
        row_pick.operator("view3d.ai3d_click_place_mouth", text="Click Figure to Place", icon='EYEDROPPER')
        row_pick.operator("mesh.ai3d_place_mouth_at_cursor", text="At 3D Cursor", icon='PIVOT_CURSOR')

        col_pos = box_mouth.column(align=True)
        col_pos.prop(settings, "mouth_pos_z", slider=True)
        col_pos.prop(settings, "mouth_pos_x", slider=True)

        row_m1 = box_mouth.row(align=True)
        row_m1.scale_y = 1.3
        row_m1.operator("mesh.ai3d_add_update_mouth", text="Add / Update Mouth", icon='ADD')
        row_m1.operator("view3d.ai3d_zoom_to_mouth", text="", icon='VIEWZOOM')
        row_m1.operator("mesh.ai3d_remove_mouth", text="", icon='X')

        row_m2 = box_mouth.row(align=True)
        row_m2.scale_y = 1.3
        row_m2.operator("mesh.ai3d_apply_mouth", text="Apply Mouth to Mesh", icon='CHECKMARK')

def register():
    bpy.utils.register_class(AI3D_PT_ArmorSharpenerPanel)

def unregister():
    bpy.utils.unregister_class(AI3D_PT_ArmorSharpenerPanel)
