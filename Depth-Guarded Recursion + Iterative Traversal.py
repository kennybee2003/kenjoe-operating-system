def collect_leaves_recursive(node: dict, depth: int = 0, max_depth: int = 100) -> list:
    if depth > max_depth:
        raise ValueError(f"Maximum nesting depth ({max_depth}) exceeded")
    if "children" not in node or not node["children"]:
        return [node.get("value")]

    leaves = []
    for child in node["children"]:
        leaves.extend(collect_leaves_recursive(child, depth + 1, max_depth))
    return leaves


def collect_leaves_iterative(root: dict) -> list:
    leaves = []
    stack = [root]

    while stack:
        current = stack.pop()
        children = current.get("children") or []
        if not children:
            leaves.append(current.get("value"))
        else:
            stack.extend(reversed(children))

    return leaves