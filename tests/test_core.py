import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from src.core import ROOT,load_data,physics,optimise,FEATURES
from src.geometry import section_points
import joblib

def test_physics():
    p=physics(.1,.05,250,6000,10); assert p['J']==pytest.approx(.4); assert p['efficiency']==pytest.approx(.8); assert p['thrust_N']==pytest.approx(.1*1.225*100**2*.25**4)
def test_preview():
    if not list((ROOT/'data/preview').glob('*.txt')):
        pytest.skip('Historical preview source files are local')
    df,g=load_data(ROOT/'data/preview'); assert len(g)==6; assert len(df)==212; assert df.source.nunique()==12; assert not df[FEATURES].isna().any().any()
def test_reject_unsupported():
    if not list((ROOT/'data/preview').glob('*.txt')):
        pytest.skip('Historical preview source files are local')
    df,g=load_data(ROOT/'data/preview'); m=json.loads((ROOT/'outputs/metrics.json').read_text()); model=joblib.load(ROOT/'outputs/model.joblib');
    with pytest.raises(ValueError,match='Diameter unsupported'): optimise(df,g,model,m,allow_fallback=False)
def test_geometry():
    p=section_points(100,20,12); assert p.shape[1]==3; assert np.all(p[:,0]==100); assert np.ptp(p[:,2])>0

def test_cad_consistency():
    d=json.loads((ROOT/'outputs/optimised_propeller.json').read_text()); c=json.loads((ROOT/'outputs/cad_verification.json').read_text()); assert d['design_id']==c['design_id']; assert c['solid_valid'] and c['solid_count']==1 and c['mesh_watertight']; assert abs(c['bounding_box_mm'][0]-d['diameter_mm'])<1

def test_grouped_predictions():
    if not (ROOT/'outputs/heldout_predictions.csv').is_file():
        pytest.skip('Row-level wind-tunnel predictions are local')
    p=pd.read_csv(ROOT/'outputs/heldout_predictions.csv'); assert len(p)==json.loads((ROOT/'outputs/metrics.json').read_text())['rows']; assert p[['CT_pred','CP_pred']].notna().all().all()
