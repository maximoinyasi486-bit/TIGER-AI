extends SceneTree

func _initialize() -> void:
    call_deferred("_validate_city")

func _validate_city() -> void:
    var packed: PackedScene = load("res://TIGER_V8_City_Test.glb")
    if packed == null:
        push_error("Godot could not import the V8 city GLB")
        quit(1)
        return
    var root: Node = packed.instantiate()
    var meshes := root.find_children("*", "MeshInstance3D", true, false)
    if meshes.size() != 57:
        push_error("Expected 57 road/building MeshInstance3D nodes, got %d" % meshes.size())
        root.free()
        quit(1)
        return
    var surfaces := 0
    for candidate in meshes:
        var instance: MeshInstance3D = candidate
        if instance.mesh == null or instance.mesh.get_surface_count() < 1:
            push_error("City contains a missing/empty mesh surface")
            root.free()
            quit(1)
            return
        surfaces += instance.mesh.get_surface_count()
    print("GODOT V8 CITY GLB IMPORT: PASS")
    print("GODOT V8 CITY MESH INSTANCES: ", meshes.size())
    print("GODOT V8 CITY MESH SURFACES: ", surfaces)
    root.free()
    quit(0)
