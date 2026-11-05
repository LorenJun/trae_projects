# 第139轮：真实市场偏置上的暴露趋势残差

完整1433场真实三盘训练池，1175旧季/258当前；评估完整258场。新增最高148/258，历史最高153/258，目标至少168命中。
所有1433场快照重算终赔去水概率，匹配第39/95轮与当前目标市场；三盘质量、日期、球队顺序、开球时间及MatchID重核。复读2156原文/1867特征验收图谱。
同联赛严格更早北京日；58/122维匹配训练ID，ridge0.3/3，截距L2为0.1、旧季权重0.25。训练和目标均使用log真实市场偏置。

| 方案 | 命中/258 | 准确率% | NLL | Brier | ECE10 | 对94新增/丢失 |
|---|---:|---:|---:|---:|---:|---:|
| market | 139 | 53.8760 | 0.960107 | 0.569127 | 0.083645 | 10/24 |
| round22_best | 151 | 58.5271 | 0.966659 | 0.573377 | 0.078467 | 1/3 |
| round94_best | 153 | 59.3023 | 0.963128 | 0.571365 | 0.086385 | 0/0 |
| round123_latent_outcome_native | 142 | 55.0388 | 0.991710 | 0.587792 | 0.036542 | 26/37 |
| round123_latent_outcome_native_market25 | 146 | 56.5891 | 0.954806 | 0.565622 | 0.076236 | 15/22 |
| round123_latent_outcome_native_round94_25 | 146 | 56.5891 | 0.956766 | 0.567170 | 0.051287 | 8/15 |
| round123_latent_joint_native | 136 | 52.7132 | 1.001924 | 0.593218 | 0.049447 | 25/42 |
| round123_latent_joint_native_market25 | 144 | 55.8140 | 0.956139 | 0.566377 | 0.060138 | 14/23 |
| round123_latent_joint_native_round94_25 | 146 | 56.5891 | 0.958250 | 0.568111 | 0.052135 | 7/14 |
| round123_latent_joint_offset | 137 | 53.1008 | 0.974286 | 0.578312 | 0.056171 | 14/30 |
| round123_latent_joint_offset_market25 | 139 | 53.8760 | 0.959805 | 0.568999 | 0.090522 | 9/23 |
| round123_latent_joint_offset_round94_25 | 145 | 56.2016 | 0.959737 | 0.569164 | 0.054607 | 3/11 |
| round124_latent_quadratic_outcome_native | 140 | 54.2636 | 0.996417 | 0.589031 | 0.024818 | 27/40 |
| round124_latent_quadratic_outcome_native_market25 | 146 | 56.5891 | 0.954841 | 0.565412 | 0.069117 | 15/22 |
| round124_latent_quadratic_outcome_native_round94_25 | 148 | 57.3643 | 0.956820 | 0.567115 | 0.063804 | 9/14 |
| round124_latent_quadratic_joint_native | 136 | 52.7132 | 1.018322 | 0.599257 | 0.078313 | 26/43 |
| round124_latent_quadratic_joint_native_market25 | 145 | 56.2016 | 0.957402 | 0.567052 | 0.075937 | 15/23 |
| round124_latent_quadratic_joint_native_round94_25 | 145 | 56.2016 | 0.960064 | 0.568962 | 0.071308 | 6/14 |
| round124_latent_quadratic_joint_offset | 134 | 51.9380 | 0.978477 | 0.580134 | 0.067435 | 12/31 |
| round124_latent_quadratic_joint_offset_market25 | 140 | 54.2636 | 0.960516 | 0.569100 | 0.098437 | 10/23 |
| round124_latent_quadratic_joint_offset_round94_25 | 141 | 54.6512 | 0.960463 | 0.569265 | 0.062727 | 3/15 |
| round125_latent_local_outcome_native | 140 | 54.2636 | 1.015460 | 0.607017 | 0.087866 | 21/34 |
| round125_latent_local_outcome_native_market25 | 143 | 55.4264 | 0.964092 | 0.570931 | 0.090826 | 11/21 |
| round125_latent_local_outcome_native_round94_25 | 149 | 57.7519 | 0.966544 | 0.573020 | 0.086564 | 5/9 |
| round125_latent_local_joint_native | 119 | 46.1240 | 1.055044 | 0.635685 | 0.039736 | 17/51 |
| round125_latent_local_joint_native_market25 | 142 | 55.0388 | 0.970772 | 0.575335 | 0.069220 | 10/21 |
| round125_latent_local_joint_native_round94_25 | 149 | 57.7519 | 0.973066 | 0.577324 | 0.085753 | 3/7 |
| round125_latent_local_joint_offset | 141 | 54.6512 | 0.966992 | 0.574527 | 0.037186 | 10/22 |
| round125_latent_local_joint_offset_market25 | 140 | 54.2636 | 0.960178 | 0.569451 | 0.079347 | 11/24 |
| round125_latent_local_joint_offset_round94_25 | 143 | 55.4264 | 0.960127 | 0.569381 | 0.067052 | 4/14 |
| round126_latent_mass_outcome_native | 145 | 56.2016 | 0.995790 | 0.592373 | 0.089343 | 22/30 |
| round126_latent_mass_outcome_native_market25 | 142 | 55.0388 | 0.960378 | 0.568761 | 0.102223 | 11/22 |
| round126_latent_mass_outcome_native_round94_25 | 149 | 57.7519 | 0.962850 | 0.570763 | 0.081190 | 6/10 |
| round126_latent_mass_joint_native | 137 | 53.1008 | 1.017363 | 0.607938 | 0.083944 | 17/33 |
| round126_latent_mass_joint_native_market25 | 143 | 55.4264 | 0.964818 | 0.571526 | 0.069337 | 11/21 |
| round126_latent_mass_joint_native_round94_25 | 150 | 58.1395 | 0.967247 | 0.573521 | 0.083602 | 3/6 |
| round126_latent_mass_joint_offset | 138 | 53.4884 | 0.975610 | 0.579656 | 0.025470 | 12/27 |
| round126_latent_mass_joint_offset_market25 | 139 | 53.8760 | 0.960823 | 0.569732 | 0.107083 | 9/23 |
| round126_latent_mass_joint_offset_round94_25 | 145 | 56.2016 | 0.961148 | 0.569965 | 0.064557 | 4/12 |
| round127_latent_priced_outcome_offset | 133 | 51.5504 | 0.982854 | 0.583318 | 0.053779 | 11/31 |
| round127_latent_priced_outcome_offset_market25 | 142 | 55.0388 | 0.960666 | 0.569466 | 0.068821 | 11/22 |
| round127_latent_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.961004 | 0.569573 | 0.062123 | 6/14 |
| round127_latent_residual_outcome_offset | 134 | 51.9380 | 0.990745 | 0.589691 | 0.046817 | 12/31 |
| round127_latent_residual_outcome_offset_market25 | 142 | 55.0388 | 0.962351 | 0.570819 | 0.064266 | 10/21 |
| round127_latent_residual_outcome_offset_round94_25 | 146 | 56.5891 | 0.962921 | 0.571180 | 0.062568 | 6/13 |
| round127_latent_residual_joint_offset | 138 | 53.4884 | 0.979830 | 0.582111 | 0.035364 | 15/30 |
| round127_latent_residual_joint_offset_market25 | 140 | 54.2636 | 0.961843 | 0.570300 | 0.087061 | 9/22 |
| round127_latent_residual_joint_offset_round94_25 | 147 | 56.9767 | 0.962344 | 0.570600 | 0.058227 | 6/12 |
| round128_latent_tilt_priced_outcome_offset | 136 | 52.7132 | 0.974258 | 0.578127 | 0.032251 | 12/29 |
| round128_latent_tilt_priced_outcome_offset_market25 | 140 | 54.2636 | 0.960087 | 0.569101 | 0.085669 | 10/23 |
| round128_latent_tilt_priced_outcome_offset_round94_25 | 146 | 56.5891 | 0.960164 | 0.569082 | 0.056993 | 6/13 |
| round128_latent_tilt_residual_outcome_offset | 136 | 52.7132 | 0.980851 | 0.583465 | 0.050029 | 11/28 |
| round128_latent_tilt_residual_outcome_offset_market25 | 142 | 55.0388 | 0.961452 | 0.570203 | 0.062115 | 10/21 |
| round128_latent_tilt_residual_outcome_offset_round94_25 | 145 | 56.2016 | 0.961804 | 0.570437 | 0.051868 | 4/12 |
| round128_latent_tilt_residual_joint_offset | 144 | 55.8140 | 0.973473 | 0.578086 | 0.060737 | 15/24 |
| round128_latent_tilt_residual_joint_offset_market25 | 140 | 54.2636 | 0.961263 | 0.569916 | 0.078847 | 9/22 |
| round128_latent_tilt_residual_joint_offset_round94_25 | 146 | 56.5891 | 0.961493 | 0.570073 | 0.061883 | 5/12 |
| round129_latent_context_priced_outcome_offset | 138 | 53.4884 | 0.976523 | 0.580059 | 0.028955 | 12/27 |
| round129_latent_context_priced_outcome_offset_market25 | 139 | 53.8760 | 0.960745 | 0.569617 | 0.096285 | 10/24 |
| round129_latent_context_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.960676 | 0.569483 | 0.047753 | 6/14 |
| round129_latent_context_residual_outcome_offset | 136 | 52.7132 | 0.979990 | 0.582807 | 0.042894 | 13/30 |
| round129_latent_context_residual_outcome_offset_market25 | 142 | 55.0388 | 0.961089 | 0.569978 | 0.065962 | 10/21 |
| round129_latent_context_residual_outcome_offset_round94_25 | 146 | 56.5891 | 0.961522 | 0.570309 | 0.051657 | 5/12 |
| round129_latent_context_residual_joint_offset | 143 | 55.4264 | 0.974223 | 0.578607 | 0.051791 | 14/24 |
| round129_latent_context_residual_joint_offset_market25 | 140 | 54.2636 | 0.961420 | 0.570018 | 0.094966 | 9/22 |
| round129_latent_context_residual_joint_offset_round94_25 | 147 | 56.9767 | 0.961676 | 0.570217 | 0.054188 | 5/11 |
| round130_latent_affine_priced_outcome_offset | 136 | 52.7132 | 0.977987 | 0.581037 | 0.051675 | 12/29 |
| round130_latent_affine_priced_outcome_offset_market25 | 139 | 53.8760 | 0.960866 | 0.569679 | 0.096094 | 10/24 |
| round130_latent_affine_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.960795 | 0.569529 | 0.051586 | 6/14 |
| round130_latent_affine_residual_outcome_offset | 136 | 52.7132 | 0.981497 | 0.583870 | 0.059594 | 13/30 |
| round130_latent_affine_residual_outcome_offset_market25 | 142 | 55.0388 | 0.961146 | 0.570006 | 0.065979 | 10/21 |
| round130_latent_affine_residual_outcome_offset_round94_25 | 146 | 56.5891 | 0.961609 | 0.570364 | 0.056321 | 6/13 |
| round130_latent_affine_residual_joint_offset | 141 | 54.6512 | 0.974703 | 0.578939 | 0.032697 | 14/26 |
| round130_latent_affine_residual_joint_offset_market25 | 140 | 54.2636 | 0.961408 | 0.569980 | 0.098780 | 9/22 |
| round130_latent_affine_residual_joint_offset_round94_25 | 147 | 56.9767 | 0.961645 | 0.570165 | 0.058195 | 5/11 |
| round131_latent_secondary_priced_outcome_offset | 134 | 51.9380 | 0.984580 | 0.586101 | 0.048348 | 12/31 |
| round131_latent_secondary_priced_outcome_offset_market25 | 138 | 53.4884 | 0.962274 | 0.570755 | 0.108464 | 9/24 |
| round131_latent_secondary_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.961927 | 0.570488 | 0.044876 | 6/14 |
| round131_latent_secondary_residual_outcome_offset | 134 | 51.9380 | 0.990043 | 0.590076 | 0.082669 | 12/31 |
| round131_latent_secondary_residual_outcome_offset_market25 | 141 | 54.6512 | 0.962908 | 0.571302 | 0.117901 | 10/22 |
| round131_latent_secondary_residual_outcome_offset_round94_25 | 143 | 55.4264 | 0.963255 | 0.571594 | 0.049040 | 4/14 |
| round131_latent_secondary_residual_joint_offset | 134 | 51.9380 | 0.979921 | 0.583268 | 0.045972 | 11/30 |
| round131_latent_secondary_residual_joint_offset_market25 | 140 | 54.2636 | 0.962547 | 0.570908 | 0.095428 | 9/22 |
| round131_latent_secondary_residual_joint_offset_round94_25 | 146 | 56.5891 | 0.962686 | 0.571062 | 0.052480 | 4/11 |
| round132_latent_conversion_priced_outcome_offset | 135 | 52.3256 | 0.979285 | 0.582042 | 0.054132 | 12/30 |
| round132_latent_conversion_priced_outcome_offset_market25 | 141 | 54.6512 | 0.958959 | 0.568534 | 0.057553 | 11/23 |
| round132_latent_conversion_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.958739 | 0.568366 | 0.044197 | 3/11 |
| round132_latent_conversion_residual_outcome_offset | 132 | 51.1628 | 0.988948 | 0.589070 | 0.069638 | 14/35 |
| round132_latent_conversion_residual_outcome_offset_market25 | 140 | 54.2636 | 0.960792 | 0.569988 | 0.050133 | 9/22 |
| round132_latent_conversion_residual_outcome_offset_round94_25 | 145 | 56.2016 | 0.961430 | 0.570479 | 0.058892 | 2/10 |
| round132_latent_conversion_residual_joint_offset | 133 | 51.5504 | 0.979592 | 0.583356 | 0.041797 | 9/29 |
| round132_latent_conversion_residual_joint_offset_market25 | 139 | 53.8760 | 0.961430 | 0.570315 | 0.061034 | 9/23 |
| round132_latent_conversion_residual_joint_offset_round94_25 | 145 | 56.2016 | 0.961783 | 0.570617 | 0.056975 | 2/10 |
| latent_multiscale_priced_outcome_offset | 137 | 53.1008 | 0.977434 | 0.580907 | 0.044651 | 12/28 |
| latent_multiscale_priced_outcome_offset_market25 | 141 | 54.6512 | 0.959022 | 0.568578 | 0.054687 | 11/23 |
| latent_multiscale_priced_outcome_offset_round94_25 | 144 | 55.8140 | 0.958792 | 0.568411 | 0.037431 | 3/12 |
| latent_multiscale_residual_outcome_offset | 133 | 51.5504 | 0.986188 | 0.587297 | 0.064733 | 12/32 |
| latent_multiscale_residual_outcome_offset_market25 | 140 | 54.2636 | 0.960626 | 0.569880 | 0.059519 | 9/22 |
| latent_multiscale_residual_outcome_offset_round94_25 | 145 | 56.2016 | 0.961234 | 0.570340 | 0.051931 | 2/10 |
| latent_multiscale_residual_joint_offset | 134 | 51.9380 | 0.978126 | 0.582358 | 0.026685 | 9/28 |
| latent_multiscale_residual_joint_offset_market25 | 139 | 53.8760 | 0.961358 | 0.570258 | 0.064224 | 9/23 |
| latent_multiscale_residual_joint_offset_round94_25 | 145 | 56.2016 | 0.961659 | 0.570532 | 0.056275 | 2/10 |
| latent_uncertainty_priced_outcome_offset | 137 | 53.1008 | 0.976567 | 0.580362 | 0.056664 | 12/28 |
| latent_uncertainty_priced_outcome_offset_market25 | 141 | 54.6512 | 0.958999 | 0.568564 | 0.051040 | 11/23 |
| latent_uncertainty_priced_outcome_offset_round94_25 | 145 | 56.2016 | 0.958700 | 0.568357 | 0.045389 | 3/11 |
| latent_uncertainty_residual_outcome_offset | 134 | 51.9380 | 0.985903 | 0.587062 | 0.050388 | 12/31 |
| latent_uncertainty_residual_outcome_offset_market25 | 140 | 54.2636 | 0.960719 | 0.569924 | 0.056606 | 9/22 |
| latent_uncertainty_residual_outcome_offset_round94_25 | 145 | 56.2016 | 0.961245 | 0.570349 | 0.047433 | 2/10 |
| latent_uncertainty_residual_joint_offset | 134 | 51.9380 | 0.977942 | 0.582188 | 0.023304 | 9/28 |
| latent_uncertainty_residual_joint_offset_market25 | 138 | 53.4884 | 0.961365 | 0.570256 | 0.069031 | 9/24 |
| latent_uncertainty_residual_joint_offset_round94_25 | 145 | 56.2016 | 0.961633 | 0.570507 | 0.056409 | 2/10 |
| gain_legacy6_ridge0.3 | 140 | 54.2636 | 0.997446 | 0.589775 | 0.061458 | 0/13 |
| gain_legacy6_ridge3.0 | 153 | 59.3023 | 0.963128 | 0.571365 | 0.086385 | 0/0 |
| gain_matched6_ridge0.3 | 139 | 53.8760 | 0.986187 | 0.588130 | 0.064262 | 2/16 |
| gain_matched6_ridge3.0 | 153 | 59.3023 | 0.963128 | 0.571365 | 0.086385 | 0/0 |
| gain_expanded9_ridge0.3 | 141 | 54.6512 | 0.992207 | 0.586940 | 0.061266 | 1/13 |
| gain_expanded9_ridge3.0 | 153 | 59.3023 | 0.963128 | 0.571365 | 0.086385 | 0/0 |
| uniform_spectral_baseline | 138 | 53.4884 | 0.959125 | 0.568641 | 0.089123 | 8/23 |
| uniform_matched6_ridge0.3 | 127 | 49.2248 | 0.996384 | 0.586557 | 0.068265 | 9/35 |
| uniform_matched6_ridge3.0 | 137 | 53.1008 | 0.961783 | 0.570594 | 0.086622 | 8/24 |
| uniform_expanded9_ridge0.3 | 130 | 50.3876 | 0.989193 | 0.583567 | 0.070736 | 10/33 |
| uniform_expanded9_ridge3.0 | 137 | 53.1008 | 0.959815 | 0.569158 | 0.089851 | 8/24 |
| three_state_matched6_ridge0.3 | 125 | 48.4496 | 1.003533 | 0.591571 | 0.071479 | 8/36 |
| three_state_matched6_ridge3.0 | 136 | 52.7132 | 0.962707 | 0.571233 | 0.087418 | 8/25 |
| three_state_expanded9_ridge0.3 | 129 | 50.0000 | 0.996939 | 0.587212 | 0.065377 | 10/34 |
| three_state_expanded9_ridge3.0 | 135 | 52.3256 | 0.962120 | 0.571177 | 0.087771 | 8/26 |
| exposure138_compact_ridge0.3 | 127 | 49.2248 | 1.011778 | 0.605576 | 0.046519 | 10/36 |
| exposure138_compact_ridge0.3_market25 | 137 | 53.1008 | 0.965595 | 0.572329 | 0.087049 | 7/23 |
| exposure138_compact_ridge0.3_round94_25 | 148 | 57.3643 | 0.969328 | 0.575462 | 0.083411 | 2/7 |
| exposure138_compact_ridge3.0 | 143 | 55.4264 | 1.008386 | 0.602340 | 0.097364 | 10/20 |
| exposure138_compact_ridge3.0_market25 | 143 | 55.4264 | 0.967145 | 0.573380 | 0.096472 | 10/20 |
| exposure138_compact_ridge3.0_round94_25 | 146 | 56.5891 | 0.969431 | 0.575354 | 0.076586 | 2/9 |
| exposure138_expanded_ridge0.3 | 122 | 47.2868 | 1.007128 | 0.603309 | 0.090342 | 12/43 |
| exposure138_expanded_ridge0.3_market25 | 140 | 54.2636 | 0.955970 | 0.567091 | 0.060490 | 9/22 |
| exposure138_expanded_ridge0.3_round94_25 | 141 | 54.6512 | 0.960531 | 0.571182 | 0.044389 | 3/15 |
| exposure138_expanded_ridge3.0 | 141 | 54.6512 | 0.996842 | 0.594820 | 0.077868 | 13/25 |
| exposure138_expanded_ridge3.0_market25 | 140 | 54.2636 | 0.963863 | 0.571475 | 0.094106 | 10/23 |
| exposure138_expanded_ridge3.0_round94_25 | 147 | 56.9767 | 0.966543 | 0.573850 | 0.064090 | 3/9 |
| market_exposure139_compact_ridge0.3 | 129 | 50.0000 | 1.001485 | 0.595929 | 0.073504 | 11/35 |
| market_exposure139_compact_ridge0.3_market25 | 135 | 52.3256 | 0.962031 | 0.570231 | 0.086978 | 7/25 |
| market_exposure139_compact_ridge0.3_round94_25 | 148 | 57.3643 | 0.965133 | 0.572596 | 0.051214 | 3/8 |
| market_exposure139_compact_ridge3.0 | 135 | 52.3256 | 0.970087 | 0.576005 | 0.050430 | 6/24 |
| market_exposure139_compact_ridge3.0_market25 | 138 | 53.4884 | 0.961343 | 0.569971 | 0.082295 | 9/24 |
| market_exposure139_compact_ridge3.0_round94_25 | 146 | 56.5891 | 0.961699 | 0.570407 | 0.052114 | 2/9 |
| market_exposure139_expanded_ridge0.3 | 129 | 50.0000 | 1.005816 | 0.598515 | 0.094054 | 10/34 |
| market_exposure139_expanded_ridge0.3_market25 | 146 | 56.5891 | 0.953242 | 0.565689 | 0.046768 | 13/20 |
| market_exposure139_expanded_ridge0.3_round94_25 | 143 | 55.4264 | 0.957129 | 0.568737 | 0.041231 | 5/15 |
| market_exposure139_expanded_ridge3.0 | 139 | 53.8760 | 0.965215 | 0.573679 | 0.025781 | 9/23 |
| market_exposure139_expanded_ridge3.0_market25 | 140 | 54.2636 | 0.959089 | 0.568743 | 0.081176 | 10/23 |
| market_exposure139_expanded_ridge3.0_round94_25 | 146 | 56.5891 | 0.959922 | 0.569570 | 0.059053 | 2/9 |

| ridge | 融合 | 新增/丢失（对紧凑） | 净增 | NLL变化 | Brier变化 |
|---|---|---:|---:|---:|---:|
| 0.3 | pure | 24/24 | 0 | 0.004331 | 0.002586 |
| 0.3 | _market25 | 11/0 | 11 | -0.008789 | -0.004542 |
| 0.3 | _round94_25 | 6/11 | -5 | -0.008004 | -0.003859 |
| 3.0 | pure | 10/6 | 4 | -0.004872 | -0.002326 |
| 3.0 | _market25 | 2/0 | 2 | -0.002254 | -0.001228 |
| 3.0 | _round94_25 | 1/1 | 0 | -0.001777 | -0.000837 |

| 联赛 | 新方案 | 分母 | 命中 | NLL | Brier |
|---|---|---:|---:|---:|---:|
| bundesliga | market_exposure139_compact_ridge0.3 | 36 | 17 | 1.106254 | 0.656965 |
| bundesliga | market_exposure139_compact_ridge0.3_market25 | 36 | 19 | 1.038097 | 0.623064 |
| bundesliga | market_exposure139_compact_ridge0.3_round94_25 | 36 | 20 | 1.032573 | 0.619750 |
| bundesliga | market_exposure139_compact_ridge3.0 | 36 | 19 | 1.057889 | 0.636009 |
| bundesliga | market_exposure139_compact_ridge3.0_market25 | 36 | 21 | 1.035668 | 0.623874 |
| bundesliga | market_exposure139_compact_ridge3.0_round94_25 | 36 | 21 | 1.027211 | 0.618710 |
| bundesliga | market_exposure139_expanded_ridge0.3 | 36 | 20 | 1.026940 | 0.603736 |
| bundesliga | market_exposure139_expanded_ridge0.3_market25 | 36 | 21 | 1.012293 | 0.607091 |
| bundesliga | market_exposure139_expanded_ridge0.3_round94_25 | 36 | 20 | 1.005346 | 0.603335 |
| bundesliga | market_exposure139_expanded_ridge3.0 | 36 | 19 | 1.041514 | 0.625496 |
| bundesliga | market_exposure139_expanded_ridge3.0_market25 | 36 | 21 | 1.030684 | 0.620671 |
| bundesliga | market_exposure139_expanded_ridge3.0_round94_25 | 36 | 21 | 1.022501 | 0.615727 |
| la_liga | market_exposure139_compact_ridge0.3 | 69 | 38 | 0.944527 | 0.561790 |
| la_liga | market_exposure139_compact_ridge0.3_market25 | 69 | 36 | 0.930009 | 0.551914 |
| la_liga | market_exposure139_compact_ridge0.3_round94_25 | 69 | 41 | 0.942441 | 0.558520 |
| la_liga | market_exposure139_compact_ridge3.0 | 69 | 36 | 0.937158 | 0.557121 |
| la_liga | market_exposure139_compact_ridge3.0_market25 | 69 | 36 | 0.935130 | 0.554775 |
| la_liga | market_exposure139_compact_ridge3.0_round94_25 | 69 | 41 | 0.944566 | 0.559670 |
| la_liga | market_exposure139_expanded_ridge0.3 | 69 | 38 | 0.927192 | 0.564751 |
| la_liga | market_exposure139_expanded_ridge0.3_market25 | 69 | 39 | 0.917975 | 0.546761 |
| la_liga | market_exposure139_expanded_ridge0.3_round94_25 | 69 | 40 | 0.931535 | 0.554215 |
| la_liga | market_exposure139_expanded_ridge3.0 | 69 | 39 | 0.925318 | 0.553244 |
| la_liga | market_exposure139_expanded_ridge3.0_market25 | 69 | 37 | 0.931288 | 0.553082 |
| la_liga | market_exposure139_expanded_ridge3.0_round94_25 | 69 | 41 | 0.941396 | 0.558487 |
| ligue_1 | market_exposure139_compact_ridge0.3 | 43 | 25 | 0.971855 | 0.572131 |
| ligue_1 | market_exposure139_compact_ridge0.3_market25 | 43 | 24 | 0.909013 | 0.531678 |
| ligue_1 | market_exposure139_compact_ridge0.3_round94_25 | 43 | 26 | 0.927490 | 0.540167 |
| ligue_1 | market_exposure139_compact_ridge3.0 | 43 | 24 | 0.908231 | 0.533605 |
| ligue_1 | market_exposure139_compact_ridge3.0_market25 | 43 | 25 | 0.900879 | 0.526869 |
| ligue_1 | market_exposure139_compact_ridge3.0_round94_25 | 43 | 26 | 0.916196 | 0.533330 |
| ligue_1 | market_exposure139_expanded_ridge0.3 | 43 | 21 | 1.012436 | 0.586198 |
| ligue_1 | market_exposure139_expanded_ridge0.3_market25 | 43 | 26 | 0.903206 | 0.527703 |
| ligue_1 | market_exposure139_expanded_ridge0.3_round94_25 | 43 | 26 | 0.923656 | 0.537533 |
| ligue_1 | market_exposure139_expanded_ridge3.0 | 43 | 23 | 0.910190 | 0.533867 |
| ligue_1 | market_exposure139_expanded_ridge3.0_market25 | 43 | 25 | 0.899955 | 0.526083 |
| ligue_1 | market_exposure139_expanded_ridge3.0_round94_25 | 43 | 25 | 0.915897 | 0.532923 |
| premier_league | market_exposure139_compact_ridge0.3 | 50 | 16 | 1.123524 | 0.683141 |
| premier_league | market_exposure139_compact_ridge0.3_market25 | 50 | 22 | 1.044610 | 0.629401 |
| premier_league | market_exposure139_compact_ridge0.3_round94_25 | 50 | 27 | 1.044924 | 0.631378 |
| premier_league | market_exposure139_compact_ridge3.0 | 50 | 22 | 1.055071 | 0.636139 |
| premier_league | market_exposure139_compact_ridge3.0_market25 | 50 | 22 | 1.032337 | 0.621430 |
| premier_league | market_exposure139_compact_ridge3.0_round94_25 | 50 | 24 | 1.032812 | 0.623316 |
| premier_league | market_exposure139_expanded_ridge0.3 | 50 | 18 | 1.140052 | 0.694416 |
| premier_league | market_exposure139_expanded_ridge0.3_market25 | 50 | 23 | 1.040058 | 0.628112 |
| premier_league | market_exposure139_expanded_ridge0.3_round94_25 | 50 | 23 | 1.039200 | 0.630219 |
| premier_league | market_exposure139_expanded_ridge3.0 | 50 | 23 | 1.057821 | 0.638341 |
| premier_league | market_exposure139_expanded_ridge3.0_market25 | 50 | 22 | 1.032239 | 0.621611 |
| premier_league | market_exposure139_expanded_ridge3.0_round94_25 | 50 | 24 | 1.032414 | 0.623605 |
| serie_a | market_exposure139_compact_ridge0.3 | 60 | 33 | 0.923660 | 0.542946 |
| serie_a | market_exposure139_compact_ridge0.3_market25 | 60 | 34 | 0.922397 | 0.537919 |
| serie_a | market_exposure139_compact_ridge0.3_round94_25 | 60 | 34 | 0.911250 | 0.534745 |
| serie_a | market_exposure139_compact_ridge3.0 | 60 | 34 | 0.928786 | 0.541993 |
| serie_a | market_exposure139_compact_ridge3.0_market25 | 60 | 34 | 0.931065 | 0.543110 |
| serie_a | market_exposure139_compact_ridge3.0_round94_25 | 60 | 34 | 0.915443 | 0.536255 |
| serie_a | market_exposure139_expanded_ridge0.3 | 60 | 32 | 0.966952 | 0.563119 |
| serie_a | market_exposure139_expanded_ridge0.3_market25 | 60 | 37 | 0.921879 | 0.537818 |
| serie_a | market_exposure139_expanded_ridge0.3_round94_25 | 60 | 34 | 0.913231 | 0.535807 |
| serie_a | market_exposure139_expanded_ridge3.0 | 60 | 35 | 0.927579 | 0.540735 |
| serie_a | market_exposure139_expanded_ridge3.0_market25 | 60 | 35 | 0.929525 | 0.542113 |
| serie_a | market_exposure139_expanded_ridge3.0_round94_25 | 60 | 35 | 0.914822 | 0.535856 |

新增最高market_exposure139_compact_ridge0.3_round94_25混淆矩阵[[99, 0, 19], [38, 5, 20], [32, 1, 44]]；整日bootstrap95%描述区间50.9959%至63.5221%。
88折×4完整重拟合；独立数值梯度坐标96096，最大误差3.58e-11，标量梯度最大误差1.39e-16。目标污染352组，零系数还原market1032条。
队列已多次查看，多轮搜索未校正，没有未触碰留出集。历史事后重抓市场仅作研究，不冒称线上赛前冻结可用证据。第94轮仅作固定目标融合，不冒称同质旧季OOF。不拼接联赛赢家、不自动激活生产。
