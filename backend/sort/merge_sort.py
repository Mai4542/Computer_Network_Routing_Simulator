def merge(array, left, middle, right, key=None):
    left_size = middle - left + 1
    right_size = right - middle

    left_half = [0] * left_size
    right_half = [0] * right_size

    for i in range(left_size):
        left_half[i] = array[left + i]
    for j in range(right_size):
        right_half[j] = array[middle + 1 + j]

    i = j = 0
    k = left

    while i < left_size and j < right_size:
        left_value = key(left_half[i]) if key is not None else left_half[i]
        right_value = key(right_half[j]) if key is not None else right_half[j]
        if left_value <= right_value:
            array[k] = left_half[i]
            i += 1
        else:
            array[k] = right_half[j]
            j += 1
        k += 1

    while i < left_size:
        array[k] = left_half[i]
        i += 1
        k += 1
    while j < right_size:
        array[k] = right_half[j]
        j += 1
        k += 1

def _merge_sort(array, left, right, key=None):
    if left < right:
        middle = left + (right - left) // 2
        _merge_sort(array, left, middle, key)
        _merge_sort(array, middle + 1, right, key)
        merge(array, left, middle, right, key)

def merge_sort(items, key=None):
    _merge_sort(items, 0, len(items) - 1, key)

