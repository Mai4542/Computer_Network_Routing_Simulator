
import random
from datetime import datetime

class Bench:

    def __init__(self, count = 1_000_000,generator=None):
        self._generator = (self._generate_random_numbers if generator is None else generator)
        self._result_list = []
        self._current_count = count

    @staticmethod
    def _generate_random_numbers(count, converter = None, min_value = None, max_value = None):
        if min_value is None:
            min_value = 0

        if max_value is None:
            max_value = count

        numbers = [random.randint(min_value, max_value) for _ in range(count)]

        return numbers if converter is None else list(map(converter, numbers))

    def bench(self, test_function, iterations = 2, converter = None, min = None, max = None, growing_factor = 2):
        for i in range(iterations):
            list = self.get_random_list(converter, min, max)
            start = datetime.now()
            test_function(list)
            end = datetime.now()

            self._current_count *= growing_factor
            self._result_list.append((end - start).total_seconds())

    def get_result(self):
        if len(self._result_list) < 2:
            raise ValueError("Expected at least 2 benches")

        average_ratio = 0

        for i in range(len(self._result_list) - 1):
            average_ratio += (
                self._result_list[i + 1] / self._result_list[i]
            )

        return average_ratio / (len(self._result_list) - 1)

    def get_random_list(self, converter = None, min = None, max = None):
        return self._generator(self._current_count, converter, min, max)