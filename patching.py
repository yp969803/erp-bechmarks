"""Tiny patch language used by the fault catalog and (later) the injector.

A patch is a list of operations. Each operation is a dict:
  {op: set,           id: <object id>, path: <dotted path>, value: <any>}
  {op: append,        id: <object id>, path: <dotted path to list>, value: <any>}
  {op: remove_item,   id: <object id>, path: <dotted path to list>, value: <any>}
  {op: delete_object, id: <object id>}
  {op: add_object,    type: <config list key, e.g. acls>, value: {...}}
Optional `file: requirements` applies the op to requirements.yaml instead of config.yaml.
Ids are looked up across every list of dicts in the document (objects, roles, groups, tables,
requirements). Dotted paths walk dict keys; keys such as "1-1" contain no dots.
"""
import copy


def _find(doc, oid):
    for key, val in doc.items():
        if isinstance(val, list):
            for item in val:
                if isinstance(item, dict) and item.get("id") == oid:
                    return key, item
    raise KeyError(f"no object with id {oid!r}")


def _walk(obj, path):
    parts = path.split(".")
    for p in parts[:-1]:
        obj = obj[p]
    return obj, parts[-1]


def apply_patch(cfg, reqs, patch):
    """Return (new_cfg, new_reqs); inputs are not modified."""
    cfg, reqs = copy.deepcopy(cfg), copy.deepcopy(reqs)
    for op in patch:
        doc = reqs if op.get("file") == "requirements" else cfg
        kind = op["op"]
        if kind == "add_object":
            doc[op["type"]].append(copy.deepcopy(op["value"]))
            continue
        key, obj = _find(doc, op["id"])
        if kind == "delete_object":
            doc[key] = [o for o in doc[key] if o is not obj]
            continue
        parent, leaf = _walk(obj, op["path"])
        if kind == "set":
            parent[leaf] = copy.deepcopy(op["value"])
        elif kind == "append":
            parent[leaf].append(copy.deepcopy(op["value"]))
        elif kind == "remove_item":
            parent[leaf].remove(op["value"])
        else:
            raise ValueError(f"unknown op {kind!r}")
    return cfg, reqs


def op_applied(cfg, reqs, op):
    """True if the effect of one patch operation is visible in (cfg, reqs)."""
    doc = reqs if op.get("file") == "requirements" else cfg
    kind = op["op"]
    if kind == "add_object":
        return any(o == op["value"] for o in doc.get(op["type"], []))
    try:
        _, obj = _find(doc, op["id"])
    except KeyError:
        return kind == "delete_object"
    if kind == "delete_object":
        return False
    parent, leaf = _walk(obj, op["path"])
    if kind == "set":
        return parent.get(leaf) == op["value"]
    if kind == "append":
        return op["value"] in parent[leaf]
    if kind == "remove_item":
        return op["value"] not in parent[leaf]
    raise ValueError(f"unknown op {kind!r}")


def touched_ids(patch):
    """Ids of objects a patch modifies, deletes or adds (used to check faults do not collide)."""
    ids = set()
    for op in patch:
        ids.add(op["value"]["id"] if op["op"] == "add_object" else op["id"])
    return ids
