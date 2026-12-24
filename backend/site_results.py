"""Read only final exported comparisons. Never split one SG into several tests."""

import csv
import re
from pathlib import Path

from .public_data import LookupFailure


def _tables(folder, branch):
    directory, mask = {
        "G2": ("Branch06_G2_output", "14_nglycosite_site_groups_significance*.csv"),
        "P2": ("Branch02_P2_output", "11_pqe_significance_*.csv"),
    }[branch]
    tables = sorted((folder / "inputs" / directory / "tables").glob(mask))
    if not tables or (branch == "G2" and len(tables) != 1):
        raise LookupFailure(
            "This run has no unambiguous final significance table for the explorer."
        )
    return tables


def read_index(folder: Path, branch: str):
    entries = []
    glyco = branch == "G2"
    for table in _tables(folder, branch):
        with table.open(encoding="utf-8-sig", newline="") as handle:
            for line, raw in enumerate(csv.DictReader(handle), start=2):
                row = {k.lower(): v or "" for k, v in raw.items() if k}
                ident = row.get(
                    "site_group_id" if glyco else "protein_quantitative_entity_id"
                )
                if not ident or "significant" not in row:
                    raise LookupFailure(
                        "Unsupported result columns. Inspect the original table."
                    )
                tokens = row.get(
                    "candidate_sites" if glyco else "pqe_member_accessions"
                ) or ("" if glyco else row.get("representative_uniprot_id", ""))
                motifs = {
                    s.rpartition(":")[0]: s.rpartition(":")[2]
                    for s in row.get("candidate_motifs", "").split(";")
                }
                candidates = []
                for token in dict.fromkeys(
                    v.strip() for v in tokens.split(";") if v.strip()
                ):
                    acc, _, site = token.partition(":")
                    candidates.append(
                        dict(
                            accession=acc,
                            site=site if glyco else "",
                            motif=motifs.get(token, ""),
                        )
                    )
                entries.append(
                    dict(
                        id=ident,
                        table=table.name,
                        line=line,
                        candidates=candidates,
                        label=row.get(
                            "canonical_pqe_id" if glyco else "condition_name", ""
                        ),
                        ambiguity=glyco
                        and (
                            len(candidates) != 1
                            or row.get("mapping_status", "unique") != "unique"
                            or row.get("candidate_site_count", "1") != "1"
                        ),
                        metric=row.get("significance_metric") or "p_value",
                        value=row.get("significance_value") or row.get("p_value", ""),
                        delta=row.get("mean_deltarm")
                        or row.get("mean_delta_rm")
                        or row.get("delta_rm_mean", ""),
                        hit=row["significant"].strip().lower() in ("true", "1", "yes"),
                    )
                )
    fasta = folder / "inputs" / "fasta.fasta"
    if glyco and fasta.is_file():
        # GN is a local search hint only. Require an exact accession even for isoforms.
        names = {}
        with fasta.open(encoding="utf-8-sig", errors="replace") as source:
            for line in source:
                if line.startswith(">"):
                    token = _token(line)
                    match = re.search(r"\bGN=([\w.-]{1,40})\b", line)
                    names[token] = (
                        match.group(1) if match and token not in names else ""
                    )
        for item in entries:
            for c in item["candidates"]:
                c["gene"] = names.get(c["accession"], "")
    entries.sort(key=lambda row: not row["hit"])
    return {"rows": entries, "branch": branch}


def _token(line):
    parts = line[1:].strip().split()
    token = parts[0].split(";")[0] if parts else ""
    fields = [p for p in token.split("|") if p]
    if len(fields) > 1 and fields[0].lower() in {
        "sp",
        "tr",
        "up",
        "ref",
        "gb",
        "emb",
        "dbj",
        "gi",
    }:
        token = fields[1]
    return token


def reference(folder, accession, site):
    """Use the frozen input, never the current task FASTA or a path in a manifest."""
    selected = False
    found = False
    fragments = []
    gene = ""
    fasta = folder / "inputs" / "fasta.fasta"
    if not fasta.is_file():
        raise LookupFailure("Run FASTA unavailable. Cannot verify the site.")
    with fasta.open(encoding="utf-8-sig") as handle:
        for line in handle:
            if not line.startswith(">"):
                if selected:
                    fragments.append(line.strip())
                continue
            token = _token(line)
            selected = token == accession
            if selected:
                if found:
                    raise LookupFailure(
                        "Duplicate accession in the run FASTA. Resolve the sequence before mapping."
                    )
                found = True
                match = re.search(r"\bGN=([\w.-]+)", line)
                gene = match.group(1) if match else ""
    seq = "".join(fragments).upper().rstrip("*")
    n = int(site[1:])
    if seq[n - 1 : n] != site[0]:
        raise LookupFailure("The run FASTA does not match this accession and residue.")
    return seq, gene


def local_context(folder, branch, accession, site):
    if branch != "G2":
        return None, ""
    return reference(folder, accession, site)
