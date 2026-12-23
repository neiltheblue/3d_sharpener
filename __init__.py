bl_info = {
    "name": "3D Sharpener",
    "author": "neiltheblue",
    "version": (1, 2, 0),
    "blender": (4, 0, 0),
    "location": "View3D > Sidebar (N) > 3D Sharpener",
    "description": "True physical edge sharpening & plate smoothing for AI-generated STL figures",
    "category": "Mesh",
}

if "bpy" in locals():
    import importlib

    importlib.reload(utils)
    importlib.reload(geometry)
    importlib.reload(properties)
    importlib.reload(operators)
    importlib.reload(ui)
else:
    import bpy
    from . import geometry, operators, properties, ui, utils

def register():
    properties.register()
    operators.register()
    ui.register()

def unregister():
    ui.unregister()
    operators.unregister()
    properties.unregister()

if __name__ == "__main__":
    register()
