def insertion_sort(array, start=0, end=None):
    if end is None:
        end = len(array)
    for i in range(start + 1, end):
        j = i
        while j > start and array[j] < array[j - 1]:
            temp = array[j]
            array[j] = array[j - 1]
            array[j - 1] = temp
            j -= 1
