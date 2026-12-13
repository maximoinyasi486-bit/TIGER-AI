extends SceneTree

const LOD = preload("res://lod_group_v10.gd")

func _initialize() -> void:
    call_deferred("_validate_lod")

func _validate_lod() -> void:
    var root := Node3D.new()
    root.name = "V10_LOD_TestRoot"
    get_root().add_child(root)
    var paths: Array[String] = [
        "res://v10_lod_bundle/TIGER_V10_LOD0.glb",
        "res://v10_lod_bundle/TIGER_V10_LOD1.glb",
        "res://v10_lod_bundle/TIGER_V10_LOD2.glb"
    ]
    var instances: Array[MeshInstance3D] = LOD.attach_lod_group(root, paths, [40.0, 100.0])
    if instances.size() != 3:
        push_error("Expected three runtime LOD mesh instances, got %d" % instances.size())
        root.free()
        quit(1)
        return
    var expected_begin := [0.0, 40.0, 100.0]
    var expected_end := [40.0, 100.0, 0.0]
    for i in range(instances.size()):
        if not is_equal_approx(instances[i].visibility_range_begin, expected_begin[i]):
            push_error("Incorrect LOD begin range at level %d" % i)
            root.free()
            quit(1)
            return
        if not is_equal_approx(instances[i].visibility_range_end, expected_end[i]):
            push_error("Incorrect LOD end range at level %d" % i)
            root.free()
            quit(1)
            return
        if instances[i].mesh == null or instances[i].mesh.get_surface_count() < 1:
            push_error("LOD mesh has no renderable surfaces")
            root.free()
            quit(1)
            return
    print("GODOT V10 RUNTIME LOD GROUP: PASS")
    print("GODOT V10 CAMERA DISTANCE RANGES: PASS")
    print("GODOT V10 THREE RENDERABLE LOD MESHES: PASS")
    root.free()
    quit(0)
