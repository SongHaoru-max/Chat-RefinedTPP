from .construct_pqes import execute as construct_pqes
from .normalize_rm import execute as normalize_rm
from .map_peptides import execute as map_peptides
from .aggregate_sites import execute as aggregate_sites
from .resolve_references import execute as resolve_references
from .calculate_delta import execute as calculate_delta
from .filter_cv import execute as filter_cv
from .assess_normality import execute as assess_normality
from .infer_significance import execute as infer_significance
from .write_metadata import execute as write_metadata

STAGES = [
    ('Stage 1/10 - Protein quantitative evidence / PQE QC', construct_pqes),
    ('Stage 2/10 - PQE Rm calculation and replicate-median normalization', normalize_rm),
    ('Stage 3/10 - N-glycopeptide evidence collapse and sequence/site mapping', map_peptides),
    ('Stage 4/10 - Site Group aggregation, PQE-reference resolution, and completeness QC', aggregate_sites),
    ('Stage 5/10 - Resolve fully quantified Site Groups to unique complete control PQE references', resolve_references),
    ('Stage 6/10 - Raw Rm CV QC, normalized Rm, and mean DeltaRm using matched PQEs', calculate_delta),
    ('Stage 7/10 - Joint Site Group / matched-PQE raw-Rm CV filtering', filter_cv),
    ('Stage 8/10 - Mean DeltaRm population distribution and normality diagnostics (QC only)', assess_normality),
    ('Stage 9/10 - Paired limma, right-tailed SG vs matched PQE', infer_significance),
    ('Stage 10/10 - Save run metadata', write_metadata),
]
