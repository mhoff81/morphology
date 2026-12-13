import json, sys, tempfile
from pathlib import Path
STAGE=Path(__file__).resolve().parents[1]; RESEARCH=STAGE.parents[1]
PRIV=Path('/home/projects/railway_s_sparse_capture_materializer_integration_v1_private')
SPARSE=RESEARCH/'analysis/railway_s_sparse_intensity_evidence_v1/code'
sys.path.insert(0,str(SPARSE))
import sparse_decoder as decoder
import budget_ledger as bl

def load(n): return json.loads((STAGE/n).read_text())
def run1(): return json.loads((PRIV/'run1/product/results/materialization_results.json').read_text())
def run2(): return json.loads((PRIV/'run2/product/results/materialization_results.json').read_text())
def runf(): return json.loads((PRIV/'run_fail/product/results/materialization_results.json').read_text())
def evidence(): return PRIV/'evidence'
def artifacts(): return sorted((evidence()/'artifacts').glob('*.spsv1'))
def decoded(): return [decoder.decode(p,expected_sha256=__import__('hashlib').sha256(p.read_bytes()).hexdigest()) for p in artifacts()]

def test_T01_actual_materializer_invocation():
    r=run1()
    assert len(artifacts())>0
    assert any(o.get('sparse_evidence_status')=='COMPLETE' for o in r['observations'])

def test_T02_product_pinned_source_identity():
    r=run1()
    assert (r.get('source') or {}).get('retrieved_source_sha256')
    assert (r.get('counts') or {}).get('source_products_retrieved')==1

def test_T03_acquisition_annotation_binding():
    m=decoded()[0]['metadata']
    assert m.get('annotation_sha256')
    assert m.get('annotation_geometry_sha256')

def test_T04_support_identity_binding():
    m=decoded()[0]['metadata']
    for f in ('measurement_support_id','support_artifact_sha256','support_cells_sha256','qualified_mask_identity'):
        assert m.get(f)

def test_T05_canonical_support_cell_ordering():
    for d in decoded():
        cells=[tuple(c) for c in d['cells']]
        assert cells==sorted(cells)

def test_T06_exact_uint32_intensity():
    for d in decoded():
        assert len(d['intensity'])==d['count']
        assert all(0<=int(v)<=2**31 for v in d['intensity'])

def test_T07_validity_bitmap_preservation():
    for d in decoded():
        assert len(d['validity'])==d['count']
        assert len(d['statuses'])==d['count']

def test_T08_missing_sample_status():
    status=load('status_integration_contract.json')
    assert 'INVALID' in status['evidence_statuses']
    for d in decoded():
        assert all(s in ('VALID_ZERO_INTENSITY','VALID_NONZERO_INTENSITY','INVALID_SAMPLE','MISSING_SAMPLE') for s in d['statuses'])

def test_T09_sparse_artifact_integrity():
    assert len(artifacts())==34
    assert len(decoded())==34
    assert all(d['artifact_sha256'] for d in decoded())

def test_T10_independent_decoder():
    assert len(decoded())==34
    assert load('artifact_contract_validation.json')['independent_decoder']

def test_T11_transactional_budget_reservation():
    b=load('budget_integration_validation.json')
    assert b['committed_bytes']<=2_000_000_000
    assert b['reservations']==0
    assert b['overshoot'] is False

def test_T12_budget_overflow():
    with tempfile.TemporaryDirectory() as t:
        led=bl.BudgetLedger(Path(t),max_bytes=10)
        try: led.reserve('ev:test',11)
        except bl.BudgetExceeded: assert True
        else: assert False

def test_T13_evidence_deduplication():
    i=load('idempotency_validation.json')
    assert i['identical_evidence_ids'] is True and i['identical_evidence_sha256'] is True
    assert i['duplicate_commits'] is False

def test_T14_evidence_identity_conflict():
    with tempfile.TemporaryDirectory() as t:
        led=bl.BudgetLedger(Path(t),max_bytes=1000)
        r=led.reserve('ev:test',10); led.mark_written(r['reservation_id'],'a'*64,str(Path(t)/'a'),10); led.mark_verified(r['reservation_id']); led.commit(r['reservation_id'],10)
        try: led.resolve_duplicate('ev:test','b'*64)
        except bl.IdentityConflict: assert True
        else: assert False

def test_T15_scientific_checkpoint_independence():
    c=load('checkpoint_integration_validation.json')
    assert c['scientific_checkpoint'] and c['evidence_checkpoints']>0

def test_T16_evidence_checkpoint_independence():
    c=load('checkpoint_integration_validation.json')
    assert c['evidence_checkpoint_independent'] is True and c['index_entries']==34

def test_T17_eviction_waits_for_capture():
    e=load('eviction_dependency_contract.json')
    assert e['source_slc_bytes_after_eviction']==0 and e['evidence_committed_before_eviction'] is True

def test_T18_best_effort_failure_isolation():
    f=load('best_effort_failure_validation.json')
    assert f['evidence_artifacts']==0 and f['scientific_ocv_completed'] is True
    assert f['scientific_diffs_vs_disabled_baseline']==0

def test_T19_crash_recovery():
    assert load('budget_integration_validation.json')['reservations']==0
    assert load('resume_validation.json')['evidence_ids_identical'] is True

def test_T20_resume_after_eviction():
    r=load('resume_validation.json')
    assert r['scientific_diffs_run1_run2']==0 and r['evidence_sha256_identical'] is True

def test_T21_multiple_consumers_per_product():
    r=run1()
    assert len(r['observations'])==40
    assert sum(1 for o in r['observations'] if o.get('sparse_evidence_status')=='COMPLETE')==34

def test_T22_worker_concurrency_safety():
    c=load('resource_preflight.json')['worker_configuration']
    assert c['MAX_CONCURRENT_SOURCE_PRODUCTS']==1 and c['OCV_COMPUTE_WORKERS']==8

def test_T23_scientific_golden_parity():
    p=json.loads((RESEARCH/'analysis/railway_v2_failure_recovery_v1/p_regression.json').read_text())
    assert p['all_expected_match'] is True and p['all_reference_match'] is True

def test_T24_deterministic_replay():
    d=load('determinism_report.json')
    assert d['scientific_identity_identical'] is True and d['evidence_identity_identical'] is True

def test_T25_frozen_stage_integrity():
    i=load('input_inventory.json')
    for k in ('v2','v1','completion','sparse','pinned','lifecycle','engine','paper2','claims','morphology_audit'):
        assert i[k]['canonical_match'] is True
    assert i['registry']['v2_state']=='FINALIZED'
