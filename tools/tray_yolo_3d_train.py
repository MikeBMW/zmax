#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练环前环后 2 相机光模块 3D 检测 YOLO11n-Pose (1 类 module + 4 个顶面角点).
权重从 detect 底座 models/yolo11n.pt 迁 backbone/neck, pose 头新初始化.
用法: gui-venv311/bin/python tools/tray_yolo_3d_train.py --epochs 40 --imgsz 768 --batch 8
"""
import argparse, os, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
from ultralytics import YOLO

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--epochs', type=int, default=40)
    ap.add_argument('--imgsz', type=int, default=768)
    ap.add_argument('--batch', type=int, default=8)
    ap.add_argument('--name', default='ring_2cam_1cls')
    ap.add_argument('--data', default='zmax_data/tray_yolo_3d_ring/data.yaml')
    ap.add_argument('--base', default='models/yolo11n.pt')
    ap.add_argument('--model-yaml', default='zmax_data/tray_yolo_3d_ring/yolo11-pose4-1cls.yaml')
    args = ap.parse_args()
    model = YOLO(args.model_yaml)
    if args.base and os.path.isfile(args.base):
        model.load(args.base)
        print('[train] loaded backbone/neck from', args.base, flush=True)
    t0 = time.time()
    model.train(data=args.data, epochs=args.epochs, imgsz=args.imgsz, batch=args.batch,
                device=0, workers=4, project='zmax_data/tray_yolo_3d/runs', name=args.name,
                exist_ok=True, pretrained=True, seed=20261216, deterministic=True,
                plots=False, verbose=True, val=True, save=True, amp=True,
                degrees=0.0, fliplr=0.0, flipud=0.0, mosaic=0.0, mixup=0.0,
                hsv_h=0.01, hsv_s=0.15, hsv_v=0.15, scale=0.15, translate=0.05,
                cos_lr=True, patience=15)
    print('[train] done %.1fs' % (time.time()-t0), flush=True)

if __name__ == '__main__':
    main()
