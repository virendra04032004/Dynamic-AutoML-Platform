"""Small CPU-only AutoAI engine. Fit transforms exclusively inside CV folds."""
import time
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import (RandomForestClassifier, RandomForestRegressor, ExtraTreesClassifier, ExtraTreesRegressor,
                              HistGradientBoostingClassifier, HistGradientBoostingRegressor)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.inspection import permutation_importance
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score, mean_absolute_error, r2_score, confusion_matrix
from sklearn.model_selection import (train_test_split, cross_val_score, StratifiedKFold, KFold,
                                     GroupShuffleSplit, StratifiedGroupKFold, GroupKFold)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler, PolynomialFeatures
from threadpoolctl import threadpool_limits


def prepare(frame, target, task, fields):
    if task not in {"classification","regression"}:
        raise ValueError("Choose category prediction or numeric prediction.")
    if target not in frame:
        raise ValueError("Choose an existing outcome column.")
    if not fields or len(fields)!=len(set(fields)) or target in fields or any(f not in frame for f in fields):
        raise ValueError("Choose one or more distinct input fields, excluding the outcome.")
    df = frame.loc[frame[target].notna(), [*fields,target]].drop_duplicates()
    if len(df)<40:
        raise ValueError("At least 40 distinct, labeled records are needed for this starter engine.")
    X = df[fields].copy()
    numeric, cats = [], []
    for c in fields:
        if X[c].isna().all() or X[c].nunique() < 2:
            raise ValueError(f"'{c}' contains no useful variation. Remove it from the inputs.")
        if pd.api.types.is_numeric_dtype(X[c]) and not pd.api.types.is_bool_dtype(X[c]):
            numeric.append(c)
        else:
            X[c] = X[c].map(lambda v: str(v) if pd.notna(v) else np.nan)
            if X[c].nunique() > 40:
                raise ValueError(f"'{c}' has too many distinct text values. Remove IDs, names and free-text fields.")
            cats.append(c)
    y = df[target]
    if task=="regression":
        if not pd.api.types.is_numeric_dtype(y) or y.nunique()<5:
            raise ValueError("Select a numeric outcome with at least five distinct values.")
        y = y.astype(float)
    else:
        y = y.astype(str)
        counts = y.value_counts()
        if not 2<=len(counts)<=8 or counts.min()<8:
            raise ValueError("Category prediction needs 2–8 classes with at least 8 records in each.")
    return X,y,numeric,cats


def evaluation_split(X, y, classifier):
    """Keep identical input profiles together even if their recorded label differs."""
    groups = pd.util.hash_pandas_object(X, index=False).to_numpy()
    idx = np.arange(len(X))
    grouped = len(np.unique(groups)) != len(groups)
    if grouped:
        if len(np.unique(groups)) < 12:
            raise ValueError("Too few distinct input combinations to test this tool reliably. Add more varied records or useful input fields.")
        partitions = GroupShuffleSplit(n_splits=18, test_size=.25, random_state=42).split(X, y, groups)
    else:
        partitions = [train_test_split(idx, test_size=.25, random_state=42, stratify=y if classifier else None)]
    labels = set(y) if classifier else set()
    for train_idx, test_idx in partitions:
        if len(train_idx)<30 or len(test_idx)<8:
            continue
        Xtr, Xte = X.iloc[train_idx], X.iloc[test_idx]
        ytr, yte = y.iloc[train_idx], y.iloc[test_idx]
        if Xtr.isna().all().any() or (classifier and (set(ytr)!=labels or set(yte)!=labels)):
            continue
        if grouped:
            cv = StratifiedGroupKFold(3, shuffle=True, random_state=42) if classifier else GroupKFold(3)
            splits = list(cv.split(Xtr, ytr, groups[train_idx]))
        else:
            cv = StratifiedKFold(3, shuffle=True, random_state=42) if classifier else KFold(3, shuffle=True, random_state=42)
            splits = list(cv.split(Xtr, ytr))
        if classifier and any(set(ytr.iloc[a])!=labels or set(ytr.iloc[b])!=labels for a,b in splits):
            continue
        if any(Xtr.iloc[a].isna().all().any() for a,b in splits):
            continue
        return train_idx, test_idx, splits, grouped
    raise ValueError("There is not enough varied information for a reliable holdout and cross-validation split. Add more complete records, especially for rare categories.")


def preprocessor(numeric, cats, *, dense=False, interactions=False):
    steps = [("fill", SimpleImputer(strategy="median",keep_empty_features=True)), ("scale", StandardScaler())]
    if interactions:
        steps.extend([("interactions",PolynomialFeatures(degree=2,include_bias=False)),("rescale",StandardScaler())])
    return ColumnTransformer([
        ("number", Pipeline(steps), numeric),
        ("category", Pipeline([("fill",SimpleImputer(strategy="most_frequent",keep_empty_features=True)),
                                ("encode",OneHotEncoder(handle_unknown="ignore",max_categories=40,sparse_output=not dense))]), cats)
    ], sparse_threshold=0 if dense else .3)


def candidate_models(Xtrain, numeric, cats, classifier):
    """Small deterministic search budget, CPU-only; no GPU or third-party service."""
    prep=preprocessor(numeric,cats)
    if classifier:
        base=DummyClassifier(strategy="most_frequent")
        linear=LogisticRegression(max_iter=500,class_weight="balanced",C=1)
        regularized=LogisticRegression(max_iter=500,class_weight="balanced",C=.1)
        forest=RandomForestClassifier(n_estimators=50,max_depth=8,n_jobs=1,random_state=42,class_weight="balanced")
        forest_deep=RandomForestClassifier(n_estimators=64,max_depth=12,max_leaf_nodes=256,min_samples_leaf=2,n_jobs=1,random_state=42,class_weight="balanced")
        extra=ExtraTreesClassifier(n_estimators=64,max_depth=12,max_leaf_nodes=256,min_samples_leaf=2,n_jobs=1,random_state=42,class_weight="balanced")
        boosted=HistGradientBoostingClassifier(max_iter=100,max_leaf_nodes=15,l2_regularization=1,random_state=42,class_weight="balanced")
        lname="Logistic regression"
    else:
        base=DummyRegressor(strategy="median")
        linear=Ridge(solver="lsqr")
        regularized=Ridge(solver="lsqr",alpha=.1)
        forest=RandomForestRegressor(n_estimators=50,max_depth=8,n_jobs=1,random_state=42)
        forest_deep=RandomForestRegressor(n_estimators=64,max_depth=12,max_leaf_nodes=256,min_samples_leaf=2,n_jobs=1,random_state=42)
        extra=ExtraTreesRegressor(n_estimators=64,max_depth=12,max_leaf_nodes=256,min_samples_leaf=2,n_jobs=1,random_state=42)
        boosted=HistGradientBoostingRegressor(max_iter=100,max_leaf_nodes=15,l2_regularization=1,random_state=42)
        lname="Ridge regression"
    specs=[("Baseline",base,prep),(lname,linear,prep),
           ("Random forest",forest,prep), (lname+" · tuned",regularized,prep),
           ("Random forest · tuned",forest_deep,prep),("Extra trees",extra,prep)]
    if 1 <= len(numeric)<=12:
        specs.append(("Linear + interactions",clone(linear),preprocessor(numeric,cats,interactions=True)))
    # Dense one-hot encoding is only used on narrow datasets, limiting memory.
    width=len(numeric)+sum(Xtrain[c].nunique()+1 for c in cats)
    if width<=128:
        specs.append(("Gradient boosting",boosted,preprocessor(numeric,cats,dense=True)))
    return [(name,Pipeline([("prep",clone(p)),("model",est)])) for name,est,p in specs]


def train(frame, target, task, fields, progress=None):
    started=time.monotonic()
    X,y,numeric,cats=prepare(frame,target,task,fields)
    classifier=task=="classification"
    ti,vi,splits,grouped=evaluation_split(X,y,classifier)
    Xtrain,Xtest,ytrain,ytest=X.iloc[ti],X.iloc[vi],y.iloc[ti],y.iloc[vi]
    scorer="balanced_accuracy" if classifier else "neg_mean_absolute_error"
    candidates=candidate_models(Xtrain,numeric,cats,classifier)
    scores=[]; skipped=[]
    with threadpool_limits(limits=1):
        for i,(name,pipeline) in enumerate(candidates):
            if progress: progress({"phase":"compare","completed":i,"total":len(candidates),"candidate":name})
            try:
                cv=cross_val_score(pipeline,Xtrain,ytrain,cv=splits,scoring=scorer,n_jobs=1,error_score="raise")
                if not np.isfinite(cv).all(): raise ValueError("Non-finite validation score")
                scores.append((name,float(cv.mean()),float(cv.std()),pipeline))
            except (ValueError, FloatingPointError, OverflowError, np.linalg.LinAlgError):
                skipped.append(name)
        if not scores or not any(x[0]=="Baseline" for x in scores):
            raise ValueError("Could not validate a baseline on these records. Check your data for invalid or extreme numbers.")
        # Select using training folds only. The final holdout never chooses the winner.
        scores.sort(key=lambda s:s[1],reverse=True)
        winner,_,_,model=scores[0]
        if progress: progress({"phase":"evaluate","completed":len(candidates),"total":len(candidates)})
        model.fit(Xtrain,ytrain)
        pred=model.predict(Xtest)
        baseline=clone(next(p for n,_,_,p in scores if n=="Baseline")).fit(Xtrain,ytrain)
        basepred=baseline.predict(Xtest)
        if classifier:
            metrics={"balanced_accuracy":float(balanced_accuracy_score(ytest,pred)),
                     "macro_f1":float(f1_score(ytest,pred,average="macro",zero_division=0)),
                     "accuracy":float(accuracy_score(ytest,pred))}
            baseline_score=float(balanced_accuracy_score(ytest,basepred))
            model_score=metrics["balanced_accuracy"]
            labels=sorted(set(ytrain))
            cm=confusion_matrix(ytest,pred,labels=labels)
            evidence={"correct":int(np.sum(pred==ytest.to_numpy())),
                      "class_results":[{"label":l,"correct":int(cm[i,i]),"total":int(cm[i].sum())} for i,l in enumerate(labels)]}
            gain=model_score-baseline_score
        else:
            errors=np.abs(ytest.to_numpy()-pred)
            metrics={"mae":float(mean_absolute_error(ytest,pred)),"r2":float(r2_score(ytest,pred))}
            baseline_score=float(mean_absolute_error(ytest,basepred))
            model_score=metrics["mae"]
            evidence={"median_error":float(np.median(errors)), "p80_error":float(np.quantile(errors,.8,method="higher"))}
            gain=baseline_score-model_score
        # Global input usefulness, not per-prediction explanations or causation.
        importance=[]
        if 20<=len(Xtest) and len(fields)<=20 and winner!="Baseline":
            try:
                imp=permutation_importance(model,Xtest,ytest,scoring=scorer,n_repeats=2,random_state=42,n_jobs=1)
                importance=sorted([{"field":name,"effect":float(v)} for name,v in zip(fields,imp.importances_mean) if np.isfinite(v)],key=lambda r:r["effect"],reverse=True)
            except (ValueError,FloatingPointError,OverflowError):
                pass
    schema=[]
    for name in fields:
        s=Xtrain[name].dropna()
        if name in numeric:
            schema.append({"name":name,"kind":"number","default":float(s.median()),"min":float(s.min()),"max":float(s.max())})
        else:
            opts=sorted(str(v) for v in s.unique())
            schema.append({"name":name,"kind":"category","options":opts,"default":str(s.mode().iloc[0])})
    cautions=["Identical input profiles were kept together in validation." if grouped else "No identical input profiles remained after exact deduplication.",
              "The holdout is not time-based; it does not establish forecasting performance.",
              "Predictions describe learned associations, not causal effects.",
              "Reliability depends on representative, correctly recorded data."]
    if len(ytest)<50: cautions.append("The test set is small, so measured performance may vary substantially on new records.")
    if classifier and min(r["total"] for r in evidence["class_results"])<10:
        cautions.append("Some categories have fewer than ten test records; their measured recall is uncertain.")
    suspected=[] 
    for c in fields:
        if classifier:
            match=(X[c].astype(str)==y.astype(str)).mean()
            if match>.98: suspected.append(c)
        elif c in numeric:
            corr=X[c].corr(y)
            if pd.notna(corr) and abs(corr)>.995: suspected.append(c)
    if suspected: cautions.append("Check these strongly outcome-linked inputs for information that is only known after the event: "+", ".join(suspected)+".")
    if gain<=0: cautions.append("The selected model did not outperform a simple baseline on the separate test records.")
    # All advice is deterministic, from measured evidence. No generated model claims.
    advice=[]
    if gain<=0: advice.append("Collect more useful information known before the outcome, and compare again. A simple rule may work just as well.")
    if len(ytest)<50: advice.append("Add more varied, correctly labeled records to make the reliability check more meaningful.")
    if suspected: advice.append("Check whether "+", ".join(suspected)+" gives away the answer before retraining. Only use information available before the outcome.")
    if X.isna().sum().sum(): advice.append("Where possible, fill missing information using the original records, not guesses.")
    if classifier and min(r["total"] for r in evidence["class_results"])<10: advice.append("Collect more examples of the less represented categories.")
    if not advice: advice.append("Test with fresh records from the people or situations where you plan to use the tool.")
    summary={"task":task,"target":target,"winner":winner,"training_rows":len(Xtrain),"test_rows":len(Xtest),
             "comparison_metric":"Balanced accuracy (higher is better)" if classifier else "Mean absolute error (lower is better)",
             "candidates":[{"name":name,"score":score if classifier else -score,"spread":std} for name,score,std,_ in scores],
             "metrics":metrics,"schema":schema,"baseline_selected":winner=="Baseline","cautions":cautions,
             "evaluation":{"engine":"0.3","folds":3,"split":"grouped" if grouped else "random",
                           "baseline_score":baseline_score,"gain":float(gain),"evidence":evidence,
                           "importance":importance,"advice":advice,"skipped":skipped,"attempted":len(candidates),
                           "seconds":round(time.monotonic()-started,2),"usable_rows":len(X)}}
    return model,summary


def predict(model,summary,values):
    expected={s["name"] for s in summary["schema"]}
    if set(values)!=expected:
        raise ValueError("Provide exactly the required input fields.")
    row={}
    warnings=[]
    for field in summary["schema"]:
        name=field["name"]
        v=values[name]
        if field["kind"]=="number":
            try:
                if isinstance(v,bool): raise ValueError()
                num=float(v)
                if not np.isfinite(num): raise ValueError()
            except (ValueError,TypeError,OverflowError):
                raise ValueError(f"Enter a valid number for {name}.")
            if not field["min"]<=num<=field["max"]:
                warnings.append(f"{name} is outside the range seen in training; results may be less reliable.")
            row[name]=num
        else:
            if v not in field["options"]:
                raise ValueError(f"Choose a known category for {name}.")
            row[name]=v
    df=pd.DataFrame([row])
    with threadpool_limits(limits=1):
        result=model.predict(df)[0]
    if summary["task"]=="regression" and not np.isfinite(result):
        raise ValueError("The model returned a non-finite estimate. Try values inside the training ranges.")
    return {"value":str(result) if summary["task"]=="classification" else float(result),"warnings":warnings}
