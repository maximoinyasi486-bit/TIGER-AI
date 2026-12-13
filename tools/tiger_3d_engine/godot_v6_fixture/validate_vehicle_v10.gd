extends SceneTree

func _initialize() -> void:
    call_deferred("_validate_sedan")

func _validate_sedan() -> void:
    var levels := ["LOD0", "LOD1", "LOD2"]
    for level in levels:
        var path: String = "res://v10_vehicle_sedan/TIGER_V10_" + level + ".glb"
        var packed: PackedScene = load(path)
        if packed == null:
            push_error("Godot could not import sedan " + level)
            quit(1)
            return
        var root: Node = packed.instantiate()
        var meshes := root.find_children("*", "MeshInstance3D", true, false)
        if meshes.size() != 1:
            push_error("Expected one sedan MeshInstance3D in " + level)
            root.free()
            quit(1)
            return
        var instance: MeshInstance3D = meshes[0]
        if instance.mesh == null or instance.mesh.get_surface_count() < 1:
            push_error("Sedan has no renderable surface in " + level)
            root.free()
            quit(1)
            return
        var faces := instance.mesh.get_faces()
        if faces.size() < 3:
            push_error("Sedan mesh has no triangle geometry in " + level)
            root.free()
            quit(1)
            return
        print("GODOT V10 SEDAN ", level, " IMPORT: PASS")
        print("GODOT V10 SEDAN ", level, " TRIANGLES: ", faces.size() / 3)
        root.free()
    print("GODOT V10 PROCEDURAL SEDAN GLB IMPORT: PASS")
    quit(0)
