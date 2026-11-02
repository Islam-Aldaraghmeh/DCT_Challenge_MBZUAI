"""
Small helpers used across the repo and in the notebook.

    @timed
    def build_something():
        ...
    build_something()      # prints: build_something finished in 3.2 seconds
"""
import functools
import time


def timed(function):
    """Decorator: print how long the function took every time it is called."""

    @functools.wraps(function)          # keeps the original name and docstring on the wrapped function
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        result = function(*args, **kwargs)
        seconds = time.perf_counter() - start
        print(f"{function.__name__} finished in {seconds:.1f} seconds")
        return result

    return wrapper
