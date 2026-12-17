from backend.ds.hash_table import HashTable
class Device :
    def __init__(self,name,device_type):
        self.name = name
        self.device_type = device_type


class Link :
    def __init__(self,source,destination,cost,directed= False):
        self.source = source
        self.destination = destination
        self.cost = cost
        self.directed = directed


def parse_network(path):

    devices = []
    device_names = HashTable()
    links = []

    allowed_words = ["DEVICE", "LINK"]
    allowed_devices = ["ROUTER","SWITCH"]
    allowed_length = [4,5]

    with open(path) as file:
        for number , line in enumerate(file , start= 1) :
            strip_line = line.strip()
            if strip_line =="" or strip_line.startswith("#"):
                continue

            words = strip_line.split()
            if words[0].upper() not in allowed_words :
                raise ValueError (f"line {number}: First Name isn't known")
            
            if words[0].upper() == "DEVICE":
                
                if len(words) != 3 :
                    raise ValueError(f"Line {number}: must be three words")
                
                name = words[1].upper()
                device_type = words[2].upper()

                if device_type.upper() not in allowed_devices :
                    raise ValueError (f"line {number} Device Error")

                if device_names.get(name) is not None:
                    raise ValueError(f"line {number} :Repeated Name")

                device = Device(name, device_type)
                devices.append(device)
                device_names.put(name,device_type)


            elif words[0].upper() == "LINK":

                if len(words) not in allowed_length :
                    raise ValueError (f"line {number}: Length of Link statment is wrong")

                if len(words) == 5 and words[4].upper() != "DIRECTED":
                    raise ValueError (f"line {number}:The Fifth word isn't DIRECTED")

                source = words[1].upper()
                destination = words[2].upper()
                
                try:
                    cost = float(words[3])
                except ValueError:
                    raise ValueError(f"Line {number}: cost isn't number")
                if cost < 0 or cost == float("inf") or cost != cost:
                    raise ValueError(f"Line {number}: cost is not allowed")

                if len(words) == 5:
                    directed = True
                else:
                    directed = False

                if device_names.get(source) is None or device_names.get(destination) is None:
                    raise ValueError(f"line {number}: Device isn't known")

                if source == destination:
                     continue
                    

                link = Link(source,destination,cost,directed)
                links.append(link)

    return devices , links

if __name__ == "__main__":
    d , l = parse_network("data/test_network.txt")
    for dev in d :
        print(dev.name , dev.device_type)

    for lin in l :    
        print(lin.source , lin.destination , lin.cost , lin.directed)

