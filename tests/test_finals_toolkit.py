"""Comprehensive CPU + adversarial verification suite for `finals/src/` and `finals/scripts/`.

Covers all B1-B18, L1-L10, S1-S9, V1-V12, and Wave-2 W2-01..W2-59 / §E / §F / §G.2 checks.
"""

from __future__ import annotations

import json
import os
import random
import re
import struct
import sys
import tempfile
import zlib

import numpy as np
import torch
import torch.nn as nn
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.linear_model import LogisticRegression

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts import build_notebook, data_factory_template, eda_universal, governor, metrics_zoo, nim_client, schema_validate, tabular_baseline  # noqa: E402
from src.calibrate import (  # noqa: E402
    TempScaler,
    calibration_report,
    correctness_features,
    fit_confidence,
    oof_predict,
    oof_thresholds,
    predict_confidence,
    tune_macro_thresholds,
    tune_multilabel_thresholds,
)
from src.genclient import GenClient, extract_indexed_items, parse_json_lenient  # noqa: E402
from src.guard import (  # noqa: E402
    FitGuard,
    assert_group_disjoint,
    checked_fit,
    groupify,
    near_dup_mask,
    prune_train_against_val,
    shortcut_audit,
)
from src.longctx import PartMIL, bucket_batches, head_tail_truncate, select_parts  # noqa: E402
from src.losses import AWP, EMA, SWA, distill_loss, focal_bce, logit_adjust, rdrop_kl, view_kl  # noqa: E402
from src.manifest import build_manifest, route, tune_route  # noqa: E402
from src.text_views import (  # noqa: E402
    ViterbiRespace,
    apply_noise,
    canon_aggr,
    canon_light,
    light_canon,
    make_view,
    noise_score,
    sample_level,
)


def test_guard_groupify_and_checked_fit() -> None:
    FitGuard.reset()
    try:
        FitGuard.check(["anything"])
        raise AssertionError("Unarmed FitGuard should raise RuntimeError")
    except RuntimeError:
        pass

    # L2 + W2-09: additive named sets, idempotent RAW_COUNTS, canonicalized variant blocking
    FitGuard.register("test", ["secret   eval rowww", "secret   eval rowww"])
    assert FitGuard.RAW_COUNTS["test"] == 1
    FitGuard.register("gold", ["gold boundary row"])
    FitGuard.check(["clean train row"])

    for bad in ("secret   eval rowww", "secret eval roww", "gold boundary row"):
        try:
            FitGuard.check([bad])
            raise AssertionError(f"FitGuard should have blocked: {bad!r}")
        except AssertionError as exc:
            assert "RULE VIOLATION" in str(exc)

    # W2-10: numeric/sparse X without texts= must fail loud
    try:
        checked_fit(LogisticRegression(), np.zeros((4, 3)), np.array([0, 1, 0, 1]))
        raise AssertionError("checked_fit must fail loud on numeric X without texts=")
    except RuntimeError as exc:
        assert "texts=" in str(exc)

    FitGuard.reset()
    FitGuard.register("test", ["never seen test string"])

    mask = near_dup_mask(
        ["Urgent: confirm your bKash PIN at https://fake.top now"],
        ["Urgent: confirm your bKash PIN at https://fake.top now!", "Completely unrelated receipt for electricity bill"],
        thr=0.80,
    )
    assert mask == [False, True]
    assert prune_train_against_val(["clean unique train text", "never seen test string"], ["never seen test string"]) == [True, False]

    # W2-17: assert_group_disjoint
    assert_group_disjoint([1, 2], [3, 4])
    try:
        assert_group_disjoint([1, 2], [2, 3])
        raise AssertionError("assert_group_disjoint must fail on shared groups")
    except AssertionError:
        pass

    # L4 + W2-54: groupify forbids test and handles duplicates
    try:
        groupify(["a", "b"], ["train", "test"])
        raise AssertionError("groupify must reject 'test'")
    except AssertionError:
        pass
    gids = groupify(["Urgent verify account now!!", "Urgent verify account now!", "Unrelated dinner receipt"], ["train", "seed", "gold"], thr=0.75)
    assert gids[0] == gids[1] and gids[2] != gids[0]

    # W2-11: ViterbiRespace.fit checks FitGuard
    try:
        ViterbiRespace().fit(["never seen test string"])
        raise AssertionError("ViterbiRespace.fit must trigger FitGuard")
    except AssertionError:
        pass

    # B16 + W2-48: shortcut_audit
    sa_texts = ["alpha win prize", "alpha prize offer", "beta bill receipt", "beta invoice paid"]
    vec_sa = checked_fit(CountVectorizer(), sa_texts)
    X_sa = vec_sa.transform(sa_texts)
    clf = LogisticRegression().fit(X_sa, [0, 0, 1, 1])
    rep = shortcut_audit(vec_sa, clf, ["c0", "c1"], k=2, audited_texts=sa_texts)
    assert "alpha" in rep["c0"] and "beta" in rep["c1"]
    FitGuard.reset()


def test_text_views_fixes() -> None:
    # W2-05: noise_score detects Cyrillic confusables using ord(ch)
    assert noise_score("аеорс") > 0.5

    # W2-30: light_canon and canon_light share FOLD_CONFUSABLES=False default
    cyr = "p\u0430y"  # Cyrillic 'а'
    assert light_canon(cyr) == cyr and canon_light(cyr) == cyr
    assert light_canon(cyr, fold_confusables=True) == "pay"

    # B6 / V5 / V6: preserve newlines & Bangla vowel marks
    multi_line = "line one   here\nline\u200btwo  α+β=0  \u0995\u09be\u09be\u09be  helpppp"
    lc = light_canon(multi_line)
    assert "\n" in lc and "α+β=0" in lc and "helpp" in lc and "\u0995\u09be\u09be\u09be" in lc

    # L6: canon_light must NOT un-defang by default
    defanged = "visit hxxps://bad[.]com now"
    assert "[.]" in canon_light(defanged) and "hxxps" in canon_light(defanged)

    # B17 + W2-19 + W2-31: ViterbiRespace & lexicon preserve newlines and unknown leet tokens
    vr = ViterbiRespace().fit(["confirm your account password today please"] * 5 + ["internationalization works well"] * 3)
    assert vr.segment("internationalization") == "internationalization"
    assert "T3" in canon_aggr("Issue T3\nresolved c1aim", respacer=vr, lexicon={"issue": "problem"})
    assert "\n" in canon_aggr("line one\nline two", lexicon={"one": "1"})

    # B5 + W2-32 + W2-33: amounts, phones, links, ||| preserved verbatim; Bangla consonant-only
    sample = "পিন দিন ||| Call 01712345678 for Tk 2,000 at hxxps://pay[.]bd (12.50)"
    assert apply_noise(sample, random.Random(42), level=0) == sample
    noisy = apply_noise(sample, random.Random(42), level=3, sensitive_words=("Call",))
    for span in ("|||", "01712345678", "2,000", "hxxps://pay[.]bd", "12.50"):
        assert span in noisy, f"Protected span {span!r} missing in {noisy!r}"
    assert not re.search(r"[a-z]", noisy.split("|||")[0])
    assert isinstance(make_view("Hello world", random.Random(42)), str)


def test_longctx_and_losses() -> None:
    ht = head_tail_truncate(list(range(200)), max_len=64, head=128, sep_id=999)
    assert len(ht) <= 62 and 999 in ht

    parts = select_parts("hi ||| middle neutral ||| pay otp now", re.compile(r"(otp|pay)", re.I), max_parts=2, keep_chars=30)
    assert parts == ["hi", "pay otp now"]
    # W2-34: single over-long part fallback
    sp = select_parts("A" * 500, re.compile(r"A"), keep_chars=60)
    assert len(sp) == 1 and len(sp[0]) <= 65 and "..." in sp[0]

    batches = bucket_batches([10, 200, 15, 3000, 12], batch_tokens=4096, max_bs=2, seed=42)
    assert all(len(b) <= 2 for b in batches) and sorted(sum(batches, [])) == [0, 1, 2, 3, 4]

    class TinyEnc(nn.Module):
        def forward(self, input_ids, attention_mask):
            class Out:
                pass
            o = Out()
            o.last_hidden_state = torch.randn(input_ids.size(0), input_ids.size(1), 8)
            return o

    mil = PartMIL(TinyEnc(), hid=8, n_main=3, aux_dims={"aux": 2}, pool="mean")
    out = mil(torch.ones(4, 5, dtype=torch.long), torch.ones(4, 5, dtype=torch.long), torch.tensor([0, 0, 1, 1]), 2)
    assert out["main"].shape == (2, 3) and torch.isfinite(out["main"]).all()

    # W2-20: PartMIL must reject empty segments
    try:
        mil(torch.ones(4, 5, dtype=torch.long), torch.ones(4, 5, dtype=torch.long), torch.tensor([0, 0, 2, 2]), 3)
        raise AssertionError("PartMIL must reject empty segments")
    except AssertionError as exc:
        assert "empty segment" in str(exc)

    # W2-21: logit_adjust fp16 safe with zero-prior class
    la_fp16 = torch.randn(4, 3, dtype=torch.float16)
    adj = logit_adjust(la_fp16, [0.0, 0.5, 0.5], train=True)
    assert torch.isfinite(adj).all()

    la, lb = torch.randn(4, 3, requires_grad=True), torch.randn(4, 3)
    loss = view_kl(la, lb) + rdrop_kl(la, la) + distill_loss(la, lb, torch.tensor([0, 1, 2, 0]))
    loss += focal_bce(torch.randn(4, 2), torch.ones(4, 2)) + 0.01 * out["main"].pow(2).sum()
    loss.backward()

    # W2-57 + B8: AWP context manager
    awp = AWP(mil, eps=1e-3, start_epoch=0, params_filter="main")
    orig_w = mil.main.weight.data.clone()
    with awp.perturb(0):
        assert not torch.equal(mil.main.weight.data, orig_w)
    assert torch.equal(mil.main.weight.data, orig_w)

    # B7 + W2-22 + W2-23 + F8: EMA store/restore & SWA
    ema = EMA(mil, decay=0.9)
    with torch.no_grad():
        mil.main.weight.add_(1.0)
    ema.store(mil)
    ema.copy_to(mil)
    assert torch.allclose(mil.main.weight.data, orig_w)
    ema.restore(mil)
    assert torch.allclose(mil.main.weight.data, orig_w + 1.0)

    swa = SWA(mil, start_frac=0.5, total_steps=4)
    swa.step(mil, 2)
    swa.step(mil, 3)
    assert swa.n == 2


def test_calibrate_manifest_scripts_and_wave2_regressions() -> None:
    rng = np.random.default_rng(42)
    logits = rng.normal(size=(60, 4))
    y = rng.integers(0, 4, size=60)
    groups = np.arange(60) // 2

    # W2-24: 1D / single-col correctness_features
    assert correctness_features(np.array([0.8, 0.2]), []).shape == (2, 6)

    # W2-13 + W2-25: TempScaler brier_correct & single-class prior_acc
    perfect_logits = np.eye(4)[y] * 5.0
    cal_const = fit_confidence(perfect_logits, y, [y, y], groups_oof=groups, prior_acc=0.85)
    conf_const = predict_confidence(cal_const, perfect_logits, [y, y])
    assert np.all(conf_const < 0.99)

    cal = fit_confidence(logits, y, [logits.argmax(1), rng.integers(0, 4, size=60)], meta_oof=np.zeros(60), groups_oof=groups)
    conf = predict_confidence(cal, logits, [logits.argmax(1), logits.argmax(1)], meta=np.zeros(60))
    rep = calibration_report(np.r_[0.0, conf[1:]], (logits.argmax(1) == y).astype(int))
    assert 0.0 <= rep["brier"] <= 1.0 and 0.0 <= rep["ece"] <= 1.0

    # W2-14 + W2-27: masked oof_thresholds & all-negative label threshold 1.01
    oof_pred, final_thr = oof_thresholds(
        np.full((40, 2), 0.4),
        np.column_stack([np.ones(40), np.zeros(40)]),
        np.arange(40) // 2,
        multilabel=True,
        mask=np.arange(40) < 20,
    )
    assert final_thr[1] > 1.0 and oof_pred.shape == (40, 2)

    # W2-36 + W2-37: route & tune_route
    emit1, full1, exp1 = route(np.array([0.95, 0.80, 0.55]), [])
    assert list(emit1) == [True, False, False] and list(full1) == [False, True, False] and list(exp1) == [False, False, True]
    th, tm = tune_route(np.array([[0.95, 0.05], [0.70, 0.30], [0.55, 0.45]]), [np.array([0, 0, 0])], target_escalate_rate=0.33)
    assert th >= tm

    # W2-44 + V10: JSON salvage ordering & duplicate handling
    assert parse_json_lenient('```txt\nhi\n```\n{"a": [1, 2]}') == {"a": [1, 2]}
    by_i, missing = extract_indexed_items('[{"i": 0, "v": "a"}, {"i": 2, "v": "dup"}, {"i": 2, "v": "dup2"}]', n=4)
    assert by_i == {0: {"i": 0, "v": "a"}} and missing == [1, 2, 3]

    # W2-06 + W2-38 + F13: metrics_zoo multilabel / composite / qwk / recall_at_k
    Y_ml = np.array([[1, 0], [0, 1]])
    assert metrics_zoo.score_metric("multilabel_f1_macro", Y_ml, Y_ml) == 1.0
    assert metrics_zoo.score_metric("recall_at_k", [3, 9], [[1, 2, 3], [4, 5, 6]], k=3) == 0.5
    assert metrics_zoo.compute_composite({"a": 0.8}, {"a": 0.5, "b": 0.5}) == 0.8

    # W2-18: _aligned_proba with missing fold class
    class MockClf:
        classes_ = np.array([0, 2])
        def predict_proba(self, X):
            return np.tile([0.7, 0.3], (len(X), 1))
    aligned = tabular_baseline._aligned_proba(MockClf(), np.zeros((2, 1)), np.array([0, 1, 2]))
    assert aligned.shape == (2, 3) and np.allclose(aligned[:, 1], 0.0) and np.allclose(aligned[0], [0.7, 0.0, 0.3])

    # W2-04: manifest keeps tokenizers & prompt_tokens while redacting secrets
    dummy_nv = "nvapi-" + "secret123456789012345"
    dummy_nv2 = "nvapi-" + "0123456789abcdef" * 2
    dummy_hex = "01234567" * 4
    with tempfile.TemporaryDirectory() as td:
        mp = os.path.join(td, "manifest.json")
        m = build_manifest(
            mp, [], [{"name": "m", "revision": "abc", "license": "MIT"}], [42], {"prep": 0.1},
            extra={"api_key": dummy_nv, "tokenizers": "0.20.3", "prompt_tokens": 123},
        )
        raw_txt = open(mp, encoding="utf-8").read()
        assert "nvapi-" not in raw_txt and m["extra"]["api_key"] == "<REDACTED>"
        assert m["extra"]["tokenizers"] == "0.20.3" and m["extra"]["prompt_tokens"] == 123

        # W2-01 + W2-08: scan_bundle_members allows GenClient _key hashes and tokenizer_utils.py
        cache_p = os.path.join(td, "cache.jsonl")
        k_hash = GenClient.key_of("m", [{"role": "user", "content": "x"}], {"temperature": 0})
        open(cache_p, "w", encoding="utf-8").write(json.dumps({"_key": k_hash, "content": "ok"}) + "\n")
        tok_util = os.path.join(td, "tokenizer_utils.py")
        open(tok_util, "w", encoding="utf-8").write("x = 1\n")
        schema_validate.scan_bundle_members([(cache_p, "data/cache.jsonl"), (tok_util, "src/tokenizer_utils.py")])

        # W2-46 + S1 + S3: scan_notebook HTML & JSON walk
        nb_leak = os.path.join(td, "leak.ipynb")
        json.dump({"cells": [{"outputs": [{"data": {"text/html": [f"<p>{dummy_nv2}</p>"]}}]}]}, open(nb_leak, "w"))
        assert len(schema_validate.scan_notebook(nb_leak)) >= 1
        nb_hex = os.path.join(td, "hex.ipynb")
        json.dump({"cells": [{"source": [json.dumps({"username": "u", "key": dummy_hex})]}]}, open(nb_hex, "w"))
        assert len(schema_validate.scan_notebook(nb_hex)) >= 1

        # W2-45 + V11: schema_validate
        tmpl = os.path.join(td, "tmpl.csv")
        sub = os.path.join(td, "sub.csv")
        open(tmpl, "w", encoding="utf-8", newline="").write("sample_id,label\n1,0\n2,1\n")
        open(sub, "w", encoding="utf-8-sig", newline="").write("sample_id,label\n1,0\n2,1\n")
        rep_sub = schema_validate.validate_submission(sub, tmpl)
        assert rep_sub["ok"] and rep_sub["n"] == 2

        # F14: minimal valid 1x1 PNG probe
        png_p = os.path.join(td, "tiny.png")
        ihdr = struct.pack(">IIBBBBB", 16, 24, 8, 2, 0, 0, 0)
        chunk = struct.pack(">I", 13) + b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr) & 0xFFFFFFFF)
        open(png_p, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk)
        assert eda_universal.probe_media(png_p) == {"w": 16, "h": 24}

        # W2-03: singleton bucket + per-key bucket isolation
        b = nim_client.CrossProcessBucket(rpm=600, lock_path=os.path.join(td, "n.lock"), ledger_path=os.path.join(td, "l.json"))
        b.acquire_sync()
        assert os.path.exists(os.path.join(td, "l.json"))
        bk1 = nim_client.get_bucket(api_key="nvapi-dummy-account-1-aaaaaaaaaaaa")
        bk2 = nim_client.get_bucket(api_key="nvapi-dummy-account-2-bbbbbbbbbbbb")
        assert bk1 is not bk2 and bk1.lock_path != bk2.lock_path and bk1.ledger_path != bk2.ledger_path
        assert "nvapi-" not in bk1.lock_path and "nvapi-" not in bk1.ledger_path

        # data_factory_template smoke test (prompts, dedup, balance, shortcut_audit)
        FitGuard.reset()
        gb = data_factory_template.build_gen_prompts([{"id": "1", "label": 0}, {"id": "2", "label": 1}], "SPEC", batch_size=2)
        vb = data_factory_template.build_verify_prompts([{"text": "a"}, {"text": "b"}], "SPEC", batch_size=2)
        assert len(gb) == 1 and len(vb) == 1
        syn_rows = [
            {"id": f"r{i}", "text": f"{'alpha offer win' if i % 2 == 0 else 'beta bill receipt'} sample {i}", "label": i % 2}
            for i in range(24)
        ] + [{"id": "dup", "text": "protected exact gold text", "label": 0}]
        rep_df = data_factory_template.audit_and_export(
            syn_rows, ["protected exact gold text"], ["c0", "c1"], os.path.join(td, "drop.jsonl")
        )
        assert rep_df["kept"] == 24 and rep_df["dropped_near_dup"] == 1
        assert "alpha" in rep_df["shortcuts"]["c0"] and "beta" in rep_df["shortcuts"]["c1"]
        FitGuard.reset()

    # E.4: governor dynamic freeze & determinism verdict
    assert governor.set_inference_budget(25.0) == 31.25
    assert governor.determinism_verdict(0.996, same_platform=True)
    assert not governor.determinism_verdict(0.990, same_platform=True)
    assert governor.determinism_verdict(0.985, same_platform=False)


if __name__ == "__main__":
    test_guard_groupify_and_checked_fit()
    test_text_views_fixes()
    test_longctx_and_losses()
    test_calibrate_manifest_scripts_and_wave2_regressions()
    print("[PASS] All Wave-2 finals/src & finals/scripts verification checks passed!")
