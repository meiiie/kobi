"""Pool consecutive I3D descriptors from one sleep/wake observation window."""
import numpy as np


def pool_stacks(stacks, method):
    matrix = np.asarray(stacks).reshape(-1, 1024)
    mean = matrix.mean(axis=0)
    if method == 'mean':
        return mean
    if method != 'temporal' or len(matrix) < 2:
        raise ValueError('Temporal pooling requires consecutive I3D stacks')
    changes = np.abs(np.diff(matrix, axis=0)).mean(axis=0)
    return np.concatenate((mean, matrix.std(axis=0), changes))
