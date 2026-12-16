#!/usr/bin/env python3
"""EUA 3.4 — End-to-End Integration of MinghaoFu/lewam with EUA 3.3 / RoboCasa on NVIDIA H200."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import h5py
import numpy as np
import torch
import torch.nn.functional as F

BASE = Path(__file__).resolve().parents[3]
REPO = BASE / "agentic-robotics"
sys.path.insert(0, str(REPO / "cap-runtime"))
sys.path.insert(0, str(REPO / "cap-runtime" / "agentic_cap" / "eua_v2"))

import robosuite
import robocasa  # noqa: F401
from robosuite.controllers import load_composite_controller_config

from robocasa_data_collector import CAMERAS, run_pick_place_episode
from task_verifier import set_live_lighting
from lewam.models.lewam import build_model
from lewam.train.datasets import H5Frames, MultiViewFrames

OUT_DIR = REPO / "research" / "eua34_aligned" / time.strftime("%Y%m%d-%H%M%S")
OUT_DIR.mkdir(parents=True, exist_ok=True)

IMG_SIZE = 128
ENCODER_SIZE = 224
FRAMESKIP = 4
HISTORY_LEN = 2
NUM_ACTIONS_PRED = 12
SEED = 42


def make_env(style_id: int = 1) -> Any:
    ctrl = load_composite_controller_config(robot="PandaOmron")
    return robosuite.make(
        env_name="PickPlaceCounterToSink",
        robots="PandaOmron",
        controller_configs=ctrl,
        layout_ids=1,
        style_ids=int(style_id),
        has_renderer=False,
        has_offscreen_renderer=True,
        use_camera_obs=True,
        camera_names=[c for c, _ in CAMERAS],
        camera_widths=IMG_SIZE,
        camera_heights=IMG_SIZE,
        obj_registries=("objaverse", "lightwheel"),
        seed=SEED,
        ignore_done=True,
        translucent_robot=False,
    )


def reset_scene(env: Any, seed: int = 1000, dx: float = 0.0, light_intensity: float = 0.95, light_ambient: float = 0.35, light_rgb=None) -> Dict[str, Any]:
    env.rng = np.random.default_rng(int(seed))
    obs = env.reset()
    zero = np.zeros(env.action_dim, dtype=np.float64)
    for _ in range(2):
        obs, _, _, _ = env.step(zero)
    if abs(dx) > 1e-4:
        oid = "obj" if "obj" in env.objects else next(iter(env.objects.keys()))
        jname = env.objects[oid].joints[0]
        q = np.array(env.sim.data.get_joint_qpos(jname), dtype=np.float64).copy()
        q[0] += float(dx)
        env.sim.data.set_joint_qpos(jname, q)
        env.sim.data.set_joint_qvel(jname, np.zeros(6, dtype=np.float64))
    set_live_lighting(env, intensity=light_intensity, ambient=light_ambient, color_rgb=light_rgb or [1.0, 1.0, 1.0])
    env.sim.forward()
    for _ in range(3):
        obs, _, _, _ = env.step(zero)
    return obs


def convert_episodes_to_lewam_h5(episodes: List[Dict[str, Any]], out_h5: Path) -> Dict[str, Any]:
    pixels_all = np.concatenate([e["left_rgb"] for e in episodes], axis=0).astype(np.uint8)
    wrist_all = np.concatenate([e["wrist_rgb"] for e in episodes], axis=0).astype(np.uint8)
    actions_all = np.concatenate([e["actions"] for e in episodes], axis=0).astype(np.float32)
    ep_len = np.array([len(e["actions"]) for e in episodes], dtype=np.int32)
    ep_offset = np.zeros(len(episodes), dtype=np.int64)
    if len(episodes) > 1:
        ep_offset[1:] = np.cumsum(ep_len[:-1])
    with h5py.File(out_h5, "w") as hf:
        hf.create_dataset("pixels", data=pixels_all)
        hf.create_dataset("pixels_r0eih", data=wrist_all)
        hf.create_dataset("action", data=actions_all)
        hf.create_dataset("ep_len", data=ep_len)
        hf.create_dataset("ep_offset", data=ep_offset)
    mv = MultiViewFrames([H5Frames(str(out_h5), "pixels"), H5Frames(str(out_h5), "pixels_r0eih")])
    assert mv.shape == (len(actions_all), 2, 3, IMG_SIZE, IMG_SIZE)
    return {"h5_path": str(out_h5), "total_steps": int(len(actions_all)), "num_episodes": len(episodes), "multiview_shape": list(mv.shape), "action_dim": int(actions_all.shape[1])}


def _prep_imgs(imgs_uint8_nhwc: np.ndarray, device: torch.device) -> torch.Tensor:
    t = torch.from_numpy(np.ascontiguousarray(imgs_uint8_nhwc)).to(device=device, dtype=torch.float32) / 255.0
    t = t.movedim(-1, -3)
    leading = t.shape[:-3]
    t = F.interpolate(t.reshape(-1, 3, *t.shape[-2:]), size=(ENCODER_SIZE, ENCODER_SIZE),
                      mode="bilinear", align_corners=False)
    t = t.reshape(*leading, 3, ENCODER_SIZE, ENCODER_SIZE)
    mean = torch.tensor([0.485, 0.456, 0.406], device=device).view(*([1] * (t.ndim - 3)), 3, 1, 1)
    std = torch.tensor([0.229, 0.224, 0.225], device=device).view(*([1] * (t.ndim - 3)), 3, 1, 1)
    return (t - mean) / std


def sigreg_loss(z: torch.Tensor) -> torch.Tensor:
    zf = z.reshape(-1, z.shape[-1])
    std = torch.sqrt(zf.var(dim=0) + 1e-4)
    return F.relu(1.0 - std).mean()


def main() -> None:
    t0 = time.time()
    torch.manual_seed(SEED)
    np.random.seed(SEED)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"=== EUA 3.4 MinghaoFu/lewam on {torch.cuda.get_device_name(0)} ===", flush=True)

    env_id = make_env(style_id=1)
    episodes = []
    for attempt in range(8):
        obs = reset_scene(env_id, seed=1000 + attempt)
        ok, rec, meta = run_pick_place_episode(env_id, "PickPlaceCounterToSink", obs=obs)
        if ok and len(rec.actions) >= 80:
            episodes.append({
                "seed": 1000 + attempt,
                "left_rgb": np.stack(rec.frames["observation.images.left"], axis=0).astype(np.uint8),
                "wrist_rgb": np.stack(rec.frames["observation.images.wrist"], axis=0).astype(np.uint8),
                "actions": np.stack(rec.actions, axis=0).astype(np.float32),
            })
            print(f"[COLLECT] demo {len(episodes)} OK (seed={1000+attempt}, steps={len(rec.actions)}, {time.time()-t0:.1f}s)", flush=True)
            break
    assert len(episodes) >= 1

    h5_path = OUT_DIR / "eua_lewam_dualview_12d.h5"
    conv_meta = convert_episodes_to_lewam_h5(episodes, h5_path)
    print("[CONVERT] Official LeWAM H5:", json.dumps(conv_meta), flush=True)

    ep = episodes[0]
    T = len(ep["actions"])
    act_mean = ep["actions"].mean(axis=0).astype(np.float32)
    act_std = np.maximum(ep["actions"].std(axis=0), 1e-3).astype(np.float32)
    act_norm = (ep["actions"] - act_mean) / act_std

    dual_frames = np.stack([ep["left_rgb"], ep["wrist_rgb"]], axis=1)
    all_imgs_t = _prep_imgs(dual_frames, device)
    all_acts_t = torch.from_numpy(act_norm).to(device)

    cfg = {
        "encoder_backbone": "resnet18dp", "encoder_size": "tiny", "img_size": ENCODER_SIZE,
        "z_dim": 192, "proj_hidden": 384, "d_model": 192, "n_heads": 4, "depth": 4, "dropout": 0.0,
        "n_flow_steps": 8, "num_actions_pred": NUM_ACTIONS_PRED, "num_states_pred": 1,
        "action_head": "flow", "state_head": "mse", "history_len": HISTORY_LEN, "history_stride": FRAMESKIP,
        "frameskip": FRAMESKIP, "goal_type": "none", "H_max": 10, "flow_alpha_act": 1.0,
        "flow_alpha_state": 1.0, "sigreg_grouped": True, "sigreg_proj_dim": 0,
        "num_views": 2, "goal_view_indices": [0], "action_raw_dim": 12,
    }
    model = build_model(cfg).to(device)
    n_params = sum(p.numel() for p in model.parameters())
    print(f"[LEWAM] Official MinghaoFu/lewam (resnet18dp + MoTBlock, dual-view, 12D): {n_params:,} params", flush=True)

    valid_ts = list(range(0, T - FRAMESKIP - 1))
    opt = torch.optim.AdamW(model.parameters(), lr=3e-4, weight_decay=1e-4)
    epochs = int(os.environ.get("EUA_EPOCHS", "180"))
    batch_size = 64
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)

    history_log = []
    t_tr = time.time()
    for epoch in range(1, epochs + 1):
        model.train()
        perm = np.random.permutation(valid_ts)
        ep_act, ep_dyn, ep_reg, ep_zstd, nb = 0.0, 0.0, 0.0, 0.0, 0
        for s in range(0, len(perm), batch_size):
            b_idx = perm[s : s + batch_size]
            B = len(b_idx)
            h_idx = np.stack([[max(0, t - FRAMESKIP), t] for t in b_idx], axis=0)
            h_pad = torch.tensor([[bool(t < FRAMESKIP), False] for t in b_idx], dtype=torch.bool, device=device)
            nxt_idx = np.array([min(T - 1, t + FRAMESKIP) for t in b_idx])

            h_imgs = all_imgs_t[h_idx]
            z_h = model.encode(h_imgs.reshape(-1, 3, ENCODER_SIZE, ENCODER_SIZE)).reshape(B, HISTORY_LEN, 2, cfg["z_dim"]).permute(0, 2, 1, 3).contiguous()
            with torch.no_grad():
                n_imgs = all_imgs_t[nxt_idx]
                z_tgt = model.encode(n_imgs.reshape(-1, 3, ENCODER_SIZE, ENCODER_SIZE)).reshape(B, 2, cfg["z_dim"])

            a_chunk = torch.zeros((B, NUM_ACTIONS_PRED, 12), device=device)
            a_valid = torch.zeros((B, NUM_ACTIONS_PRED), device=device)
            for bi, t in enumerate(b_idx):
                for k in range(NUM_ACTIONS_PRED):
                    ti = t + k
                    if ti < T:
                        a_chunk[bi, k] = all_acts_t[ti]
                        a_valid[bi, k] = 1.0
                    else:
                        a_chunk[bi, k] = all_acts_t[T - 1]
                        a_valid[bi, k] = 0.0
            s_valid = torch.ones((B, 2), device=device)

            loss_act, loss_dyn = model.loss(z_h, h_pad, a_chunk, a_valid, z_tgt, s_valid)
            loss_reg = sigreg_loss(z_h)
            loss = loss_act + loss_dyn + 0.04 * loss_reg

            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()

            ep_act += float(loss_act.item())
            ep_dyn += float(loss_dyn.item())
            ep_reg += float(loss_reg.item())
            ep_zstd += float(z_h.detach().std(dim=0).mean().item())
            nb += 1
        sched.step()
        row = {"epoch": epoch, "loss_act": round(ep_act / nb, 5), "loss_dyn": round(ep_dyn / nb, 5), "loss_reg": round(ep_reg / nb, 5), "z_std": round(ep_zstd / nb, 4)}
        history_log.append(row)
        if epoch in (1, 30, 60, 120, epochs):
            print(f"[TRAIN LeWAM] ep {epoch:3d}/{epochs} | act={row['loss_act']:.5f} | dyn={row['loss_dyn']:.5f} | z_std={row['z_std']:.4f} ({time.time()-t_tr:.1f}s)", flush=True)

    ckpt_path = OUT_DIR / "lewam_dualview_12d_overfit.pt"
    torch.save({"cfg": cfg, "model": model.state_dict(), "act_mean": act_mean, "act_std": act_std, "history": history_log}, ckpt_path)

    @torch.no_grad()
    def rollout_and_measure_wm_error(label: str, env: Any, seed: int, dx: float = 0.0, light_intensity: float = 0.95, light_ambient: float = 0.35, light_rgb=None, max_steps: int = max(560, T)) -> Dict[str, Any]:
        model.eval()
        obs = reset_scene(env, seed=seed, dx=dx, light_intensity=light_intensity, light_ambient=light_ambient, light_rgb=light_rgb)
        if label == "ID_train_scene":
            for attempt in range(5):
                errors = [float(np.abs(np.flipud(obs[camera]).astype(float) - ep[key][0]).mean())
                          for camera, key in (("robot0_agentview_left_image", "left_rgb"),
                                              ("robot0_eye_in_hand_image", "wrist_rgb"))]
                if max(errors) < 1.0:
                    print("Initial frame MAE", errors, flush=True)
                    break
                if attempt == 4:
                    raise RuntimeError(f"ID initial images differ from demo: {errors}")
                obs = reset_scene(env, seed=seed)
        oid = "obj" if "obj" in env.objects else next(iter(env.objects.keys()))
        obj = env.objects[oid]
        init_z = float(env.sim.data.get_joint_qpos(obj.joints[0])[2])
        max_z = init_z

        def encode_obs(o):
            lf = np.flipud(o["robot0_agentview_left_image"]).copy()
            wr = np.flipud(o["robot0_eye_in_hand_image"]).copy()
            pair = np.stack([lf, wr], axis=0)
            return model.encode(_prep_imgs(pair, device))

        z_prev = encode_obs(obs)
        z_curr = z_prev.clone()
        wm_errors = []
        success = False
        step = 0
        while step < max_steps:
            z_h = torch.stack([z_prev, z_curr], dim=1).unsqueeze(0)
            h_pad = torch.tensor([[step == 0, False]], dtype=torch.bool, device=device)
            a_norm_pred = model.predict_actions(z_h, h_pad)
            z_next_pred = model.predict_states(z_h, h_pad, a_norm_pred)
            a_exec = a_norm_pred[0].cpu().numpy() * act_std + act_mean
            for k in range(FRAMESKIP):
                if step >= max_steps:
                    break
                obs, _, _, _ = env.step(a_exec[k])
                step += 1
                cur_z = float(env.sim.data.get_joint_qpos(obj.joints[0])[2])
                if cur_z > max_z:
                    max_z = cur_z
                if env._check_success():
                    success = True
                    break
            z_next_real = encode_obs(obs)
            err = float(F.mse_loss(z_next_pred[0], z_next_real).item())
            wm_errors.append(round(err, 5))
            z_prev = z_curr
            z_curr = z_next_real
            if success:
                break

        res = {"label": label, "success": bool(success), "lifted_m": round(max(0.0, max_z - init_z), 4), "steps": step, "mean_wm_error": round(float(np.mean(wm_errors)), 5), "max_wm_error": round(float(np.max(wm_errors)), 5), "wm_error_curve": wm_errors}
        print(f"[EVAL {label:22s}] success={res['success']} | lift={res['lifted_m']:.3f}m | steps={step:3d} | mean_WM_err={res['mean_wm_error']:.5f}", flush=True)
        return res

    train_time_s = time.time() - t_tr
    ev_id = rollout_and_measure_wm_error("ID_train_scene", env_id, seed=ep["seed"])
    if os.environ.get("EUA_ID_ONLY") == "1":
        (OUT_DIR / "id_report.json").write_text(json.dumps(dict(seed=ep["seed"], epochs=epochs, train_time_s=train_time_s, dataset=conv_meta, train_end=history_log[-1], eval_id=ev_id), indent=2))
        env_id.close()
        return
    ev_light = rollout_and_measure_wm_error("OOD_dim_warm_light", env_id, seed=ep["seed"], light_intensity=0.32, light_ambient=0.10, light_rgb=[1.0, 0.72, 0.45])
    env_ood = make_env(style_id=8)
    ev_ood = rollout_and_measure_wm_error("OOD_style8_shift12cm", env_ood, seed=ep["seed"], dx=0.12)

    report = {
        "schema": "eua34_lewam_h200_report.v1",
        "gpu": torch.cuda.get_device_name(0),
        "n_params": n_params,
        "dataset": conv_meta,
        "train_epochs": epochs,
        "train_time_s": round(train_time_s, 2),
        "train_start": history_log[0],
        "train_end": history_log[-1],
        "eval_id": ev_id,
        "eval_ood_light": ev_light,
        "eval_ood_style_shift": ev_ood,
        "wm_error_ratio_light_vs_id": round(ev_light["mean_wm_error"] / max(1e-6, ev_id["mean_wm_error"]), 2),
        "wm_error_ratio_ood_vs_id": round(ev_ood["mean_wm_error"] / max(1e-6, ev_id["mean_wm_error"]), 2),
        "total_elapsed_s": round(time.time() - t0, 2),
    }
    (OUT_DIR / "eua34_lewam_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("EUA34_SUMMARY:", json.dumps({k: report[k] for k in ("gpu", "n_params", "train_time_s", "train_start", "train_end", "wm_error_ratio_light_vs_id", "wm_error_ratio_ood_vs_id", "total_elapsed_s")}), flush=True)
    print("EUA34_H200_COMPLETE", flush=True)


if __name__ == "__main__":
    main()