"""Reproducible fixed-seed comparison: original candidate families vs expanded search.

Both strategies use the v0.3 split and identical CV folds, and each selects its
winner from training scores, before evaluation on the identical unseen holdout.
These fictional datasets illustrate behavior, not real-world accuracy guarantees.
"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))

import numpy as np
import pandas as pd
from sklearn.metrics import balanced_accuracy_score,mean_absolute_error
from threadpoolctl import threadpool_limits
from app.engine import evaluation_split,candidate_models,prepare,train
from app.samples import sample_frame


def main():
    rng=np.random.default_rng(71)
    n=500
    x=rng.uniform(-3,3,n); z=rng.uniform(-2,2,n)
    nonlinear=pd.DataFrame({"x":x,"z":z,"outcome":2*x*x+3*x*z+rng.normal(0,.35,n)})
    noise=pd.DataFrame({"x":rng.normal(size=n),"z":rng.normal(size=n),"outcome":rng.normal(size=n)})
    cases=[("bakery",sample_frame("bakery"),"completion_hours","regression"),
           ("subscription",sample_frame("subscription"),"renewed","classification"),
           ("nonlinear",nonlinear,"outcome","regression"),("noise",noise,"outcome","regression")]
    print("case | metric | original family winner | original holdout | expanded winner | expanded holdout | naive holdout | seconds")
    for name,frame,target,task in cases:
        fields=[c for c in frame if c!=target]
        cls=task=="classification"
        X,y,num,cat=prepare(frame,target,task,fields)
        tr,te,_,_=evaluation_split(X,y,cls)
        model,s=train(frame,target,task,fields)
        old=candidate_models(X.iloc[tr],num,cat,cls)[:3]
        old_names={name for name,_ in old}
        # Ranked by the same CV scores. Not selected from holdout performance.
        winner=next(c["name"] for c in s["candidates"] if c["name"] in old_names)
        previous=next(p for n,p in old if n==winner)
        with threadpool_limits(limits=1):
            previous.fit(X.iloc[tr],y.iloc[tr])
            pred=previous.predict(X.iloc[te])
        old_score=balanced_accuracy_score(y.iloc[te],pred) if cls else mean_absolute_error(y.iloc[te],pred)
        metric="balanced accuracy" if cls else "MAE"
        result=s["metrics"]["balanced_accuracy" if cls else "mae"]
        print(f"{name} | {metric} | {winner} | {old_score:.4f} | {s['winner']} | {result:.4f} | {s['evaluation']['baseline_score']:.4f} | {s['evaluation']['seconds']:.2f}")

if __name__=="__main__":
    main()
