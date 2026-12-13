extends RefCounted
class_name TigerLODGroupV10

static func attach_lod_group(parent: Node3D, glb_paths: Array[String],
        thresholds: Array[float]) -> Array[MeshInstance3D]:
    if glb_paths.size() < 2 or thresholds.size() != glb_paths.size() - 1:
        push_error("LOD group requires N paths and N-1 distance thresholds")
        return []
    for i in range(thresholds.size()):
        if thresholds[i] <= 0.0 or (i > 0 and thresholds[i] <= thresholds[i-1]):
            push_error("LOD distance thresholds must be positive and increasing")
            return []

    var instances: Array[MeshInstance3D] = []
    for level in range(glb_paths.size()):
        var packed: PackedScene = load(glb_paths[level])
        if packed == null:
            push_error("Unable to load LOD scene: " + glb_paths[level])
            return []
        var root: Node = packed.instantiate()
        parent.add_child(root)
        var meshes := root.find_children("*", "MeshInstance3D", true, false)
        if meshes.is_empty():
            push_error("LOD scene has no MeshInstance3D: " + glb_paths[level])
            root.queue_free()
            return []
        var range_begin := 0.0 if level == 0 else thresholds[level-1]
        var range_end := 0.0 if level == glb_paths.size()-1 else thresholds[level]
        for item in meshes:
            var mesh_instance: MeshInstance3D = item
            mesh_instance.visibility_range_begin = range_begin
            mesh_instance.visibility_range_end = range_end
            mesh_instance.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_DISABLED
            instances.append(mesh_instance)
    return instances
