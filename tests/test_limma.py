"""Checks independent of the native vs IDE parity test."""
import csv
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from scipy.stats import t
from backend.contracts import AnalysisConfig, branch_config
from backend.evidence import table_facts
from backend.reports import build_report
from pipelines.native.g2.science import check_limma_runtime, fit_site_groups_limma


def example_sg():
    d = np.array([[.10,.18,.29],[-.10,-.18,-.29],[.16,-.01,.20],[.09,.09,.12],
                  [.41,.44,.38],[-.3,.16,.08],[.02,.14,.25],[.18,.10,.2]])
    data = pd.DataFrame({"site_group_id":[f"SG{i:06d}" for i in range(len(d))], "ΔRm":d.mean(axis=1)})
    for i in range(3):
        data[f"Rm_pqe{i+1}_norm_ref"] = 1 + .2*i
        data[f"Rm_sg{i+1}_norm"] = 1 + .2*i + d[:,i]
    return data


def test_signed_upper_tail_with_paired_sg_and_negative_controls():
    frame=example_sg()
    estimates,rversion,lversion=fit_site_groups_limma(frame)
    assert rversion and lversion
    assert set(estimates)=={"limma_coefficient","limma_moderated_t","limma_df_total","p_value"}
    np.testing.assert_allclose(estimates.limma_coefficient,frame["ΔRm"],atol=1e-12)
    np.testing.assert_allclose(estimates.p_value,
                               t.sf(estimates.limma_moderated_t,estimates.limma_df_total),atol=1e-12)
    assert estimates.p_value[0]<.5<estimates.p_value[1]
    assert estimates.p_value[0]+estimates.p_value[1]==pytest.approx(1)
    # Perturbing each matched pair by the same BR-specific offset leaves inference unchanged.
    for i in range(1,4):
        for k in (f"Rm_pqe{i}_norm_ref",f"Rm_sg{i}_norm"):
            frame[k]+=i*.3
    repeat,*_=fit_site_groups_limma(frame)
    np.testing.assert_allclose(repeat.p_value,estimates.p_value,atol=1e-12)


def test_invalid_data_or_environment_cannot_fall_back(monkeypatch,tmp_path):
    frame=example_sg()
    frame.loc[0,"Rm_pqe2_norm_ref"]=np.nan
    with pytest.raises(ValueError,match="finite"):
        fit_site_groups_limma(frame)
    frame=example_sg()
    frame.loc[1,"site_group_id"]=frame.site_group_id[0]
    with pytest.raises(ValueError,match="unique"):
        fit_site_groups_limma(frame)
    monkeypatch.setenv("RSCRIPT",str(tmp_path/"missing"/"Rscript"))
    with pytest.raises(RuntimeError,match="RSCRIPT"):
        check_limma_runtime()
    with pytest.raises(RuntimeError,match="Rscript"):
        fit_site_groups_limma(example_sg())


def test_wide_agent_excerpt_retains_the_hit_and_test(tmp_path):
    p=tmp_path/"tables"/"wide.csv"
    p.parent.mkdir()
    filler=[f"x{i}" for i in range(48)]
    with p.open("w",newline="") as fh:
        writer=csv.writer(fh)
        writer.writerow(filler+["site_group_id","canonical_pqe_id","limma_moderated_t","p_value","Mean_DeltaRm","Significant"])
        writer.writerow([0]*48+["SG1","PQE1",3.9,.01,.12,True])
    facts=table_facts(tmp_path,"tables/wide.csv")
    assert len(facts["columns"])==40
    assert facts["final_hits_among_matches"]==1
    assert facts["rows"][0]["p_value"]=="0.01"
    assert facts["top_final_hits_by_mean_delta"][0]["canonical_pqe_id"]=="PQE1"


@pytest.mark.parametrize("branch,route,word",[
    ("G2","limma_paired_right_tailed","one-sided"),
    ("P2","limma_joint_paired","two-sided"),
    ("G2","within_site_paired_t","paired t-test"),
    ("P2","any_condition_non_normal_adjusted_rm_paired_t_two_tailed","paired two-tailed")
])
def test_frozen_report_branch_and_old_configuration(tmp_path,branch,route,word):
    cfg=AnalysisConfig(bin_size=90)
    assert 'bin_size' not in branch_config(branch,cfg)
    g2=branch=="G2"
    output=tmp_path/"inputs"/("Branch06_G2_output" if g2 else "Branch02_P2_output")
    (output/"metadata").mkdir(parents=True)
    metadata=output/"metadata"/("run_parameters.json" if g2 else "run_metadata.json")
    metadata.write_text(json.dumps({("statistical_route" if g2 else "analysis_mode"):route}))
    manifest=dict(run_id="test",config=cfg.model_dump(),input_sha256={},branch=branch)
    result=build_report(tmp_path,manifest)
    facts=json.loads((tmp_path/"report_evidence.json").read_text())
    assert word in result["method"] and facts["statistical_route"]==route
    assert ("bin_size" in facts["config"])==("limma" not in route)
    assert ("limma" in result["method"])==route.startswith("limma")
    assert manifest["config"]["bin_size"]==90
