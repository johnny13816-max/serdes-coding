# Project config GUI

> 178A 頁籤與 SiCoPR 對齊控制已調整，single-run GUI 已接入。SiCoPR 對齊欄位
> 先解析有效值再驗證；原始值仍保留於
> project 與覆蓋紀錄。

## 新手教學：從零建立並執行一個 178A case

這個例子使用 SiCoPR Akinwale 的 **無 crosstalk** channel，從原始 workbook
建立新的 project config，再用 GUI 執行 single run。流程是：

```text
準備輸入 → 啟動 GUI → 載入 mapping → 加入 victim channel
        → 檢查 physical / search / execution / algorithm
        → 確認 effective settings → 儲存 → single run → 查看結果
```

**使用者已依此流程完成一次無 crosstalk GUI single run；其數值比較與已知方法差異
見[公司端交接](company_agent_handoff.md)。** 後續 GUI 版面調整仍需手動確認。
範例檔案是公開 reference，換電腦後需自行準備並遵守資料來源與公司規範。
無 crosstalk 練習與已有的有 crosstalk 驗證案例不同，不會得到相同 COM。

### 0. 準備檔案

以下路徑均以實際的專案根目錄為起點，換電腦時使用新環境的專案位置。

確認以下項目存在：

- 專案的 `.venv` 已建立，且已安裝專案依賴；GUI 啟動器不會自動安裝環境。
- 原始 Ad Hoc workbook：`reference_data\COM_adhoc_config\sicopr\config_com_dj_200G_CAKR_178_PKGA_06_2_2025__Case1.xlsx`。
- Victim channel：`reference_data\COM_channel_data\CR\akinwale_3dj_02_2311\Tx_PCB_4dB_OSFP_22dB_OSFP_4dB_PCB_Rx_TP0_TP5_VendorX_thru1.s4p`。

GUI 的 channel 檔案必須放在本專案的 `reference_data\COM_channel_data` 之下；
選檔只建立路徑參照，不會自動複製檔案。這個練習只加入 victim，不加入 FEXT／NEXT。
若檔案不存在，先確認實際交付資料，不要拿名稱相似的檔案代替。

### 1. 啟動與建立新 case

1. 在檔案總管開啟專案根目錄，進入 `scripts`，雙擊
   `run_config_conversion_gui.bat`。
2. 視窗最上方 `Workflow` 選 **新增 config**。
3. `Case config / Case ID` 輸入一個**尚不存在**的名稱，例如
   `sicopr_no_xtalk_practice`。先確認名稱尚未存在，以免覆蓋之前的練習。
4. `Version` 選 **178A**；`Source note` 可以留空。下方的 project template 由
   程式自動選取，不需手動 browse。
5. 在 `Ad Hoc workbook (reference_data)` 按 **Browse**，選步驟 0 的原始
   workbook；`Parser format` 保持 **Auto-detect exact format**，按 **Load Mapping**。
6. 確認載入資訊出現 workbook 格式，並確認 `TX profile`、`RX profile` 都是
   `PKG_LowR_CLASSA`，`Testcase` 是 `1`。變更這些選項會重新載入相關 mapping，
   所以請在人工修改欄位之前確認。

若載入失敗，先看錯誤視窗中的**完整檔案路徑**是否存在；Ad Hoc workbook 是外部
來源，project template 則是自動選用的專案模板，兩者不是同一個檔案。

### 2. 加入 victim channel

在 `Reference channels` 下方：

1. `Channel kind` 選 `victim`。
2. 按 **Browse…**，選步驟 0 的 `...VendorX_thru1.s4p`。
3. `Port order (0-based)` 輸入 `0,2,1,3`；這是本範例資料的 port order，
   **不是所有 S4P 的通用設定**。
4. `Use channel` 選 `True`，按 **Add channel**。
5. 確認上面的表格**真的出現一列** `victim`，而且 path、port order、use 正確。
   僅填寫下方輸入框不會自動加入表格。

選錯時，選表格中的那一列，修改下方欄位後按 **Update selected**；要移除則按
**Remove selected**。本練習應有且只有一列啟用的 victim，且沒有 FEXT／NEXT。

### 3. 檢查 Ad Hoc → Project mapping

選 **Ad Hoc → Project mapping** 頁籤，再用上方 `欄位狀態` 依序篩選：

| 狀態 | 如何處理 |
| --- | --- |
| `fail` | 必須逐列查明原因並處理，不要為了通過而猜值。點選列可查看下方詳細資訊。 |
| `empty` | 代表未提供值；確認該參數是否可留空及其條件，不代表所有空欄都能忽略。 |
| `success` | 已取得值；仍應檢查重要參數與單位，尤其有轉換或 reduction 的欄位。 |

要修改數值：點選表格列 → 在下方 `Selected project value` 輸入或選取 → 按
**Apply edit**。只在輸入框輸入但未按按鈕，不代表修改已套用。

可能遇到的兩個例子：

- `mlsd_trunc_len` 的來源是 `N_tc`／`trunc`。如果啟用 MLSD 而此列是 `fail`，
  必須先從可信來源確認正確的 truncation 值再填入；**不要自行假設 128 或其他值**。
  若無法確認，先停止並向熟悉該 reference 的人確認。
- `delta_com_an` 是 optional，來源可能為空；若畫面標示 `empty`，不必為了消除
  空白而任意填值。它的 runtime fallback 與 `minimum_com_limit` 是不同概念。

處理完之後，將篩選切回 `全部`。若有其他 fail、來源不支援的功能或不明數值，
先查明；不要只看顏色就假設整個 case 正確。

### 4. 檢查 SRCH & EXE 與 ALG Branch

1. 在 **SRCH & EXE** 確認 `single_run.target`。若目標是比較完整 final COM，
   選 `all_enabled` 並確認 MLSD 確實已啟用、必要輸入已具備；`mse` 或 `dfe`
   只執行較早階段，不應預期一定有完整 MLSD final COM。
2. Single run 用的是 **fixed filter values**，不是 search ranges。本範例要與
   公開固定候選做比較時，確認 `c_m2 = 0`、`c_m1 = -0.02`、`c_1 = 0`、
   `g_DC = -20 dB`、`g_DC2 = -2 dB`；同時確認其餘 fixed inputs 沒被意外修改。
   Search axes／enabled 影響的是 search，不會讓 single run 掃描候選範圍。
3. 要對照 SiCoPR 時，勾選 **Aligned to SiCoPR**；這會使 adapter 套用其具名
   方法設定，並鎖定受控欄位，不是建立新的 runtime config field。
4. 在 **ALG Branch** 查看方法及數值欄位。對照 preset 的 effective 設定應顯示
   `eq_ch_imp_len = truncated`、`num_trunc_ui = 4096`。其他受控值以
   **Effective settings** 的實際解析結果為準，不需要逐個猜測並覆寫。

這些值只用於本公開參考例；未來公司設計應依其模型、reference plane 與資料來源
決定設定，不能直接套用此例後宣稱結果已對齊。

### 5. 最後確認與儲存

1. 往設定表格與詳細資訊的下方捲動，在 **Review effective settings and save**
   區按 **Effective settings**。確認畫面使用目前的 channel 與已套用修改；對照
   `single_run` 的 target、fixed filter values、共用設定，以及 preset 覆蓋後的值。
   這只是預覽，**不會儲存或執行**。
2. 關閉預覽，按 **Export Project Config**。看到 `Export complete` 才代表匯出
   成功。此步產生 `cases\<case_id>\178A\config.xlsx` 與轉換稽核檔，
   **不代表模擬已執行**。
3. 若詢問是否取代既有 config，先停止確認 Case ID；不確定就選不要覆寫。

### 6. 執行 single run 與查看結果

1. 往頁面底部捲動，在 `178A single run (saved config)` 按
   **Run 178A single run**；核對確認視窗中的 config 路徑，再確認執行。
2. 若提示尚有未儲存修改，先 **Apply edit**／**Add channel**／**Update selected**，
   再匯出或儲存。執行使用的是已儲存的 workbook，不是尚未套用的輸入框。
3. 在 Run 區看進度；執行中請等待完成，目前沒有中止按鈕，也不能關閉 GUI。
   出現失敗訊息時保留 log；部分輸出不代表成功。
4. 完成後按 **Open results folder**。每次執行會建立獨立的
   `cases\<case_id>\178A\results\single_run_<時間>_<識別碼>\`，不覆寫舊結果。
   裡面的 `config_input.xlsx` 是本次設定副本，另有 config／status 摘要、plot
   manifest 和 `plots` 圖片；先看 status 摘要中的結果，再查看需要的圖。

SiCoPR 公開的此例無 crosstalk、固定候選 final COM 為 **3.507002840250303 dB**，
可用來檢查量級；但只有 channel、候選值、模型設定與執行目標相同時才適合比較。
這是公開 reference 值。使用者實際 GUI run 的結果與方法差異見
[公司端交接](company_agent_handoff.md)；目前不能宣稱 production 結果與此值一致。
有 crosstalk 的 `2.8959 dB` 屬於另一案例，不應拿來判定此練習。

### 7. 下次開啟已完成的 case

1. 啟動 GUI，`Workflow` 選 **開啟既有 config**。
2. 按 **Browse**，選 `cases\<case_id>\178A\config.xlsx`；確認內容已載入。
3. 修改後按 **Save Project Config**；想用新 Case ID 另存時按 **Save As**。
   儲存前先確認取代提示，不要覆蓋需要保留的設定。
4. 要重新執行時，再按 **Run 178A single run**；結果會放在新的資料夾。

### 遇到問題時先檢查

| 現象 | 先確認 |
| --- | --- |
| `channels sheet must contain exactly one enabled victim row, got 0` | victim 是否已按 **Add channel** 加到表格、`Use channel` 是否為 `True`。 |
| 找不到 workbook 或 channel | 完整路徑及檔案是否存在；channel 是否位於本專案 `reference_data\COM_channel_data`。 |
| 無法匯出 | `fail` 列、數值格式、必要條件與畫面顯示的詳細錯誤；不要任意補值。 |
| 按 Run 說未儲存或找不到 config | 先套用欄位／channel 修改，重新儲存並核對 case 路徑。 |
| 沒有 final COM | 確認 single-run target、MLSD enable、必要參數及 log 是否顯示成功；`mse`／`dfe` 不是完整 final 路徑。 |
| 結果與 reference 不同 | 先核對 victim、port order、固定候選、profile、target 與輸入版本；不要只比較最後一個數字。 |

以下是較詳細的介面與設定說明，供需要時查閱。

Start `scripts/run_config_conversion_gui.bat` at the canonical project. The BAT
uses the project's .venv; launching it does not itself execute a COM model.

## 178A single run

儲存或匯出 178A project config 後，在頁面底部按 **Run 178A single run**。
有尚未儲存的修改時必須先儲存；輸入框中的修改需先按 Apply edit，channel 表單
需先 Add／Update。執行前會確認使用的設定檔。Single run 採用 fixed config 的
固定 filter 值，不使用 search ranges；search 仍由既有獨立流程執行。

執行在獨立程序進行，進度與錯誤顯示在 Run 區。每次建立新的
`results/single_run_<timestamp>_<id>/`，不覆蓋舊結果；`config_input.xlsx` 是
本次輸入副本，另有 config／status 摘要與 report 圖。執行期間不可再次啟動或關閉
視窗；目前沒有中止按鈕。失敗時可開啟已建立的資料夾檢查部分輸出，不能視為完成。

## 建立 178A case 的操作順序

先選 Workflow → 載入 Ad Hoc workbook → 選 TX/RX profile 與 testcase →
處理 mapping `fail`、確認 `empty` → 選 victim/NEXT/FEXT 與 port order →
確認 search range／enabled → 確認 single-run baseline → 用 Effective settings
檢查各執行模式實際採用的 profile 與方法 → Export。匯出成功只代表輸入通過
adapter 驗證，不代表模型或結果已與參考工具全面對齊。

178A GUI 保留三頁：`Ad Hoc → Project mapping`（physical）、`SRCH & EXE`
（搜尋與執行）及 `ALG Branch`（方法與數值控制，以 domain 區分）；channel 位於
上方 `cfg.src.channel` 區。`Aligned to SiCoPR` 是轉換層控制而非 runtime field：
啟用時顯示並鎖定受控值，Effective settings 顯示各模式解析結果。
`project_standard` 的 ADC grid rule 依執行模式解析；該欄 runtime 說明列出各模式的
effective rule，Value 欄仍代表 project 原始值，且該欄在此模式下鎖定。要使用
project 指定的 rule，可在 `Project mode` 選 `custom`；SiCoPR 對齊時則鎖定模式。
`project_standard` 先套用各模式的 rule 才驗證該欄；原始值不被修改，
Effective settings 的 profile 覆蓋紀錄會列出與實際值不同的項目。
Search `keep_top_n`、`group_size`、`top_k` 及各模式 `pos_coarse_stride` 必須
為正整數；小數不會被截斷成另一個 runtime 值。
Physical tap／level／phase 計數和 `num_trunc_ui` 亦必須是整數。

Effective settings 的 single-run 內容與 Run 按鈕一致：使用 fixed config 的固定值；
search 範圍及候選數另外顯示，不會覆蓋 single-run 預覽。畫面會分別提示各模式的
coarse stride／MLSD 條件；儲存不依候選數推斷將執行哪個模式，按 single run 時
才檢查該模式的條件。預覽不執行模型，也不驗證所有 search 候選值。

1. Select **新增 config** in the top Workflow control, enter Case ID and Version,
   and optionally a source note.
   The corresponding version template is selected automatically. Output preview
   is `cases/<case_id>/<version>/config.xlsx`.
2. Browse an original Ad Hoc workbook under reference_data/COM_adhoc_config.
   Exact format detection loads automatically; compatible-only formats require
   explicitly selecting the parser after review. Format identity and source hash
   appear above the mapping view.
3. Confirm TX/RX profiles and choose a testcase if the source offers several.
   Changing a choice reloads all affected mappings. Unsaved edits require a
   discard confirmation before reloading.
4. Add one victim and any needed FEXT/NEXT rows using the channel editor. Select
   a row to update/remove it. Use the labeled Channel kind, Touchstone path, Port order,
   and Use channel fields; Browse selects an S2P or S4P for 178A (S4P for 93A). Confirm the port order for the selected
   dataset. `R_0`, `R_d_tx`, and `R_d_rx` are intrinsic fixed-config mappings;
   runtime derives source/load Gamma from them. No Touchstone files are copied.
   In 178A each row uses its own zero-based port order; the editor default is
   `0,1,2,3`. Fractional values are rejected rather than truncated. 93A retains
   its existing shared-order constraint.
5. Review mapping outcomes: fail needs action, empty is a permitted omission,
   success has an adopted value. Inspect source location and conversion/reduction
   details in the lower panel. A conditional controller such as MLSE is shown on
   its own Condition line and is not presented as the target field's source.
   “Edited” preserves a separate manual-edit marker.
6. Use the three 178A views above to review inputs by runtime owner. Single-run
   fixed values remain distinct from search candidates.
   Search `<parameter>.enabled` controls
   whether its workbook range participates in search. For 178A, **Effective
   settings** resolves the applied draft field edits through the runtime adapter
   for single run, search sweep and search final, showing shared effective
   values, mode-specific differences, and raw-to-effective profile overrides.
   The current channel editor contents
   are included; the preview does not save the workbook or run COM.

   點選設定列後，下方 Selected project value 會對可選的 policy
   顯示下拉清單；數字、自由文字欄位仍可輸入。選擇或輸入後須按 Apply edit。
   外層頁面可用右側捲軸／滑鼠滾輪捲動，參數表與 channel 表仍可各自捲動。
   數值與 search 控制不因出現在 runtime 分頁而成為算法分支。
   勾選 `Aligned to SiCoPR` 後，受控欄位顯示套用值並鎖定；
   實際套用結果仍可用 Effective settings 確認。
7. Export validates the workbook through the versioned runtime and search adapters.
   Confirm replacement if config.xlsx already exists. Correct validation errors
   in the GUI before retrying. This does not start single run or search.

For an existing config, first choose **開啟既有 config** in the top Workflow
control, then Browse for the project `config.xlsx`. Fields load
immediately, with policy/baseline separation and editable channels. Source audit
may be absent; “source not recorded” is not a successful source mapping claim.
Changing Case ID requires Save As. Save As may create a new canonical case folder.

Source-level unsupported-feature errors appear below the mapping table and at
export. A missing target input can be manually supplied; an unsupported source
feature cannot be silently hidden by editing a different target value.

Channel audit identity is stable across create/open/save: victim is `victim[0]`;
FEXT and NEXT rows begin at index 1.

Older 93A workbooks need the four TL coefficients per package path and b_min
added from their source before the strict adapter can accept them. This change
does not migrate or overwrite existing cases automatically.

See [mapping contract](../architecture/adhoc_mapping_contract.md) and the
[complete mapping table](../architecture/adhoc_mapping_fields.md).
