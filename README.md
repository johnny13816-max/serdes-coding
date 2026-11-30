# SerDes Coding

Python SerDes／IEEE COM 建模與模擬專案。現階段以 178A 的 case 設定、single run、
search 和結果分析為主要工作；專案亦包含 93A，兩個版本的設定與能力不可直接等同。

移交公司時先讀[公司端 agent 交接入口](docs/operations/company_agent_handoff.md)：
目前工作樹含未提交修改，不能只複製 Git HEAD 就假設取得所有程式、case 與資料。

## 如何使用

在專案根目錄使用專案專屬 `.venv`；Python 版本需求見 `pyproject.toml`。換機後應
重新建立環境，並確認 workbook、channel 檔案與輸出目錄存在。外部資料的取得和
攜帶需遵守來源授權及公司規範。

1. **設定 case**：在 Windows 執行 `scripts/run_config_conversion_gui.bat`，載入
   Ad Hoc workbook 或開啟既有 project config，檢查 mapping、channel、搜尋與方法設定，
   再儲存至 `cases/<case_id>/<version>/config.xlsx`。操作見 [GUI 指南](docs/operations/config_gui.md)。
2. **執行模擬**：GUI 可執行已儲存的 178A single run；search 仍使用獨立流程。
   178A 手動 entry 位於 `src/serdes_coding/models/com_model_178A.py`；使用前須設定有效的
   `CASE_ID` 和 `RUN_MODE`。執行 single run／search 的方式與限制見
   [手動執行](docs/operations/manual_execution.md)與[搜尋操作](docs/operations/search_execution.md)。
3. **查看結果**：手動 entry 輸出至 `cases/<case_id>/<version>/results/<run_name>/`，
   包含設定／狀態摘要及適用的 report 圖。一般畫圖也可獨立使用
   `serdes_coding.plotting`，見 [plotting 指南](docs/operations/plotting_guide.md)。

### 從 Python 執行 178A single run

以下例子直接執行已設定好的 case；將路徑換成自己的 project config。它只取得
`status`，不會自動輸出 report 或圖片。

```python
from serdes_coding.io.com_excel_io_178A import excel_to_config_178A
from serdes_coding.models.com_model_178A import COM

cfg = excel_to_config_178A('cases/<case_id>/178A/config.xlsx', run_mode='single_run')
status = COM(cfg).run(progress=True)
print(status.final_COM)
```

`single_run` 使用固定候選值；search 使用 workbook 的搜尋範圍及獨立的 sweep／final
設定。設定匯出成功不等於模型結果已驗證。

## 資料流程

```text
外部 Ad Hoc workbook → project config → 版本 adapter → runtime COMConfig
                              ↑                            ↓
                         GUI / channel                COM / search
                                                           ↓
                                                    status → report / plots
```

178A runtime 包含 physical fields、`cfg.src`、`cfg.alg`、`cfg.num`、`cfg.srch`、
`cfg.exe`。GUI 的 `Aligned to SiCoPR` 是 project-to-runtime 的 preset，並非新增的
runtime field；實際值應以 adapter 解析結果為準。

## 程式與資料夾

```text
serdes-coding/
├─ src/serdes_coding/
│  ├─ interfaces/   GUI 與使用者互動
│  ├─ io/           外部資料、project config 與 runtime config 轉換
│  ├─ models/       COM 模型、config/status 與各 stage
│  ├─ search/       候選值搜尋、分組與結果整理
│  ├─ plotting/     通用 array-level 繪圖
│  ├─ reporting/    COM report 與組圖
│  └─ utilities/    通用數值與 S-parameter 功能
├─ cases/           模板、各 case 的設定與模擬結果
├─ reference_data/  外部 workbook、channel 與來源資訊
├─ scripts/         GUI 啟動與執行／驗證腳本
├─ tests/           自動化測試
├─ docs/            操作、模型、架構、驗證與交接文件
├─ compatibility/   舊版 Python 的獨立 utility exports
└─ .github/         CI 與 search workflows
```

## 文件地圖

| 需求 | 文件 |
| --- | --- |
| 移交公司、現況與後續方向 | [公司端 agent 交接入口](docs/operations/company_agent_handoff.md) |
| 操作 GUI、執行模擬或畫圖 | [GUI](docs/operations/config_gui.md) · [手動執行](docs/operations/manual_execution.md) · [search](docs/operations/search_execution.md) · [plotting](docs/operations/plotting_guide.md) |
| 178A 設定、模型流程與分支 | [config tree](docs/models/178A/config_tree.md) · [模型文件](docs/models/178A/README.md) · [branch registry](docs/models/178A/branch_behavior_registry.md) |
| 專案分層與模組邊界 | [software layers](docs/architecture/software_layers.md) · [configuration architecture](docs/architecture/configuration_architecture.md) |
| 驗證方法與證據 | [驗證索引](docs/validation/README.md)；[有 crosstalk 的 single-run 比較](cases/sicopr_xtalk_verification_20261119/README.md)為本機 case，移轉前須確認已納入交付 |
| 文件總覽、狀態與未決想法 | [文件索引](docs/README.md) · [文件登錄表](docs/document_registry.md) · [future ideas](docs/planning/future_ideas.md) |

`docs/planning/` 中的草案與歷史紀錄不一定反映現行實作；修改程式前請依
`AGENTS.md` 和相關版本文件核對現況。現有驗證只支持其所記錄的條件，不代表
IEEE 官方合規或所有案例均與 reference 等價。
