import numpy as np
from numpy.typing import NDArray
from svgpathtools import Path

def transform(curve: Path, tf: NDArray[np.float64]) -> Path: ...
