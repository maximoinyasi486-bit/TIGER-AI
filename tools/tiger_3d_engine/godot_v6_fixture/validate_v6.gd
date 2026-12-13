extends SceneTree

func _initialize() -> void:
    call_deferred("_validate")

func _validate() -> void:
    var packed: PackedScene = load("res://TIGER_V6_Skinned_Test.glb")
    if packed == null:
        push_error("Godot could not import/load the V6 GLB as a PackedScene")
        quit(1)
        return

    var root: Node = packed.instantiate()
    var skeletons := root.find_children("*", "Skeleton3D", true, false)
    var meshes := root.find_children("*", "MeshInstance3D", true, false)
    var players := root.find_children("*", "AnimationPlayer", true, false)

    if skeletons.is_empty():
        push_error("Imported GLB contains no Skeleton3D")
        root.free()
        quit(1)
        return
    if meshes.is_empty():
        push_error("Imported GLB contains no MeshInstance3D")
        root.free()
        quit(1)
        return

    var skeleton: Skeleton3D = skeletons[0]
    if skeleton.get_bone_count() < 2:
        push_error("Expected at least two imported skeleton bones")
        root.free()
        quit(1)
        return

    var skinned_mesh_found := false
    for candidate in meshes:
        var mesh_instance: MeshInstance3D = candidate
        if mesh_instance.skin != null:
            skinned_mesh_found = true
            break
    if not skinned_mesh_found:
        push_error("No imported MeshInstance3D has a Skin resource")
        root.free()
        quit(1)
        return

    var animation_found := false
    for candidate in players:
        var player: AnimationPlayer = candidate
        for animation_name in player.get_animation_list():
            var animation: Animation = player.get_animation(animation_name)
            if animation != null and animation.get_track_count() > 0:
                animation_found = true
                break
        if animation_found:
            break
    if not animation_found:
        push_error("No imported animation with tracks was found")
        root.free()
        quit(1)
        return

    print("GODOT GLB IMPORT: PASS")
    print("GODOT SKELETON BONES: ", skeleton.get_bone_count())
    print("GODOT SKINNED MESH: PASS")
    print("GODOT ANIMATION TRACKS: PASS")
    root.free()
    quit(0)
