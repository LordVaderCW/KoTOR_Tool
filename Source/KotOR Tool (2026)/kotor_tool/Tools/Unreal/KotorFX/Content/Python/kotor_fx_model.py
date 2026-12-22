"""Read-only Aurora emitter extraction. No Unreal dependency; retains raw properties."""
import math
import re
from pathlib import Path

SAFE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def number(value):
    result = float(value)
    if not math.isfinite(result) or abs(result) > 1e9:
        raise ValueError("Non-finite or excessive emitter value")
    return result


def scalar(node, key, default=0):
    values = node["properties"].get(key, [str(default)])
    if len(values) != 1:
        raise ValueError("Invalid scalar: " + key)
    return number(values[0])


def vector(node, key, default):
    values = node["properties"].get(key, default)
    if len(values) != len(default):
        raise ValueError("Invalid vector: " + key)
    return [number(v) for v in values]


def rotate(q, v):
    x, y, z, w = q
    tx, ty, tz = (2 * (y*v[2]-z*v[1]), 2 * (z*v[0]-x*v[2]), 2 * (x*v[1]-y*v[0]))
    return [v[0]+w*tx+y*tz-z*ty, v[1]+w*ty+z*tx-x*tz, v[2]+w*tz+x*ty-y*tx]


def multiply(a, b):
    x,y,z,w = a
    X,Y,Z,W = b
    return [w*X+x*W+y*Z-z*Y, w*Y-x*Z+y*W+z*X, w*Z+x*Y-y*X+z*W, w*W-x*X-y*Y-z*Z]


def read_model(path):
    path = Path(path)
    if path.stat().st_size > 64*1024*1024:
        raise ValueError("ASCII model exceeds 64 MiB")
    nodes, node, warnings = [], None, []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        key = words[0].lower()
        if key in ("newanim", "donemodel"):
            if key == "newanim":
                warnings.append("Animated emitter controllers are retained in the source but not converted.")
            break
        if key == "node":
            if node is not None or len(words) != 3 or len(nodes) >= 10000:
                raise ValueError("Invalid node declaration")
            node = {"kind": words[1].lower(), "name": words[2], "properties": {}}
            nodes.append(node)
        elif key == "endnode":
            if node is None:
                raise ValueError("Unexpected endnode")
            node = None
        elif node is not None:
            node["properties"][key] = words[1:]
    if node is not None:
        raise ValueError("Truncated node")
    emitters = [n for n in nodes if n["kind"] == "emitter"]
    if not emitters or len(emitters) > 128:
        raise ValueError("Expected between 1 and 128 emitters")

    def world(n, chain):
        if id(n) in chain or len(chain) > 128:
            raise ValueError("Cyclic or excessive node hierarchy")
        pos = vector(n, "position", [0,0,0])
        axis = vector(n, "orientation", [0,0,1,0])
        length = math.sqrt(sum(v*v for v in axis[:3]))
        if length == 0 and axis[3] != 0:
            raise ValueError("Invalid orientation axis")
        q = [v/length*math.sin(axis[3]/2) if length else 0 for v in axis[:3]] + [math.cos(axis[3]/2)]
        scale = scalar(n, "scale", 1)
        parent = n["properties"].get("parent", ["null"])
        if len(parent) != 1:
            raise ValueError("Invalid parent")
        if parent[0].lower() != "null":
            matches = [m for m in nodes if m is not n and m["name"].lower() == parent[0].lower()]
            if len(matches) != 1:
                raise ValueError("Missing or ambiguous parent: " + parent[0])
            pp, pq, ps = world(matches[0], chain | {id(n)})
            offset = rotate(pq, [v*ps for v in pos])
            pos, q, scale = [a+b for a,b in zip(pp, offset)], multiply(pq,q), scale*ps
        return pos, q, scale

    for n in emitters:
        n["position"], n["rotation"], n["scale"] = world(n, set())
        texture = n["properties"].get("texture", ["null"])
        if len(texture) != 1 or not SAFE_NAME.fullmatch(texture[0]):
            raise ValueError("Unsafe emitter texture")
        n["texture"] = texture[0]
        # Validate all numeric fields consumed by the converter before creating assets.
        for key in ("birthrate", "lifeexp", "velocity", "randvel", "spread", "grav", "drag", "xsize", "ysize", "xgrid", "ygrid", "framestart", "frameend", "fps", "percentmid"):
            scalar(n, key)
        for stage in ("start", "mid", "end"):
            scalar(n, "size"+stage, 1)
            scalar(n, "size"+stage+"_y")
            scalar(n, "alpha"+stage, 1)
            vector(n, "color"+stage, [1,1,1])
    return emitters, warnings
