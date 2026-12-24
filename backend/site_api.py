"""Interactive lookups are separate from frozen evidence and never start during polling."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import workbench, pubmed_mcp, site_results, structures
from .public_data import LookupFailure, enabled, validated_site


class SiteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accession: str = Field(max_length=18)
    site: str = Field(max_length=8)
    run_id: str | None = Field(default=None, max_length=64)
    structure: str = Field(default="", max_length=15)
    chain: str = Field(default="", max_length=30)
    local_cif: str | None = Field(default=None, max_length=8_000_000)


class PubMedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gene: str = Field(max_length=40)
    site: str = Field(default="", max_length=8)
    run_id: str | None = Field(default=None, max_length=64)
    accession: str = Field(default="", max_length=18)
    scope: Literal["site", "glycosylation", "protein", "thermal", "function"] = "site"


def install(app, current_user, own_run, own_task, run_path):
    def completed(rid, user):
        run = own_run(rid, user)
        if run["analysis_status"] != "succeeded":
            raise HTTPException(409, "Wait until the analysis completes.")
        return own_task(run["task_id"], user)["branch"]

    @app.get("/api/runs/{rid}/site-index")
    def index(rid: str, user=Depends(current_user)):
        branch = completed(rid, user)
        try:
            return {
                **site_results.read_index(run_path(rid), branch),
                "online": enabled(),
            }
        except (LookupFailure, OSError) as exc:
            raise HTTPException(
                422,
                str(exc)
                if isinstance(exc, LookupFailure)
                else "Could not open the result tables.",
            ) from None

    @app.post("/api/proteins/symbol")
    def symbol(body: SiteRequest, user=Depends(current_user)):
        import re
        from .public_data import record, ACCESSION

        if not re.fullmatch(ACCESSION, body.accession):
            raise HTTPException(422, "Expected a UniProt accession.")
        try:
            info = record(
                "https://rest.uniprot.org/uniprotkb/" + body.accession + ".json",
                "UniProt",
            )
            name = (info.get("genes") or [{}])[0].get("geneName", {}).get("value")
            if info.get("primaryAccession") != body.accession or not name:
                raise LookupFailure(
                    "No exact match with a gene symbol. Enter a symbol manually."
                )
            description = info.get("proteinDescription", {})
            protein = (
                description.get("recommendedName")
                or (description.get("submissionNames") or [{}])[0]
            )
            return {
                "gene": name,
                "protein": protein.get("fullName", {}).get("value", ""),
                "species": info.get("organism", {}).get("scientificName", ""),
                "length": info.get("sequence", {}).get("length"),
            }
        except LookupFailure as exc:
            raise HTTPException(422, str(exc)) from None

    @app.post("/api/sites/{action}")
    def site(
        action: Literal["reference", "protein", "structure"],
        body: SiteRequest,
        user=Depends(current_user),
    ):
        branch = completed(body.run_id, user) if body.run_id else None
        if branch == "P2":
            raise HTTPException(
                422,
                "P2 measures protein comparisons. Open Learn for independent structure lookups.",
            )
        try:
            acc, site = validated_site(body.accession, body.site)
            seq, gene = (
                site_results.local_context(run_path(body.run_id), branch, acc, site)
                if branch
                else (None, "")
            )
            if action == "reference":
                return dict(gene=gene, sequence=seq, online=enabled())
            info = structures.protein_info(acc, site, seq)
            if action == "protein":
                data = info
            elif body.local_cif is not None:
                if body.structure != "AF":
                    raise LookupFailure(
                        "Local import expects an AlphaFold DB monomer mmCIF."
                    )
                data = structures.local_prediction(info, body.local_cif)
            else:
                data = structures.structure(info, body.structure, body.chain)
            if action == "structure" and body.run_id:
                picked = data["selected"]
                info = {k: picked[k] for k in ("chain", "position", "residue", "plddt")}
                info.update(
                    id=data["id"],
                    predicted=data["predicted"],
                    sha256=data.get("sha256"),
                    key=picked.get("key"),
                    glycan=data.get("glycan", [])[:20],
                )
                data = {
                    **data,
                    "receipt": workbench.receipt(
                        user["id"], body.run_id, (acc, site), "structure", info
                    ),
                }
            return {
                **data,
                "checked": datetime.now(UTC).isoformat(timespec="seconds"),
            }
        except LookupFailure as exc:
            raise HTTPException(422, str(exc)) from None
        except (
            KeyError,
            ValueError,
            IndexError,
            OSError,
            TypeError,
            RuntimeError,
            AttributeError,
        ):
            raise HTTPException(
                502,
                "The selected record could not be parsed or mapped. Try another structure.",
            ) from None

    @app.post("/api/literature/{action}")
    def literature(
        action: Literal["preview", "search"],
        body: PubMedRequest,
        user=Depends(current_user),
    ):
        try:
            if (
                body.run_id
                and completed(body.run_id, user) == "P2"
                and (body.site or body.scope == "site")
            ):
                raise HTTPException(
                    422, "Choose a protein-level search for a P2 result."
                )
            if action == "preview":
                return pubmed_mcp.site_query(body.gene, body.site, body.scope)
            result = pubmed_mcp.call(
                "search_pubmed",
                **body.model_dump(include={"gene", "site", "scope"}),
                limit=8,
            )
            if body.run_id:
                digest = dict(
                    scope=body.scope,
                    gene=body.gene,
                    retrieved=result["retrieved"],
                    articles=[
                        {
                            k: a.get(k)
                            for k in (
                                "pmid",
                                "year",
                                "journal",
                                "doi",
                                "title",
                                "retracted",
                                "siteMention",
                                "sameTitle",
                            )
                        }
                        for a in result["articles"]
                    ],
                )
                result["receipt"] = workbench.receipt(
                    user["id"],
                    body.run_id,
                    (body.accession, body.site),
                    "literature",
                    digest,
                )
            return result
        except LookupFailure as exc:
            raise HTTPException(422, str(exc)) from None

    @app.post("/api/citations/{pmid}/abstract")
    def abstract(pmid: str, user=Depends(current_user)):
        try:
            return pubmed_mcp.abstract(pmid)
        except LookupFailure as exc:
            raise HTTPException(422, str(exc)) from None
