"""Read-only, initial-pose check in a disposable Blender process."""
import argparse
import math
from pathlib import Path
import sys

import bpy


def main():
    parser = argparse.ArgumentParser(prog="asset-check")
    parser.add_argument("model", type=Path)
    parser.add_argument("--max-triangles", type=int)
    parser.add_argument("--max-size", type=float, help="Longest world axis in metres")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.max_size is not None and not (0 < args.max_size < math.inf):
        raise ValueError("expected a positive, finite size")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    source = str(args.model.resolve(strict=True))
    importer = bpy.ops.import_scene.gltf if source.lower().endswith(".glb") else bpy.ops.import_scene.fbx
    if "FINISHED" not in importer(filepath=source):
        raise ValueError("import failed")

    low, high = [math.inf] * 3, [-math.inf] * 3
    triangles = 0
    for instance in bpy.context.evaluated_depsgraph_get().object_instances:
        obj = instance.object
        if obj.type != "MESH":
            continue
        triangles += len(obj.data.loop_triangles)
        matrix = instance.matrix_world
        for vertex in obj.data.vertices:
            for i, value in enumerate(matrix @ vertex.co):
                if not math.isfinite(value):
                    raise ValueError("non-finite vertex")
                low[i] = min(low[i], value)
                high[i] = max(high[i], value)
    if not triangles:
        raise ValueError("no triangles")
    size = [b - a for a, b in zip(low, high)]
    print(f"triangles={triangles} size_m={'x'.join(f'{v:.5g}' for v in size)}")
    missing = [img.name for img in bpy.data.images
               if img.source == "FILE" and not img.packed_file and not img.has_data
               and not Path(bpy.path.abspath(img.filepath)).is_file()]
    if missing:
        raise ValueError(f"unresolved images: {missing}")
    if args.max_triangles is not None and triangles > args.max_triangles:
        raise ValueError("triangle budget exceeded")
    if args.max_size is not None and max(size) > args.max_size:
        raise ValueError("size budget exceeded")


main()
