import pyeit.eit.protocol as protocol
import numpy as np

pr = protocol.create(16, dist_exc=1, step_meas=1, parser_meas="std")
print("Third injection:", pr.ex_mat[2])
idx = np.where((pr.ex_mat[:,0] == pr.ex_mat[2,0]) & (pr.ex_mat[:,1] == pr.ex_mat[2,1]))[0]
print(pr.meas_mat[idx])
