# -*- coding: utf-8 -*-
"""
Phase 1 - 검출 검증 (Detection Verification)  [실제 스키마 확정판]
------------------------------------------------------------
합성 학습셋의 주입 세션유형(situation)이 피처로 실제 검출되는지 확인.
  1-a) 라벨 정합성: situation(세션 정답) × y_risk_level(윈도우 규칙) 교차표
  1-b) 세션 단위 검출: 윈도우 피처를 세션으로 집계 → situation 4-class 분류
       (페르소나 단위 train/test 분리로 누수 방지)

  실행: python detection_verification.py
  의존: pip install pandas numpy scikit-learn

먼저 SAMPLE_N 작게 두고 확인 → 마지막에 SAMPLE_N=None 으로 전체(221만) 실행.
"""
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import classification_report, confusion_matrix, recall_score

# ===================== CONFIG =====================
CSV_PATH  = r"C:\Users\user\Desktop\산행ai 프로젝트 정리\safe-agi-integrated\Input\F1\synth\windows\window_dataset.csv"
GT_COL    = "situation"       # 세션 단위 주입 정답
RULE_COL  = "y_risk_level"    # 윈도우 단위 규칙 라벨
GROUP_COL = "persona_name"    # 누수 방지 그룹 키(사람)
SESSION_COL = "session_id"
ORDER     = ["정상","주의","경고","위험"]
POS       = {"경고","위험"}   # '이상'으로 볼 유형
# 세션 집계에 쓸 신호 컬럼
SIG = ["hr_mean_bpm__mean","hr_mean_bpm__max","hr_mean_bpm__slope",
       "hr_z_personal__mean","hr_z_personal__max","hr_z_personal__slope",
       "hr_ratio_maxhr__max","spo2_min_pct__min","spo2_min_pct__mean",
       "steps_1min__mean","speed_mean_mpm__mean","cumulative_min__last",
       "heat_index__last","accident_prior__last"]
SAMPLE_N     = None
RANDOM_STATE = 42
# ==================================================

def load():
    for enc in ("utf-8-sig","utf-8","cp949"):
        try:
            df = pd.read_csv(CSV_PATH, encoding=enc)
            print(f"[load] enc={enc} shape={df.shape}"); return df
        except UnicodeDecodeError: continue
    raise RuntimeError("인코딩 확인 필요")

def step1a(df):
    print("\n"+"="*60+"\nSTEP 1-a  라벨 정합성 (situation × y_risk_level)\n"+"="*60)
    print("세션당 situation 고유값(=1 이어야 세션단위):",
          df.groupby(SESSION_COL)[GT_COL].nunique().max())
    ct = pd.crosstab(df[GT_COL], df[RULE_COL]).reindex(index=ORDER,columns=ORDER).fillna(0).astype(int)
    print("\n교차표(row=주입 정답, col=규칙 라벨):"); print(ct.to_string())
    print("\n행 정규화(%) — 위험형 세션도 초반 정상윈도우 다수는 정상:")
    print((ct.div(ct.sum(axis=1),axis=0)*100).round(1).to_string())
    print("\n[참고] 윈도우 단위 y_risk_level 위험 비율: "
          f"{(df[RULE_COL]=='위험').mean()*100:.2f}%  (목표 대비 확인)")

def step1b(df):
    print("\n"+"="*60+"\nSTEP 1-b  세션 단위 검출\n"+"="*60)
    agg = df.groupby(SESSION_COL).agg(
        persona=(GROUP_COL,"first"), age=("age","first"), situation=(GT_COL,"first"),
        **{f"{c}__smax":(c,"max") for c in SIG},
        **{f"{c}__smean":(c,"mean") for c in SIG}).reset_index()
    feat=[c for c in agg.columns if c.endswith(("__smax","__smean"))]+["age"]
    X,y,g = agg[feat].to_numpy(), agg["situation"].to_numpy(), agg["persona"].to_numpy()
    tr,te=next(GroupShuffleSplit(1,test_size=0.25,random_state=RANDOM_STATE).split(X,y,g))
    clf=HistGradientBoostingClassifier(random_state=RANDOM_STATE,max_iter=300).fit(X[tr],y[tr])
    pred=clf.predict(X[te])
    print(f"train {len(tr)} / test {len(te)} 세션 (페르소나 분리)")
    print("\n혼동행렬(row=실제, col=예측):")
    print(pd.DataFrame(confusion_matrix(y[te],pred,labels=ORDER),index=ORDER,columns=ORDER).to_string())
    print("\n"+classification_report(y[te],pred,labels=ORDER,digits=3,zero_division=0))
    yb,pb=np.isin(y[te],list(POS)),np.isin(pred,list(POS))
    rec=recall_score(yb,pb)
    print(f"이상형(경고|위험) 세션 recall: {rec:.2%}")
    print(f"위험형 세션 recall          : {recall_score(y[te]=='위험',pred=='위험'):.2%}")
    print("="*60); print("판정:", "탐지 가능 (PASS)" if rec>=0.80 else "임계 미달 (CHECK)"); print("="*60)

def main():
    df=load()
    if SAMPLE_N and len(df)>SAMPLE_N:
        df=df.sample(SAMPLE_N,random_state=RANDOM_STATE).reset_index(drop=True)
        print(f"[sample] {SAMPLE_N:,}행")
    step1a(df); step1b(df)

if __name__=="__main__":
    main()
