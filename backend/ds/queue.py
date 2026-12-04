class Node:
    def __init__(self,value):
        self.value = value
        self.next = None

class Queue:
    def __init__(self):
        self.size = 0
        self.head = None
        self.tail = None

    def enqueue (self,value):
        new_node = Node(value)
        if self.head is None:
            self.head = new_node
            self.tail = new_node
        else:
            self.tail.next = new_node
            self.tail = new_node
        self.size += 1
    def dequeue (self):
        if self.head is None:   
            return None
        removed_value = self.head.value
        self.head = self.head.next
        if self.head is None:
            self.tail = None
        self.size -=1
        return removed_value

    def peek(self):
        if self.head is None :
            return None
        return self.head.value

    
    def is_empty(self):
        if self.head is None :
            return True
        return False

    def display(self):
        if self.head is None :
            return None
        current_head = self.head
        while current_head is not None :
            print(current_head.value,end="-->")
            current_head = current_head.next
        print("None")

