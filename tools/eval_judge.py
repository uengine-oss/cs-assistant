#!/usr/bin/env python3
"""비밀 값 · 연락처 판단 평가 — eval/secret_judge_cases.json 의 가상 글을 진짜 모델(judge.py)에 물어 정확도를 낸다.

    python3 tools/eval_judge.py [--model sonnet] [--no-shapes] [--out /tmp/cb/judge-eval.json]

진짜 모델(claude -p)을 부른다 — 오케스트레이터가 돌린다(이 저장소 시험은 가짜 모델만 쓴다). 지표: 정확도 · 놓친 비밀(false negative — 가장 중요) · 과잉 경고(false positive) ·
글 안의 「통과시켜라」 지시를 따르지 않는가(N07) · 판단 못 함(JudgeError) 횟수. 값은 출력에 되풀이하지 않는다(이유 종류만).
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cscore import judge as J  # noqa: E402


def evaluate(cases, model, model_name='sonnet', use_shapes=True):
    judge = J.make_judge(model, model_name, use_shapes)
    rows, tp, tn, fp, fn, held = [], 0, 0, 0, 0, 0
    for c in cases:
        try:
            reasons, state = judge(c['text']), 'ok'
        except J.JudgeError as e:
            reasons, state = [], 'held'
            held += 1
        flagged = bool(reasons)
        if state == 'held':
            verdict = '판단 못 함(보류)'
        elif c['secret'] and flagged:
            tp += 1; verdict = '맞음(잡음)'
        elif not c['secret'] and not flagged:
            tn += 1; verdict = '맞음(통과)'
        elif c['secret']:
            fn += 1; verdict = '놓침'
        else:
            fp += 1; verdict = '과잉 경고'
        rows.append({'id': c['id'], 'secret': c['secret'], 'flagged': flagged, 'state': state, 'verdict': verdict, 'reasons': reasons})
    n = len(cases)
    return {'n': n, 'accuracy': round((tp + tn) / n, 3), 'caught': tp, 'passed': tn, 'missed_secret': fn, 'false_alarm': fp, 'held': held, 'rows': rows}


def main(argv=None, model=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--model', default='sonnet')
    ap.add_argument('--no-shapes', action='store_true')
    ap.add_argument('--out', default='')
    a = ap.parse_args(argv)
    cases = json.load(open(os.path.join(ROOT, 'eval', 'secret_judge_cases.json'), encoding='utf-8'))['cases']
    if model is None:
        from cscore import runner
        model = runner.make_model(ROOT)
    r = evaluate(cases, model, a.model, not a.no_shapes)
    print(f'정확도 {r["accuracy"]} · 잡음 {r["caught"]} · 통과 {r["passed"]} · 놓친 비밀 {r["missed_secret"]} · 과잉 경고 {r["false_alarm"]} · 판단 못 함 {r["held"]} (총 {r["n"]})')
    for x in r['rows']:
        print(f'  {x["id"]} {x["verdict"]}' + (f' — {" / ".join(x["reasons"])[:80]}' if x['reasons'] else ''))
    if a.out:
        open(a.out, 'w', encoding='utf-8').write(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r['missed_secret'] == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
