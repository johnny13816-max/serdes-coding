# 公司端 agent 交接入口

> 快照：2026-11-30。此頁是導覽與現況摘要，不取代程式、版本專屬技術文件或公司規範。

## 目的與目前狀態

這是 Python SerDes／COM modeling 專案。近期目標是將現有平台移至公司環境，
由使用者與公司端 agent 繼續操作、驗證及擴充；目前以 IEEE 802.3 178A 流程
為主要工作範圍。專案也有 93A，但不要假設兩個版本的設定或能力完全相同。

178A 已有 Ad Hoc workbook 轉換、project config GUI、single run／search、
COM status／report 及通用 plotting。GUI 與 project/runtime config 已進行一輪
對齊與測試；使用者已透過 GUI 操作無 crosstalk 的 178A single run，
但這不代表其他案例、搜尋模式或整個平台已全面驗證。

## 接手先做什麼

1. 先和使用者確認公司規範、允許匯入的程式／公開資料／結果，以及交付版本。
   以交付 commit 為準，並確認外部輸入與結果是否實際提供；不要自行還原、
   刪除或覆蓋使用者的既有變更。
2. 在新環境建立並驗證專案專用 `.venv`，再依 `pyproject.toml` 安裝套件。
   Python 需求為 `>=3.11`；原機驗證使用 Python 3.14、NumPy 2.5.3、
   SciPy 1.18.1、scikit-rf 2.1.0。依賴未完整鎖版，重新安裝不保證數值逐位相同。
3. 核對 workbook、S-parameter 和結果檔是否隨交付實際存在，並修正新環境的
   合法路徑／權限。不要假設 `.venv`、`reference_data` 或 `results` 會隨 Git 自動帶入；
   外部資料需依來源、授權與公司政策處理。`sicopr_no_xtalk_practice` 的通道
   是原機絕對路徑且不納入 Git 交付；`sicopr_akinwale_vendorx_22db` 使用相對路徑。
   相對路徑案例建議從專案根目錄啟動；GUI 批次啟動檔會先切換至根目錄。
   有 crosstalk 驗證案例的 `source_config` 是原機轉換時的來源紀錄，不是需在
   新環境重建的 channel 路徑；重新 mapping 時改選新環境的 Ad Hoc workbook。
   SiCoPR Case1 原始 workbook 內含 802-COM Authors 的 BSD-3-Clause License Notice；
   散布時需遵循並保留其授權聲明。
4. 啟動 `scripts/run_config_conversion_gui.bat`，以可取得的 case 驗證新環境中
   config 到 single run 的操作。不要覆蓋使用者 case；有 crosstalk 的驗證案例
   可供對照。操作順序與限制見 [GUI 指南](config_gui.md)。

## 核心資料流與位置

```text
外部 Ad Hoc workbook → project config workbook → 178A adapter → COMConfig
                           ↑ GUI                         ↓
                      channel / policy              COM → status → report / plots
```

- `src/serdes_coding/io/conversion/`：外部資料解析及 project workbook mapping。
- `src/serdes_coding/io/com_excel_io_178A.py`：project config → runtime config。
- `src/serdes_coding/models/com_178a/config.py`：178A config dataclasses；
  `com_model_178A.py` 與 `com_178a/`：模型及 stage 實作。
- `src/serdes_coding/search/com_search_178A.py`：候選值、搜尋與分組執行。
- `src/serdes_coding/plotting/`：通用 array-level 繪圖；`reporting/`：COM report 組圖。
- `cases/<case_id>/178A/config.xlsx`：case 設定；結果位於該 case 的 `results/`。

Runtime 的 physical fields 加上 `cfg.src`、`cfg.alg`、`cfg.num`、`cfg.srch`、
`cfg.exe` 是目前 178A 的分類。GUI 的三頁分別是 physical mapping、`SRCH & EXE`、
`ALG Branch`；channel 對應 `cfg.src.channel`。`Aligned to SiCoPR` 是轉換層 preset，
不是 `COMConfig` field；受控值在建構 runtime config 前解析。不要加入舊 `cfg.pmf`
相容資料流。詳細設定樹見 [178A config tree](../models/178A/config_tree.md)。

## 可用驗證與操作

- 有 crosstalk：[驗證 case](../../cases/sicopr_xtalk_verification_20261119/README.md)
  使用 1 victim、3 FEXT、2 NEXT 和固定候選，single-run final COM
  `2.895898684873275 dB`；SiCoPR 公開 reference 為 `2.8958986848732575 dB`。
  FOM／DFE tap 有微小差異；這不是完整 search 或全面中間量對齊的證明，
  也不是本次重跑 SiCoPR。其結果來自當時含未提交修改的工作樹。
- 無 crosstalk：使用者以 `sicopr_no_xtalk_practice` 完成 GUI single run，
  final COM 為 `3.547736654609104 dB`；公開 SiCoPR reference 為
  `3.507002840250303 dB`。差異與 RX FFE floating-group 選擇有關：現行
  `spec-defined` 搜尋合法組合，而 SiCoPR `FOM` 逐組貪婪選擇；對齊 preset
  目前不覆寫該選項。在本機同候選 counterfactual 下逐組選擇得到
  `3.5070028402503297 dB`，但那不是 production 分支或全面等價的證明。
  本機原始結果未必隨 Git 交付，使用者另選 `mlsd_trunc_len=128`。
- GUI 啟動／資料來源／匯出見 [config GUI](config_gui.md)；模型手動執行與輸出見
  [manual execution](manual_execution.md)。GUI 可執行已儲存的 178A single run；
  search 不在此按鈕的範圍。目前手動模型 entry 的 `CASE_ID` 是
  程式內控制項，移轉後先核對其值是否指向實際存在的 case。
- 繪圖函式與客製方式見 [plotting guide](plotting_guide.md)；設定使用位置與
  方法選項分別見 [config tree](../models/178A/config_tree.md) 與
  [branch registry](../models/178A/branch_behavior_registry.md)。

## 後續發展與注意事項

- 優先驗證公司環境可重現的輸入、runtime 設定及結果；再處理真正阻礙公司使用
  的問題。GUI 易用性與效能優化可依需要後續處理。
- 公司 channel、TX/RX on-die、CTLE 等可能均以 S-parameter 提供。是否先串接成
  ball-to-ball S4P、以及何時關閉 COM package／filter model，仍是**未決設計**：
  需在公司確認 reference plane、port order、阻抗、頻率範圍及避免重複建模後再決定。
- 目前沒有已承諾的通用 plugin／extension API；早期 company-platform CP 文件是
  提案或歷史評估，不代表已實作。先依實際需求確認既有 seam，再決定擴充方式。
- 現有 config／status 摘要與 search artifacts 可供追溯，但未承諾為可完整重建
  `COMStatus` 的穩定 checkpoint；公司若需要保存／還原，需另外定義格式與驗證。
- 修改 COM 核心公式或數值資料流前，先界定變更、驗證基準與預期影響，並取得
  使用者同意；不得因單一 reference case 接近就宣稱 IEEE 官方合規或全面等價。
- 公司內部模型、設計資料、結果與路徑應留在公司允許的環境；不要未經授權回寫
  公開專案或對外分享。遇到相互衝突的舊文件時，先核對現行程式、版本技術文件與
  實際測試，不依舊的對話快照推測已完成。
