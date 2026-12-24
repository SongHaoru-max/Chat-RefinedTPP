"""Sequence-first UniProt, experimental PDBe/SIFTS and AlphaFold DB mapping."""

from __future__ import annotations

import hashlib
import math
import re
import threading
import time
from functools import lru_cache

import gemmi

from .public_data import LookupFailure, check_online, fetch, record, validated_site

PDB_ID = r"(?:[0-9][A-Z0-9]{3}|PDB_[A-Z0-9]{8})"
FEATURES = {
    "Domain",
    "Transmembrane",
    "Signal",
    "Topological domain",
    "Glycosylation",
    "Modified residue",
    "Active site",
    "Binding site",
    "Lipidation",
    "Disulfide bond",
    "Propeptide",
    "Region",
}
PARSERS = threading.BoundedSemaphore(2)


def protein_info(acc, site, frozen=None):
    acc, site = validated_site(acc, site)
    n = int(site[1:])
    url = f"https://rest.uniprot.org/uniprotkb/{acc}.json"
    entry = record(url, "UniProt")
    if entry.get("primaryAccession") != acc:
        raise LookupFailure(
            "UniProt did not return the exact accession. No canonical or isoform substitution was made."
        )
    seq = entry["sequence"]["value"]
    if frozen is not None and frozen != seq:
        raise LookupFailure(
            "The frozen FASTA differs from current UniProt. Automatic structural mapping stopped. Check the isoform or sequence version."
        )
    if seq[n - 1 : n] != site[0]:
        raise LookupFailure(
            f"UniProt {acc} has {seq[n - 1 : n] or 'no residue'} at position {n}. Check the reference numbering."
        )
    features = []
    direct = set()
    for f in entry.get("features", []):
        kind = f.get("type")
        if kind not in FEATURES:
            continue
        loc = f["location"]
        if loc.get("sequence") and loc["sequence"] != acc:
            continue
        start, end = loc.get("start", {}), loc.get("end", {})
        if any(x.get("modifier", "EXACT") != "EXACT" for x in (start, end)):
            continue
        lo, hi = start.get("value"), end.get("value")
        if not lo or not hi:
            continue
        touches = n in (lo, hi) if kind == "Disulfide bond" else lo <= n <= hi
        if not touches and kind not in (
            "Domain",
            "Transmembrane",
            "Signal",
            "Glycosylation",
            "Propeptide",
        ):
            continue
        refs = [e for e in f.get("evidences", []) if e.get("id")]
        pmids = sorted(
            {e["id"] for e in refs if e.get("source") == "PubMed" and e["id"].isdigit()}
        )
        if lo == hi == n:
            direct.update(e["id"] for e in refs if e.get("source") == "PDB")
        features.append(
            dict(
                kind=kind,
                start=lo,
                end=hi,
                selected=touches,
                description=f.get("description", ""),
                pmids=pmids if touches else [],
            )
        )
    options = []
    for link in entry.get("uniProtKBCrossReferences", []):
        if link["database"] != "PDB" or not re.fullmatch(PDB_ID, link["id"]):
            continue
        props = {p["key"]: p["value"] for p in link.get("properties", [])}
        coverage = props.get("Chains", "")
        spans = re.findall(r"=([0-9]+)-([0-9]+)", coverage)
        if (
            spans
            and not any(int(a) <= n <= int(b) for a, b in spans)
            and link["id"] not in direct
        ):
            continue
        options.append(
            dict(
                id=link["id"],
                method=props.get("Method", ""),
                resolution=props.get("Resolution", ""),
                coverage=coverage,
                referenced=link["id"] in direct,
            )
        )

    def rank(item):
        resolution = re.search(r"[0-9]+(?:\.[0-9]+)?", item["resolution"])
        return (
            not item["referenced"],
            float(resolution[0]) if resolution else 999,
            item["id"],
        )

    names = entry.get("proteinDescription", {})
    name = names.get("recommendedName") or (names.get("submissionNames") or [{}])[0]
    return dict(
        accession=acc,
        site=site,
        gene=(entry.get("genes") or [{}])[0].get("geneName", {}).get("value", ""),
        organism=entry.get("organism", {}).get("scientificName", ""),
        name=name.get("fullName", {}).get("value", ""),
        sequence=seq,
        sequenceVersion=entry.get("entryAudit", {}).get("sequenceVersion"),
        features=features,
        structures=sorted(options, key=rank),
        source=url,
    )


def prediction(acc, seq, n):
    data = record("https://alphafold.ebi.ac.uk/api/prediction/" + acc, "AlphaFold DB")
    models = []
    for m in data:
        if m.get("uniprotAccession") != acc or m.get("isComplex"):
            continue
        lo = int(m.get("sequenceStart") or m.get("uniprotStart") or 1)
        hi = int(m.get("sequenceEnd") or m.get("uniprotEnd") or len(seq))
        if not (1 <= lo <= n <= hi <= len(seq)):
            continue
        if (m.get("sequence") or m.get("uniprotSequence")) not in (
            seq,
            seq[lo - 1 : hi],
        ):
            continue
        model_id = m.get("modelEntityId") or m.get("entryId", "")
        url = m.get("cifUrl", "")
        if not re.fullmatch("AF-" + re.escape(acc) + r"-F[0-9]+", model_id):
            continue
        if not re.fullmatch(
            r"https://alphafold\.ebi\.ac\.uk/files/"
            + re.escape(model_id)
            + r"-model_v[0-9]+\.cif",
            url,
        ):
            continue
        models.append((min(n - lo, hi - n), lo, hi, model_id, url))
    if not models:
        raise LookupFailure(
            "No sequence-matched AlphaFold DB monomer covers this residue."
        )
    _, lo, hi, model_id, url = max(models)
    return lo, hi, model_id, url


@lru_cache(maxsize=2)
def _download(url, service, hour):
    return fetch(url, service, limit=30_000_000)


def _columns(table):
    return {tag.split(".")[-1]: i for i, tag in enumerate(table.tags)}


def _glycans(block, chain, position):
    # Follow explicit links to a glycan asym ID. Never infer glycan identity by distance.
    table = block.find_mmcif_category("_struct_conn.")
    index = _columns(table)
    linked = {}
    for row in table:

        def get(field, row=row):
            return row[index[field]] if field in index else ""

        if get("conn_type_id") != "covale":
            continue
        for i, j in ((1, 2), (2, 1)):
            p, q = f"ptnr{i}_label_", f"ptnr{j}_label_"
            if (
                get(p + "asym_id") == chain
                and get(p + "seq_id") == position
                and get(p + "comp_id") == "ASN"
                and get(p + "atom_id") == "ND2"
                and get(q + "comp_id")
                in {"NAG", "NDG", "BMA", "MAN", "GLC", "FUC", "GAL", "BGC"}
                and get(q + "asym_id") not in ("", "?", ".", chain)
                and get(f"ptnr{i}_symmetry") == get(f"ptnr{j}_symmetry")
            ):
                linked[get(q + "asym_id")] = (
                    get(f"ptnr{j}_auth_seq_id"),
                    get(q + "atom_id"),
                )
    return linked


def _parse(raw, info, model_id, source, bounds=None, choice=""):
    block = gemmi.cif.read_string(raw).sole_block()
    predicted = bounds is not None
    acc, site, seq = info["accession"], info["site"], info["sequence"]
    n = int(site[1:])
    entry = (block.find_value("_entry.id") or block.name).strip("'").upper()
    if entry != model_id.upper():
        raise LookupFailure(
            "The coordinate entry ID does not match the selected structure."
        )
    atoms = block.find_mmcif_category("_atom_site.")
    col = _columns(atoms)
    if (
        not predicted
        and not {
            "pdbx_sifts_xref_db_acc",
            "pdbx_sifts_xref_db_num",
            "pdbx_sifts_xref_db_res",
        }
        <= col.keys()
    ):
        raise LookupFailure(
            "No residue-level SIFTS mapping in this entry. Choose another PDB or AlphaFold DB."
        )

    def get(row, key, default=""):
        return row[col[key]] if key in col else default

    def visible(row):
        return (
            get(row, "pdbx_PDB_model_num", "1") == "1"
            and get(row, "label_alt_id", ".") in (".", "?", "A", "1")
            and float(get(row, "occupancy", "1")) > 0
        )

    chain_hits = {}
    mismatch = False
    ca_sequence = {}
    for r in atoms:
        if get(r, "label_atom_id") != "CA" or not visible(r):
            continue
        chain = get(r, "label_asym_id")
        label = get(r, "label_seq_id")
        if not label.isdigit():
            continue
        aa = gemmi.find_tabulated_residue(get(r, "label_comp_id")).one_letter_code
        if predicted:
            ca_sequence.setdefault(chain, {})[int(label)] = aa
            if int(label) != n - bounds[0] + 1:
                continue
        else:
            if (
                get(r, "pdbx_sifts_xref_db_name") != "UNP"
                or get(r, "pdbx_sifts_xref_db_acc") != acc
                or get(r, "pdbx_sifts_xref_db_num") != str(n)
            ):
                continue
            if get(r, "pdbx_sifts_xref_db_res") != site[0]:
                mismatch = True
                continue
        if aa != site[0]:
            mismatch = True
            continue
        ic = get(r, "pdbx_PDB_ins_code")
        authpos = get(r, "auth_seq_id", label) + ("" if ic in ("?", ".") else ic)
        confidence = float(get(r, "B_iso_or_equiv")) if predicted else None
        if predicted and not (0 <= confidence <= 100):
            raise LookupFailure("No valid pLDDT for this site.")
        key = chain + ":" + label
        chain_hits[key] = dict(
            key=key,
            labelChain=chain,
            chain=get(r, "auth_asym_id", chain),
            label=label,
            position=authpos,
            residue=get(r, "label_comp_id"),
            plddt=confidence,
        )
    if not chain_hits:
        raise LookupFailure(
            "The deposited residue differs from UniProt (possible mutation). No highlight."
            if mismatch
            else "No observed, mapped Cα for this residue in model 1. The nominal range may contain gaps. Try another structure."
        )
    if choice and choice not in chain_hits:
        raise LookupFailure("No such mapped chain for this site.")
    selected = chain_hits[choice] if choice else next(iter(chain_hits.values()))
    chain = selected["labelChain"]
    if predicted:
        expected = seq[bounds[0] - 1 : bounds[1]]
        if len(ca_sequence) != 1 or ca_sequence[chain] != dict(enumerate(expected, 1)):
            raise LookupFailure(
                "Coordinate sequence differs from the AlphaFold DB record."
            )
    linked = _glycans(block, chain, selected["label"]) if not predicted else set()
    # Internal short identifiers are used only by 3Dmol. Display the original chain, author
    # number and insertion code in all user-visible provenance and labels.
    lines = []
    target_atoms = set()
    connectors = []
    nd2 = None
    glycan_names = set()
    residue_ids = {}
    for r in atoms:
        asym = get(r, "label_asym_id")
        ligand = asym in linked
        if asym != chain and not ligand:
            continue
        if not visible(r) or get(r, "type_symbol") in ("H", "D"):
            continue
        label = get(r, "label_seq_id")
        if not ligand and not label.isdigit():
            continue
        elem = get(r, "type_symbol").upper()
        atom = get(r, "label_atom_id").strip('"')
        comp = get(r, "label_comp_id")
        if not re.fullmatch("[A-Z0-9]{1,3}", comp) or not re.fullmatch(
            "[A-Za-z0-9']{1,4}", atom
        ):
            continue
        if not re.fullmatch("[A-Z]{1,2}", elem):
            continue
        if ligand:
            glycan_names.add(comp)
        elif label == selected["label"]:
            if comp != selected["residue"]:
                continue
            target_atoms.add(atom)
        key = (asym, label, get(r, "auth_seq_id"))
        serial = len(lines) + 1
        resi = residue_ids.setdefault(key, len(residue_ids) + 1)
        if not ligand and label == selected["label"]:
            selected["renderId"] = resi
        if resi > 9999 or serial > 99999:
            raise LookupFailure("This chain exceeds the viewer limit.")
        xyz = [float(get(r, "Cartn_" + dim)) for dim in "xyz"]
        if any(not math.isfinite(v) or len(f"{v:8.3f}") > 8 for v in xyz):
            raise LookupFailure("Unsupported coordinates.")
        if ligand and linked[asym] == (get(r, "auth_seq_id"), atom):
            connectors.append(xyz)
        elif not ligand and label == selected["label"] and atom == "ND2":
            nd2 = xyz
        b = float(get(r, "B_iso_or_equiv")) if predicted else 0
        if not 0 <= b <= 100:
            raise LookupFailure("Invalid confidence values.")
        name = " " + atom if len(elem) == 1 and len(atom) < 4 else atom
        kind, render_chain = ("HETATM", "G") if ligand else ("ATOM  ", "A")
        lines.append(
            f"{kind}{serial:5d} {name:<4} {comp:>3} {render_chain}{resi:4d}    "
            + "".join(f"{v:8.3f}" for v in xyz)
            + f"  1.00{b:6.2f}          {elem:>2}"
        )
    if "CA" not in target_atoms:
        raise LookupFailure("Cannot render this residue.")
    return dict(
        id=model_id,
        source=source,
        sha256=hashlib.sha256(raw).hexdigest(),
        predicted=predicted,
        site=site,
        chains=list(chain_hits.values()),
        selected=selected,
        glycan=sorted(glycan_names),
        links=[
            [nd2, v] for v in connectors if nd2 is not None and math.dist(nd2, v) < 2.1
        ],
        sidechain=("ND2" in target_atoms if site[0] == "N" else "CB" in target_atoms),
        pdb="\n".join(lines + ["END", ""]),
    )


def structure(info, selection, choice=""):
    check_online()
    selection = selection.strip().upper()
    bounds = None
    if selection == "AF":
        lo, hi, model_id, url = prediction(
            info["accession"], info["sequence"], int(info["site"][1:])
        )
        service = "AlphaFold DB"
        bounds = (lo, hi)
    else:
        if not re.fullmatch(PDB_ID, selection):
            raise LookupFailure("Enter a PDB ID such as 1IVO or select AlphaFold DB.")
        model_id = selection
        service = "PDBe"
        url = f"https://www.ebi.ac.uk/pdbe/entry-files/download/{selection.lower()}_updated.cif"
    with PARSERS:
        content = _download(url, service, int(time.time() // 3600))
        return _parse(content, info, model_id, url, bounds, choice)


def local_prediction(info, text):
    """Verify a local AFDB single-chain record without persisting the file."""
    if len(text.encode()) > 8_000_000 or not text.lstrip().startswith("data_AF-"):
        raise LookupFailure("Choose a text AlphaFold DB mmCIF file.")
    with PARSERS:
        block = gemmi.cif.read_string(text).sole_block()
        accession = info["accession"]
        n = int(info["site"][1:])
        model_id = block.name
        fields = "_ma_target_ref_db_details."
        if (
            not re.fullmatch("AF-" + re.escape(accession) + r"-F[0-9]+", model_id)
            or block.find_value(fields + "db_accession") != accession
            or "pLDDT" not in block.find_values("_ma_qa_metric.type")
        ):
            raise LookupFailure(
                "The accession or pLDDT metadata in this model does not match the reference."
            )
        lo, hi = (
            int(block.find_value(fields + "seq_db_align_" + f) or 0)
            for f in ("begin", "end")
        )
        if not (1 <= lo <= n <= hi <= len(info["sequence"])):
            raise LookupFailure("The prediction does not cover the requested residue.")
        return _parse(
            text.encode(), info, model_id, "Local AlphaFold DB mmCIF", (lo, hi)
        )
