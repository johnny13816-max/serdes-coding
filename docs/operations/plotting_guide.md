# Plotting 使用指南與能力盤點

本文件幫助使用者單獨畫資料，以及理解 COM report 如何組圖。COM report 的輸出與
ownership 仍由 [reporting architecture](../architecture/reporting_architecture.md) 管理。
底層數值不因顯示而變更；使用既有 `Axes` 時，由建立 figure 的 caller 控制 show/save。

## 通用 plotting library

`serdes_coding.plotting` 接收 array，不依賴 COM、LinkSegment 或其他模型；函式回傳
`Axes`，不自動 show、save 或 close。沒有傳 `ax` 時會建立 figure，仍由 caller 管理。
下列函式不預設切掉範圍外資料：可隨時用 `ax.set_xlim(...)` 調整顯示範圍。

| 函式 | 主要輸入與用途 |
|---|---|
| `plot_time_response(time, response)` | 已知時間座標的 IR、SBR、pulse、step 等。 |
| `plot_sampled_response(samples, x=..., style='stem')` | 已知 index／座標的離散 samples；style 為 `stem` 或 `line`。 |
| `plot_response_and_samples(response, phase, per_ui)` | response 與 UI samples 疊圖；可傳既有 `samples` 與 `reference_index`。 |
| `plot_eye(time, traces)` | 已準備的 traces，shape 為 `(trace 數, time 點數)`；不重建波形。 |
| `plot_frequency_response(frequency, response, representation=...)` | 指定 `value`、`magnitude`、`db` 或 `phase`；phase 輸出度數，`unwrap=True` 可展開。 |
| `plot_sparameter(frequency, values, representation=...)` | 已選好的 S-parameter；不推斷 port、reference impedance、IL／RL 定義。 |
| `plot_pmf(x, probability)`、`plot_cdf(x, cumulative_probability)` | 直接畫給定分布；不做正規化，也不自動由 PMF 建立 CDF。 |
| `plot_psd(frequency, psd)` | 直接畫 PSD；frequency 和 PSD 的單位由使用者提供並標註。 |
| `plot_equalizer_taps(ffe, dfe, main_cursor=...)` | FFE／DFE 疊圖；DFE 固定以輸入負值呈現。 |
| `plot_tap_series(series)` | 畫 `(label, index, values)` 多組資料，數值不改號。 |
| `plot_matrix(values)` | 二維 matrix；預設顯示 colorbar，可用 `colorbar=False` 關閉。 |

頻率與時間座標一律按輸入數值繪製，**不自動換單位**。除 response／samples 與
equalizer 的專用圖，其餘 array-level 函式主要負責繪圖；標題、座標名稱、圖例與
單位可由 caller 按資料意義設定。例如：

```python
import matplotlib.pyplot as plt
from serdes_coding.plotting import plot_frequency_response, plot_psd

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 7))
plot_frequency_response(freq_hz / 1e9, transfer, representation='db', ax=ax1)
ax1.set(xlabel='Frequency (GHz)', ylabel='Magnitude (dB)', xlim=(1, 40))
plot_psd(freq_hz / 1e9, psd_values, ax=ax2)
ax2.set(xlabel='Frequency (GHz)', ylabel='PSD (V²/Hz)')  # 單位須符合輸入資料
fig.tight_layout()
plt.show()
```

這些 array-level 函式不同於既有 utility 方法的 `xlim`：部分 utility 仍保留原本
篩選資料的行為。`SparamModel.plot_smith()`／`plot_all()` 暫時維持 scikit-rf 介面，
未納入上述通用 Axes 行為。

## 目前入口

| 資料／圖 | 目前入口 | 備註 |
|---|---|---|
| `LinkSegment` TF、IR、SR、SBR、eye | `LinkSegment.plot_tf/plot_ir/plot_sr/plot_sbr/plot_eye` | 方法與資料同屬 utility；依各方法 docstring 確認 Axes、時間原點與正規化。 |
| `SampledResponse` TF、IR | `SampledResponse.plot_tf/plot_ir` | `plot_ir` 可接收 Axes、指定 `reference_index` 及 `line`／`stem`。 |
| S-parameter | `SparamModel.plot_IL/plot_RL/plot_phase/plot_sdd/plot_smith/plot_ir/plot_sbr` | 輸入 representation、reference impedance 與 port order 仍依 SparamModel contract。 |
| PMF／CDF | `Pmf1D.plot` | 操作既有 PMF；不因繪圖重建 COM 結果。 |
| PSD | `ContinuousPSD.plot`、`SampledPSD.plot` | 使用各物件既有頻率軸與單位。 |
| 路徑總覽、DTE、impairment、PMF 等 COM 組圖 | `COMReport`／`COMReport178A`，共用 renderer 位於 `reporting/com_report_common.py` | 使用已完成的 config/status；報表不重新計算 COM。 |
| Pulse + sampled response | `plot_ct_pulse_and_samples` | 共用報表組圖；下例示範用既有 Axes 自行調整。 |

`plot_sampled_ir_values(ax, values, x=..., style=...)` 是僅繪製資料的底層 helper，
不建立、顯示或儲存 figure。通用 response 疊圖與 tap 疊圖位於 `serdes_coding.plotting`，
不依賴 COM；report 負責提供資料和加上報表註記。`LinkSegment`、`SampledResponse`、PMF、PSD 和 SparamModel
的一般 plot methods 接收外部 `ax` 時不自動 show／close；明確指定 `save_path` 可
存檔但不關閉外部 figure。`plot_smith`／`plot_all` 委派 scikit-rf，figure 行為依
該工具，不假設符合此介面；`plot_all` 使用 pyplot 的目前 figure。

注意 `xlim` 的輸入與圖上單位可能不同：`LinkSegment.plot_tf` 和
`SparamModel.plot_IL` 的 `xlim` 用 Hz，圖上顯示 GHz；`ContinuousPSD.plot`
也接收 Hz、顯示 GHz。`SampledPSD.plot(x_axis='CT')` 的輸入與顯示均為 Hz，
`x_axis='DT'` 均為 rad/sample。部分 utility 以 `xlim` 篩選要畫的資料；例如
`LinkSegment.plot_tf` 即使未指定也只繪預設頻帶。先指定涵蓋所需資料的範圍，再依
圖上單位呼叫 `ax.set_xlim()`；放大超過已繪範圍不會補回未繪資料。

## 以指定取樣點對齊 SBR

也可以直接使用通用 plotting，無須準備 `LinkSegment` 或 COM config：

```python
import matplotlib.pyplot as plt
from serdes_coding.plotting import plot_response_and_samples, plot_equalizer_taps

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8))
plot_response_and_samples(sbr, phase, per_ui, ax=ax1)
ax1.set_xlim(-3, 12)
plot_equalizer_taps(ffe, dfe, main_cursor=ffe_main_index, ax=ax2)
ax2.set_xlim(-5, 20)
fig.tight_layout()
plt.show()  # 也可由 caller 使用 fig.savefig(...)
```

`phase` 是原始 response 的 sample offset，介於 0 和 `per_ui - 1`；預設以取樣後最大
絕對值的位置作為 0 UI。若已知 cursor 的原始 array index，傳入 `reference_index`；
若已有實際 samples，可用 `samples` 傳入（其位置仍依 `phase + n * per_ui`）。
資料不必是 SBR，但 response 與 samples 的物理意義及振幅單位須由使用者確認。

`main_cursor` 是 FFE vector 的零起始 index；DFE 第一個 tap 畫在 +1，且固定畫出
輸入值的負數（請傳入尚未反號的 DFE）。兩個函式都不修改輸入，也不自動 show、
save 或 close；未傳 `ax` 時會建立 figure，並回傳其 Axes，仍由 caller 控制顯示。

`LinkSegment.plot_sbr(x_origin='index', reference_index=...)` 以原始 SBR array 的
整數 index 為 0 UI。既有 `start`／`max` 不變；`index` 模式需提供有效 index。
以下 `segment`、`phase` 已由使用者準備：

```python
import matplotlib.pyplot as plt
import numpy as np

per_ui = segment.cfg.per_ui
sbr = segment.sbr
sampled = sbr[phase::per_ui]
selected_ts = phase + int(np.argmax(np.abs(sampled))) * per_ui
sample_x_ui = (np.arange(len(sampled)) * per_ui + phase - selected_ts) / per_ui

fig, ax = plt.subplots(figsize=(12, 5))
segment.plot_sbr(ax=ax, x_origin='index', reference_index=selected_ts, label='SBR')
ax.stem(sample_x_ui, sampled, linefmt='C1-', markerfmt='C1o', basefmt=' ', label='samples')
ax.set_xlim(-3, 12)
ax.legend()
fig.tight_layout()
plt.show()
```

這個例子以取樣後最大絕對值作對齊；若已知要比較的 sampling time，應使用該
index。`sampled` 必須與 `segment.sbr` 取自同一條資料、使用相同振幅尺度。
此功能不會改變 SBR 本身，也不代表 `pulse.ir` 與 `segment.sbr` 是同一個 array。

## 上層繪圖盤點（2026-11-18）

| 上層圖／renderer | 底層或組圖現況 | 後續處置 |
|---|---|---|
| `plot_sparam_sdd`、`plot_sparam_il` | 委派 `SparamModel.plot_sdd/plot_IL`；上層加註記與輸出 | 保留分工；底層使用 caller Axes 時不自動關閉。 |
| `plot_link_tf`、`plot_link_ir`、`plot_link_sr` | 委派 `LinkSegment.plot_tf/plot_ir/plot_sr` | 保留分工；軸與 reference plane 不自行改變。 |
| `plot_path_pulse_overview`、`plot_path_sbr_overview` | 上層逐 path 作對齊與繪線；SBR 分別正規化 | 保留上層組圖：其對齊、零值與逐 path 正規化是報表專屬行為。 |
| `plot_path_il_overview`、`plot_path_h21_overview` | 委派 path 各自的 SparamModel／LinkSegment method，並處理共同顯示 | 保留組圖與上層共同刻度。 |
| `plot_ct_pulse_and_samples`、`plot_discrete_sequence` | 前者委派通用 response 疊圖；後者使用 sampled helper | 報表負責取資料與註記；保留原報表預設。 |
| `plot_equalizer_coefficients`、`plot_impairment_bars` | tap series 委派通用繪圖；impairment 仍由上層組圖 | 178A 的 FFE/DFE 疊圖呼叫 `plot_equalizer_taps`，DFE 在該函式內反號。 |
| `plot_pmf_component`、`plot_pmf_components`、`plot_combined_pmf_cdf` | 委派 `Pmf1D.plot`；上層加組圖、結果標記與註記 | 保留分工；不重新計算 model quantities。 |
| 178A phase MSE、unlimited taps、matrices、XT group、MLSD/search | 版本 reporter 中的 status-specific 組圖 | 保留上層：輸入是不同階段的結果，並非單一 utility 的自有資料。 |
| 93A equalizer／FOM search 及其他 stage 組圖 | `COMReport` 及共用 renderer | 保留 93A 專屬結果與既有圖形；不把語義不同的曲線強行合併。 |

## 範例：pulse 與 selected samples

下例假設 `pulse_ir` 是每 UI `per_ui` 點的**原始 pulse IR array**，`phase` 是
`0 <= phase < per_ui` 的 sample offset。它不是自動將 `LinkSegment.sbr` 和
`LinkSegment.ir` 視為相同量；請傳入實際想畫的資料。

```python
from types import SimpleNamespace
import matplotlib.pyplot as plt
import numpy as np
from serdes_coding.reporting.com_report_common import plot_ct_pulse_and_samples

# pulse_ir、phase、per_ui、symbol_rate_hz、frequency_step_hz 由使用者提供
sampled = np.asarray(pulse_ir)[phase::per_ui]
cursor = phase + int(np.argmax(np.abs(sampled))) * per_ui
cfg = SimpleNamespace(link=SimpleNamespace(
    per_ui=per_ui, fb=symbol_rate_hz, df=frequency_step_hz,
))

fig, ax = plt.subplots(figsize=(12, 5))
plot_ct_pulse_and_samples(
    cfg, pulse_ir, sampled, selected_pos=phase, selected_ts=cursor,
    root='', ax=ax, xlim_ui=(-3, 12),
)
# 可直接用 Matplotlib 修改這張圖，不需要先存檔。
ax.set_title('My pulse and sampled response')
fig.tight_layout()
plt.show()
# 或使用 fig.savefig('my_plot.png', dpi=150)；注意同名檔案會覆寫。
```

`selected_ts` 是原始 array 的絕對 sample index，決定 0 UI；`phase` 則是每 UI
取樣 offset。用最大絕對 sample 當 cursor 只是此例的選擇，已知 cursor 時應直接
使用自己的 index。`cfg.link.fb`、`cfg.link.df` 在此用於圖上註記；`per_ui`
用於 x 軸與樣本位置。`root` 非空且未提供 `ax` 時維持原本報表自動存檔流程；
提供 `ax` 時 `root` 必須為空，由 caller 決定是否顯示或存檔。

## 後續擴充原則

- 新增圖時先看資料是否屬於單一 utility；多項結果的組圖留在 reporter，並維持既有
  輸出路徑、預設尺度、對齊及資料語義。
- 可依實際使用需求增加範例，不以搬動每個 plotting body 為目標。
