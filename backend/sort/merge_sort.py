def merge(arr, l, m, r, key=None):
    n1 = m - l + 1
    n2 = r - m

    L = [0] * n1
    R = [0] * n2

    for i in range(n1):
        L[i] = arr[l + i]
    for j in range(n2):
        R[j] = arr[m + 1 + j]

    i = j = 0
    k = l

    while i < n1 and j < n2:
        left_value = key(L[i]) if key is not None else L[i]
        right_value = key(R[j]) if key is not None else R[j]
        if left_value <= right_value:
            arr[k] = L[i]
            i += 1
        else:
            arr[k] = R[j]
            j += 1
        k += 1

    while i < n1:
        arr[k] = L[i]
        i += 1
        k += 1
    while j < n2:
        arr[k] = R[j]
        j += 1
        k += 1

def _merge_sort(arr, l, r, key=None):
    if l < r:
        m = l + (r - l) // 2
        _merge_sort(arr, l, m, key)
        _merge_sort(arr, m + 1, r, key)
        merge(arr, l, m, r, key)

def merge_sort(items, key=None):
    result = items[:]
    _merge_sort(result, 0, len(result) - 1, key)
    return result

