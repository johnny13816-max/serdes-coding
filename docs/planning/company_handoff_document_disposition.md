# 公司交接文件收斂：文件處置紀錄

狀態：**使用者核准，已刪除**。此清單只涉及文件，不涉及程式、case、模型或結果。
2026-11-17 的 [Boundary B 紀錄](document_disposition_manifest.md) 是已執行的舊清單，
不代表本清單已獲核准。

| 已刪除 | 判斷與保留位置 | 執行紀錄 |
| --- | --- | --- |
| `docs/planning/company_platform_cp1_gap_map.md` | 2026-10-29 的唯讀平台盤點，並非執行結果或現行契約；公司接手所需的主要限制與後續方向保留於 [公司交接](../operations/company_agent_handoff.md)，歷史目標與暫停狀態保留於 [rebaseline](v1_0_rebaseline.md)。尚未建立的 extension interface 不因刪除而視為已實作。 | 使用者核准後刪除；刪除前核對下方雜湊，並移除 registry entry。舊 Boundary B 紀錄中的純文字路徑保留為當時歷史事實。 |

核對時 SHA-256：`C680FD01E4EE3C2330841736226FB92AD609E4E8C9A8BBF572897C80AD5E5715`。

其他已登錄的 paused contracts 暫不刪除；仍含尚未恢復的範圍或待決內容。
歷史 branch／數值 contract 和 validation records 暫保留，用於追溯受保護的設計決策、
驗證條件與結果；`comconfig_domain_migration.md` 仍有現行 config tree 的明確引用。
`contract_migration_inventory.md` 含尚未完成分流的內容，不在這次刪除清單。
