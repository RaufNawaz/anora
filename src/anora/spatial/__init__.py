"""Where the units are and what their neighbours do: geometry, neighbour weights and the spatial models.

Viewer ports, compared bit for bit by tests/parity (keep their order of additions and their RNG, see
anora.stats): geometry (polygons, contiguity, centroids, which unit holds a point), conley (the Conley
covariance; its kernel sums are matrix products, held to 1e-9) and moran.moran_of with the neighbour lists it
builds (moran.neighbours, lag_cols).

Estimators checked against PySAL, spdep or spatialreg goldens to a tolerance (tests/unit): moran's Cliff-Ord and
distance-band pieces, moran_exact, lisa (local Moran), lmtests (the LM tests, and the (rows, cols, weights) form
of a row-standardised W every model here reads: _row_std, _lag, _csr), lag (GM/S2SLS lag, error and SAC models),
ml (the same by maximum likelihood, dense, at most ML_MAX units) and skater (contiguous regions).

Two earth radii are in use on purpose: the viewer ports' 6371.0088 km with an equirectangular distance
(conley.KM, anora.stats.context.Context.km), as the viewer; the estimators' haversine with 6371 km
(moran.EARTH_KM, anora.stats.gwr), as spdep and mgwr.
"""
