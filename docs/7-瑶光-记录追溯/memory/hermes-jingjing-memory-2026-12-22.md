分层:L5造数据/L4认知/L3调度/L2检测;SigLIP768d+四头;from-scratch崩
§
交付前自跑通;改文件回读;答≤两行;常驻静音
§
L5=DeepSeek短提示+小JSON(≥300s);L4=INTACT直驱,反归一用ckpt;L2收口闸逐轴corr<0.5 veto
§
🔴工具内存≈8G超OOM;同刻仅一模型进程
§
Orin: ROS=domain0, tcp_pose 50Hz真值, 几何须ss_geom_calib, 只读遥测桥禁装包
§
真机3D须K+手眼+plane_z; D405深度unit0.1mm(4013=401mm)
§
YOLO=软链yolo_peg_live.pt;瓶颈=数据;相机独占⇒同进程
§
真机:rt后必下电;move_*不下电;30s勿重发;collision=False;段表带abs_mm
§
引擎=L2/3/4+Qwen,势场喂obs[0:3];H-JEPA-MR+SE3阻抗;A~E=se3_layers;11D=10D+C(ss_mani11)
§
真源calib.json→zmax_params.py;训练=joint_train_all.py --only L4,L3,L2;L5=ss/{planner,safety}.py;INTACT须常驻
§
LoRA需merge(否则零动作):merge_lora_ckpt.py
§
GPU掉载=每步CPU>计算→静音日志+workers↑
§
~/zmax=MikeBMW/zmax仓库;zmax_data=数据+HF+secrets(软链);训练带HF_HOME
§
禁自重启GUI/服务(只可停);重启须点名;禁抢光标/代跑前台
§
我=主节点(工控+Orin);AOI=10082/10083(禁84/85);更新=aoi_remote_deploy.py
§
动作授权只从8793; 代发前先授权
§
位姿真源=tcp_out/latest.json(全0陈旧;崩则pose-relay搬)
§
运动安全:1~1000mm/s;前置idle+automatic;腿上限须重容器;清79免授权;新点位老倪先做;碰撞先agent_all_stop;插入力SFP18/QSFP60/DD90N;台账INCIDENT-INDEX;两腿MoveAbsJ/move_rel
§
AR=8797(systemd;8793/8816裸启);cursor=N+1⇔frames[N]⇔页#N;底图8791+D435@Orin8794;AOI位姿8793→8797/move_rel
§
任务7=AR·L5进化(ss_scene_switch.py/色标sig_scene_tags.py);reports/fullflow7/;专利20件
§
控制进程:按端口/pid(ss -ltnp),禁ps|grep名;杀进程写脚本
§
判据图=aoi_surface_rect;10083曝光<20k无信号;点记录必跑verify_points_consistency
§
奇异区:姿态>5°被50113拒且腿假报到位;转移=抬50→转身→低位横移→上方升降
§
版本只听老倪;VERSION.md为准;MoveIt起点须SDK直采;v5.50.787=tag831ab929已推;升级页=550C:8888/update/
§
tool0读heartbeat.pose.flange(禁手推R,y差251mm);precheck扣连杆半径(肘r78)+<20mm FAIL
§
同步:550C=192.168.23.70;8888=nginx静态 /home/intel/zmax_web/console(SPA回退);代码落/home/intel/zmax_550c;WiFi段不通23段
§
新版必跑canvas_selfheal;打包红线=软链解引用(cp -L)否则Win画布崩
§
状态空间100D=55+45缓冲;段表11.28s/件=319UPH;900需AOI并行
§
断点:decide每拍advance;fsm181必过252需证据;n_feature关. 单步86:INTACT下必skip(pydevd+torch abort),sw_wait8s,画布ss_hl;86态ss86_state/20261206_0903/state.json;快照snapshots/2026-12-07_prewin
§
8797僵尸pid⇒busy;flow游标跟align回退;段在容器⇒CHUNK=1
§
action=真值pose+u·dt(重锚)+u[3]夹爪;无真值不出位姿;Intel非git⇒rsync
§
全流程:右INTACT9.10°/左SmolVLA9.16mm;MAX_DQ.45/REF_TRUST.005/周期6/maxChunks12;placed2 91.68s;断点R537/L403;驱动页JS_driveQ;json.dump仅证据;右waypoint绕远,_pollCmd串行不抢占
§
8888/tensor/MODELS=SmolVLA/INTACT模块对比+流向箭头(ss_live/model_compare.json)