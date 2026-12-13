"""Traceable, deliberately small-domain propeller design pipeline."""
from pathlib import Path
import re, json, hashlib
import numpy as np
import pandas as pd
from sklearn.model_selection import LeaveOneGroupOut, GroupKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler, PolynomialFeatures
from sklearn.linear_model import Ridge
from sklearn.ensemble import ExtraTreesRegressor, RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
import joblib
ROOT=Path(__file__).resolve().parents[1]
STATIONS=np.linspace(.15,1,18)
FEATURES=['diameter_mm','pitch_ratio','rpm','J']+[f'{k}{i}' for k in ('chord','twist') for i in (3,7,12,16)]
TARGET=['CT','CP']

def load_data(folder):
    """Only exact-matched APC Slow Flyer IDs; no guesses about other blade families."""
    geometries={}; records=[]
    for p in sorted(Path(folder).rglob('apcsf_*_geom.txt')):
        m=re.fullmatch(r'apcsf_(\d+(?:\.\d+)?x\d+(?:\.\d+)?)_geom\.txt',p.name,re.I)
        if not m: continue
        try:
            a=np.loadtxt(p,skiprows=1)
            if a.ndim!=2 or a.shape[1]<3 or not np.isfinite(a[:,:3]).all() or np.any(np.diff(a[:,0])<=0) or a[0,0]>.15+1e-6 or a[-1,0]<1-1e-6 or np.any(a[:,1]<=0): continue
            name=m[1]; d,pitch=map(float,name.split('x')); g=np.c_[STATIONS,np.interp(STATIONS,a[:,0],a[:,1]),np.interp(STATIONS,a[:,0],a[:,2])]; geometries[name]=(d*25.4,pitch/d,g)
            for f in sorted(p.parent.glob(f'apcsf_{name}_*.txt')):
                r=re.search(r'_(\d{4,5})\.txt$',f.name)
                if not r: continue
                try: a=np.loadtxt(f,skiprows=1,ndmin=2)
                except ValueError: continue
                if a.shape[1]<3: continue
                for j,ct,cp in a[:,:3]:
                    if np.isfinite([j,ct,cp]).all() and j>=0 and cp>0:
                        records.append(dict(propeller=name,source=f.name,**features(d*25.4,pitch/d,g,int(r[1]),j),CT=ct,CP=cp))
        except (ValueError,OSError): continue
    df=pd.DataFrame(records).drop_duplicates() if records else pd.DataFrame()
    if df.empty or df.propeller.nunique()<4: raise ValueError('At least four matched geometry groups required; check source archive.')
    return df,geometries

def features(d,p,g,rpm,j):
    return dict(diameter_mm=d,pitch_ratio=p,rpm=rpm,J=j,**{f'{k}{i}':float(g[i,col]) for k,col in [('chord',1),('twist',2)] for i in (3,7,12,16)})

def physics(ct,cp,d_mm,rpm,v,rho=1.225):
    d=d_mm/1000; n=rpm/60
    if min(d,n,rho,cp)<=0 or v<0: raise ValueError('Positive diameter, speed, density, CP required.')
    thrust=ct*rho*n*n*d**4; power=cp*rho*n**3*d**5
    return dict(thrust_N=thrust,power_W=power,torque_Nm=power/(2*np.pi*n),efficiency=thrust*v/power,J=v/(n*d),tip_speed_m_s=np.pi*d*n)

def train(df):
    X=df[FEATURES]; y=df[TARGET]; groups=df.propeller
    # Nested grouped validation: choose model on inner folds, evaluate only held-out design.
    def candidates():
        return {'ridge':make_pipeline(StandardScaler(),Ridge(alpha=3)), 'quadratic_ridge':make_pipeline(StandardScaler(),PolynomialFeatures(2,include_bias=False),Ridge(alpha=15)), 'extra_trees':ExtraTreesRegressor(n_estimators=100,min_samples_leaf=3,random_state=42,n_jobs=1),'random_forest':RandomForestRegressor(n_estimators=100,min_samples_leaf=3,random_state=42,n_jobs=1)}
    def score(a,b): return float(np.mean(np.abs(a-b)/np.array([.1,.05])))
    outer=np.zeros_like(y.to_numpy()); choices=[]
    for tr,te in LeaveOneGroupOut().split(X,y,groups):
        xx=X.iloc[tr]; yy=y.iloc[tr]; gg=groups.iloc[tr]
        cv=GroupKFold(n_splits=min(4,gg.nunique())); scores={k:score(yy.to_numpy(),cross_val_predict(m,xx,yy,groups=gg,cv=cv)) for k,m in candidates().items()}
        k=min(scores,key=scores.get); model=candidates()[k].fit(xx,yy); outer[te]=model.predict(X.iloc[te]); choices.append(k)
    cv=GroupKFold(n_splits=min(5,groups.nunique())); scores={k:score(y.to_numpy(),cross_val_predict(m,X,y,groups=groups,cv=cv)) for k,m in candidates().items()}; winner=min(scores,key=scores.get); model=candidates()[winner].fit(X,y)
    err=np.abs(y.to_numpy()-outer); q=np.quantile(err,.9,axis=0)
    metrics={'rows':len(df),'designs':int(groups.nunique()),'runs':int(df.source.nunique()),'selected_model':winner,'selection_cv_scaled_mae':scores,'nested_group_holdout':{k:{'MAE':float(mean_absolute_error(y[k],outer[:,i])),'RMSE':float(np.sqrt(mean_squared_error(y[k],outer[:,i]))),'R2':float(r2_score(y[k],outer[:,i]))} for i,k in enumerate(TARGET)},'outer_model_choices':choices,'empirical_abs_error_p90':q.tolist(),'uncertainty_note':'Empirical pooled grouped residual quantile; not a calibrated confidence interval.'}
    predictions=df[['propeller','source','rpm','J','CT','CP']].copy(); predictions[['CT_pred','CP_pred']]=outer
    return model,metrics,predictions

def optimise(df,geos,model,metrics,diameter_mm=345,rpm=6000,v=10,thrust_min=5,allow_fallback=True):
    if min(diameter_mm,rpm,v,thrust_min)<=0: raise ValueError('Positive forward-flight design requirements only.')
    sizes=sorted(set(x[0] for x in geos.values())); nearest=min(sizes,key=lambda x:abs(x-diameter_mm)); fallback=abs(nearest-diameter_mm)>1e-6
    if fallback and not allow_fallback: raise ValueError(f'Diameter unsupported. Available measured nominal sizes: {sizes}')
    d=nearest; j=v/(rpm/60*d/1000); q=np.array(metrics['empirical_abs_error_p90']); eligible=[]
    for name,(dd,p,g) in geos.items():
        if dd!=d: continue
        a=df[(df.propeller==name)&(abs(df.rpm-rpm)<=1100)]
        if any(b.J.min()<=j<=b.J.max() for _,b in a.groupby('source')): eligible.append(name)
    if not eligible: raise ValueError('No measured run brackets requested J within 1100 RPM at supported diameter.')
    # Convex interpolation only between same-diameter profiles. Candidate resolution is explicit.
    candidates=[]; sections=[]
    for i,a in enumerate(eligible):
        for b in eligible[i:]:
            for w in ([0.] if a==b else np.linspace(0,1,41)):
                _,pa,ga=geos[a]; _,pb,gb=geos[b]; g=(1-w)*ga+w*gb; p=(1-w)*pa+w*pb
                candidates.append(dict(parent_a=a,parent_b=b,weight_b=float(w),**features(d,p,g,rpm,j))); sections.append(g)
    cand=pd.DataFrame(candidates); pred=model.predict(cand[FEATURES]); rows=[]
    for i,(ct,cp) in enumerate(pred):
        if ct<=0 or cp<=0: continue
        ph=physics(ct,cp,d,rpm,v); low=physics(max(0,ct-q[0]),cp+q[1],d,rpm,v)
        if not 0<ph['efficiency']<=1: continue
        rows.append(dict(candidate=i,CT=float(ct),CP=float(cp),**ph,conservative_thrust_N=low['thrust_N'],conservative_efficiency=low['efficiency'],**{k:cand.iloc[i][k] for k in ('parent_a','parent_b','weight_b','pitch_ratio')}))
    table=pd.DataFrame(rows)
    if table.empty: raise ValueError('No physically admissible predictions.')
    feasible=table[table.conservative_thrust_N>=thrust_min]
    best=(feasible if len(feasible) else table).sort_values(['conservative_efficiency','power_W'],ascending=[False,True]).iloc[0]
    g=sections[int(best.candidate)]; design=dict(best.to_dict(),requested_diameter_mm=diameter_mm,diameter_mm=d,rpm=rpm,air_speed_m_s=v,target_thrust_N=thrust_min,diameter_fallback=bool(fallback),thrust_screen_pass=bool(len(feasible)),blades=2,hub_radius_mm=d*.095,hub_height_mm=d*.045,bore_radius_mm=d*.014,section_profile='Assumed NACA 4412; measured chord/twist only; performance transfer to this section unvalidated',status='conceptual unvalidated geometry; not approved for rotation')
    design['design_id']=hashlib.sha256(json.dumps(design,sort_keys=True).encode()+g.tobytes()).hexdigest()[:12]
    return design,pd.DataFrame(g,columns=['r_over_R','chord_over_R','twist_deg']),table
