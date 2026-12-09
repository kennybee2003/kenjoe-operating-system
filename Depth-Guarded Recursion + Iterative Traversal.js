function collectLeavesRecursive(node, depth = 0, maxDepth = 100) {
  if (depth > maxDepth) {
    throw new Error(`Maximum nesting depth (${maxDepth}) exceeded`);
  }
  const children = Array.isArray(node.children) ? node.children : [];
  if (children.length === 0) {
    return [node.value];
  }

  const leaves = [];
  for (const child of children) {
    leaves.push(...collectLeavesRecursive(child, depth + 1, maxDepth));
  }
  return leaves;
}

function collectLeavesIterative(root) {
  const leaves = [];
  const stack = [root];

  while (stack.length > 0) {
    const current = stack.pop();
    const children = Array.isArray(current.children) ? current.children : [];
    if (children.length === 0) {
      leaves.push(current.value);
    } else {
      for (let i = children.length - 1; i >= 0; i -= 1) {
        stack.push(children[i]);
      }
    }
  }

  return leaves;
}