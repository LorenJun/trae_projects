# 第140轮：固定多类间隔排序损失

完整1433场真实三盘训练池，1175旧季/258当前；评估完整258场。新增最高149/258，历史最高153/258；目标至少168命中。
继承139完整三盘/身份/时间验收图谱。所有训练同联赛、严格早于目标北京日。58/122维，ridge0.3/3，截距L2为0.1，旧季权重0.25。市场log偏置与输入保持不变，目标函数改为固定间隔1的多类平方排序损失。
softmax仅为未经校准的排序分数；NLL、Brier、ECE及高置信错误均公开。对139同设计同正则的比较用于区分目标函数效果与特征效果。

| 方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | 对94新增/丢失 | ≥70%错/样本 |
|---|---:|---:|---:|---:|---:|---:|---:|
| market | 139 | 53.8760 | 0.960107 | 0.569127 | 0.083645 | 10/24 | 4/26 |
| round22_best | 151 | 58.5271 | 0.966659 | 0.573377 | 0.078467 | 1/3 | 4/28 |
| round94_best | 153 | 59.3023 | 0.963128 | 0.571365 | 0.086385 | 0/0 | 4/28 |
| round123_latent_outcome_native | 142 | 55.0388 | 0.991710 | 0.587792 | 0.036542 | 26/37 | 8/31 |
| round123_latent_outcome_native_market25 | 146 | 56.5891 | 0.954806 | 0.565622 | 0.076236 | 15/22 | 5/25 |
| round123_latent_outcome_native_round94_25 | 146 | 56.5891 | 0.956766 | 0.567170 | 0.051287 | 8/15 | 2/21 |
| round123_latent_joint_native | 136 | 52.7132 | 1.001924 | 0.593218 | 0.049447 | 25/42 | 8/32 |
| round123_latent_joint_native_market25 | 144 | 55.8140 | 0.956139 | 0.566377 | 0.060138 | 14/23 | 4/23 |
| round123_latent_joint_native_round94_25 | 146 | 56.5891 | 0.958250 | 0.568111 | 0.052135 | 7/14 | 4/23 |
| round123_latent_joint_offset | 137 | 53.1008 | 0.974286 | 0.578312 | 0.056171 | 14/30 | 7/41 |
| round123_latent_joint_offset_market25 | 139 | 53.8760 | 0.959805 | 0.568999 | 0.090522 | 9/23 | 5/27 |
| round123_latent_joint_offset_round94_25 | 145 | 56.2016 | 0.959737 | 0.569164 | 0.054607 | 3/11 | 4/30 |
| round124_latent_quadratic_outcome_native | 140 | 54.2636 | 0.996417 | 0.589031 | 0.024818 | 27/40 | 10/36 |
| round124_latent_quadratic_outcome_native_market25 | 146 | 56.5891 | 0.954841 | 0.565412 | 0.069117 | 15/22 | 4/23 |
| round124_latent_quadratic_outcome_native_round94_25 | 148 | 57.3643 | 0.956820 | 0.567115 | 0.063804 | 9/14 | 3/22 |
| round124_latent_quadratic_joint_native | 136 | 52.7132 | 1.018322 | 0.599257 | 0.078313 | 26/43 | 11/40 |
| round124_latent_quadratic_joint_native_market25 | 145 | 56.2016 | 0.957402 | 0.567052 | 0.075937 | 15/23 | 3/23 |
| round124_latent_quadratic_joint_native_round94_25 | 145 | 56.2016 | 0.960064 | 0.568962 | 0.071308 | 6/14 | 2/23 |
| round124_latent_quadratic_joint_offset | 134 | 51.9380 | 0.978477 | 0.580134 | 0.067435 | 12/31 | 9/44 |
| round124_latent_quadratic_joint_offset_market25 | 140 | 54.2636 | 0.960516 | 0.569100 | 0.098437 | 10/23 | 5/27 |
| round124_latent_quadratic_joint_offset_round94_25 | 141 | 54.6512 | 0.960463 | 0.569265 | 0.062727 | 3/15 | 4/29 |
| round125_latent_local_outcome_native | 140 | 54.2636 | 1.015460 | 0.607017 | 0.087866 | 21/34 | 0/0 |
| round125_latent_local_outcome_native_market25 | 143 | 55.4264 | 0.964092 | 0.570931 | 0.090826 | 11/21 | 1/14 |
| round125_latent_local_outcome_native_round94_25 | 149 | 57.7519 | 0.966544 | 0.573020 | 0.086564 | 5/9 | 0/15 |
| round125_latent_local_joint_native | 119 | 46.1240 | 1.055044 | 0.635685 | 0.039736 | 17/51 | 0/0 |
| round125_latent_local_joint_native_market25 | 142 | 55.0388 | 0.970772 | 0.575335 | 0.069220 | 10/21 | 0/8 |
| round125_latent_local_joint_native_round94_25 | 149 | 57.7519 | 0.973066 | 0.577324 | 0.085753 | 3/7 | 0/11 |
| round125_latent_local_joint_offset | 141 | 54.6512 | 0.966992 | 0.574527 | 0.037186 | 10/22 | 6/33 |
| round125_latent_local_joint_offset_market25 | 140 | 54.2636 | 0.960178 | 0.569451 | 0.079347 | 11/24 | 4/26 |
| round125_latent_local_joint_offset_round94_25 | 143 | 55.4264 | 0.960127 | 0.569381 | 0.067052 | 4/14 | 3/30 |
| round126_latent_mass_outcome_native | 145 | 56.2016 | 0.995790 | 0.592373 | 0.089343 | 22/30 | 0/0 |
| round126_latent_mass_outcome_native_market25 | 142 | 55.0388 | 0.960378 | 0.568761 | 0.102223 | 11/22 | 2/19 |
| round126_latent_mass_outcome_native_round94_25 | 149 | 57.7519 | 0.962850 | 0.570763 | 0.081190 | 6/10 | 1/18 |
| round126_latent_mass_joint_native | 137 | 53.1008 | 1.017363 | 0.607938 | 0.083944 | 17/33 | 0/0 |
| round126_latent_mass_joint_native_market25 | 143 | 55.4264 | 0.964818 | 0.571526 | 0.069337 | 11/21 | 0/13 |
| round126_latent_mass_joint_native_round94_25 | 150 | 58.1395 | 0.967247 | 0.573521 | 0.083602 | 3/6 | 1/14 |
| round126_latent_mass_joint_offset | 138 | 53.4884 | 0.975610 | 0.579656 | 0.025470 | 12/27 | 7/38 |
| round126_latent_mass_joint_offset_market25 | 139 | 53.8760 | 0.960823 | 0.569732 | 0.107083 | 9/23 | 5/27 |
| round126_latent_mass_joint_offset_round94_25 | 145 | 56.2016 | 0.961148 | 0.569965 | 0.064557 | 4/12 | 4/30 |
| round127_latent_priced_outcome_offset | 133 | 51.5504 | 0.982854 | 0.583318 | 0.053779 | 11/31 | 13/53 |
| round127_latent_priced_outcome_offset_market25 | 142 | 55.0388 | 0.960666 | 0.569466 | 0.068821 | 11/22 | 5/28 |
| round127_latent_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.961004 | 0.569573 | 0.062123 | 6/14 | 7/34 |
| round127_latent_residual_outcome_offset | 134 | 51.9380 | 0.990745 | 0.589691 | 0.046817 | 12/31 | 6/38 |
| round127_latent_residual_outcome_offset_market25 | 142 | 55.0388 | 0.962351 | 0.570819 | 0.064266 | 10/21 | 4/25 |
| round127_latent_residual_outcome_offset_round94_25 | 146 | 56.5891 | 0.962921 | 0.571180 | 0.062568 | 6/13 | 3/27 |
| round127_latent_residual_joint_offset | 138 | 53.4884 | 0.979830 | 0.582111 | 0.035364 | 15/30 | 6/36 |
| round127_latent_residual_joint_offset_market25 | 140 | 54.2636 | 0.961843 | 0.570300 | 0.087061 | 9/22 | 4/26 |
| round127_latent_residual_joint_offset_round94_25 | 147 | 56.9767 | 0.962344 | 0.570600 | 0.058227 | 6/12 | 3/27 |
| round128_latent_tilt_priced_outcome_offset | 136 | 52.7132 | 0.974258 | 0.578127 | 0.032251 | 12/29 | 11/48 |
| round128_latent_tilt_priced_outcome_offset_market25 | 140 | 54.2636 | 0.960087 | 0.569101 | 0.085669 | 10/23 | 5/28 |
| round128_latent_tilt_priced_outcome_offset_round94_25 | 146 | 56.5891 | 0.960164 | 0.569082 | 0.056993 | 6/13 | 6/33 |
| round128_latent_tilt_residual_outcome_offset | 136 | 52.7132 | 0.980851 | 0.583465 | 0.050029 | 11/28 | 4/33 |
| round128_latent_tilt_residual_outcome_offset_market25 | 142 | 55.0388 | 0.961452 | 0.570203 | 0.062115 | 10/21 | 4/25 |
| round128_latent_tilt_residual_outcome_offset_round94_25 | 145 | 56.2016 | 0.961804 | 0.570437 | 0.051868 | 4/12 | 3/25 |
| round128_latent_tilt_residual_joint_offset | 144 | 55.8140 | 0.973473 | 0.578086 | 0.060737 | 15/24 | 5/34 |
| round128_latent_tilt_residual_joint_offset_market25 | 140 | 54.2636 | 0.961263 | 0.569916 | 0.078847 | 9/22 | 4/26 |
| round128_latent_tilt_residual_joint_offset_round94_25 | 146 | 56.5891 | 0.961493 | 0.570073 | 0.061883 | 5/12 | 3/27 |
| round129_latent_context_priced_outcome_offset | 138 | 53.4884 | 0.976523 | 0.580059 | 0.028955 | 12/27 | 12/52 |
| round129_latent_context_priced_outcome_offset_market25 | 139 | 53.8760 | 0.960745 | 0.569617 | 0.096285 | 10/24 | 5/28 |
| round129_latent_context_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.960676 | 0.569483 | 0.047753 | 6/14 | 7/34 |
| round129_latent_context_residual_outcome_offset | 136 | 52.7132 | 0.979990 | 0.582807 | 0.042894 | 13/30 | 6/37 |
| round129_latent_context_residual_outcome_offset_market25 | 142 | 55.0388 | 0.961089 | 0.569978 | 0.065962 | 10/21 | 4/25 |
| round129_latent_context_residual_outcome_offset_round94_25 | 146 | 56.5891 | 0.961522 | 0.570309 | 0.051657 | 5/12 | 3/26 |
| round129_latent_context_residual_joint_offset | 143 | 55.4264 | 0.974223 | 0.578607 | 0.051791 | 14/24 | 7/36 |
| round129_latent_context_residual_joint_offset_market25 | 140 | 54.2636 | 0.961420 | 0.570018 | 0.094966 | 9/22 | 4/25 |
| round129_latent_context_residual_joint_offset_round94_25 | 147 | 56.9767 | 0.961676 | 0.570217 | 0.054188 | 5/11 | 3/27 |
| round130_latent_affine_priced_outcome_offset | 136 | 52.7132 | 0.977987 | 0.581037 | 0.051675 | 12/29 | 12/54 |
| round130_latent_affine_priced_outcome_offset_market25 | 139 | 53.8760 | 0.960866 | 0.569679 | 0.096094 | 10/24 | 5/28 |
| round130_latent_affine_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.960795 | 0.569529 | 0.051586 | 6/14 | 7/34 |
| round130_latent_affine_residual_outcome_offset | 136 | 52.7132 | 0.981497 | 0.583870 | 0.059594 | 13/30 | 6/38 |
| round130_latent_affine_residual_outcome_offset_market25 | 142 | 55.0388 | 0.961146 | 0.570006 | 0.065979 | 10/21 | 4/25 |
| round130_latent_affine_residual_outcome_offset_round94_25 | 146 | 56.5891 | 0.961609 | 0.570364 | 0.056321 | 6/13 | 3/26 |
| round130_latent_affine_residual_joint_offset | 141 | 54.6512 | 0.974703 | 0.578939 | 0.032697 | 14/26 | 7/36 |
| round130_latent_affine_residual_joint_offset_market25 | 140 | 54.2636 | 0.961408 | 0.569980 | 0.098780 | 9/22 | 4/25 |
| round130_latent_affine_residual_joint_offset_round94_25 | 147 | 56.9767 | 0.961645 | 0.570165 | 0.058195 | 5/11 | 3/27 |
| round131_latent_secondary_priced_outcome_offset | 134 | 51.9380 | 0.984580 | 0.586101 | 0.048348 | 12/31 | 13/58 |
| round131_latent_secondary_priced_outcome_offset_market25 | 138 | 53.4884 | 0.962274 | 0.570755 | 0.108464 | 9/24 | 5/28 |
| round131_latent_secondary_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.961927 | 0.570488 | 0.044876 | 6/14 | 7/34 |
| round131_latent_secondary_residual_outcome_offset | 134 | 51.9380 | 0.990043 | 0.590076 | 0.082669 | 12/31 | 6/42 |
| round131_latent_secondary_residual_outcome_offset_market25 | 141 | 54.6512 | 0.962908 | 0.571302 | 0.117901 | 10/22 | 4/25 |
| round131_latent_secondary_residual_outcome_offset_round94_25 | 143 | 55.4264 | 0.963255 | 0.571594 | 0.049040 | 4/14 | 3/27 |
| round131_latent_secondary_residual_joint_offset | 134 | 51.9380 | 0.979921 | 0.583268 | 0.045972 | 11/30 | 7/39 |
| round131_latent_secondary_residual_joint_offset_market25 | 140 | 54.2636 | 0.962547 | 0.570908 | 0.095428 | 9/22 | 4/26 |
| round131_latent_secondary_residual_joint_offset_round94_25 | 146 | 56.5891 | 0.962686 | 0.571062 | 0.052480 | 4/11 | 4/29 |
| round132_latent_conversion_priced_outcome_offset | 135 | 52.3256 | 0.979285 | 0.582042 | 0.054132 | 12/30 | 11/54 |
| round132_latent_conversion_priced_outcome_offset_market25 | 141 | 54.6512 | 0.958959 | 0.568534 | 0.057553 | 11/23 | 4/26 |
| round132_latent_conversion_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.958739 | 0.568366 | 0.044197 | 3/11 | 6/33 |
| round132_latent_conversion_residual_outcome_offset | 132 | 51.1628 | 0.988948 | 0.589070 | 0.069638 | 14/35 | 6/37 |
| round132_latent_conversion_residual_outcome_offset_market25 | 140 | 54.2636 | 0.960792 | 0.569988 | 0.050133 | 9/22 | 4/25 |
| round132_latent_conversion_residual_outcome_offset_round94_25 | 145 | 56.2016 | 0.961430 | 0.570479 | 0.058892 | 2/10 | 4/27 |
| round132_latent_conversion_residual_joint_offset | 133 | 51.5504 | 0.979592 | 0.583356 | 0.041797 | 9/29 | 6/34 |
| round132_latent_conversion_residual_joint_offset_market25 | 139 | 53.8760 | 0.961430 | 0.570315 | 0.061034 | 9/23 | 4/25 |
| round132_latent_conversion_residual_joint_offset_round94_25 | 145 | 56.2016 | 0.961783 | 0.570617 | 0.056975 | 2/10 | 4/28 |
| latent_multiscale_priced_outcome_offset | 137 | 53.1008 | 0.977434 | 0.580907 | 0.044651 | 12/28 | 10/50 |
| latent_multiscale_priced_outcome_offset_market25 | 141 | 54.6512 | 0.959022 | 0.568578 | 0.054687 | 11/23 | 4/26 |
| latent_multiscale_priced_outcome_offset_round94_25 | 144 | 55.8140 | 0.958792 | 0.568411 | 0.037431 | 3/12 | 6/33 |
| latent_multiscale_residual_outcome_offset | 133 | 51.5504 | 0.986188 | 0.587297 | 0.064733 | 12/32 | 6/37 |
| latent_multiscale_residual_outcome_offset_market25 | 140 | 54.2636 | 0.960626 | 0.569880 | 0.059519 | 9/22 | 4/25 |
| latent_multiscale_residual_outcome_offset_round94_25 | 145 | 56.2016 | 0.961234 | 0.570340 | 0.051931 | 2/10 | 4/27 |
| latent_multiscale_residual_joint_offset | 134 | 51.9380 | 0.978126 | 0.582358 | 0.026685 | 9/28 | 7/35 |
| latent_multiscale_residual_joint_offset_market25 | 139 | 53.8760 | 0.961358 | 0.570258 | 0.064224 | 9/23 | 4/26 |
| latent_multiscale_residual_joint_offset_round94_25 | 145 | 56.2016 | 0.961659 | 0.570532 | 0.056275 | 2/10 | 4/28 |
| latent_uncertainty_priced_outcome_offset | 137 | 53.1008 | 0.976567 | 0.580362 | 0.056664 | 12/28 | 10/49 |
| latent_uncertainty_priced_outcome_offset_market25 | 141 | 54.6512 | 0.958999 | 0.568564 | 0.051040 | 11/23 | 4/26 |
| latent_uncertainty_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.958700 | 0.568357 | 0.045389 | 3/11 | 6/33 |
| latent_uncertainty_residual_outcome_offset | 134 | 51.9380 | 0.985903 | 0.587062 | 0.050388 | 12/31 | 6/37 |
| latent_uncertainty_residual_outcome_offset_market25 | 140 | 54.2636 | 0.960719 | 0.569924 | 0.056606 | 9/22 | 4/25 |
| latent_uncertainty_residual_outcome_offset_round94_25 | 145 | 56.2016 | 0.961245 | 0.570349 | 0.047433 | 2/10 | 4/27 |
| latent_uncertainty_residual_joint_offset | 134 | 51.9380 | 0.977942 | 0.582188 | 0.023304 | 9/28 | 6/33 |
| latent_uncertainty_residual_joint_offset_market25 | 138 | 53.4884 | 0.961365 | 0.570256 | 0.069031 | 9/24 | 4/25 |
| latent_uncertainty_residual_joint_offset_round94_25 | 145 | 56.2016 | 0.961633 | 0.570507 | 0.056409 | 2/10 | 4/28 |
| gain_legacy6_ridge0.3 | 140 | 54.2636 | 0.997446 | 0.589775 | 0.061458 | 0/13 | 5/29 |
| gain_legacy6_ridge3.0 | 153 | 59.3023 | 0.963128 | 0.571365 | 0.086385 | 0/0 | 4/28 |
| gain_matched6_ridge0.3 | 139 | 53.8760 | 0.986187 | 0.588130 | 0.064262 | 2/16 | 4/28 |
| gain_matched6_ridge3.0 | 153 | 59.3023 | 0.963128 | 0.571365 | 0.086385 | 0/0 | 4/28 |
| gain_expanded9_ridge0.3 | 141 | 54.6512 | 0.992207 | 0.586940 | 0.061266 | 1/13 | 4/28 |
| gain_expanded9_ridge3.0 | 153 | 59.3023 | 0.963128 | 0.571365 | 0.086385 | 0/0 | 4/28 |
| uniform_spectral_baseline | 138 | 53.4884 | 0.959125 | 0.568641 | 0.089123 | 8/23 | 4/26 |
| uniform_matched6_ridge0.3 | 127 | 49.2248 | 0.996384 | 0.586557 | 0.068265 | 9/35 | 4/25 |
| uniform_matched6_ridge3.0 | 137 | 53.1008 | 0.961783 | 0.570594 | 0.086622 | 8/24 | 4/25 |
| uniform_expanded9_ridge0.3 | 130 | 50.3876 | 0.989193 | 0.583567 | 0.070736 | 10/33 | 4/25 |
| uniform_expanded9_ridge3.0 | 137 | 53.1008 | 0.959815 | 0.569158 | 0.089851 | 8/24 | 4/26 |
| three_state_matched6_ridge0.3 | 125 | 48.4496 | 1.003533 | 0.591571 | 0.071479 | 8/36 | 4/25 |
| three_state_matched6_ridge3.0 | 136 | 52.7132 | 0.962707 | 0.571233 | 0.087418 | 8/25 | 4/25 |
| three_state_expanded9_ridge0.3 | 129 | 50.0000 | 0.996939 | 0.587212 | 0.065377 | 10/34 | 4/25 |
| three_state_expanded9_ridge3.0 | 135 | 52.3256 | 0.962120 | 0.571177 | 0.087771 | 8/26 | 4/25 |
| exposure138_compact_ridge0.3 | 127 | 49.2248 | 1.011778 | 0.605576 | 0.046519 | 10/36 | 5/26 |
| exposure138_compact_ridge0.3_market25 | 137 | 53.1008 | 0.965595 | 0.572329 | 0.087049 | 7/23 | 4/25 |
| exposure138_compact_ridge0.3_round94_25 | 148 | 57.3643 | 0.969328 | 0.575462 | 0.083411 | 2/7 | 3/25 |
| exposure138_compact_ridge3.0 | 143 | 55.4264 | 1.008386 | 0.602340 | 0.097364 | 10/20 | 0/3 |
| exposure138_compact_ridge3.0_market25 | 143 | 55.4264 | 0.967145 | 0.573380 | 0.096472 | 10/20 | 2/17 |
| exposure138_compact_ridge3.0_round94_25 | 146 | 56.5891 | 0.969431 | 0.575354 | 0.076586 | 2/9 | 2/18 |
| exposure138_expanded_ridge0.3 | 122 | 47.2868 | 1.007128 | 0.603309 | 0.090342 | 12/43 | 10/42 |
| exposure138_expanded_ridge0.3_market25 | 140 | 54.2636 | 0.955970 | 0.567091 | 0.060490 | 9/22 | 3/27 |
| exposure138_expanded_ridge0.3_round94_25 | 141 | 54.6512 | 0.960531 | 0.571182 | 0.044389 | 3/15 | 3/26 |
| exposure138_expanded_ridge3.0 | 141 | 54.6512 | 0.996842 | 0.594820 | 0.077868 | 13/25 | 0/4 |
| exposure138_expanded_ridge3.0_market25 | 140 | 54.2636 | 0.963863 | 0.571475 | 0.094106 | 10/23 | 2/17 |
| exposure138_expanded_ridge3.0_round94_25 | 147 | 56.9767 | 0.966543 | 0.573850 | 0.064090 | 3/9 | 3/20 |
| market_exposure139_compact_ridge0.3 | 129 | 50.0000 | 1.001485 | 0.595929 | 0.073504 | 11/35 | 9/39 |
| market_exposure139_compact_ridge0.3_market25 | 135 | 52.3256 | 0.962031 | 0.570231 | 0.086978 | 7/25 | 5/29 |
| market_exposure139_compact_ridge0.3_round94_25 | 148 | 57.3643 | 0.965133 | 0.572596 | 0.051214 | 3/8 | 4/27 |
| market_exposure139_compact_ridge3.0 | 135 | 52.3256 | 0.970087 | 0.576005 | 0.050430 | 6/24 | 5/30 |
| market_exposure139_compact_ridge3.0_market25 | 138 | 53.4884 | 0.961343 | 0.569971 | 0.082295 | 9/24 | 5/27 |
| market_exposure139_compact_ridge3.0_round94_25 | 146 | 56.5891 | 0.961699 | 0.570407 | 0.052114 | 2/9 | 4/26 |
| market_exposure139_expanded_ridge0.3 | 129 | 50.0000 | 1.005816 | 0.598515 | 0.094054 | 10/34 | 16/63 |
| market_exposure139_expanded_ridge0.3_market25 | 146 | 56.5891 | 0.953242 | 0.565689 | 0.046768 | 13/20 | 5/32 |
| market_exposure139_expanded_ridge0.3_round94_25 | 143 | 55.4264 | 0.957129 | 0.568737 | 0.041231 | 5/15 | 4/31 |
| market_exposure139_expanded_ridge3.0 | 139 | 53.8760 | 0.965215 | 0.573679 | 0.025781 | 9/23 | 5/34 |
| market_exposure139_expanded_ridge3.0_market25 | 140 | 54.2636 | 0.959089 | 0.568743 | 0.081176 | 10/23 | 4/27 |
| market_exposure139_expanded_ridge3.0_round94_25 | 146 | 56.5891 | 0.959922 | 0.569570 | 0.059053 | 2/9 | 5/29 |
| market_margin140_compact_ridge0.3 | 126 | 48.8372 | 1.024204 | 0.615628 | 0.035921 | 15/42 | 3/7 |
| market_margin140_compact_ridge0.3_market25 | 140 | 54.2636 | 0.967608 | 0.574085 | 0.064703 | 11/24 | 2/19 |
| market_margin140_compact_ridge0.3_round94_25 | 149 | 57.7519 | 0.969363 | 0.575772 | 0.079264 | 2/6 | 2/16 |
| market_margin140_compact_ridge3.0 | 133 | 51.5504 | 1.002301 | 0.599009 | 0.078024 | 13/33 | 1/4 |
| market_margin140_compact_ridge3.0_market25 | 141 | 54.6512 | 0.965509 | 0.572649 | 0.073218 | 10/22 | 2/19 |
| market_margin140_compact_ridge3.0_round94_25 | 149 | 57.7519 | 0.966039 | 0.573410 | 0.079376 | 2/6 | 1/15 |
| market_margin140_expanded_ridge0.3 | 125 | 48.4496 | 1.006045 | 0.601829 | 0.042976 | 19/47 | 4/20 |
| market_margin140_expanded_ridge0.3_market25 | 147 | 56.9767 | 0.957694 | 0.568347 | 0.063615 | 15/21 | 4/23 |
| market_margin140_expanded_ridge0.3_round94_25 | 147 | 56.9767 | 0.959575 | 0.570231 | 0.064177 | 5/11 | 3/19 |
| market_margin140_expanded_ridge3.0 | 129 | 50.0000 | 0.987568 | 0.589771 | 0.080339 | 10/34 | 2/11 |
| market_margin140_expanded_ridge3.0_market25 | 143 | 55.4264 | 0.960920 | 0.569965 | 0.053167 | 12/22 | 2/21 |
| market_margin140_expanded_ridge3.0_round94_25 | 148 | 57.3643 | 0.961669 | 0.571002 | 0.071659 | 2/7 | 1/17 |

## 同设计对139 NLL训练

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_margin140_compact_ridge0.3 | market_exposure139_compact_ridge0.3 | 8/11 | -3 | 0.022719 | 0.019699 |
| market_margin140_expanded_ridge0.3 | market_exposure139_expanded_ridge0.3 | 15/19 | -4 | 0.000229 | 0.003314 |
| market_margin140_compact_ridge0.3_market25 | market_exposure139_compact_ridge0.3_market25 | 6/1 | 5 | 0.005577 | 0.003854 |
| market_margin140_expanded_ridge0.3_market25 | market_exposure139_expanded_ridge0.3_market25 | 4/3 | 1 | 0.004452 | 0.002658 |
| market_margin140_compact_ridge0.3_round94_25 | market_exposure139_compact_ridge0.3_round94_25 | 3/2 | 1 | 0.004230 | 0.003176 |
| market_margin140_expanded_ridge0.3_round94_25 | market_exposure139_expanded_ridge0.3_round94_25 | 7/3 | 4 | 0.002446 | 0.001494 |
| market_margin140_compact_ridge3.0 | market_exposure139_compact_ridge3.0 | 13/15 | -2 | 0.032214 | 0.023004 |
| market_margin140_expanded_ridge3.0 | market_exposure139_expanded_ridge3.0 | 7/17 | -10 | 0.022353 | 0.016092 |
| market_margin140_compact_ridge3.0_market25 | market_exposure139_compact_ridge3.0_market25 | 3/0 | 3 | 0.004166 | 0.002678 |
| market_margin140_expanded_ridge3.0_market25 | market_exposure139_expanded_ridge3.0_market25 | 3/0 | 3 | 0.001831 | 0.001222 |
| market_margin140_compact_ridge3.0_round94_25 | market_exposure139_compact_ridge3.0_round94_25 | 4/1 | 3 | 0.004340 | 0.003003 |
| market_margin140_expanded_ridge3.0_round94_25 | market_exposure139_expanded_ridge3.0_round94_25 | 2/0 | 2 | 0.001747 | 0.001432 |

## 同损失扩展对紧凑设计

| 候选 | 对照 | 新增/丢失 | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| market_margin140_expanded_ridge0.3 | market_margin140_compact_ridge0.3 | 27/28 | -1 | -0.018159 | -0.013799 |
| market_margin140_expanded_ridge0.3_market25 | market_margin140_compact_ridge0.3_market25 | 7/0 | 7 | -0.009914 | -0.005738 |
| market_margin140_expanded_ridge0.3_round94_25 | market_margin140_compact_ridge0.3_round94_25 | 5/7 | -2 | -0.009788 | -0.005541 |
| market_margin140_expanded_ridge3.0 | market_margin140_compact_ridge3.0 | 10/14 | -4 | -0.014733 | -0.009238 |
| market_margin140_expanded_ridge3.0_market25 | market_margin140_compact_ridge3.0_market25 | 2/0 | 2 | -0.004589 | -0.002684 |
| market_margin140_expanded_ridge3.0_round94_25 | market_margin140_compact_ridge3.0_round94_25 | 0/1 | -1 | -0.004370 | -0.002408 |

| 联赛 | 新方案 | 分母 | 命中 | NLL | Brier | ECE10 |
|---|---|---:|---:|---:|---:|---:|
| bundesliga | market_margin140_compact_ridge0.3 | 36 | 17 | 1.067959 | 0.642190 | 0.072174 |
| bundesliga | market_margin140_compact_ridge0.3_market25 | 36 | 21 | 1.031376 | 0.618673 | 0.168483 |
| bundesliga | market_margin140_compact_ridge0.3_round94_25 | 36 | 20 | 1.024540 | 0.614905 | 0.125853 |
| bundesliga | market_margin140_compact_ridge3.0 | 36 | 15 | 1.068215 | 0.644682 | 0.137439 |
| bundesliga | market_margin140_compact_ridge3.0_market25 | 36 | 21 | 1.033548 | 0.622409 | 0.190031 |
| bundesliga | market_margin140_compact_ridge3.0_round94_25 | 36 | 21 | 1.025653 | 0.617787 | 0.174069 |
| bundesliga | market_margin140_expanded_ridge0.3 | 36 | 20 | 0.991226 | 0.590047 | 0.098227 |
| bundesliga | market_margin140_expanded_ridge0.3_market25 | 36 | 22 | 1.009068 | 0.605270 | 0.164726 |
| bundesliga | market_margin140_expanded_ridge0.3_round94_25 | 36 | 21 | 1.001515 | 0.601283 | 0.169264 |
| bundesliga | market_margin140_expanded_ridge3.0 | 36 | 18 | 1.023750 | 0.616873 | 0.192325 |
| bundesliga | market_margin140_expanded_ridge3.0_market25 | 36 | 21 | 1.021349 | 0.614756 | 0.160300 |
| bundesliga | market_margin140_expanded_ridge3.0_round94_25 | 36 | 21 | 1.013285 | 0.610188 | 0.172383 |
| la_liga | market_margin140_compact_ridge0.3 | 69 | 36 | 0.991239 | 0.597246 | 0.182151 |
| la_liga | market_margin140_compact_ridge0.3_market25 | 69 | 36 | 0.942229 | 0.558960 | 0.140166 |
| la_liga | market_margin140_compact_ridge0.3_round94_25 | 69 | 41 | 0.953459 | 0.566291 | 0.125336 |
| la_liga | market_margin140_compact_ridge3.0 | 69 | 42 | 0.961361 | 0.571874 | 0.148796 |
| la_liga | market_margin140_compact_ridge3.0_market25 | 69 | 37 | 0.937662 | 0.555345 | 0.175442 |
| la_liga | market_margin140_compact_ridge3.0_round94_25 | 69 | 42 | 0.947905 | 0.561812 | 0.153590 |
| la_liga | market_margin140_expanded_ridge0.3 | 69 | 34 | 0.952026 | 0.579882 | 0.047496 |
| la_liga | market_margin140_expanded_ridge0.3_market25 | 69 | 39 | 0.930545 | 0.553151 | 0.073438 |
| la_liga | market_margin140_expanded_ridge0.3_round94_25 | 69 | 43 | 0.941743 | 0.560449 | 0.117623 |
| la_liga | market_margin140_expanded_ridge3.0 | 69 | 37 | 0.940702 | 0.561426 | 0.093211 |
| la_liga | market_margin140_expanded_ridge3.0_market25 | 69 | 38 | 0.932134 | 0.552635 | 0.108164 |
| la_liga | market_margin140_expanded_ridge3.0_round94_25 | 69 | 42 | 0.942684 | 0.559434 | 0.143889 |
| ligue_1 | market_margin140_compact_ridge0.3 | 43 | 23 | 1.006872 | 0.601115 | 0.101761 |
| ligue_1 | market_margin140_compact_ridge0.3_market25 | 43 | 25 | 0.919558 | 0.538815 | 0.162500 |
| ligue_1 | market_margin140_compact_ridge0.3_round94_25 | 43 | 26 | 0.934609 | 0.545339 | 0.189290 |
| ligue_1 | market_margin140_compact_ridge3.0 | 43 | 23 | 0.972103 | 0.578488 | 0.103094 |
| ligue_1 | market_margin140_compact_ridge3.0_market25 | 43 | 25 | 0.915020 | 0.536398 | 0.133238 |
| ligue_1 | market_margin140_compact_ridge3.0_round94_25 | 43 | 25 | 0.927397 | 0.541478 | 0.184761 |
| ligue_1 | market_margin140_expanded_ridge0.3 | 43 | 22 | 1.004602 | 0.585861 | 0.166503 |
| ligue_1 | market_margin140_expanded_ridge0.3_market25 | 43 | 25 | 0.909401 | 0.531563 | 0.138363 |
| ligue_1 | market_margin140_expanded_ridge0.3_round94_25 | 43 | 26 | 0.924428 | 0.538850 | 0.123145 |
| ligue_1 | market_margin140_expanded_ridge3.0 | 43 | 21 | 0.963407 | 0.570742 | 0.163156 |
| ligue_1 | market_margin140_expanded_ridge3.0_market25 | 43 | 25 | 0.911395 | 0.533707 | 0.131220 |
| ligue_1 | market_margin140_expanded_ridge3.0_round94_25 | 43 | 25 | 0.924047 | 0.539096 | 0.163048 |
| premier_league | market_margin140_compact_ridge0.3 | 50 | 16 | 1.124151 | 0.685111 | 0.151902 |
| premier_league | market_margin140_compact_ridge0.3_market25 | 50 | 22 | 1.042141 | 0.628309 | 0.058530 |
| premier_league | market_margin140_compact_ridge0.3_round94_25 | 50 | 26 | 1.043542 | 0.631601 | 0.075932 |
| premier_league | market_margin140_compact_ridge3.0 | 50 | 19 | 1.080096 | 0.654218 | 0.098161 |
| premier_league | market_margin140_compact_ridge3.0_market25 | 50 | 23 | 1.034548 | 0.622683 | 0.042360 |
| premier_league | market_margin140_compact_ridge3.0_round94_25 | 50 | 25 | 1.036319 | 0.625956 | 0.033756 |
| premier_league | market_margin140_expanded_ridge0.3 | 50 | 17 | 1.121244 | 0.678909 | 0.150682 |
| premier_league | market_margin140_expanded_ridge0.3_market25 | 50 | 24 | 1.033382 | 0.623818 | 0.064005 |
| premier_league | market_margin140_expanded_ridge0.3_round94_25 | 50 | 23 | 1.033896 | 0.626910 | 0.111321 |
| premier_league | market_margin140_expanded_ridge3.0 | 50 | 18 | 1.079129 | 0.653404 | 0.123820 |
| premier_league | market_margin140_expanded_ridge3.0_market25 | 50 | 23 | 1.033106 | 0.622236 | 0.090234 |
| premier_league | market_margin140_expanded_ridge3.0_round94_25 | 50 | 25 | 1.034395 | 0.625621 | 0.069805 |
| serie_a | market_margin140_compact_ridge0.3 | 60 | 34 | 0.964995 | 0.573327 | 0.113586 |
| serie_a | market_margin140_compact_ridge0.3_market25 | 60 | 36 | 0.930856 | 0.544813 | 0.106140 |
| serie_a | market_margin140_compact_ridge0.3_round94_25 | 60 | 36 | 0.917637 | 0.538481 | 0.129207 |
| serie_a | market_margin140_compact_ridge3.0 | 60 | 34 | 0.966645 | 0.571511 | 0.170491 |
| serie_a | market_margin140_compact_ridge3.0_market25 | 60 | 35 | 0.935361 | 0.546976 | 0.094014 |
| serie_a | market_margin140_compact_ridge3.0_round94_25 | 60 | 36 | 0.920250 | 0.539218 | 0.094416 |
| serie_a | market_margin140_expanded_ridge0.3 | 60 | 32 | 0.982095 | 0.581347 | 0.088566 |
| serie_a | market_margin140_expanded_ridge0.3_market25 | 60 | 37 | 0.929629 | 0.543804 | 0.108826 |
| serie_a | market_margin140_expanded_ridge0.3_round94_25 | 60 | 34 | 0.918171 | 0.538108 | 0.073047 |
| serie_a | market_margin140_expanded_ridge3.0 | 60 | 35 | 0.960769 | 0.566715 | 0.144990 |
| serie_a | market_margin140_expanded_ridge3.0_market25 | 60 | 36 | 0.933103 | 0.545446 | 0.093176 |
| serie_a | market_margin140_expanded_ridge3.0_round94_25 | 60 | 35 | 0.918892 | 0.538144 | 0.071903 |

新增最高market_margin140_compact_ridge0.3_round94_25混淆矩阵[[98, 1, 19], [37, 6, 20], [30, 2, 45]]；整日bootstrap95%描述区间51.1253%至63.8889%。
88折×4完整重拟合；独立数值梯度坐标96096，最大误差1.59e-09，标量梯度最大误差3.89e-16。目标污染352组，零系数还原market1032条。
全量162项及联赛/月的概率质量、置信桶与错判ID保存于风险JSON。队列反复查看，多轮搜索未校正，没有未触碰留出集；历史事后重抓市场仅作研究。第94轮仅作固定目标融合对照，不冒称同质历史OOF或线上赛前冻结验收。不筛样、不拼接联赛赢家、不自动激活生产。
