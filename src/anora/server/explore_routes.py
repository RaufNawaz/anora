"""Exploration (a project only; anora.analysis.explore):

    GET /api/explore?unit=U&x=K[&tfx=TF][&y=K2][&tfy=TF][&c=K3[:TF],...]
                                                           one variable's summary and histogram at a unit, or two
                                                           variables' pairs with Pearson's r and Spearman's rho and
                                                           a binned scatter (adjusted for the controls c); no
                                                           p-value. 422 for an unknown unit, variable or
                                                           transform; 403 for a planned outcome while blinded.
    GET /api/explore/correlations?unit=U&keys=K1,K2,...[&method=pearson|spearman][&format=md|tex|docx|csv|json]
                                                           Pearson's r or Spearman's rho of every pair (2 to 30 variables), each
                                                           with its count of units; no p-value. keys is required,
                                                           so blinding can check each one. With format, the
                                                           same as a table (anora.paper.corrtable; download=1,
                                                           standalone=1 and bare=1 as the paper table takes them).
    GET /api/explore/describe?unit=U&keys=K1,K2,...       each variable's n, missing, mean, sd, min, quartiles and
                                                           max (Stata's summarize), and how the gaps fall together
                                                           (misstable patterns); keys required, as above.
    GET /api/explore/rows?unit=U[&dataset=K][&sort=K|name|id][&desc=1][&q=TEXT][&offset=0][&limit=100]
                                                           a page of the table at U (anora.analysis.browse): every
                                                           variable there or one dataset's, sorted (missing last),
                                                           filtered by part of a name or id, at most 500 rows; a
                                                           blinded column's values are None, sorting by it is 422.
    GET /api/explore/scale?unit=U&keys=K1,K2,...          how well the variables hang together as one index:
                                                           Cronbach's alpha (alpha, asis item) and the principal
                                                           components (pca); keys required, as above.
    GET /api/explore/weights?unit=U[&weights=contig|knn|dist][&k=6]
                                                           the neighbours of a unit level: links per unit, islands,
                                                           connected pieces (spdep's summary.nb, n.comp.nb); reads
                                                           no variable.
    GET /api/explore/oaxaca?unit=U&y=K[&tf=TF]&by=K&x=K[:TF],...
                                                           the gap in y between the units where by is 1 and where it
                                                           is 0, split by Oaxaca-Blinder (twofold, pooled; threefold);
                                                           y, by and every x blinded.
    GET /api/explore/rates?unit=U&x=K&per=P[&weights=contig|knn][&k=6]
                                                           a count's rate per population, raw, as Empirical Bayes
                                                           towards the overall rate and towards each unit's
                                                           neighbourhood, the spatial rate and the excess risk
                                                           (spdep's EBest, EBlocal, probmap); x and per blinded.
    GET /api/explore/clusters?unit=U&keys=K1,K2,...[&k=K][&method=ward|skater|medoids|kmeans][&min_size=M]
                                                           Ward's clusters of the units on the variables standardized
                                                           (cluster wardslinkage), or SKATER's contiguous regions
                                                           (spdep's skater), k-medoids (R cluster's pam) or k-means
                                                           from Ward's (cluster kmeans, start(group())), the
                                                           pseudo-F for 2 to 8 (cluster stop) and silhouettes;
                                                           keys required, as above.
    GET /api/power?unit=U&x=K[:TF],...[&c=K[:TF],...][&fe=G][&alpha=0.05][&power=0.8]
                                                           the minimum detectable effect of each explanatory variable
                                                           in a planned OLS test (anora.analysis.power); reads no
                                                           outcome, so it answers while the plan blinds one.
    GET /api/explore/correlogram?unit=U&x=K[&tf=TF][&perms=999][&seed=1]
                                                           Moran's I by distance band up to each Conley cutoff;
                                                           blinded like x in /api/explore.
    GET /api/explore/bygroup?unit=U&x=K&group=G[&tf=TF]   x summarised within each group G (a province or
                                                           district level): n, mean, sd, quartiles; blinded like x.
    GET /api/explore/segregation?unit=U&a=K1&b=K2[&group=G]   how unevenly two counts spread over the units:
                                                           dissimilarity D, isolation, exposure, Theil's H (as seg),
                                                           each within each group G; a and b separate groups
                                                           (each unit's total is a + b); blinded like x, both.
    GET /api/explore/inequality?unit=U&x=K[&tf=TF][&w=K2][&group=G]   Gini, Theil T and L and CV of x across the
                                                           units, weighted by w, the Theil indices split within and
                                                           between the groups G; blinded like x, and w too.
    GET /api/lisa?unit=U&x=K[&tf=TF][&weights=contig|knn|dist][&k=6][&perms=999][&seed=1][&alpha=0.05][&adjust=fdr]
        [&stat=moran|gi|g|geary|join|match|losh][&y=K2&ty=TF][&per=POP]         local Moran's I (bivariate with y, or the multivariate local Geary c of x and y with stat=geary; of an EB rate with per) or Gi* or Gi hot spots (anora.analysis.explore.lisa);
                                                           422 and 403 as above.
"""
from __future__ import annotations

import json

from fastapi import FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response

from anora.analysis import bygroup as bg
from anora.analysis import explore as ex
from anora.analysis import jobs as jb


def add_explore_routes(app: FastAPI, project_dir) -> None:
    """Register the endpoints above. project_dir: the project's folder, or None for a bare frame."""
    cache = jb.ContextCache(project_dir) if project_dir is not None else None

    def answer(fn, *args):
        """fn(ctx, *args) as JSON: 404 without a project, 400 for unreadable data, 422 for a bad question."""
        if cache is None:
            raise HTTPException(404, detail="exploration belongs to a project; this server is serving a frame folder")
        try:
            ctx = cache.get()[0]
        except (ValueError, OSError) as e:
            raise HTTPException(400, detail=f"the project's data could not be read: {e}") from None
        try:
            return JSONResponse(jsonable_encoder(fn(ctx, *args)))
        except ex.ExploreError as e:
            raise HTTPException(422, detail=str(e)) from None

    @app.get("/api/explore")
    def explore(unit: str, x: str, tfx: str = "none", y: str | None = None, tfy: str = "none", c: str = ""):
        """One variable's summary, or two variables' pairs and correlations."""
        cs = [(k, tf or "none") for k, _, tf in (v.partition(":") for v in c.split(",") if v)]  # "key:tf"
        return answer(ex.explore, unit, x, tfx, y or None, tfy, cs)

    @app.get("/api/explore/correlations")
    def correlations(unit: str, keys: str = "", method: str = "pearson", format: str | None = None,
                     download: bool = False, standalone: bool = False, bare: bool = False):
        """Pearson's r or Spearman's rho of every pair of the keys; with format, as a table."""
        ks = [k for k in keys.split(",") if k]
        if format is None:
            return answer(ex.correlations, unit, ks, method)
        from anora.paper import corrtable
        from anora.server.paper_routes import MEDIA
        if format not in corrtable.FORMATS:
            raise HTTPException(422, detail=f"no correlations as {format!r}; the formats are {', '.join(corrtable.FORMATS)}")
        body = corrtable.render(json.loads(answer(ex.correlations, unit, ks, method).body), format, standalone, bare)
        head = ({"Content-Disposition": f'attachment; filename="correlations_{unit}.{format}"'}
                if download or format == "docx" else {})
        return Response(body if isinstance(body, bytes) else body.encode("utf-8"), media_type=MEDIA[format], headers=head)

    @app.get("/api/explore/scale")
    def scale(unit: str, keys: str = ""):
        """Cronbach's alpha and the principal components of the keys."""
        from anora.analysis.scale import scale
        return answer(scale, unit, [k for k in keys.split(",") if k])

    @app.get("/api/explore/weights")
    def weights_summary(unit: str, weights: str = "contig", k: int = 6):
        """How the units' neighbours look: counts, islands, connected pieces."""
        from anora.analysis.weights import summary
        return answer(summary, unit, weights, k)

    @app.get("/api/explore/oaxaca")
    def oaxaca(unit: str, y: str, by: str, x: str, tf: str = "none"):
        """The Oaxaca-Blinder split of y's gap between the units where by is 1 and where it is 0."""
        from anora.analysis.decompose import oaxaca
        terms = [{"key": k, "tf": t or "none"} for k, _, t in (v.partition(":") for v in x.split(",") if v)]
        return answer(oaxaca, unit, y, tf, by, terms)

    @app.get("/api/explore/clusters")
    def clusters(unit: str, keys: str = "", k: int | None = None, method: str = "ward", min_size: int = 1):
        """Ward's clusters (or SKATER's contiguous regions) of the units on the keys."""
        from anora.analysis.cluster import clusters
        return answer(clusters, unit, [key for key in keys.split(",") if key], k, method, min_size)

    @app.get("/api/explore/describe")
    def describe(unit: str, keys: str = ""):
        """Each key's summary statistics and the pattern of its gaps."""
        return answer(ex.describe, unit, [k for k in keys.split(",") if k])

    @app.get("/api/explore/rows")
    def rows(unit: str, dataset: str | None = None, sort: str | None = None, desc: bool = False, q: str = "",
             offset: int = 0, limit: int = 100):
        """A page of the table at the unit; browse.rows withholds blinded values itself (no Blind rule needed)."""
        from anora.analysis import browse
        from anora.analysis import prereg as pr
        return answer(lambda ctx: browse.rows(
            ctx, unit, dataset=dataset or None, blinded=frozenset(pr.state(project_dir)["blinded"]),
            codebook=cache.get()[1], sort=sort or None, desc=desc, q=q, offset=offset, limit=limit))

    @app.get("/api/power")
    def power(unit: str, x: str, c: str = "", fe: str = "", alpha: float = 0.05, power: float = 0.8):
        """The smallest detectable coefficient of each explanatory variable in a planned OLS test."""
        from anora.analysis.power import mde
        terms = lambda s: [{"key": k, "tf": tf or "none"} for k, _, tf in (v.partition(":") for v in s.split(",") if v)]
        return answer(mde, unit, terms(x), terms(c), fe or None, alpha, power)

    @app.get("/api/explore/bygroup")
    def by_group(unit: str, x: str, group: str, tf: str = "none"):
        """x summarised within each group."""
        return answer(bg.by_group, unit, x, tf, group)

    @app.get("/api/explore/segregation")
    def segregation(unit: str, a: str, b: str, group: str | None = None):
        """How unevenly the counts a and b are spread over the units (anora.analysis.segregation)."""
        from anora.analysis.segregation import segregation
        return answer(segregation, unit, a, b, group or None)

    @app.get("/api/explore/inequality")
    def inequality(unit: str, x: str, tf: str = "none", w: str | None = None, group: str | None = None):
        """How unequal x is across the units: Gini, Theil T and L, CV, weighted by w, split within and between groups."""
        from anora.analysis.inequality import inequality
        return answer(inequality, unit, x, tf, w or None, group or None)

    @app.get("/api/explore/rates")
    def rates(unit: str, x: str, per: str, weights: str = "contig", k: int = 6):
        """x's rate per population per, raw and smoothed (anora.analysis.rates)."""
        from anora.analysis.rates import rates
        return answer(rates, unit, x, per, weights, k)

    @app.get("/api/explore/correlogram")
    def correlogram(unit: str, x: str, tf: str = "none", perms: int = 999, seed: int = 1):
        """Moran's I of x by distance band."""
        return answer(ex.correlogram, unit, x, tf, perms, seed)

    @app.get("/api/lisa")
    def lisa(unit: str, x: str, tf: str = "none", weights: str = "contig", k: int = 6, perms: int = 999,
             seed: int = 1, alpha: float = 0.05, adjust: str = "fdr", stat: str = "moran", y: str | None = None,
             ty: str = "none", per: str | None = None):
        """Local spatial statistics of x (local Moran's I by default) for the cluster map."""
        return answer(ex.lisa, unit, x, tf, weights, k, perms, seed, alpha, adjust, stat, y, ty, per)
