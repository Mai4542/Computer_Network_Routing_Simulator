class ServiceError(Exception):
    pass

class NetworkNotLoadedError(ServiceError):
    pass

class UnknownDeviceError(ServiceError):
    pass

class InvalidInputError(ServiceError):
    pass