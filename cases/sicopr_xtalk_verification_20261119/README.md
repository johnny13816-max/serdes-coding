# SiCoPR Akinwale 有 crosstalk：single-run 比較

## 結果

2026-11-19 在本機專案 `.venv` 執行 `178A/config.xlsx` 的 `single_run`、
`target=all_enabled`；32 個 phase 全部掃描，六條 channel 均載入，DFE 與 MLSD
計算完成。右側 reference 是 SiCoPR 公開的 with-crosstalk CSV，並非本次重跑
SiCoPR 的結果。

| 項目 | 本工具 | SiCoPR reference | 本工具 − SiCoPR |
| --- | ---: | ---: | ---: |
| Final COM (dB) | 2.895898684873275 | 2.8958986848732575 | +1.73e-14 |
| DFE COM (dB) | 1.5247607834260184 | 1.5247607834259944 | +2.40e-14 |
| MLSD delta COM (dB) | 1.3711379014472564 | 1.371137901447263 | −6.66e-15 |
| FOM (dB) | 12.094227852397665 | 12.094255868167654 | −2.80e-5 |
| DFE tap | 0.8420100592512799 | 0.8420108271485084 | −7.68e-7 |

本工具 FOM 由 `10*log10(As²/MSE)` 計算，`As=0.31666666666666665`、
`MSE=0.006191300963670364`。Final COM、DFE COM、delta COM 在浮點精度等級
一致；FOM 與 DFE tap 接近但非完全相同。以上不代表所有中間量或其他 case 對齊。
本工具 phase `pos=5`、cursor `ts=38149`；SiCoPR `itick=-6` 使用不同定義，
不直接將數字相減。

## 執行條件與檔案

- 通道：1 victim、3 FEXT、2 NEXT；六條 S4P 的 SHA-256 均符合 reference 清單。
- SiCoPR Case1 workbook SHA-256：`47d3fafde9bfbc585372fe13ec3b39b9ae3eb8ea211ab603159cff77dacd38e0`。
- 67 GHz 邊界、port order `0,2,1,3`、TX FFE `[0,0,1,0]`、CTLE `-20/-2 dB`。
- `sicopr_reference_v1`、PMF convolution `linear`；關閉五個外層 search axes，
  保留 workbook 固定候選值。未執行完整 search。
- 執行時間約 81.9 秒；工作樹含未提交變更，HEAD `2477d0b0d427332d08466fb821c74844a565bdeb`，
  故結果不應當成乾淨 HEAD 的重現證據。
- 本工具輸出：`178A/results/single_run/status_summary.txt`、`config_summary.txt`、
  `plot_manifest.json` 與 `plots/`（53 張）。
- Reference：`reference_data/COM_channel_data/CR/akinwale_3dj_02_2311/reference_results/sicopr/expected_sicopr_with_crosstalk.csv`；
  來源與 4p16p0／Octave 邊界見同目錄 `EXPECTED.md`。

此案例不使用、不修改無 crosstalk 的練習 case。
