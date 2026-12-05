def exchange (arr,a,b):
    temp = arr[a]
    arr[a] = arr[b]
    arr[b] = temp

def insertion_sort(arr):
    for i in range(1, len(arr)):
        j = i
        while   j>=1 and arr[j] < arr[j-1]:
            exchange(arr,j,j-1)
            j-=1
           

if __name__ == "__main__":
    data = [7,4,6,9,8,5,2,1,4,7,9,3,2,1,5,0]
    insertion_sort(data)
    print(data)