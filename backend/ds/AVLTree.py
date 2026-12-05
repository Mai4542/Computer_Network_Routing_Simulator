class AVLTree:

    class Node:

        def __init__(self, value):
            self.value = value
            self.right = None
            self.left = None
            self.height = 1

    def __init__(self):
        self.root = None
        self.size = 0

    def is_empty(self):
        return self.root is None

    def _height(self, node):
        if node is None:
            return 0

        return node.height

    def _update_height(self, node):
        node.height = 1 + max(self._height(node.left), self._height(node.right))

    def contains(self, value):
        return self._contains(self.root, value)

    def _contains(self, node, value):
        if node is None:
            return False

        compare_result = value.compare(node.value)

        if compare_result < 0:
            return self._contains(node.left, value)

        if compare_result > 0:
            return self._contains(node.right, value)

        return True

    def insert(self, value):
        if value is None:
            return False

        before = self.size
        self.root = self._insert(self.root, value)
        return self.size > before

    def _insert(self, node, value):
        if node is None:
            self.size += 1
            return self.Node(value)

        compare_result = value.compare(node.value)

        if compare_result < 0:
            node.left = self._insert(node.left, value)
        elif compare_result > 0:
            node.right = self._insert(node.right, value)
        else:
            return node

        self._update(node)
        return self._balance(node)

    def _update(self, node):
        node.height = 1 + max(self._height(node.left), self._height(node.right))

    def _balance(self, node):
        balance_factor = self._height(node.right) - self._height(node.left)

        if balance_factor == -2:
            left_node_balance_factor = self._height(node.left.right) - self._height(node.left.left)

            if left_node_balance_factor > 0:
                node.left = self._rotate_left(node.left)

            return self._rotate_right(node)
        elif balance_factor == 2:
            right_node_balance_factor = self._height(node.right.right) - self._height(node.right.left)

            if right_node_balance_factor < 0:
                node.right = self._rotate_right(node.right)

            return self._rotate_left(node)

        return node

    def remove(self, value):
        if value is None:
            return False

        before = self.size
        self.root = self._remove(self.root, value)
        return self.size < before

    def _remove(self, node, value):
        if node is None:
            return None

        compare_result = value.compare(node.value)

        if compare_result < 0:
            node.left = self._remove(node.left, value)
        elif compare_result > 0:
            node.right = self._remove(node.right, value)
        else:
            self.size -= 1
            if node.left is None:
                return node.right

            if node.right is None:
                return node.left
            s = node.right

            while s.left is not None:
                s = s.left
            node.value = s.value
            node.right = self._remove_min(node.right)

        self._update(node)
        return self._balance(node)

    def _remove_min(self, node):
        if node.left is None:
            return node.right

        node.left = self._remove_min(node.left)
        self._update(node)
        return self._balance(node)

    def _rotate_right(self, node):
        left_node = node.left
        temp = left_node.right
        left_node.right = node
        node.left = temp
        self._update(node)
        self._update(left_node)

        return left_node

    def _rotate_left(self, node):
        right_node = node.right
        temp = right_node.left
        right_node.left = node
        node.right = temp
        self._update(node)
        self._update(right_node)

        return right_node