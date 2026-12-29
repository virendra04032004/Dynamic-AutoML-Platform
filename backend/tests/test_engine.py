"""Engine verification: split isolation, measured evidence and bounded search."""
import unittest
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, balanced_accuracy_score
from app.engine import prepare, evaluation_split, train, predict
from app.samples import sample_frame


class TestAutoAIEngine(unittest.TestCase):
    def test_repeated_profiles_never_cross_holdout_or_cv(self):
        for key, target, task in [("bakery","completion_hours","regression"),("subscription","renewed","classification")]:
            frame=sample_frame(key)
            X,y,_,_=prepare(frame,target,task,[c for c in frame if c!=target])
            groups=pd.util.hash_pandas_object(X,index=False).to_numpy()
            tr,te,folds,grouped=evaluation_split(X,y,task=="classification")
            self.assertTrue(grouped)
            self.assertFalse(set(groups[tr]) & set(groups[te]))
            for a,b in folds:
                self.assertFalse(set(groups[tr[a]]) & set(groups[tr[b]]))
                if task=="classification":
                    self.assertEqual(set(y.iloc[tr[a]]),set(y))
                    self.assertEqual(set(y.iloc[tr[b]]),set(y))

    def test_regression_holdout_and_baseline_are_measured(self):
        f=sample_frame("bakery"); target="completion_hours"; fields=[c for c in f if c!=target]
        X,y,_,_=prepare(f,target,"regression",fields)
        tr,te,_,_=evaluation_split(X,y,False)
        updates=[]
        model,s=train(f,target,"regression",fields,progress=updates.append)
        pred=model.predict(X.iloc[te])
        true=y.iloc[te].to_numpy()
        e=s["evaluation"]
        self.assertAlmostEqual(s["metrics"]["mae"],mean_absolute_error(true,pred))
        self.assertAlmostEqual(e["baseline_score"],mean_absolute_error(true,np.full(len(te),np.median(y.iloc[tr]))))
        self.assertAlmostEqual(e["gain"],e["baseline_score"]-s["metrics"]["mae"])
        self.assertGreaterEqual(np.mean(np.abs(true-pred)<=e["evidence"]["p80_error"]),.8)
        self.assertEqual(s["winner"],min(s["candidates"],key=lambda x:x["score"])["name"])
        self.assertEqual(updates[-1]["phase"],"evaluate")
        self.assertEqual(updates[-1]["completed"],e["attempted"])
        self.assertLessEqual(e["attempted"],8)
        self.assertTrue(all(np.isfinite(c["score"]) and c["spread"]>=0 for c in s["candidates"]))

    def test_classification_test_counts_and_balanced_accuracy(self):
        f=sample_frame("subscription"); target="renewed"; fields=[c for c in f if c!=target]
        X,y,_,_=prepare(f,target,"classification",fields)
        tr,te,_,_=evaluation_split(X,y,True)
        model,s=train(f,target,"classification",fields)
        pred=model.predict(X.iloc[te]); true=y.iloc[te].to_numpy(); evidence=s["evaluation"]["evidence"]
        self.assertEqual(evidence["correct"],int(sum(pred==true)))
        self.assertEqual(sum(r["total"] for r in evidence["class_results"]),len(te))
        self.assertEqual(sum(r["correct"] for r in evidence["class_results"]),evidence["correct"])
        self.assertAlmostEqual(s["metrics"]["balanced_accuracy"],balanced_accuracy_score(true,pred))
        self.assertAlmostEqual(s["evaluation"]["baseline_score"],.5)
        self.assertEqual(s["winner"],max(s["candidates"],key=lambda x:x["score"])["name"])

    def test_too_few_varied_profiles_rejected(self):
        frame=pd.DataFrame({"x":np.repeat([1,2],30),"y":np.arange(60)})
        X,y,_,_=prepare(frame,"y","regression",["x"])
        with self.assertRaisesRegex(ValueError,"Too few distinct input"):
            evaluation_split(X,y,False)

    def test_missing_values_and_unknown_categories(self):
        rng=np.random.default_rng(91)
        n=100
        x=rng.normal(size=n)
        z=np.where(np.arange(n)%2,"A","B").astype(object);z[::7]=None
        f=pd.DataFrame({"x":x,"z":z,"y":2*x+rng.normal(0,.2,n)})
        f.loc[::8,"x"]=np.nan
        model,s=train(f,"y","regression",["x","z"])
        self.assertTrue(any("missing" in a.lower() for a in s["evaluation"]["advice"]))
        values={s["name"]:s["default"] for s in s["schema"]}
        self.assertTrue(np.isfinite(predict(model,s,values)["value"]))
        with self.assertRaises(ValueError): predict(model,s,values|{"z":"unknown"})

    def test_old_summary_is_still_predictable(self):
        f=sample_frame("bakery")
        model,s=train(f,"completion_hours","regression",["items","workers","complexity","rush_order"])
        values={v["name"]:v["default"] for v in s["schema"]}
        legacy={k:v for k,v in s.items() if k!="evaluation"}
        self.assertEqual(predict(model,legacy,values),predict(model,s,values))


if __name__=="__main__":unittest.main()
