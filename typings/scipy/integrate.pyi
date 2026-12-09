from collections.abc import Callable

def quad(
    func: Callable[[float], float],
    a: float,
    b: float,
    *,
    epsabs: float = ...,
) -> tuple[float, float]: ...
