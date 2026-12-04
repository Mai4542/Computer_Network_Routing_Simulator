class Stack:

    class Node:
        def __init__(self, value):
            self.value = value
            self.next = None

    def __init__(self):
        self.top = None
        self.size = 0

    def push(self,value):
        new_node = self.Node(value)
        new_node.next = self.top
        self.top = new_node
        self.size +=1


    def pop(self):
        if self.top is None :
            return None
        removed_value = self.top.value
        self.top = self.top.next
        self.size -=1
        return removed_value

    def peek(self):
        if self.top is None:
            return None
        return self.top.value

    def is_empty(self):
        return self.top is None

    def display(self):
        if self.top is None:
            return None
        current_node = self.top
        while current_node is not None :
            print(current_node.value,end="-->")
            current_node = current_node.next
        print("None")
        return None
