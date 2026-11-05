# 第134轮：局部系数不确定性的固定概率积分

完整258场后处理与独立复算已通过；复用第132轮774份已核验逐日拟合，新模型训练次数为0。保留第133轮全部102项对照，共111项完整比较。目标日前同联赛历史、真实三盘、71维特征、rank2/2/4、核质量0.10保持父轮证据。
完整H⁻¹/n_eff取前2×2边缘协方差，128×128标准正态Hermite积分为固定输出；256阶复算和160×160独立Legendre验收，不据目标结果择优。每个积分点先对三类截距应用0.6*tanh和目标欧赔softmax，再平均概率。
这是有效样本温度Laplace近似，不是精确贝叶斯后验或置信区间。零协方差精确恢复点估计；不能用海森矩阵前2×2的逆替代完整逆的边缘子块。

| 固定方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 |
|---|---:|---:|---:|---:|---:|
| market | 139 | 53.8760 | 0.960107 | 0.569127 | 0.083645 |
| round22_best | 151 | 58.5271 | 0.966659 | 0.573377 | 0.078467 |
| round94_best | 153 | 59.3023 | 0.963128 | 0.571365 | 0.086385 |
| round123_latent_outcome_native | 142 | 55.0388 | 0.991710 | 0.587792 | 0.036542 |
| round123_latent_outcome_native_market25 | 146 | 56.5891 | 0.954806 | 0.565622 | 0.076236 |
| round123_latent_outcome_native_round94_25 | 146 | 56.5891 | 0.956766 | 0.567170 | 0.051287 |
| round123_latent_joint_native | 136 | 52.7132 | 1.001924 | 0.593218 | 0.049447 |
| round123_latent_joint_native_market25 | 144 | 55.8140 | 0.956139 | 0.566377 | 0.060138 |
| round123_latent_joint_native_round94_25 | 146 | 56.5891 | 0.958250 | 0.568111 | 0.052135 |
| round123_latent_joint_offset | 137 | 53.1008 | 0.974286 | 0.578312 | 0.056171 |
| round123_latent_joint_offset_market25 | 139 | 53.8760 | 0.959805 | 0.568999 | 0.090522 |
| round123_latent_joint_offset_round94_25 | 145 | 56.2016 | 0.959737 | 0.569164 | 0.054607 |
| round124_latent_quadratic_outcome_native | 140 | 54.2636 | 0.996417 | 0.589031 | 0.024818 |
| round124_latent_quadratic_outcome_native_market25 | 146 | 56.5891 | 0.954841 | 0.565412 | 0.069117 |
| round124_latent_quadratic_outcome_native_round94_25 | 148 | 57.3643 | 0.956820 | 0.567115 | 0.063804 |
| round124_latent_quadratic_joint_native | 136 | 52.7132 | 1.018322 | 0.599257 | 0.078313 |
| round124_latent_quadratic_joint_native_market25 | 145 | 56.2016 | 0.957402 | 0.567052 | 0.075937 |
| round124_latent_quadratic_joint_native_round94_25 | 145 | 56.2016 | 0.960064 | 0.568962 | 0.071308 |
| round124_latent_quadratic_joint_offset | 134 | 51.9380 | 0.978477 | 0.580134 | 0.067435 |
| round124_latent_quadratic_joint_offset_market25 | 140 | 54.2636 | 0.960516 | 0.569100 | 0.098437 |
| round124_latent_quadratic_joint_offset_round94_25 | 141 | 54.6512 | 0.960463 | 0.569265 | 0.062727 |
| round125_latent_local_outcome_native | 140 | 54.2636 | 1.015460 | 0.607017 | 0.087866 |
| round125_latent_local_outcome_native_market25 | 143 | 55.4264 | 0.964092 | 0.570931 | 0.090826 |
| round125_latent_local_outcome_native_round94_25 | 149 | 57.7519 | 0.966544 | 0.573020 | 0.086564 |
| round125_latent_local_joint_native | 119 | 46.1240 | 1.055044 | 0.635685 | 0.039736 |
| round125_latent_local_joint_native_market25 | 142 | 55.0388 | 0.970772 | 0.575335 | 0.069220 |
| round125_latent_local_joint_native_round94_25 | 149 | 57.7519 | 0.973066 | 0.577324 | 0.085753 |
| round125_latent_local_joint_offset | 141 | 54.6512 | 0.966992 | 0.574527 | 0.037186 |
| round125_latent_local_joint_offset_market25 | 140 | 54.2636 | 0.960178 | 0.569451 | 0.079347 |
| round125_latent_local_joint_offset_round94_25 | 143 | 55.4264 | 0.960127 | 0.569381 | 0.067052 |
| round126_latent_mass_outcome_native | 145 | 56.2016 | 0.995790 | 0.592373 | 0.089343 |
| round126_latent_mass_outcome_native_market25 | 142 | 55.0388 | 0.960378 | 0.568761 | 0.102223 |
| round126_latent_mass_outcome_native_round94_25 | 149 | 57.7519 | 0.962850 | 0.570763 | 0.081190 |
| round126_latent_mass_joint_native | 137 | 53.1008 | 1.017363 | 0.607938 | 0.083944 |
| round126_latent_mass_joint_native_market25 | 143 | 55.4264 | 0.964818 | 0.571526 | 0.069337 |
| round126_latent_mass_joint_native_round94_25 | 150 | 58.1395 | 0.967247 | 0.573521 | 0.083602 |
| round126_latent_mass_joint_offset | 138 | 53.4884 | 0.975610 | 0.579656 | 0.025470 |
| round126_latent_mass_joint_offset_market25 | 139 | 53.8760 | 0.960823 | 0.569732 | 0.107083 |
| round126_latent_mass_joint_offset_round94_25 | 145 | 56.2016 | 0.961148 | 0.569965 | 0.064557 |
| round127_latent_priced_outcome_offset | 133 | 51.5504 | 0.982854 | 0.583318 | 0.053779 |
| round127_latent_priced_outcome_offset_market25 | 142 | 55.0388 | 0.960666 | 0.569466 | 0.068821 |
| round127_latent_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.961004 | 0.569573 | 0.062123 |
| round127_latent_residual_outcome_offset | 134 | 51.9380 | 0.990745 | 0.589691 | 0.046817 |
| round127_latent_residual_outcome_offset_market25 | 142 | 55.0388 | 0.962351 | 0.570819 | 0.064266 |
| round127_latent_residual_outcome_offset_round94_25 | 146 | 56.5891 | 0.962921 | 0.571180 | 0.062568 |
| round127_latent_residual_joint_offset | 138 | 53.4884 | 0.979830 | 0.582111 | 0.035364 |
| round127_latent_residual_joint_offset_market25 | 140 | 54.2636 | 0.961843 | 0.570300 | 0.087061 |
| round127_latent_residual_joint_offset_round94_25 | 147 | 56.9767 | 0.962344 | 0.570600 | 0.058227 |
| round128_latent_tilt_priced_outcome_offset | 136 | 52.7132 | 0.974258 | 0.578127 | 0.032251 |
| round128_latent_tilt_priced_outcome_offset_market25 | 140 | 54.2636 | 0.960087 | 0.569101 | 0.085669 |
| round128_latent_tilt_priced_outcome_offset_round94_25 | 146 | 56.5891 | 0.960164 | 0.569082 | 0.056993 |
| round128_latent_tilt_residual_outcome_offset | 136 | 52.7132 | 0.980851 | 0.583465 | 0.050029 |
| round128_latent_tilt_residual_outcome_offset_market25 | 142 | 55.0388 | 0.961452 | 0.570203 | 0.062115 |
| round128_latent_tilt_residual_outcome_offset_round94_25 | 145 | 56.2016 | 0.961804 | 0.570437 | 0.051868 |
| round128_latent_tilt_residual_joint_offset | 144 | 55.8140 | 0.973473 | 0.578086 | 0.060737 |
| round128_latent_tilt_residual_joint_offset_market25 | 140 | 54.2636 | 0.961263 | 0.569916 | 0.078847 |
| round128_latent_tilt_residual_joint_offset_round94_25 | 146 | 56.5891 | 0.961493 | 0.570073 | 0.061883 |
| round129_latent_context_priced_outcome_offset | 138 | 53.4884 | 0.976523 | 0.580059 | 0.028955 |
| round129_latent_context_priced_outcome_offset_market25 | 139 | 53.8760 | 0.960745 | 0.569617 | 0.096285 |
| round129_latent_context_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.960676 | 0.569483 | 0.047753 |
| round129_latent_context_residual_outcome_offset | 136 | 52.7132 | 0.979990 | 0.582807 | 0.042894 |
| round129_latent_context_residual_outcome_offset_market25 | 142 | 55.0388 | 0.961089 | 0.569978 | 0.065962 |
| round129_latent_context_residual_outcome_offset_round94_25 | 146 | 56.5891 | 0.961522 | 0.570309 | 0.051657 |
| round129_latent_context_residual_joint_offset | 143 | 55.4264 | 0.974223 | 0.578607 | 0.051791 |
| round129_latent_context_residual_joint_offset_market25 | 140 | 54.2636 | 0.961420 | 0.570018 | 0.094966 |
| round129_latent_context_residual_joint_offset_round94_25 | 147 | 56.9767 | 0.961676 | 0.570217 | 0.054188 |
| round130_latent_affine_priced_outcome_offset | 136 | 52.7132 | 0.977987 | 0.581037 | 0.051675 |
| round130_latent_affine_priced_outcome_offset_market25 | 139 | 53.8760 | 0.960866 | 0.569679 | 0.096094 |
| round130_latent_affine_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.960795 | 0.569529 | 0.051586 |
| round130_latent_affine_residual_outcome_offset | 136 | 52.7132 | 0.981497 | 0.583870 | 0.059594 |
| round130_latent_affine_residual_outcome_offset_market25 | 142 | 55.0388 | 0.961146 | 0.570006 | 0.065979 |
| round130_latent_affine_residual_outcome_offset_round94_25 | 146 | 56.5891 | 0.961609 | 0.570364 | 0.056321 |
| round130_latent_affine_residual_joint_offset | 141 | 54.6512 | 0.974703 | 0.578939 | 0.032697 |
| round130_latent_affine_residual_joint_offset_market25 | 140 | 54.2636 | 0.961408 | 0.569980 | 0.098780 |
| round130_latent_affine_residual_joint_offset_round94_25 | 147 | 56.9767 | 0.961645 | 0.570165 | 0.058195 |
| round131_latent_secondary_priced_outcome_offset | 134 | 51.9380 | 0.984580 | 0.586101 | 0.048348 |
| round131_latent_secondary_priced_outcome_offset_market25 | 138 | 53.4884 | 0.962274 | 0.570755 | 0.108464 |
| round131_latent_secondary_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.961927 | 0.570488 | 0.044876 |
| round131_latent_secondary_residual_outcome_offset | 134 | 51.9380 | 0.990043 | 0.590076 | 0.082669 |
| round131_latent_secondary_residual_outcome_offset_market25 | 141 | 54.6512 | 0.962908 | 0.571302 | 0.117901 |
| round131_latent_secondary_residual_outcome_offset_round94_25 | 143 | 55.4264 | 0.963255 | 0.571594 | 0.049040 |
| round131_latent_secondary_residual_joint_offset | 134 | 51.9380 | 0.979921 | 0.583268 | 0.045972 |
| round131_latent_secondary_residual_joint_offset_market25 | 140 | 54.2636 | 0.962547 | 0.570908 | 0.095428 |
| round131_latent_secondary_residual_joint_offset_round94_25 | 146 | 56.5891 | 0.962686 | 0.571062 | 0.052480 |
| round132_latent_conversion_priced_outcome_offset | 135 | 52.3256 | 0.979285 | 0.582042 | 0.054132 |
| round132_latent_conversion_priced_outcome_offset_market25 | 141 | 54.6512 | 0.958959 | 0.568534 | 0.057553 |
| round132_latent_conversion_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.958739 | 0.568366 | 0.044197 |
| round132_latent_conversion_residual_outcome_offset | 132 | 51.1628 | 0.988948 | 0.589070 | 0.069638 |
| round132_latent_conversion_residual_outcome_offset_market25 | 140 | 54.2636 | 0.960792 | 0.569988 | 0.050133 |
| round132_latent_conversion_residual_outcome_offset_round94_25 | 145 | 56.2016 | 0.961430 | 0.570479 | 0.058892 |
| round132_latent_conversion_residual_joint_offset | 133 | 51.5504 | 0.979592 | 0.583356 | 0.041797 |
| round132_latent_conversion_residual_joint_offset_market25 | 139 | 53.8760 | 0.961430 | 0.570315 | 0.061034 |
| round132_latent_conversion_residual_joint_offset_round94_25 | 145 | 56.2016 | 0.961783 | 0.570617 | 0.056975 |
| latent_multiscale_priced_outcome_offset | 137 | 53.1008 | 0.977434 | 0.580907 | 0.044651 |
| latent_multiscale_priced_outcome_offset_market25 | 141 | 54.6512 | 0.959022 | 0.568578 | 0.054687 |
| latent_multiscale_priced_outcome_offset_round94_25 | 144 | 55.8140 | 0.958792 | 0.568411 | 0.037431 |
| latent_multiscale_residual_outcome_offset | 133 | 51.5504 | 0.986188 | 0.587297 | 0.064733 |
| latent_multiscale_residual_outcome_offset_market25 | 140 | 54.2636 | 0.960626 | 0.569880 | 0.059519 |
| latent_multiscale_residual_outcome_offset_round94_25 | 145 | 56.2016 | 0.961234 | 0.570340 | 0.051931 |
| latent_multiscale_residual_joint_offset | 134 | 51.9380 | 0.978126 | 0.582358 | 0.026685 |
| latent_multiscale_residual_joint_offset_market25 | 139 | 53.8760 | 0.961358 | 0.570258 | 0.064224 |
| latent_multiscale_residual_joint_offset_round94_25 | 145 | 56.2016 | 0.961659 | 0.570532 | 0.056275 |
| latent_uncertainty_priced_outcome_offset | 137 | 53.1008 | 0.976567 | 0.580362 | 0.056664 |
| latent_uncertainty_priced_outcome_offset_market25 | 141 | 54.6512 | 0.958999 | 0.568564 | 0.051040 |
| latent_uncertainty_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.958700 | 0.568357 | 0.045389 |
| latent_uncertainty_residual_outcome_offset | 134 | 51.9380 | 0.985903 | 0.587062 | 0.050388 |
| latent_uncertainty_residual_outcome_offset_market25 | 140 | 54.2636 | 0.960719 | 0.569924 | 0.056606 |
| latent_uncertainty_residual_outcome_offset_round94_25 | 145 | 56.2016 | 0.961245 | 0.570349 | 0.047433 |
| latent_uncertainty_residual_joint_offset | 134 | 51.9380 | 0.977942 | 0.582188 | 0.023304 |
| latent_uncertainty_residual_joint_offset_market25 | 138 | 53.4884 | 0.961365 | 0.570256 | 0.069031 |
| latent_uncertainty_residual_joint_offset_round94_25 | 145 | 56.2016 | 0.961633 | 0.570507 | 0.056409 |

| 新方案 | 父点估计命中 | 新命中 | 相对父新增/丢失 | 相对94新增/丢失 |
|---|---:|---:|---:|---:|
| latent_uncertainty_priced_outcome_offset | 135 | 137 | 2/0 | 12/28 |
| latent_uncertainty_priced_outcome_offset_market25 | 141 | 141 | 0/0 | 11/23 |
| latent_uncertainty_priced_outcome_offset_round94_25 | 145 | 145 | 0/0 | 3/11 |
| latent_uncertainty_residual_outcome_offset | 132 | 134 | 4/2 | 12/31 |
| latent_uncertainty_residual_outcome_offset_market25 | 140 | 140 | 0/0 | 9/22 |
| latent_uncertainty_residual_outcome_offset_round94_25 | 145 | 145 | 0/0 | 2/10 |
| latent_uncertainty_residual_joint_offset | 133 | 134 | 1/0 | 9/28 |
| latent_uncertainty_residual_joint_offset_market25 | 139 | 138 | 1/2 | 9/24 |
| latent_uncertainty_residual_joint_offset_round94_25 | 145 | 145 | 0/0 | 2/10 |

按固定报告顺序最高新增latent_uncertainty_priced_outcome_offset_round94_25：145/258（56.2016%）；相对第94轮净-8场。混淆矩阵[[94, 1, 23], [36, 5, 22], [29, 2, 46]]。
31北京日、10000次整日bootstrap准确率95%描述区间49.6350%至62.7196%。
264份独立几何、774份海森重建及完整逆、774次独立Legendre积分与774项入口额外结果字段污染检查通过。最大独立概率差7.327e-15，最小新增Top1优势5.794e-05。
目标截距标准差最大0.299804。
新增最高145/258，既有对照最高153/258；至少168命中才超过65%，尚差15场。
历史队列已经反复查看；描述区间未校正多轮搜索。历史研究不等于线上赛前冻结验收。不筛样、不拼接事后联赛赢家、不自动激活生产。
