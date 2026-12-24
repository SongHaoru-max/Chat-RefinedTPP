from .construct_pqes import execute as construct_pqes
from .normalize_rm import execute as normalize_rm
from .filter_cv import execute as filter_cv
from .assess_normality import execute as assess_normality
from .infer_significance import execute as infer_significance
from .write_metadata import execute as write_metadata

STAGES = [
    ('Stage 1/6 - Protein quantitative evidence / PQE construction and completeness QC', construct_pqes),
    ('Stage 2/6 - PQE Rm calculation and Vehicle-anchored panel normalization', normalize_rm),
    ('Stage 3/6 - Raw-Rm biological-replicate CV QC', filter_cv),
    ('Stage 4/6 - Treatment-wise mean DeltaRm population normality assessment', assess_normality),
    ('Stage 5/6 - Paired limma significance analysis versus Vehicle', infer_significance),
    ('Stage 6/6 - Run metadata and completion summary', write_metadata),
]
