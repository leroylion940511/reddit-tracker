# Reddit Tracker — 專案進度（現為 v2.0 AI 綜合日報）

> 跨 session 的單一狀態真相。每次有實質進展就更新。
> 現行企劃見 `docs/AI_NEWS_COMPANY_PROPOSAL.md`、規格入口見 `docs/v5/README.md`。
> 2026-11-23 以前的「本次變更」段落已搬到 `docs/archive/`（見文末「更早的紀錄」）；正文引用的舊段落請到那裡找。
> 下面各段裡的「➡️ 下一步」是當時寫的，現況一律以本節「下一步」為準。

**Last updated:** 2026-12-27（老師 12/25 複審「修改後同意」：報告重排成五章制，見「本次變更（2026-12-27）」）。前次：2026-12-24（報告定稿前第三輪：附件剩下的建議、截圖、可繳交的 PDF 腳本，見「本次變更（2026-12-24）」）。前次：2026-12-21 夜（指導老師審查回覆：程式兩處重驗修正、刊出聲明、報告修訂版、人工複標表單，見「本次變更（2026-12-21 — 指導老師審查）」）。前次：2026-12-03 19:00（回放頁版別顯示修正＋demo 影片 v2）。前次：2026-11-29 19:50（MAS 深化討論 `MAS_DISCUSSION` 併入 main 並在 production 開啟，11/30 06:00 是第一期，見「本次變更（2026-11-29 晚）」）。前次：2026-11-29 07:20（`claude-auto`：佇列第 15 項 P3-3 第 5 段 `review.py`＋`trace.py`，P3-3 完成，見「本次變更（2026-11-29 早）」）。前次：2026-11-28 21:10（撰稿改 Gemini 3.8 Flash，見「本次變更（2026-11-28 夜）」）。前次：2026-11-28 07:12（`claude-auto`：佇列第 15 項 P3-3 第 2 段 `checks.py`，見「本次變更（2026-11-28 早）」）。前次：2026-11-27 13:20（佇列第 14 項 P3-1）。更早的更新紀錄見 git log 與 `docs/archive/`。

## 線上現況（2026-11-25 19:00 查證）

資料來源：`launchctl`、`newsroom.log`、git、`rt-data-1123` 複本；沒有讀 production DB 與 `.env`。「開關」一列取自本檔紀錄。11/13 的舊現況見 git 歷史。

- **服務**：newsroom（11/24 17:01 重載後一直在跑，scheduler Python process 1 個）、rsshub 兩個 LaunchAgent。
- **出刊**：11/25 06:00–06:08 準備（P 影子＋M 組），12 篇、`degraded=[]`；08:35 發行（Telegram 557、558，`daily_editions` id 30）。11/24 同樣正常（555、556）。11/25 有一次 Codex 呼叫 150 秒逾時，重試成功。
- **開關**：⚠️ 2026-11-29 19:40 起加開 `MAS_DISCUSSION`、`MAS_MORE_INTERACTION`，`LLM_DAILY_LIMIT` 60 → 100（見「本次變更（2026-11-29 晚）」）。以下是 11/25 查證時的狀態：`DAILY_MODE=mas`、P 影子開、人工核可關（`DAILY_REQUIRE_APPROVAL=false`，第一期是 11/15）、`MAS_NOISE_CHECK=true`（第一期 11/24；11/24、11/25 有沒有 HOLD 要看 DB，沒有查）。desk-v3 各開關、`MAS_FULL_EVIDENCE`、`FACT_CHECKER_PER_SOURCE` 都關。
- **版本**：⚠️ 2026-11-28 夜起撰稿改 Gemini（`gemini-3.8-flash`），Codex 版本守門因 `DAILY_WRITER=gemini` 跳過。之前：Codex CLI 0.166.0，11/25 06:00 `codex version guard ok`；tag `final-1120` 已 push。
- **資料庫**：production 約 718 MB；Alembic 最新 `c5e1a9d3f207`（desk-v3 `item_fulltext`，11/14 部署；11/23 複本確認）。
- **git**：查證當下 main `a934e8b`，領先 origin/main（`73fddf5`）8 個 commit，**還沒 push**（👤）。
- ⚠️ **11/24 起，06:00 準備期間的收集會撞鎖**：重載讓 15 分鐘的 tick 改從重載時刻起算，從 06:09:47 變成 06:03:10（11/23 21:48 重載）、06:01:44（11/24 17:01 重載）。M 組從開始寫稿到出刊稿落地是同一個 write transaction（`daily/run.py` 的 `session_scope` 包住 `_finish_mas`，11/25 約 06:01:47–06:08:41），收集逐一來源等 30 秒後 `database is locked`：11/24 5 個來源、11/25 6 個來源寫入失敗（連同補寫健康紀錄共 13／16 次 `OperationalError`）。**不影響出刊**；失敗的來源沒有留下健康紀錄，依程式下一輪就到期重抓（06:16 那輪 29 個來源），但該時段的收集晚約 15 分鐘，健康報表看起來像沒抓。11/11 發生過同樣的事，當時只把等鎖 5→30 秒。
  - 不用改程式的做法：**下次重載選在每刻鐘的第 10–13 分（例如 19:10、19:25）**，tick 就會落在 06:10 之後（README「每日營運」已寫）。程式修法（準備期間收集讓開，或 M 組分段 commit）會動線上流程，沒有排進佇列。
  - **11/26 06:00 又撞，這次連聚合都失敗**：06:01:44 那輪 3 個來源（npr-news、nytimes-home、dw-en）寫入失敗，聚合在 06:05:33 `database is locked`、整個收集 job 拋例外（上一次是 11/11）；06:16 那輪正常。出刊沒受影響（06:08 備妥 12 篇、`degraded=[]`、id 31；有一次 Codex 150 秒逾時、重試成功）。同日 07:10:18 重載，tick 移到每刻鐘的 10:18，11/27 起應避開（要看 log 確認）。
- ⚠️ **Guardian 五個來源（world／tech／environment／culture／sport）11/24 01:03 起每次都 403**（11/24 93 次、11/25 到 18:46 76 次；11/20–11/23 是 0 次）。看起來是對方擋，還沒查是擋 UA 還是 IP；少了五個英文 T2 來源，會影響國際／科技版候選。登錄表沒動。
  - **2026-11-26 查出根因**：Guardian 擋開頭是 `Mozilla/5.0` 的 UA（同一個 IP，不帶 Mozilla 的 UA 五個 feed 都回 200）。`fix/ops-1126` 給五個來源設 `user_agent`，部署後生效。全文抓取（desk-v3，開關關著）仍用舊 UA，Guardian 文章頁同樣會 403。

## 時程與下一步（2026-11-23 起，以此為準；Claude 自主安排，志晨 11/23 授權）

**關鍵日期（志晨 2026-11-23 告知）**：👤 **專題發表申請單 12/16 截止**（要志晨本人繳交）；**專題發表 2027-01-08**。手冊原訂報告、簡報、模擬口試在 12/16–12/31，照走。

依序做（每項約一次自動開發 session；做完打 ✅ 並寫日期）：

1. ✅ 實驗三盲計與結果、試刊成本列、AIHOT 對照（2026-11-23）。
2. ✅（2026-11-23，已併入 main）**回放頁 R1：稿件協商串**。`daily/replay.py::build_replay` 加 `threads`：每篇稿依時間列出 PITCH → 記者撰稿 → CHALLENGE（查核員理由）→ REQUEST_REVISION → REVISION_DONE（v1→v2 diff）→ RELEASE／HOLD，含發送者→接收者、對應的 `llm_records` 耗時；`office.html` 的「稿件」分頁點開一篇就顯示整串，點任一步跳到那一步。介面寫進 `docs/v5/DAILY_EDITION.md`「回放時間線與 3D 編輯室」。
3. ✅（2026-11-23，已併入 main）**回放頁 R2：角色泳道時序圖**。新分頁「互動」：每個角色一條泳道、訊息畫成箭頭（顏色依訊息種類）、模型呼叫畫成區塊，點擊跳到該步；純 SVG，不加套件。
4. ✅（2026-11-23，已併入 main）**回放頁 R3：播放控制**。速度 1×／2×／4×、「只看互動」（略過收集與單純的模型思考）、「下一個 CHALLENGE」快捷鍵；發表 demo 用。
5. ✅（2026-11-23，已併入 main）**回放頁 R4：本期互動摘要卡**。誰對誰發幾則（角色×角色矩陣）、CHALLENGE 幾次／改稿成功幾次／HOLD 幾次、各角色呼叫次數與耗時；同一份數字可直接截圖進報告。
**2026-11-23 晚追加：外部稽核清單（`~/Desktop/reddit_tracker_improvement_plan.html`，12 項 P0–P3）已併進下面的佇列，志晨要求全部做完。** 定時任務 `reddit-tracker-daily-autodev` 一天跑三次（06:52／12:52／18:52），每次從上往下挑第一個沒打 ✅ 的；需要 DB 的一律用唯讀複本 `~/Documents/Developer/Lab/rt-data-1123/reddit_tracker.db`（11/23 21:45 `.backup`，CLI 用 `DATABASE_URL=sqlite:////Users/leroy/Documents/Developer/Lab/rt-data-1123/reddit_tracker.db`），要跑 Codex 的實驗一律在 `~/Documents/Developer/Lab/rt-data-1123/` 底下另建複本，不碰 production DB 與 `data/work/`。

6. ✅（2026-11-24，`claude-auto`）**P0-1 實驗三補「重複主稿數」＋M 組擋錯 trace**（12/05 前；⚠️ 查證結果和下面原本的前提不同，見「本次變更（2026-11-24）」）：`scripts/trial_metrics.py` 每期 P／M 刊出稿裡同一事件（同 cluster 或標題高相似）占兩篇的數目，成本表加一欄；挑 11/12 P #3（story 54413）或 11/15 P #8（story 69836）這類「P 混入無關來源、M 查核員擋下」的案例，用 `python -m reddit_tracker.daily trace --date … --variant mas`（指向複本）印出 M 組 CHALLENGE → v2 修稿，補進 `docs/eval/exp3_results.md`，「待補」清零。
7. ✅（2026-11-24，`claude-auto`；👤 剩本人填欄位與繳交）**P0-3a 發表申請單草稿** `docs/presentation/application.md`（12/10 前；題目、中文摘要、系統特色、成員分工、設備需求），👤 志晨照抄繳交（12/16 截止）。同時清掉 `docs/eval/exp*_results.md` 裡的內部交接字眼（`grep -n "Claude\|志晨" docs/eval/exp*_results.md`），改成正式分析語氣；exp1 明寫「跨模型 κ=0.44 是 grok vs agy，不是人類標註」。
8. ✅（2026-11-24，`claude-auto`）**P0-2 實驗二課後補充消融 (c+)**（12/08 前；⚠️ (c) 組的證據包也來自 `build_evidence_from_ids`，同一份證據三組共用，組間比較不受影響，報告照寫即可）：在複本以 `FACT_CHECKER_PER_SOURCE=true` 只重跑 (c) 有 CHALLENGE 的案例（H-T767、E02，必要時 H-T807），比較連帶誤刪 3 則 → ?；正式 (a)(b)(c) 檔案與結論不動，結果寫成 `docs/eval/exp2_results.md`「課後補充消融（Post-Freeze Ablation）」一節。要呼叫 Codex，先確認 `scripts/run_exp2.py` 能指定輸出目錄到 Lab 複本。
9. ✅（2026-11-25，`claude-auto`，整份初稿；剩截圖與老師確認事項，見「本次變更（2026-11-25）」）**P0-3b 報告 v2.0** `docs/report.md` 整份改寫（12/20 前初稿；可分兩次）：一 緒論；二 系統架構（RSS/RSSHub 來源 → TF-IDF＋實體兩段聚合 → 評分選題 → P 流水線 vs M 六角色編輯室）；三 MAS 角色協議與程式護欄（`protocol.py` 權限、T1/T2/T3、`request_hash` 錄音重播、回歸集 E01–E16）；四 資料庫（只寫現行核心表）；五 實驗一／二／三與七日試刊（整合三份 results）；六 限制與混淆因素（grok/agy 代標、P 組一次寫整版被截斷的混淆、11/14 起關閉人工核可、11/13 只有一期是發行前真人核准）與 AI 工具使用聲明。口試七題的防禦寫進第六章。
10. ✅（2026-11-25，`claude-auto`，初稿；👤 剩排練、錄備援影片、填封面個資）**P0-4 簡報＋Demo 腳本**（12/31 前；⚠️ 11/19 那兩次異議是誤報，腳本已改，見「本次變更（2026-11-25 午）」）：`docs/demo_slides.md`（問題 → 六角色編輯室與程式護欄 → 回放 R1–R4 → 三實驗誠實評估）、`docs/demo_script.md`（3–5 分鐘 live demo＋備援錄影逐字稿：`python -m reddit_tracker.web`，開 `/daily/2026-11-19/newsroom/office?only=1&speed=2`，R4 摘要卡 → R2 泳道 → 按 `C` 跳 CHALLENGE → R1 協商串 v1→v2 diff）。
11. ✅（2026-11-25，`claude-auto`）**P1-3b README／PROGRESS 對齊**：README 的測試數、Alembic revision、設定鍵表（補 `MAS_NOISE_CHECK` 與 desk-v3 四個開關）；本檔「線上現況」更新到最新日期。
12. ✅（2026-11-26，`claude-auto`；(1) 早、(2) 午、(3) 晚 `FACT_CHECKER_EVENT_CLASSES`，見三段「本次變更（2026-11-26 …）」）**P2-1 三個演算法盲區**（放新開關，預設關閉，不動 `exp1-frozen` 與實驗二重播）：(1) 早報／晚報／懶人包等彙整稿 `is_roundup_title` 不併入單一事件 cluster；(2) 查核員 `irrelevant_sources` 接當天 EntityContext，承認 ≥3 字、DF<5% 的中文共同片段（N-44224 蘇巧慧、N-54434 統一不再誤點名）；(3) 查核員提示詞加事件四分類（同次事件／後續進展／無關／彙整稿）——(3) 會改 `request_hash`，只在開關打開時生效。離線測試：T457/T523 不再錯併。
13. ✅（2026-11-27，`claude-auto`；見「本次變更（2026-11-27 早）」）**P2-2 desk-v3 高互動 demo 期**（選做）：在 `rt-data-1123` 另一份複本開 `MAS_RICH_CONTEXT`／`MAS_OPEN_LAYOUT`／`MAS_MORE_INTERACTION` 跑一期 M 組 prepare（詳見 `docs/pr/desk-v3.md`），`build_replay` 輸出存成 `tests/fixtures/replay/` 下的 fixture，供簡報對比。
14. ✅（2026-11-27，`claude-auto`；見「本次變更（2026-11-27 午）」）**P3-1 `run_mas` 只為候選池建 `Story` 列**（每期 ~4,800 → ≤30）：先確認分版主編（含 `MAS_OPEN_LAYOUT`）只需要 desk pool＋全站 top 10；改完全套測試＋回放 fixture 都要過；會動線上流程，併入後要 `newsroom-reload` 並看隔天 06:00 準備。
15. ✅（2026-11-29，`orchestrator.py` 577 行；2026-11-27 晚第 1 段 `prompts.py`、2026-11-28 早第 2 段 `checks.py`、午第 3 段 `desk_v3.py`、晚第 4 段 `front.py`、2026-11-29 早第 5 段 `review.py`＋`trace.py`，見五段「本次變更」；`run.py` 沒拆，見「本次變更（2026-11-29 早）」）**P3-3 拆 `daily/mas/orchestrator.py`**（prompts.py／checks.py／desk_v3.py／orchestrator.py ≤600 行，對外名稱相容、測試不改）；`run.py` 視剩餘時間再拆。純重構，不能改任何 `request_hash`（錄音重播測試會抓）。
16. 👤 **P3-2 DB 瘦身（需志晨同意才做，自動開發不做）**：先完整備份 → 342 列 11/12 以前的 `pending` 訊息改 `handled` → Alembic drop v4/v5 殭屍表＋刪 ORM → `VACUUM`。動正式 DB、不可逆，排在 2027-01-08 發表後。
17. ✅ **P1-1**（2026-11-23 21:47–21:48，志晨同意）：`main`（`b1639bc`）與 `final-1120` 已 push 到 origin（其他本地 tag 沒 push）；production `.env` 加了 `MAS_NOISE_CHECK=true`（原檔備份在 `~/Documents/Developer/Lab/rt-data-1123/env.bak-1123`），`newsroom-reload` 後 log 有 `codex version guard ok`、三個 job 註冊、只有一個 scheduler Python process。11/24 06:00 起 M 組稿件出刊前會掃模型雜訊，命中轉 HOLD 標「暫扣」。

- ❎ **P1-2 停用 mirrormedia-political／nikkei-asia：不做**。11/23 查證兩個來源都還在收（複本 `source_items`：鏡週刊 11/23 收 29 則、Nikkei 10 則，11/16–11/23 每天都有）；`newsroom.log` 只有 11/16–17 零星 16 次 503／連線被拒，不是每 15 分鐘失敗。`scripts/probe_news_sources.py` 對 RSSHub 回 403 是因為它沒帶 access key，不代表來源失效。
- ✅ **P1-3a**（2026-11-23）：已移除併入 main 的 worktree `rt-wt-cleanup`／`rt-wt-desk`／`rt-wt-noapproval` 與分支 `docs/exp1-results`／`feat/desk-v3`／`feat/no-approval`；`git worktree list` 只剩 main 與 `rt-wt-auto`。

- 開發回放頁用 `tests/fixtures/replay/2026-11-19_mas.json`（11/19 M 組真實 `build_replay` 輸出，2026-11-23 從 production DB 唯讀匯出；有 recorded 時間、3 次 CHALLENGE、改稿請求、版面異議），不必碰 DB。
- 回放頁只讀、不能改稿；不改 `request_hash`、提示詞、線上撰稿流程，所以不影響實驗數字。動到 `reddit_tracker/daily/replay.py`／`office.html` 會被 web 載入，但 newsroom 排程不載入 web，**不需要重載 newsroom**（web 是手動起的 FastAPI）。
- 視覺檢查：自動開發 session 沒有瀏覽器可用（production checkout 不能放 `launch.json`），改用 fixture 寫測試；畫面由互動 session 截圖確認。

## 本次變更（2026-12-29 — 老師 12/28 複審「修改後同意」，分支 `docs/teacher-review-1225`，互動 session）

老師要求 1/1 交定稿前補上貢獻、聚合檢討、地端／雲端混用說明、RQ3 改寫，1/5 前同步海報與影片；程式只准修兩項引用缺陷，其他到 1/8 前不動。

- **程式（`4da3e2d`，12/29 11:11 重載 newsroom 部署）**：`daily/citations.py`；同一括號多個來源各自轉連結；退稿、仲裁、重驗依該版 `source_ids` 重建證據包；放行前檢查超出範圍的編號（`BAD_CITATION`）。規格在 `docs/v5/DAILY_EDITION.md`「引用編號」。從 12/30 那期起生效，舊報紙不重發。
- **報告**：新增 1.3 貢獻、4.3 聚合演算法檢討、3.6 部署優勢（寫明未啟用）、RQ3 只說「沒有發現較差的證據」；統計更新到 12/29（64 期、其中 60 期由六角色編採、715 篇）。
- **更正**：12/28 版寫引用超出清單 2 篇，其中 1 篇是把「PS5」誤認成 S5，實際 1 篇（稿件 129064）；合併寫法未轉連結是 182／715 篇。
- **海報**：結論改為三點貢獻，實作結果放出刊紀錄、回放頁、129064 追查，三個實驗縮成一塊。
- **同意書（12/30）**：已簽名，照系上範例放在封面後第 ii 頁（`build_report_pdf.py` 讀輸出資料夾的 `同意書.pdf`，不進 git）；封面補「學系別」。報告共 62 頁。
- **12/30 那期（第 65 期）已確認**：94 個引用連結都對得到來源，沒有殘留的 `[Sn]`。
- **影片（12/30）**：組員補錄 6 句，片尾改成三點貢獻，片長 7 分 50 秒；舊成品備份在 film3/backup_v3_0。12/30 晚已重新上傳（不公開），`cover.json` 換成新連結並重出報告（62 頁）、海報、簡報（31 頁，`claude/slides-v1-a77061` 的 `b557f13`），三份的連結與 QR code 都核對過。
- **報告改寫（12/30）**：組員改寫摘要、第一章、5.1 與第二至四章部分段落（數字未變）；附錄 B 改為逐節列出改寫範圍，寫明初稿由 Claude 撰寫。定稿標記 `report-final`。三人是否都讀懂第三章仍要自己確認。

**已知、1/8 前不修**：縮稿後不重驗；數字檢查不認得「兆」；`_checker_llm` 改稿時證據包是刪減版，重驗會一律 `STILL_BAD`（偏保守，線上沒發生過）；回放頁發行步驟仍寫「沒核准的只發標題」；人工審核狀態沒有逐期寫進資料庫。

## 本次變更（2026-12-27 — 老師 12/25 複審，報告五章版，分支 `docs/teacher-review-1225`，互動 session）

老師複審結論「修改後同意」：1/1 前交五章制定稿，1/8 發表。只動文件與排版腳本，**線上程式沒有改**。

- `docs/report.md` 整份重排：五章＋附錄 A–G。新增架構圖、協作流程、序列、狀態、ER、模組六張圖（`scripts/report_figures.py` 產生），兩段演算法、訊息格式、提示詞、關鍵程式、效能數據、一篇稿的完整過程（稿件 129064）。κ≈0 寫進摘要與 RQ3。
- `scripts/build_report_pdf.py`：標楷體、系上邊界與字級、圖表目錄、羅馬／阿拉伯頁碼。輸出資料夾有 `同意書.pdf` 就插在封面後；組員姓名在 md 用 `{{作者}}` 這類代稱，由不進 git 的 `cover.json` 代入。
- 簡報補 κ≈0、Gemini、AI 工具清單與報告一致；`oral_prep.md` 節號對齊新版並加三題。

- A1 海報初稿：`docs/presentation/poster.html`＋`scripts/build_poster.py`，五個區塊照系上範例。`cover.json` 填 `影片連結` 後重跑，右下角就會變成 QR code。
- ✅ 成果影片（7:15，1080p，12/23 期；`~/Documents/Developer/Project/ai-daily-demo-video/film3`，重錄用 `./build.sh`）：旁白由組員本人錄音（43 句，12/28 錄），舊的 AI 合成女聲版不再使用。逐字稿在 `docs/demo_script.md`。✅ 已上傳 YouTube（不公開），連結只放 `cover.json` 的 `影片連結`，產生海報、簡報、報告時代入，**不要寫進 git**。簡報改用 `scripts/build_slides.py` 產生。

**查證時發現的線上缺陷**（第 1、2 項已於 12/29 修正，數字更正見上節）：
1. 改稿後重新引用已刪除的來源，`[S3]` 對不到來源清單（692 篇中 2 篇；`_eic_revisions`／`desk_review` 沿用刪過的 `source_ids` 卻給完整證據包）。
2. `[S1, S2]` 合併寫法不會變成連結（692 篇中 169 篇；`render.py` 的 `_CITE` 只認單一編號）。
3. 頭條縮稿後沒有重驗數字與來源。
4. 回放頁發行步驟仍寫「沒核准的只發標題」，11/15 起已不符。
5. 「這一期有沒有經過人工審核」沒有逐期寫進資料庫。

**時程**：12/28–30 三人分章讀懂、改成自己的話 → 12/31 校對、同意書簽名掃描 → **1/1 交件** → 1/2–1/4 海報試印 → 1/5–1/7 排練、寄投影片與影片連結 → **1/8 發表**，之後上傳 Moodle。

👤 要本人做：三人讀懂並改寫、同意書簽名、影片上傳 YouTube、發表排練、寄給老師。

## 本次變更（2026-12-24 — 老師審查第三輪，分支 `fix/teacher-review-1221`，互動 session）

只改文件、圖與新腳本，沒有動線上程式，不需要重載。

- ✅ **報告** `docs/report.md`：新增 1.5 相關研究（AutoGen、MetaGPT、CAMEL、多代理辯論、TDT、FEVER、AIHOT）、表 5-1 實驗設計總覽（原表 5-1～5-4 順移）、5.5 成本換算（11/30–12/21 共 22 期：P 約 0.027、M 約 0.054 美元／期；單價是第三方整理，不是帳單）、實驗三單篇 Fisher p = 0.15 與檢定力、實驗一二的樣本限制、M 組提示詞少新聞規範、版面編輯輸出沒被使用、快取是全域的、協議沒有「通過」訊息。圖 2-2～2-5 截圖補齊，圖 2-1 重排成印得清楚的版面。
- ✅ **更正兩個查證結果**：(1)「同一篇最多 2 則 CHALLENGE」是錯的，上限以同一串 `correlation_id` 計；16038、48567 各有 3 則、分屬兩串。(2) 這兩篇停在「有異議」是因為 v3 又寫回「1 時 04 分」「1 時 02 分」被數字檢查誤報，不是附件推測的文稿編輯流程問題。
- ✅ **可繳交的 PDF**：`uv run --with pypdf python scripts/build_report_pdf.py --out site/report-draft` → `專題報告.pdf`（封面、中英文摘要、目錄與圖表目錄帶頁碼；36 頁）。封面個資在 `site/report-draft/cover.json`（不進 git）；還沒填的〔…〕會列在最後，定稿前應為 0。沒有找到資工系專用的格式範本，用的是通用格式。
- ✅ `docs/presentation/oral_prep.md` 補到 20 題；`docs/demo_script.md`、`docs/demo_slides.md` 對齊報告。
- ✅ 執行成果報告另存修訂版 `site/report-draft/執行成果報告_修訂版_2026-12-24.md`（原檔沒動）；給老師的回覆草稿 `site/report-draft/回覆老師.md`（不進 git，沒有寄出）。
- ✅ 12/22、12/23、12/24 三期報紙都有「未經人工審核」（12/21 那期沒有），刊出聲明確認生效。
- ❎ 沒做（選做）：用 `MAS_FULL_EVIDENCE` 重跑 7 期 M 組再盲計；列在第七章未來工作。
- ✅ **志晨 2026-12-24 說明**：發表申請單已繳交；11/13「轉述老師同意」不屬實，當時沒有問過老師，報告 6.1 已照實寫；讀過服務條款，判斷 Codex 的用法沒有違反（填入 6.3）。
- ✅ **複標網頁表單** `scripts/manual_relabel_form.py`＋`.html`：只聽本機，一題一頁、點選即存回 CSV，畫面不顯示 pair_id、日期與 AI 答案；規則文字與給 AI 的相同（有測試）。手機填寫用 `--public`（要金鑰；`--no-key` 可取消）＋臨時公網通道，填完就關。
- ✅ **人工複標完成（作者的組員填，不是作者本人；老師的條件是「學生本人或另一位同學」）**：實驗一與 grok 18/20（κ 0.73）、agy 3/9（κ 0.07）、最終標籤 13/20；實驗三第 1–5 類 94/100 格相同但 κ −0.02，找到的錯誤沒有重疊。已寫進報告 5.1、5.3、6.1、簡報與題庫；主分析不改。結果 `docs/eval/manual_relabel_results.md`。
- 順手發現、沒修：報紙頁 `[S1, S2]` 這種一個括號多個來源的引用沒有變成連結，原樣顯示。
- 👤 **只能志晨本人做（2027-01-01 前）**：〔已完成 12/24：6.5 心得、封面指導教授〕核對封面學號、題目與組員名單（報告寫複標由「作者的組員」完成，專題共三人、都登記在 12/16 申請單，封面已填三人；6.5 的分工表已依作者說明填寫，回覆已向老師更正「單人專題」）；真人排練 demo（預計 1/1，對象已定）；確認系上格式；重跑 PDF 指令後繳交。

## 本次變更（2026-12-21 — 指導老師審查回覆，分支 `fix/teacher-review-1221`，互動 session）

老師 12/21 審查結論「修改後同意」。五個問題：AI 標註有條件接受（學生本人或另一位同學人工複標實驗一 test 20 組、實驗三 20 篇，寫出與 grok／agy 一致率）；Codex 訂閱額度接受但列限制、服務條款作者自行確認；方案 B 接受；關閉人工核可部分接受（刊出稿與 Telegram 加註「AI 撰稿、未經人工審核」）；書面報告 2027-01-01 前交 PDF 定稿（系上格式）。

- ✅ **`review.py` 兩處改程式**（`e226b50`）：(1) 記者 REBUT、查核員模型回 OK 時，先跑 `discussion.program_problems()`（無出處數字、仍引用已刪來源），有問題發 `STILL_BAD`、不放行；過了一律補 RELEASE。(2) 查核員模型要求改稿後，新稿要過同一套重驗才 checked＋RELEASE；記者沒給可用修改時不再照抄原文標 checked，改發 `STILL_BAD`。不新增模型呼叫、不改提示詞與 `request_hash`。4 個新測試，拿掉修正會失敗。**12/21 備份查證：寄給查核員的 REBUT 0 則、查核員模型發出的 CHALLENGE 0 則；實驗二三組 DB 也沒有** → 實驗與 3.5 數字不受影響。
- ✅ **刊出聲明**（`e942093`）：`DAILY_REQUIRE_APPROVAL=false` 時報頭、頁尾與 Telegram 第二行「AI 撰稿、未經人工審核」（要核可時改寫「經人工核可後刊出」）。12/22 那期起生效；之前 37 期沒有。
- ✅ **人工複標工具**（`722f8d0`）：`scripts/manual_relabel.py sample` 已產生盲表單到 `annotation/manual/`（不進 git）：`exp1_manual_20.csv`＋`README_exp1.md`、`exp3_manual_20.csv`＋`exp3_manual_20.md`＋`README_exp3.md`；抽樣清單與種子 `docs/eval/manual_relabel_sample.md`。填完跑 `uv run python scripts/manual_relabel.py agree --write` → `docs/eval/manual_relabel_results.md`，再把數字填進報告 5.1、5.3、6.1 的〔待填〕。
- ✅ **報告修訂版**（`docs/report.md`）：3.2 更正與影響範圍、3.4 兩列、3.5 異議加註至少 12 則誤報、凍結時點（`5f31fab` 11/05 23:47 早於 dev 與 test 標註 11/06 19:32）、5.1 裁決規則＋只用 grok 的敏感度表（`scripts/exp1_sensitivity.py`）、6.1／6.3 改引用 12/21 審查、6.4 加口試 4 題、6.5 改 216／258＋Cursor 3＋OpenBot 7、6.6 作者心得占位、參考文獻 12 筆、表 1-1～6-2 與圖 2-1、4-1 編號（Mermaid 轉 PNG，原始碼 `docs/figures/*.mmd`）、附錄完整 GitHub 網址。資料截止寫成兩個時點：統計 11/23（28 期）、到 12/21 共 56 期。
- ✅ **28／20／9**：9 是對的。腳本的「V2 不再點名」其實是「少了至少一個點名」：20 版中 19 版完全不再被點名、21812 v1 仍因「5」被點名 → 28 − 19 ＝ 9。驗證檔、報告、腳本輸出都改了。
- ✅ 12/03 刪「老師同意」的 6 個檔原本留在 production 工作區沒 commit，已移到本分支（`2bf33e6`）。
- 測試：worktree 全套 698 passed／7 skipped（沒有唯讀母本），併入後 production 701 passed／4 skipped（第二輪後）；ruff 通過。程式修正已 ff 併入 main 並在 19:56 `newsroom-reload`（5 個 job、scheduler Python 1 個）。
- ✅ **第二輪（同日晚，志晨在另一個 session 回「照建議改」）**：
  - 期數口徑統一到 12/21（56 期、MAS 52 期）；附件的 38／34 不用。
  - 報告 6.4 口試答案整節移到 `docs/presentation/oral_prep.md`；原 6.5 AI 工具使用聲明、6.6 心得改為 6.4、6.5。
  - **Telegram 每則頭版標題後列來源媒體**（`render.source_outlets()`，去重、最多三家；12/22 那期起）。
  - 報告：英文摘要初稿（待校對）、目錄／圖目錄／表目錄、MAS 首次定義、用字（標註者、情境一～三取代 T1–T3、開發集／測試集、補充消融、多觸發、拒絕／逾量、正式環境全套測試、日期寫法、第七章 RQ 寫成完整句）、權限改寫成「程式擋的是寫死的流程，不是模型」（1.3、3.1、第七章）、新增 2.7 發行對象與更正（讀者只有作者本人的 Telegram 私人對話、沒有更正機制）、final-1120 照實寫 11/23 補打、回歸集照實寫 11 案全通過＋E03／E05 只驗事件層＋E11／E12 改單元測試、288／282 說明（279 篇有 RELEASE、3 篇兩次、9 篇走百分比複查不發 RELEASE）、盲計 18 篇「不知道」、(c) 漏 4 篇與 (c+) 8 篇／分母 7、白名單寫成已知缺陷且線上沒開 `MAS_FULL_EVIDENCE`、6.3 Codex 只用於 10/31–11/28 那幾期。
  - 附件說回歸集「12 案完整、3 案只驗事件層」與實測不符：實際是 11＋2＋2（見上）。
- 👤 **只能志晨本人做**：回覆老師（11/13 同意怎麼記錄的：只有 commit `d277e2c` 11/13 19:25 的口頭轉述，沒有書面；12/16 申請單有沒有交，repo 沒有繳交紀錄）；人工複標 20＋20 並跑 `agree --write`；讀 Codex／ChatGPT 服務條款（只涉及 10/31–11/28）下結論填進 6.3；6.5 本人心得；封面個資與題目（須與系上登記一致）；2.7 的〔待填〕（是否有其他讀者、要不要訂更正政策）；英文摘要校對；挑截圖（圖 2-2 回放頁、圖 2-3 報紙頁）；照系上格式出 PDF 定稿（2027-01-01 前）；demo 排練。

## 本次變更（2026-12-03 — 回放頁版別顯示修正，demo 影片 v2，互動 session）

- ✅ **回放頁版別顯示 bug**（分支 `fix/replay-desk-labels`，worktree `~/Documents/Developer/Lab/rt-wt-replay`）：`MAS_DISCUSSION` 的 ANSWER、記者對分版主編的 REBUT／REVISION_DONE、編輯爭議的 ARBITRATE 在 DB 只記 `section_editor`、payload 沒有 `section`，`replay.py::_actor_of` 一律當成台灣版，12/03 的科技版、國際版答辯都顯示成「台灣版主編」。改成先看 payload，沒有就用這篇稿在 PITCH／QUESTION 裡的版別。只動顯示，不改提示詞、`request_hash`、線上流程；舊期數重開回放頁就會是對的。以 12/03 備份（`rt-backup/…-2026-12-03.db`，`immutable=1` 唯讀）重建 12/02、12/03 回放，答辯都指回正確的版。測試：`test_replay_shows_meeting_desk_review_and_arbitration` 加答辯與審稿回覆的版別斷言（拿掉修正會失敗）；全套 689 passed／7 skipped、ruff 通過。介面註記在 `docs/v5/DAILY_EDITION.md` 的 `message` beat。newsroom 不載入 web，不需要 reload。
- ✅ **demo 影片 v2**（專案外 `~/Documents/Developer/Project/ai-daily-demo-video`，`out/ai-daily-demo-v2.mp4`，114 s；分鏡 `STORYBOARD_v2.md`）：案例換成 12/03，新增編輯會議、反駁與證據（頭版巴菲特稿：主編退回離題 v1、記者引 S4／S6 反駁總編）、數字核對 V2（12/02「40」＋444 版驗證）三段，發行段補 Gemini。v1 影片保留。
- ℹ️ 觀察（沒有改程式）：12/03 文稿編輯以「虛構」要求刪掉 Megaspeed 稿末段（黃仁勳辭職後復職），但那句在來源 S2（央廣）原文裡；記者沒反駁就刪了。11/30 那期也有文稿編輯把「去年底」誤判。模型記憶落後於 2026 年事件，文稿編輯的事實類異議可能誤刪正確內容；若要處理，方向是讓文稿編輯的事實異議也要引證據（會改 `request_hash`），發表前不動。

## 本次變更（2026-12-01 — 頭版稿被數字誤報暫扣，驗證 `NUMBER_CHECK_V2`，互動 session）

- 12/01 頭版 128773（金正恩訪中）改稿後重驗仍不過（`STILL_BAD`），發行時只出標題、標「暫扣」。這是 `DAILY_WITHHOLD_CHALLENGED=true`（11/26 起）的正常行為，不是全文外洩；本檔「已知護欄缺口 (1)」那行已過時。
- 被點名的「11」出自「11 月深圳中俄美峰會」，來源英文寫 November，是 V1 數字核對的日期誤報，內容其實正確。
- 新增 `scripts/compare_number_check.py`：唯讀比對 V1／V2 在所有 MAS 稿件版本上的點名。12/01 備份：444 版，V1 點名 28、V2 9；V2 不再點名的 20 版全是日期時間片段或 m／mn 單位（證據都找得到），新增點名 0；線上 25 則數字異議重建後 25/25 重現。紀錄 `docs/eval/number_check_v2_validation.md`；報告 3.5 第 3 點與限制同步更正。
- ✅ 志晨同意後 production `.env` 加 `NUMBER_CHECK_V2=true`（原檔 `rt-backup/env.bak-1201`），11:55 `newsroom-reload`：五個 job 註冊、無錯誤、scheduler 1 個。**12/02 06:00 那期起生效**；報告限制段已註明。12/02 要看數字異議是否只剩真的找不到出處的數字。

## 本次變更（2026-11-29 晚 — MAS 深化討論 `MAS_DISCUSSION`，分支 `feat/mas-discussion`，志晨要求）

志晨想讓 M 組更像真的編輯部。這次加三個討論回合，worktree 在 `~/Documents/Developer/Lab/rt-wt-discuss`。介面見 `docs/v5/DAILY_EDITION.md`「MAS 深化討論」。

- ✅ 新開關 `MAS_DISCUSSION`（預設關閉）與 `MAS_MAX_MESSAGES`（預設 120，只在開啟時取代 80）。開啟後多三個回合，都在新檔 `daily/mas/discussion.py`：
  - D1 編輯會議：總編質詢最多 3 題 → 分版主編答辯（堅持／改角度／換候選稿／撤稿）→ 總編裁定。
  - D2 分版主編審稿：每版最多退 1 篇，記者修完照原流程重驗。
  - D3 總編仲裁：記者反駁、查核員或主編仍堅持時由總編裁決。程式查出的數字問題與已刪除來源，總編不能推翻。
  - 每回合只跑 1 輪，額度、訊息或截止時間不夠就跳過，原因記在 `edition.stats["discussion_log"]`。
- ✅ 白名單加 `QUESTION`、`ANSWER` 與分版主編的 `REQUEST_REVISION`。回放頁加標籤、會議 beat、R4 的 `questions`／`answers`／`meetings`／`arbitrations`。
- ✅ 關閉時請求、訊息與上限都不變：錄音重播、回歸集、desk-v3 測試都原樣過。`test_mas_module_split` 的提示詞計數改成排除新的 `MEETING_`／`DESK_`／`ARBITRATE_` 常數。
- 測試：新增 `tests/test_mas_discussion.py`（26 個）與 `tests/test_replay_discussion_fixture.py`（2 個，fixture `tests/fixtures/replay/2026-11-24_mas_discussion.json`）。全套 689 passed／7 skipped，ruff 通過。
- ✅ Lab 空跑：用 `DAILY_WRITER=fake` 在 `rt-data-1123` 複本跑 11/24 一期，開 `MAS_DISCUSSION`＋`MAS_MORE_INTERACTION`。結果 12 篇、`degraded=[]`，三個回合都有執行，因為假模型不會提問或退稿，所以都沒有實際互動；複本已刪除。`gemini-trial/run_trial.sh` 改成可以用 `WT`、`TRIAL_TAG`、`LLM_DAILY_LIMIT` 覆蓋設定（原檔備份 `run_trial.sh.bak-1129`）。
- ✅ Gemini 試跑（`gemini-3.8-flash`，11/24 一期，關組比照 production，開組加 `MAS_DISCUSSION`＋`MAS_MORE_INTERACTION`），結果寫在 `docs/eval/mas_discussion_trial.md`：
  - 呼叫數、成本與時間：呼叫 31 → 44 次，成本 0.040 → 0.058 美元／期（約每月多 0.55 美元），模型時間 2:24 → 3:16，訊息 36 → 50 則，`degraded=[]`。
  - 稿件品質兩組相同：字數、中文比例，修稿說明外洩與雜訊 HOLD 都是 0。
  - 編輯會議：總編問了三題，兩題質疑頭版分量、一題指出國際版和科技版重複報黃仁勳。三版都換了稿，黃仁勳相關稿從 3 篇降成 2 篇。
  - 審稿與仲裁：台灣版主編退一篇，理由是「前執行長」寫錯，但證據原文就是如此。記者引證據反駁，總編仲裁判記者對。
  - 第一次開組試跑抓到 bug：換稿沿用舊角度，三版審稿都以「角度不符」退稿，平白多 9 次呼叫；另外 DECISION 停在 pending。兩者都已修正並加測試，修正後重跑才是上述結果。
- ✅ 志晨同意後，2026-11-29 19:28 以 fast-forward 併入 main（`ffb5fec`）。production 全套 692 passed／4 skipped。
- ✅ production `.env` 改了三項，原檔備份在 `~/Documents/Developer/Lab/rt-data-1123/env.bak-1129`：
  - `LLM_DAILY_LIMIT` 60 → 100
  - 新增 `MAS_DISCUSSION=true`
  - 新增 `MAS_MORE_INTERACTION=true`
  - `MAS_OPEN_LAYOUT`、`MAS_RICH_CONTEXT`、全文相關開關照舊關閉。
- ✅ 19:40:03 執行 `newsroom-reload`（選在每刻鐘第 10 分）：五個 job 都註冊了，scheduler Python process 1 個，19:40 之後沒有 ERROR／WARNING／Traceback。收集 tick 落在每刻鐘的 10:06。
- 報告 `docs/report.md` 6.3 已註明：11 月 30 日那期起，M 組比第五章多三個討論回合，數字不能和實驗、試刊直接比較。
- ℹ️ 11/30 06:00 結果：06:00:53–06:03:43 M 組備妥 12 篇（id 35），`degraded=[]`，log 無錯誤；M 組 43 次 Gemini 呼叫全部成功，約 0.052 美元，訊息 48 則全部 handled。會議問 3 題，答辯為改角度、換稿、堅持各一，總編全數接受。兩次審稿各退一篇：台灣版記者反駁後，仲裁判記者勝；科技版修掉標題韓文。小瑕疵：文字編輯誤判「去年底＝2025年底」，技嘉稿因此出現贅句；新角度在 40 字處截斷（08:35 發行尚未確認）。
- ✅ 11/30 新角度上限從 40 字放寬到 80 字（`discussion.ANGLE_CHARS`）。起因是當天兩則新角度原本 42、52 字，被截斷在句子中間。全套 689 passed／7 skipped。11/30 那期已經在 06:03 備妥，這次修改從 12/01 06:00 那期起生效。等 08:35 發行成功（telegram 567、568）後才 ff 併入 main（`9458618`），production 全套 692 passed／4 skipped，08:40 reload，5 個 job 都註冊、無錯誤、scheduler 只有 1 個。
- ➡️ 下一步：
  1. 看 11/30 06:00 準備：
     - log 不能有 `call failed`／`MAX_TOKENS`／Traceback。
     - `edition.stats["discussion_log"]` 要有編輯會議與審稿紀錄，`degraded=[]`，訊息數小於 120，M 組呼叫約 40–50 次。
     - 08:35 正常發行。
  2. 觀察 3–5 期：
     - 主編是否被問就換稿（試跑時三題都換）。
     - 總編會不會駁回。
     - 仲裁判誰贏的比例。
     - 如果換稿過多，可以考慮在答辯提示詞強調「堅持也是選項」。這會改 `request_hash`，只影響開啟後的期數。
  3. Lab 兩份試跑 DB（各約 690 MB）看完回放可以刪。

## 本次變更（2026-11-29 早 — 拆 `orchestrator.py` 第 5 段 `review.py`＋`trace.py`，佇列第 15 項 P3-3 完成，`claude-auto`，自動開發）

純重構，沒有開關、沒呼叫模型、沒碰 DB。介面見 `docs/v5/DAILY_EDITION.md`「PR #1 整合介面」的 `review.py`／`trace.py`。

- ✅ 新檔 `daily/mas/review.py`（382 行）：原 `orchestrator.py` 第 248–580 行連續一段的 9 個函式（`cleared_item_ids`、`_cleared_payload`、`_draft_from_template`、`review_one`、`reporter_draft`、`_checker_relevance_prompt`、`_check_and_maybe_revise`、`_revise`、`_checker_llm`）。新檔 `daily/mas/trace.py`（50 行）：`format_trace`（CLI `trace`，只讀）。`orchestrator.py` 以同名重新匯出，941 → **577 行（≤600，P3-3 目標達成）**；順手移除 orchestrator 裡因此不再用到的 10 個 import（確認沒有測試或腳本從 orchestrator 取這些名稱）。
- 📌 函式本體逐字搬移：用 `ast` 依定義範圍切出，以 `tokenize` 對留在 orchestrator 的 `_ask`、`_degrade`、`_quota_left`、`_evidence_block`、`CHECKER_MODES`、`irrelevant_sources` 加 `orch.` 前綴（f-string 內的 5 處另外補）；把 `orch.` 去掉後和原本 333 行 `diff` 相同，`format_trace` 34 行原樣相同。`irrelevant_sources` 改查 `orch.irrelevant_sources`，`test_checker_zh_fragments` 對 `orchestrator.irrelevant_sources` 的 patch 照舊有效；`front.py`／`desk_v3.py` 的 `orch._revise`、`orch._check_and_maybe_revise` 透過重新匯出照舊可用。提示詞與 schema 沒動，錄音重播、回歸集都過，`request_hash` 沒變。
- 📌 `run.py`（1,157 行）沒拆：佇列寫「視剩餘時間再拆」，發表前不再動線上主流程，留待發表後再評估。
- 測試：`tests/test_mas_module_split.py` 加 4 個（9 個名稱＋`format_trace` 重新匯出是同一物件且定義在新模組、五種 import 順序都能在新直譯器載入、`trace.py` 不 import orchestrator／llm／store、`reporter_draft` 走 patch 過的 `orchestrator._ask`／`_quota_left` 並降級成模板稿）；既有測試沒改；worktree 全套 661 passed／7 skipped、ruff 通過。
- ✅ 併入 main（`dd2a27c`，2026-11-29 07:05 fast-forward）並 `newsroom-reload`（07:10:04，選在每刻鐘第 10 分）：production 全套 664 passed／4 skipped；log 五個 job 註冊、scheduler Python process 1 個（另兩個是 uv 與 caffeinate 包裝層），沒有 `codex version guard` 行（`DAILY_WRITER=gemini` 跳過），重載後無 ERROR／Traceback；收集 tick 落在每刻鐘 10:08。11/30 06:00 準備是 P3-3 拆完後第一期。

## 本次變更（2026-11-28 夜 — 撰稿模型改 Gemini，已切換 production，志晨要求）

志晨想用 Google AI Pro 每月 10 美元 Cloud 額度改打 Gemini API。試跑只在 Lab 複本 `~/Documents/Developer/Lab/rt-data-1123/gemini-trial/`；結果與做法見 `docs/eval/gemini_trial.md`。

- ✅ `GeminiClient`：送 `responseJsonSchema`（原本丟掉 schema）與 `thinkingConfig.thinkingLevel`（新設定 `GEMINI_THINKING_LEVEL=low`）；`MAX_TOKENS` 視為失敗；輸出詞元含思考詞元；回應的 `modelVersion` 寫進 `llm_records.model_version`。M 組統計 `llm_requests`／`role_calls` 改成 codex＋gemini 都算。
- ✅ 每期準備前 `GeminiClient.probe()`，402／429／403／連不上就**整期用模板稿並記 ERROR**（`run._resolve_writer_mode`），不再一篇篇失敗 30 次；試跑時付費設定沒好，整期 30 次 402。**志晨決定不留 Codex 備援**（要升級 codex CLI）。
- 📌 同一期（11/24 M 組）比較：Flash-Lite 有英文稿、把修稿說明寫進導言，不可用；3.1 Pro 思考太多、記者稿截斷且有英文稿；**`gemini-3.8-flash` 33 次全成功、無英文、無外洩，平均 4.7 秒（Codex 8.8）**，P 影子 5 次全成功。`GEMINI_DAILY_MODEL` 預設改成 `gemini-3.8-flash`。⚠️ `gemini-3.7-flash` 會被服務端轉到 3.8。
- 📌 成本估約 2 美元／月（推出價到 12/31），1/1 起據報加倍約 4 美元／月。
- 測試：`tests/test_gemini_client.py`（10 個）；ruff 通過。
- ✅ 併入 main 並切換（志晨同意）：production `.env` 改 `GEMINI_API_KEY`（付費 key）、`GEMINI_REQUESTS_PER_MINUTE=30`，加 `DAILY_WRITER=gemini`、`GEMINI_DAILY_MODEL=gemini-3.8-flash`、`DAILY_MODEL_VERSION=gemini-3.8-flash | thinking=low`；原檔備份 `~/Documents/Developer/Lab/rt-data-1123/env.bak-1128`。main `50d08f0`，production 全套 660 passed／4 skipped；2026-11-28 21:10:05 `newsroom-reload`：五個 job 註冊、scheduler Python process 1 個，沒有 `codex version guard` 行（`DAILY_WRITER=gemini` 跳過）；收集 tick 落在每刻鐘 10:09，不會撞 06:00 準備。
- ✅ Lab 清理（志晨同意，2026-11-28 21:30，移到 `~/.Trash/lab-cleanup-20261128/`，約 3.9 GB；清空垃圾桶前可救回）：`gemini-trial/` 五份試跑複本與 `.env.trial`、`desk-v3-demo/demo-fixedclock.db*`（作廢的第一次試跑）；另移除已併入的 worktree `rt-wt-gemini`＋分支 `feat/gemini-writer`、空資料夾 `rt-data-1106`／`rt-data-3d`。**留著**：`rt-backup/`（`DB_BACKUP_DIR`）、`rt-data-1123/reddit_tracker.db`、`exp2-*`、`env.bak-*`、`desk-v3-demo/demo.db`（`scripts/export_replay_fixture.py` 用）、`reddit_tracker_backups/`、`rt-wt-auto/`、實驗一時期的小檔（發表後再清）。
- ℹ️ 11/29 06:30 有一次性定時任務 `reddit-tracker-gemini-first-edition-check` 唯讀檢查第一期，結果補在下一行之後。
- ➡️ 看 11/29 06:00 準備：log 不能有 `gemini unavailable`，`llm_records` 應全是 `provider=gemini`、`model_version=gemini-3.8-flash`。報告（`docs/report.md`）要註明試刊與實驗一～三用 Codex、11/29 起線上改 Gemini。Codex CLI 不再是線上依賴，可以升級（只影響重跑實驗腳本時的版本比對）。
- ℹ️ 11/29 06:00 結果：正常。準備 06:00:00→06:02:43 跑完（edition id=34，`drafted`，`articles=12 degraded=[]`，P 影子 06:00:54 寫出），log 無 `gemini unavailable`／`call failed`／`MAX_TOKENS`／HTTP 4xx/5xx／Traceback，準備期間收集無 `database is locked`（最後一次是 11/26）。`llm_records` 29 筆全 `gemini`／`gemini-3.8-flash`、全成功：M 24 筆 in 10,325／out 5,178，平均 4.4 s、最大 7.3 s；P 5 筆 in 11,712／out 4,187，平均 10.1 s、最大 24.5 s。12 篇全 `writer=mas`、中文字比例 0.84–0.99、沒有修稿說明外洩、`why_it_matters` 無空白。估成本約 0.052 美元（M 0.027＋P 0.025）。

## 本次變更（2026-11-28 晚 — 拆 `orchestrator.py` 第 4 段 `front.py`，佇列第 15 項 P3-3，`claude-auto`，自動開發）

純重構，沒有開關、沒呼叫模型、沒碰 DB。介面見 `docs/v5/DAILY_EDITION.md`「PR #1 整合介面」的 `front.py`。

- ✅ 新檔 `daily/mas/front.py`（366 行）：原 `orchestrator.py` 第 894–1210 行連續一段的 10 個函式（`_section_pitches`、`_conflicts`、`_story_card`、`_current_front`、`merge_t1_decision`、`_resolve_t1`／`_resolve_t3`、`_maybe_shorten_lead`、`_copy_confirm`、`_copy_edit_front`）加常數 `LEAD_MAX_CHARS`。`orchestrator.py` 以同名重新匯出，1,246 → 941 行。
- 📌 函式本體逐字搬移：用 `ast` 依定義範圍切出，以 `tokenize` 只對名稱 token 加 `orch.` 前綴；把 `orch.` 去掉、`layout.layout_limits` 換回 `layout_limits` 後和原本 317 行 `diff -b` 相同。留在 orchestrator 的 `_ask`、`_revise`、`apply_decision`、`slots_from_pitches`、`_quota_left`、`_attach_fulltext`、`rich_fields`、`_default_pitches`、`SECTIONS`、`GLOBAL_TOP_N`、`build_evidence_from_ids` 都用 `orch.X` 在呼叫時查找，`test_full_evidence`／`test_mas_story_pool` 對 `orchestrator.build_evidence_from_ids` 的 patch 照舊有效。
- 📌 `_section_pitches` 的 `layout_limits` 改查 `layout.layout_limits`（同 desk_v3）；`orchestrator.layout_limits` 保留為重新匯出（`test_pipeline_ignores_open_layout_switches` 兩邊都 patch，照舊有效）。log 名稱沿用 `reddit_tracker.daily.mas.orchestrator`，`newsroom.log` 的訊息不變。提示詞與 schema 沒動，錄音重播、回歸集（含 `tests/regression/e11_replay.py` 的 `_copy_edit_front`）都過，`request_hash` 沒變。
- 測試：`tests/test_mas_module_split.py` 加 3 個（11 個名稱重新匯出是同一物件且定義在 `front`、`front`／`desk_v3`／`orchestrator` 三種 import 順序都能在新直譯器載入、`_section_pitches` 讀 patch 過的 `layout` 與 `orchestrator._ask`）；既有測試沒改；worktree 全套 648 passed／7 skipped、ruff 通過。
- ✅ 併入 main（`c43f85b`，2026-11-28 19:04 fast-forward）並 `newsroom-reload`（19:04:55）：production 全套 651 passed／4 skipped；log 有 `codex version guard ok`、五個 job 註冊、scheduler Python process 1 個（另兩個是 uv 與 caffeinate 包裝層）。舊 process 在 19:04:23 那次收集途中收到 signal 15 結束，新 process 啟動即補跑收集（19:05:06 `sources=49 ok=49 new=73`）。11/29 06:00 準備是拆分第 4 段後第一期。
- ➡️ 下一段（應是最後一段）：記者／查核流程搬到 `review.py`（`cleared_item_ids`、`_cleared_payload`、`_draft_from_template`、`review_one`、`reporter_draft`、`_checker_relevance_prompt`、`_check_and_maybe_revise`、`_revise`、`_checker_llm`，原 256–570 行約 315 行）→ orchestrator 約 630 行；再把 `format_trace`（約 35 行）或 `noise_hold` 一併移出即 ≤600。注意：`title_context`／`irrelevant_sources` 被測試 patch 在 `orchestrator` 上，`_check_and_maybe_revise` 搬走時要改成 `orch.irrelevant_sources` 查找；`front.py`／`desk_v3.py` 裡的 `orch._revise`、`orch._check_and_maybe_revise` 透過重新匯出仍可用。

## 本次變更（2026-11-28 午 — 拆 `orchestrator.py` 第 3 段 `desk_v3.py`，佇列第 15 項 P3-3，`claude-auto`，自動開發）

純重構，沒有開關、沒呼叫模型、沒碰 DB。介面見 `docs/v5/DAILY_EDITION.md`「PR #1 整合介面」的 `desk_v3.py`。

- ✅ 新檔 `daily/mas/desk_v3.py`（594 行）：原 `orchestrator.py` 第 879–1417 行連續一段的 14 個函式（開放版面 `guard_open_pitches`／`_open_section_pitches`、刪稿 `program_trim`／`_section_counts`／`guard_trim`／`_trim_edition`、申訴 `appeal_section`／`guard_appeal_ruling`／`_appeal_trim`、版面審稿 `_front_ids`／`guard_page_proposal`／`_page_review`、總編退稿 `guard_eic_requests`／`_eic_revisions`）。`orchestrator.py` 以同名重新匯出，1,771 → 1,246 行。
- 📌 函式本體逐字搬移：把 `orch.`／`layout.` 前綴去掉後和原本 539 行 `diff` 相同。共用的 `_ask`、`_check_and_maybe_revise`、`apply_decision`、`rich_fields`、`_story_card`、`_quota_left`、`_evidence_block`、`_default_pitches`、`section_pool`、`SECTIONS`、`GLOBAL_TOP_N` 留在 orchestrator，`desk_v3` 用 `orch.X` 在呼叫時查找；`from . import orchestrator as orch` 放在 `desk_v3` 檔尾，兩個模組誰先 import 都能載入（測試用新的直譯器各試一次）。
- 📌 `_trim_edition` 改用 `layout.layout_limits()` 查設定（測試 patch `layout` 模組就生效）；`_section_pitches` 還在 orchestrator，`test_pipeline_ignores_open_layout_switches` 同時 patch 兩邊，照舊有效。提示詞與 schema 沒動，錄音重播、回歸集都過，`request_hash` 沒變。
- 測試：`tests/test_mas_module_split.py` 加 3 個（14 個名稱重新匯出是同一物件且定義在 `desk_v3`、兩種 import 順序都能載入、`_trim_edition` 讀 patch 過的 `layout`）；既有測試沒改；worktree 全套 645 passed／7 skipped、ruff 通過。
- ✅ 併入 main（`b35be9e`，2026-11-28 13:03 fast-forward）並 `newsroom-reload`（13:04:23）：production 全套 648 passed／4 skipped；log 有 `codex version guard ok`、五個 job 註冊、scheduler Python process 1 個（另兩個是 uv 與 caffeinate 包裝層）。`run.py` 是在 06:00 準備時才 import `mas.orchestrator`，import 順序已由測試在新直譯器驗過；11/29 06:00 準備是拆分第 3 段後第一期。
- ➡️ 下一段：`front.py`（`_section_pitches`、`_conflicts`、`_story_card`、`_current_front`、`merge_t1_decision`、`_resolve_t1`／`_resolve_t3`、`_maybe_shorten_lead`、`_copy_confirm`、`_copy_edit_front`，約 320 行）→ 再拆記者／查核流程（`review_one`、`reporter_draft`、`_check_and_maybe_revise`、`_revise`、`_checker_llm`，約 330 行）才會 ≤600。注意：`title_context`／`irrelevant_sources`／`build_evidence_from_ids`／`layout_limits` 被測試 patch 在 `orchestrator` 上，查它們的函式搬走時要改成 `orch.X` 查找。

## 本次變更（2026-11-28 早 — 拆 `orchestrator.py` 第 2 段 `checks.py`，佇列第 15 項 P3-3，`claude-auto`，自動開發）

純重構，沒有開關、沒呼叫模型、沒碰 DB。介面見 `docs/v5/DAILY_EDITION.md`「PR #1 整合介面」的 `checks.py`。

- ℹ️ 11/28 06:00 準備（P3-1 與第 1 段拆分後第一期）：06:06 備妥 12 篇、`degraded=[]`（id 33）；06:04 收集照 11/26 的修正延後，沒有撞鎖。
- ✅ 新檔 `daily/mas/checks.py`（約 210 行）：用 `ast` 依定義範圍逐字搬出 16 個純函式／型別（`Pitch`、`_Draft`／`_Checker`／`_Decision`、`_parse`、注入標記四個函式、`guard_pitches`、`irrelevant_sources`、`checker_says_same_event`、`_sid`、`checker_source_verdicts`、`_percent_values`、`_decision_problems`）與 3 個常數（`FRONT_CAPACITY`、`INJECTION_MARKERS`、`CHECKER_MIN_ZH_FRAGMENTS`）。`orchestrator.py` 以同名重新匯出，1,943 → 1,771 行。
- 📌 `irrelevant_sources` 的呼叫端（`_check_and_maybe_revise`）留在 `orchestrator`，`test_checker_zh_fragments` 對 `orchestrator.irrelevant_sources` 的 monkeypatch 仍有效；`guard_pitches` 的 log 名稱從 `…mas.orchestrator` 變成 `…mas.checks`（沒有測試或腳本依賴）。
- 📌 提示詞與 schema 沒動，錄音重播、回歸集都過，`request_hash` 沒變。
- 測試：`tests/test_mas_module_split.py` 加 2 個（19 個名稱重新匯出是同一物件、`checks.py` 不 import orchestrator／sqlalchemy／llm／models／store）；既有測試沒改；worktree 全套 642 passed／7 skipped、ruff 通過。
- ✅ 併入 main（`f9d45fa`，2026-11-28 07:04 fast-forward）並 `newsroom-reload`（07:10:13，選在每刻鐘第 10 分，收集 tick 落在 06:10 之後）：production 全套 645 passed／4 skipped；log 有 `codex version guard ok`、五個 job 註冊、scheduler Python process 1 個（另兩個是 uv 與 caffeinate 包裝層）。11/29 06:00 準備是拆分第 2 段後第一期。
- ➡️ 下一段：`desk_v3.py`（`guard_open_pitches`、`program_trim`／`guard_trim`／`_trim_edition`、`appeal_*`、`guard_page_proposal`／`_page_review`、`guard_eic_requests`／`_eic_revisions`）→ `orchestrator.py` ≤600 行。注意 `layout_limits` 被 monkeypatch 在 `orchestrator` 上，查它的函式要留在 orchestrator 或改成模組屬性查找。

## 本次變更（2026-11-27 晚 — 拆 `orchestrator.py` 第 1 段 `prompts.py`，佇列第 15 項 P3-3，`claude-auto`，自動開發）

純重構，沒有開關、沒呼叫模型、沒碰 DB。介面見 `docs/v5/DAILY_EDITION.md`「PR #1 整合介面」的 `prompts.py`。

- ✅ 新檔 `daily/mas/prompts.py`（210 行）：原 `orchestrator.py` 第 57–257 行的 32 個常數（各角色 `*_SYSTEM`／`*_SUFFIX`、`*_SCHEMA`、`EVENT_RELATIONS`／`EVENT_RELATION_KEEP`、`EIC_REVISION_MAX`、`EIC_REQUEST_DETAIL_CHARS`）逐行搬出，不 import 任何模組。`orchestrator.py` 以同名重新匯出，2,110 → 1,943 行。
- 📌 搬移前後把 32 個常數 `json.dumps` 比對，sha256 相同（`1abb29d7…`）；錄音重播與回歸集都過，`request_hash` 沒變。
- 📌 測試 monkeypatch 的名稱（`build_evidence_from_ids`、`title_context`、`layout_limits`、`irrelevant_sources`）都是 `orchestrator` 內函式查的全域名稱，之後搬函式時要讓呼叫端留在同一模組，或改成 `module.name` 查找，否則 patch 會失效。
- 測試：新增 `tests/test_mas_module_split.py`（3 個：重新匯出是同一物件、角色提示詞齊全、`prompts.py` 不 import）；既有測試沒改；worktree 全套 640 passed／7 skipped、ruff 通過。
- ✅ 併入 main（`ede1754`，2026-11-27 19:03 fast-forward）並 `newsroom-reload`（19:04:11）：production 全套 643 passed／4 skipped；log 有 `codex version guard ok`、五個 job 註冊、scheduler Python process 1 個（另兩個是 uv 與 caffeinate 包裝層）。11/28 06:00 準備同時是 P3-1 與這次拆分後的第一期。
- ➡️ 下一段：`checks.py`（`evidence_has_injection`、`guard_*`、`irrelevant_sources`、`checker_source_verdicts`、`_decision_problems` 等純函式）→ `desk_v3.py`（open pitch／trim／appeal／page review／EIC 退稿）→ `orchestrator.py` ≤600 行。

## 本次變更（2026-11-27 午 — `run_mas` 只為候選池建 Story，佇列第 14 項 P3-1，`claude-auto`，自動開發）

沒有開關（純效能修正，選稿結果不變）；沒呼叫模型、沒碰 production DB，比對用 `rt-data-1123` 複本（`immutable=1`）。介面見 `docs/v5/DAILY_EDITION.md`「PR #1 整合介面」的「只為候選池建 `Story`」。

- ✅ `daily/mas/orchestrator.py`：新增 `mas_story_keepers(candidates, existing, has_evidence)`＋`GLOBAL_TOP_N=10`。自動選稿時先懶建證據包，只為各內版 `section_pool`（有證據、kind 合規，配額 × 2＝8 篇）、全站分數前 10（三內版，不論有無證據）、重跑時既有的列建 `Story`；池外候選連證據包都不建。新列依快照順序建，id 平手與穩定排序和舊做法相同。測試自己傳 `pitches` 時照舊全部建列。
- 📌 先確認分版主編只看這些：固定名額（`_default_pitches`＝`select_articles`，池的子集＋`global_top10`）、`MAS_OPEN_LAYOUT`（`section_pool`＋`global_top10`）、`_trim_edition` 只看已提案的稿；其他讀 M 組 `Story` 的地方（`blind._written`、`replay`、`recheck_factcheck`、`verify_t1_t3`）都只取有版本或刊出的稿。
- 📌 複本比對 `scripts/check_mas_story_pool.py --db <複本>`：10/31–11/23 共 24 期，新舊集合**逐期相同**，每期 M 組 `stories` 從 2,693–5,846 列降到 **24 列**（全站前 10 每期都已在池內）；實際寫過稿的 12 篇都在集合裡。
- ⚠️ 行為差異只有兩點：story_id 數字變小（提示裡的 story_id 本來就隨 DB 狀態變，錄音重播測試與回歸集都過）；`daily trace --cluster <池外 cluster>` 會回「找不到」。
- 測試：`tests/test_mas_story_pool.py`（5 個：每版池跳過無證據稿、前 10 只含內版、200 組隨機快照和「全部建列」比對相同、既有列占位不回傳、`run_mas` 只建 24 列且池外不建證據包）；worktree 全套 637 passed／7 skipped、ruff 通過。
- ✅ 併入 main（`c9d228c`，2026-11-27 13:07 fast-forward）並 `newsroom-reload`（13:07:54）：production 全套 640 passed／4 skipped；log 有 `codex version guard ok`、五個 job 註冊、scheduler Python process 1 個（另兩個是 uv 與 caffeinate 包裝層）。
- ℹ️ 11/27 06:00 準備（重載前的舊程式）：06:05 備妥 12 篇、`degraded=[]`（id 32），08:35 發行（Telegram 561、562）；06:00–09:59 log 沒有 `database is locked`，11/26 的收集延後修正生效。
- ➡️ 11/28 06:00 是新程式第一期，要看 log：M 組正常備妥 12 篇、`degraded=[]`。下一項：第 15 項 P3-3 拆 `orchestrator.py`。

## 本次變更（2026-11-27 早 — desk-v3 高互動 demo 期，佇列第 13 項，`claude-auto`，自動開發）

在 Lab 另一份複本 `~/Documents/Developer/Lab/rt-data-1123/desk-v3-demo/demo.db` 開 `MAS_RICH_CONTEXT`／`MAS_OPEN_LAYOUT`／`MAS_MORE_INTERACTION` 跑 2026-11-24 一期 M 組 prepare（Codex 45 次，額度檔在該目錄）；沒碰 production DB／`.env`／`data/work/`，線上開關都沒動。細節與對照表見 `docs/pr/desk-v3.md`「高互動 demo 期」。

- ✅ fixture `tests/fixtures/replay/2026-11-24_mas_desk_v3.json`＋匯出工具 `scripts/export_replay_fixture.py`（`--compare` 印 R4 數字對照 Markdown 表）＋測試 `tests/test_replay_desk_v3_fixture.py`（5 個）。
- 📌 對 11/19（全關）：稿件 12 → 17（各版 4／7／6 由主編決定）、訊息 34 → 50、查核員異議 2 → 4、修稿完成 3 → 6、模型呼叫 30 → 45；總編退稿（C3）2 次。全期沒超過 18 篇，所以 TRIM／APPEAL 沒出現。簡報推薦 story 108592 的協商串（查核員異議 → 修稿 → 總編退稿 → 修稿 → 再異議 → 再修 → 放行）。
- ⚠️ 不能用 CLI `--now` 做 demo 期：訊息走重編時鐘、模型呼叫走真實時間，回放時間序會錯亂。改用 `run._live_clock.set(True)` 後呼叫 `prepare_daily(now=…)`（腳本在 demo 目錄 `run_live.py`）。
- ⚠️ 既有行為：查核員 LLM 回 OK 時不發 RELEASE，回放協商串那篇沒有結局（108605）。要補得動線上訊息流，沒做。
- 測試：worktree 全套 632 passed／7 skipped、ruff 通過。
- ✅ 併入 main（`d4a6323`，2026-11-27 07:22 fast-forward）：production 全套 635 passed／4 skipped；只動 docs／tests／scripts／md，**不重載**。
- ➡️ 下一步：第 14 項 P3-1 `run_mas` 只為候選池建 `Story` 列。

## 本次變更（2026-11-26 晚 — 查核員事件四分類，佇列第 12 項 (3)，`claude-auto`，自動開發）

新開關 `FACT_CHECKER_EVENT_CLASSES`（預設關閉，`.env` 沒動）；沒碰 production DB。驗證在 `~/Documents/Developer/Lab/rt-data-1123/exp2-c4/`（從 `exp2-cplus` 複製 `cases.json`、`v1.json`、`results_c.json`、`ledger.db`），新的 Codex 呼叫 16 次，額度檔在該目錄。介面見 `docs/v5/DAILY_EDITION.md`「事件四分類」。

- ✅ `daily/mas/orchestrator.py`：`CHECKER_EVENT_CLASS_SUFFIX`／`CHECKER_EVENT_CLASS_SCHEMA`（`sources[].relation` ∈ `SAME_EVENT|FOLLOW_UP|UNRELATED|ROUNDUP`），`checker_source_verdicts` 依 `EVENT_RELATION_KEEP` 對應留／刪；`review_one(event_classes=None)` 讀設定，傳到 `_check_and_maybe_revise` 與 desk-v3 總編退稿重驗；優先於 `FACT_CHECKER_PER_SOURCE`。關閉時請求逐字不變（錄音重播、回歸集都過）。
- ✅ 實驗二工具：`run_ablation(event_classes=True)`＝(c4)、`scripts/run_exp2.py ablation|ablation-report --event-classes`（`results_c4.json`，不覆蓋 (c+)）。
- 📌 (c4) 結果寫進 `docs/eval/exp2_results.md`「課後補充消融：(c4) 事件四分類」：同 8 篇擋下 **7/7**（(c) 6/7、(c+) 5/7）、連帶誤刪 **3 → 1**；H-T767、H-T807 都擋下。新的誤刪是 H-T807 S2（另一位評論者評同一場辯論，被判 UNRELATED）。
- ⚠️ **提示詞是看過 (c+) 錯誤後寫的**（UNRELATED 的例子「事後另做的民調、旁人隔空喊話」對應 H-T807／H-T767），兩篇保留集案例已不算保留，不能當泛化成績；報告要提只能說「事後修正、離線驗證」。
- ℹ️ 沒有出現 FOLLOW_UP／ROUNDUP。E01 停在 `challenged` 是記者 v2 多寫「25」（抽樣差異），與分類無關。
- ⚠️ 開之前至少要：把 UNRELATED 說明改成不靠「做事的人」（評論、分析算同次事件），在複本跑一期 M 組看誤刪；和 `FACT_CHECKER_ZH_FRAGMENTS`、`MAS_FULL_EVIDENCE` 的開啟條件一起決定（三者都會改 `request_hash`）。
- 測試：`tests/test_checker_event_classes.py`（11 個）；worktree 全套 627 passed／7 skipped、ruff 通過。
- ✅ 併入 main（`b0909eb`，2026-11-26 19:09 fast-forward）並 `newsroom-reload`（19:10:20）：production 全套 630 passed／4 skipped；log 有 `codex version guard ok`、五個 job 註冊、scheduler Python process 1 個（另兩個是 uv 與 caffeinate 包裝層）；重載後第一輪收集正常。`FACT_CHECKER_EVENT_CLASSES` 沒開，線上行為不變。
- ➡️ 下一步：第 13 項 P2-2 desk-v3 高互動 demo 期（選做；要在複本跑 M 組 prepare）。

## 本次變更（2026-11-26 下午 — 前端精修交給 grok，Claude 驗收）

grok CLI（`dontAsk`＋白名單）在 worktree `rt-wt-front` 分支 `feat/frontend-polish`（`fd821ff`）改了四個檔，只動樣式與版面，沒碰 `replay.py` 資料、提示詞、`request_hash`、`telegram_digest`。

- `office.html`：開頁就看得到六個座位與名牌，訊息種類有圖例與各自的紙張／泡泡顏色，右側面板放大；`only=1`、`speed`、`C` 鍵照舊。
- `render.py`：報紙式襯線標題（系統字型堆疊，沒有外部資源）、「為什麼重要」框、淺色／深色、期別列表新的在前；日報文字內容和舊版逐字相同。
- `newsroom_page.py`：CSS 變數主題、訊息列依種類上色；狀態標籤 `HOLD` 改顯示「暫扣」（按鈕 value 與「核准／HOLD」按鈕字沒變，`docs/demo_script.md` 不用改）。
- `web.py`：`_newsroom_bar` 改樣式；**修 `/daily/index.html` 回 422**（原本被 `{edition_date}.html` 吃掉）。
- ✅ 併入 main（merge commit，2026-11-26 14:55）並 `newsroom-reload`（14:55:16；`render.py` 由排程器 in-process 載入，所以要重載）：production 全套 619 passed／4 skipped、ruff 通過；log 有 `codex version guard ok`、五個 job、scheduler Python process 1 個。收集 tick 仍在每刻鐘第 10 分（06:10），避開 06:00 準備。
- ⚠️ 已知：手機版右下回放入口會蓋到一點內文；3D 頁持續動畫讓 Chrome 無頭截圖卡住（只影響截圖，不影響瀏覽）。11/27 那期是第一份新版面，Telegram 附件也一樣。

## 本次變更（2026-11-26 午 — 查核員點名承認中文片段，佇列第 12 項 (2)，`claude-auto`，自動開發）

新開關 `FACT_CHECKER_ZH_FRAGMENTS`（預設關閉，`.env` 沒動）；沒呼叫模型、沒碰 production DB，離線比較用 `rt-data-1123` 複本（`immutable=1`）。介面見 `docs/v5/DAILY_EDITION.md`「查核員刪來源」的「中文片段」。

- ✅ `irrelevant_sources(evidence, day_context=None)`：給了當天的 `EntityContext`，S1 與來源共有當天少見的中文片段、合成後 **≥ 2 段互不相連**（`CHECKER_MIN_ZH_FRAGMENTS`）就不點名。`run_mas` 打開開關時建 `title_context`（`MAS_FULL_EVIDENCE` 開著就共用同一份），傳到 `review_one`、修稿重驗、desk-v3 總編退稿重驗。`collection/entities.py` 抽出 `rare_shared_fragments`，聚合的 `shared()` 改呼叫它，行為不變。
- ⚠️ **和佇列寫法不同：只看篇數 < 5% 分不開 5330。** 11/01 高雄辯論與台北辯論共有「市長選」41 篇、「長選戰」26 篇（當天 12,805 篇），比 N-44224 的「李四川」56、「蘇巧慧」64 篇還少見（選舉期間候選人名很常見），任何篇數門檻都會一起放掉。所以加了「至少兩段」：「市長選戰」是一段，「李四川」「蘇巧慧」是兩段。
- 📌 離線比較（`scripts/eval_checker_fragments.py`，10/31–11/01 的 10 篇＋實驗二 25 案）：N-44224、N-54434、N-44245、N-48575 和 10/31–11/01 的 14、5327、5331 等不再點名，有標註案例裡少點名的同一事件來源 **10 個**；5330 高雄辯論、5455、E01–E05 的無關來源照樣點名。**真無關但不再點名 1 個：H-T807 S3**（同樣是沈伯洋、蔣萬安，不同事件），名字分不出來，要靠 (3) 事件四分類。N-48569（只有「提彈劾案」一段）、N-69866（只有「董事會」）仍點名，照舊交給查核員 LLM。
- ⚠️ 打開的代價：不再點名的稿就不問查核員 LLM（H-T807 這種會直接過），也會改 `request_hash`。建議 (3) 做完、在複本跑一期 M 組比對後再決定開不開；實驗二與凍結的數字不受影響（`eval/exp2.py` 不傳 context）。
- 測試：`tests/test_checker_zh_fragments.py`（9 個：關閉不變、兩段放行、一段不放行、常見片段不算、只會少點名、`review_one` 不再叫查核員、5330 照樣 CHALLENGE、`run_mas` 只在開關打開時傳 context）；worktree 全套 614 passed／7 skipped、ruff 通過。
- ✅ 併入 main（`87efc1f`，2026-11-26 13:07 fast-forward）並 `newsroom-reload`（13:07:59）：production 全套 617 passed／4 skipped；log 有 `codex version guard ok`、五個 job 註冊（三個核心＋`db_backup`＋`daily_startup_catchup`）、scheduler Python process 1 個；重載後第一輪收集正常。`FACT_CHECKER_ZH_FRAGMENTS` 沒開，線上行為不變。
- ➡️ 下一步：第 12 項 (3) 查核員提示詞加事件四分類（同次事件／後續進展／無關／彙整稿；開關後面，會改 `request_hash`），用 H-T807、H-T767 驗證。

## 本次變更（2026-11-26 上午 — 四位 agent 檢查後的修正，互動 session，分支 `fix/ops-1126`）

志晨要求把四位 agent（claude／gpt／gemini／grok）檢查提出的改進做完。worktree `~/Documents/Developer/Lab/rt-wt-ops`（`fix/ops-1126`，含 grok 的 `fix/guards-1126` 合併）；605 passed、7 skipped，ruff 乾淨。

- ✅ **已部署**（志晨 11/26 同意）：10:25 fast-forward 併入 main（`9373a41`），production 全套 608 passed／4 skipped；`newsroom-deploy` 10:25:14（DB 備份 `reddit_tracker.backup-20261126-102514.db`）→ log 有 `codex version guard ok`、三個 job 註冊、scheduler Python process 1 個；重載後第一輪 `sources=42 ok=42`，Guardian 不再 403。已 push origin/main。10:30 志晨同意後 `.env` 加 `DB_BACKUP_DIR=/Users/leroy/Documents/Developer/Lab/rt-backup`、`DAILY_STARTUP_CATCHUP_MINUTES=180`、`DAILY_WITHHOLD_CHALLENGED=true`（原檔 `rt-backup/env.bak-1126`），`newsroom-reload` 10:30:47：五個 job（多 `db_backup` 09:30、一次性 `daily_startup_catchup`，當天已發行所以沒動作）。`NUMBER_CHECK_V2` 仍關（待複本重跑一期）。`rt-wt-ops`／`rt-wt-guards` worktree 與兩個本地分支已刪。11/27 06:00 要看 log 有沒有 `source collection deferred`、不再 `database is locked`。

- **06:00 撞鎖改程式修**（`newsroom/scheduler.py`）：準備期間到期的收集延後、準備結束（成功或失敗）立刻補一輪；準備開始前先等進行中的那輪寫完（最多 300 秒）；收集不會兩輪重疊。重載時間不用再挑。手動 CLI `daily prepare` 不在保護範圍。
- **冷啟動補做** `DAILY_STARTUP_CATCHUP_MINUTES`（預設 0＝關）：啟動時在準備～發行時刻之間且當天沒有版次就補準備；發行時刻後 N 分鐘內仍是 `drafted` 就補發；`publishing`／`delivery_failed` 只記 ERROR。
- **每日備份** `DB_BACKUP_DIR`（預設空＝關）、`DB_BACKUP_KEEP=3`、09:30：SQLite online backup＋`quick_check`；手動 `uv run python -m reddit_tracker.backup --dir …`。已手動備份一次：`~/Documents/Developer/Lab/rt-backup/reddit_tracker-2026-11-26.db`（728 MB，含 11/26 那期）。⚠️ Time Machine 目的地掛載失敗（`tmutil latestbackup`），異地備份要志晨處理。
- **來源**：Guardian 五個來源加 `user_agent`（見「線上現況」）；`hn-api-top`（`method: json`，collector 沒實作）改成停用並註明，測試鎖住「啟用來源都抓得到」（數據版證交所 JSON 由 `daily/market.py` 讀，排除）。
- **核可路由只收 POST**（`web.py`）：表單自己解析 urlencoded，不需要 `python-multipart`；回放頁表單改 `method="post"`。
- **three.js 本機化**：`reddit_tracker/daily/vendor/three.module.js`（0.160.0，sha256 與 jsDelivr 套件清單一致，MIT 授權檔一起放），發表教室斷網也能開 3D 編輯室。
- **grok（`fix/guards-1126`）**：`DAILY_WITHHOLD_CHALLENGED`（預設關；關核可時 `challenged` 只出標題、標「暫扣」）、`NUMBER_CHECK_V2`（預設關；數字核對排除日期時間片段、認 m／mn／k／trillion／千）、Telegram 摘要／HTML 各自入庫訊息 ID，HTML 明確失敗只補 HTML，逾時標 `stats.delivery.needs_review` 不重送（沒改 schema）。
- **文件**：`PROGRESS.md` 10/30–11/23 的「本次變更」搬到 `docs/archive/PROGRESS_2026-10-30_to_11-23.md`（94→34 KB）；CLAUDE.md／AGENTS.md 的 codex 凍結字樣改成「2027-01-08 發表前」；README 設定鍵表、`.env.example`、`docs/v5/DAILY_EDITION.md` 已補。
- **刻意沒做**（四位一致）：拆 `orchestrator.py`、Story 只建候選池、VACUUM、開 desk-v3 或 `CLUSTER_ISOLATE_ROUNDUPS`、`newsroom.log` 輪替（launchd 導 stdout，4 MB 不急）。佇列第 12 項 (2)(3) 留給自動開發照排。
- ➡️ 部署建議：fast-forward 併入 main → `.env` 加 `DB_BACKUP_DIR=/Users/leroy/Documents/Developer/Lab/rt-backup`、`DAILY_STARTUP_CATCHUP_MINUTES=180`、`DAILY_WITHHOLD_CHALLENGED=true` → `deploy/install_launchd.sh newsroom-deploy`。`NUMBER_CHECK_V2` 會改哪些稿被點名，建議先在複本重跑一期再開。

## 三項決定（2026-11-24 傍晚 — 志晨 16:5x 回「你來決定」，互動 session）

1. **M 組證據包：修，但不開**。新增 `MAS_FULL_EVIDENCE`（預設關閉，`.env` 沒動）：帶當天 context、白名單改認各來源實際文章網域。複本重建 84／84 篇和 P 一致（255 → 416 個來源）；介面與限制見 `docs/v5/DAILY_EDITION.md`「證據包對齊」。
   - 不開的理由：試刊與實驗三是關閉狀態跑的，開了會讓線上行為和已寫好的實驗數字不同；而且查核員的中文點名（佇列第 12 項 (2)）還沒修，多給來源會多誤刪。
   - ➡️ **開啟條件**：第 12 項 (2) 做完、用複本跑一期 M 組比對過，再問志晨改 `.env`（自動開發不改 `.env`）。
2. **push：做**。push 前掃過 `origin/main..main` 的新增行，沒有金鑰、token、電話、學號。
3. **P3-2 DB 瘦身：2027-01-08 發表前不做**（不可逆、動正式 DB，發表前沒有好處）；發表後仍要志晨當下同意才做。佇列第 16 項維持 👤。
- 測試：`tests/test_full_evidence.py` 5 個；worktree 全套 535 passed／7 skipped、ruff 通過；關閉時請求不變（錄音重播與回歸集都過）。

- ✅ 併入 main 並重載 newsroom（2026-11-24 17:01）：production 全套 538 passed／4 skipped；log 有 `codex version guard ok`、三個 job 註冊、scheduler Python process 1 個。`MAS_FULL_EVIDENCE` 沒開，線上行為不變。main 隨後 push 到 origin。

## 本次變更（2026-11-26 早 — 彙整稿不併入事件，佇列第 12 項 (1)，`claude-auto`，自動開發）

新開關 `CLUSTER_ISOLATE_ROUNDUPS`（預設關閉，`.env` 沒動）；沒呼叫模型、沒碰 production DB，離線驗證用 `rt-data-1123` 複本（`immutable=1`）。規則與完整數字見 `docs/v5/CLUSTERING.md`「彙整稿不併入事件」。

- ✅ `collection/entities.py::is_roundup_title`＋`MergeRules.isolate_roundups`：聚合時彙整稿自成事件、也不當橋；`desk_merges` 不拿彙整稿的標題與別名當合併依據（T523 是中英配對，只改聚合擋不住 LLM 第二意見那條路）。
- ✅ 用實驗一的 `simulate` 重跑 40,618 篇：關閉時 100／100 組和凍結的 `c_merged` 相同；打開時只有 T457、T523 由「合併」變「沒合併」（標註都是「不是」）。併在別的事件裡的彙整稿 24 → 0；其他素材只有一個 NFL 事件被拆成兩個。
- ⚠️ **和佇列寫法不同：「懶人包」不算彙整稿。** 看複本裡的素材，懶人包、一次看幾乎都是單一事件的整理（產假延長、核電公投），併進該事件是對的；算進去會多拆對的合併。
- ⚠️ 規則是看過 test 錯誤以後寫的，**不能**拿來改 `exp1_results.md` 或當方法 C 的成績；簡報若要提，只能說「事後修正、離線驗證」。
- ℹ️ 中央社「早安世界》」「晚間影音新聞／」佔了 24 篇的一半：標題是頭條、看起來合併沒錯，但「早安世界》」內文列當天多則新聞，會把別的事件的數字帶進證據包，所以算彙整稿。打開後這些事件會少一篇中央社（`t1_count`、`item_count` 變小，`outlet_count` 只有在中央社沒有別的稿時才變）。
- ℹ️ 彙整稿自成事件後仍可能被選成一篇稿（只有一家出處、分數低），這次沒有擋選題。
- 測試：`tests/test_roundups.py`（35 個；fixture `roundup_1030.json`）；worktree 全套 576 passed／7 skipped、ruff 通過。
- ✅ 併入 main（`ecc956d`，2026-11-26 07:10 fast-forward）並 `newsroom-reload`（07:10:18）：production 全套 579 passed／4 skipped；log 有 `codex version guard ok`、三個 job 註冊、scheduler Python process 1 個；重載後第一輪 `isolated_roundups=0`（開關關著）。重載刻意選在第 10 分：收集 tick 從 06:01:44 移到每刻鐘的 10:18（06:10:18），在以往 06:00–06:08 的準備之後，11/27 06:00 要看 log 確認不再撞鎖。
- ➡️ 下一步：第 12 項 (2) 查核員 `irrelevant_sources` 接當天 EntityContext（N-44224、N-54434 不再誤點名；注意既有註解「『市長選戰』這種片段高雄、台北辯論都有」，要確認 5330 的高雄辯論仍被點名），再做 (3)。

## 本次變更（2026-11-25 晚 — README／PROGRESS 對齊，`claude-auto`，自動開發）

沒有改線上程式；沒呼叫模型、沒碰 production DB、沒讀 `.env`。

- ✅ README：測試數（11/25）、Alembic 最新 revision、設定鍵表補 16 個鍵（`MAS_NOISE_CHECK`、`MAS_FULL_EVIDENCE`、desk-v3 四個開關與護欄、`FULLTEXT_*`）、實驗工具補 6 支腳本與 exp2 的 `ablation`、文件索引補實驗結果／申請單／`docs/pr`、狀態與路線圖改成現況。
- ✅ README 更正不實敘述：「兩組差別只在撰稿與審稿方式」補上證據包參數不同；關閉核可時 `challenged` 稿會照發全文；`brew upgrade codex` 的說明不再寫「11/20 凍結前」。
- ✅ `.env.example` 同步補鍵（只有註解行，沒有改任何預設值）。`tests/test_config.py` 加檢查：`Settings` 的每個鍵都要出現在 README 與 `.env.example`，以後加開關漏寫會失敗。
- ✅ 本檔「線上現況」改成 11/25；查證時發現兩個線上問題（收集撞鎖、Guardian 403），寫在該節，**沒有動手修**。
- ℹ️ `CLAUDE.md`／`AGENTS.md` 的「Do not `brew upgrade codex` before the 11/20 freeze」字面已過期，規則檔由志晨決定要不要改。
- 測試：worktree 全套 541 passed／7 skipped；ruff 通過。
- ✅ 併入 main（`7b66760`，2026-11-25 19:05 fast-forward）：production 全套 544 passed／4 skipped；只動文件、`.env.example`、測試，沒有重載；scheduler Python process 1 個。
- ➡️ 下一步：第 12 項 P2-1 三個演算法盲區（新開關、預設關閉；可分次做）。

## 本次變更（2026-11-25 午 — 發表簡報與 Demo 腳本，`claude-auto`，自動開發）

資料庫另開複本（`rt-data-1123/demo-check.db`，用完已刪）起本機網頁，在瀏覽器走過腳本第 1、3、4 步（第 2 步看過畫面、第 5 步只比對影子版 HTML 內容）；沒呼叫模型、沒碰 production DB、沒讀 `.env`。

- ✅ `docs/demo_slides.md`：Marp 20 頁（正文 15＋問答附錄 5），依手冊 11.6 的 12 分鐘配置；轉成圖檢查過，沒有溢出（之後只改第 13 頁一句，沒有重轉）。數字取自 `docs/report.md`。產生 PDF：`marp --no-stdin docs/demo_slides.md --html --pdf -o slides.pdf`（少 `--no-stdin` 在非終端機會卡住；少 `--html` 方塊畫不出來）。
- ✅ `docs/demo_script.md`：事前準備（開資料庫與 `site/daily` **兩份複本**，因為表格版回放頁的「核准／HOLD」會寫資料庫並重畫網頁）、現場 5 分鐘六步、應變表、備援影片 5–8 分鐘逐字稿、口徑提醒。時間是估計，沒有排練過。
- ✅ v4 舊簡報與舊講稿移到 `docs/archive/demo_slides_v4.md`、`demo_script_v4.md`（只改連結與加註），README 索引同步。
- ✅ `office.html`：點過分頁按鈕後焦點留在按鈕上，`C`／`I`／方向鍵都沒反應（實際點出來的，Demo 會當場失靈）；改成只有空白鍵留給按鈕。只有 web 載入這個檔。
- ⚠️ **佇列原訂拿 11/19 當「跳 CHALLENGE → 改稿」示範，但那兩次異議都是誤報**：86093 的「11, 4000」是 `November 19` 與 `40m`（4,000 萬），86123 的「1500」是 `15mn`（1,500 萬）。腳本照實講成誤報；`docs/report.md` 3.5 補一句。86123 的查核員模型另外質疑 CNBC 那則，v2 正文拿掉了，但 CNBC 標題有提到德意志銀行，拿得對不對有爭議，來源清單也沒跟著改。
- ✅ **改用 11/01 科技版當「擋對」示範**：5455 v1 把 CNBC 的 Microsoft 財報預告寫進 Amazon 財報，查核員點名 S2，v2 刪除；P 影子稿 5326 用同一則 CNBC 把兩家公司寫成一篇。這是事後挑的單一案例、在試刊 7 期之外，**不改變**實驗三「7 期找不到 M 擋下、P 刊出的無關來源」的結論。同期 5330 刪對了高雄辯論（S3），但連同一場辯論的央廣（S2）也刪了，腳本沒有用它。案例判讀由 AI 工具做，沒有第二人複核。
- ℹ️ 數字檢查誤報可能比報告寫的多：54431（1,250 萬）、64572（3,000 萬）看起來也是單位換算，沒有對原始素材，所以沒有寫進報告。修法（排除日期片段、換算 m／mn／bn／萬／億）會改線上行為，要排進佇列、放開關。
- ℹ️ 11/01 的摘要卡不要拿來展示：最後一篇 11/06 才核可，`span_secs` 算成約 130 小時。
- 👤 剩：真人排練計時、錄備援影片、封面填姓名學號與指導老師、決定要不要把 three.js 0.160.0 放到本機（沒網路時 3D 出不來，右側分頁照常）。
- 測試：worktree 全套 539 passed／7 skipped；ruff 通過。
- ✅ 併入 main（`ea757fd`，2026-11-25 13:10 fast-forward）：production 全套 542 passed／4 skipped；沒有重載（`office.html` 只有手動起的 web 會載入，import 排程模組確認過）；scheduler Python process 1 個。
- ➡️ 下一步：第 11 項 P1-3b README／PROGRESS 對齊。

## 本次變更（2026-11-25 — 報告 v2.0 初稿，`claude-auto`，自動開發）

只改文件。線上數字從 `rt-data-1123` 複本用 `immutable=1` 唯讀查；沒呼叫模型、沒碰 production DB、沒讀 `.env`。

- ✅ `docs/report.md` 整份改寫（七章＋附錄，約 3.4 萬字元）：緒論、系統架構、MAS 協議與護欄、資料庫、三實驗與試刊、限制／答辯八題（手冊 11.7）／AI 工具聲明、結論。實驗數字沒有改。舊 v4 報告移到 `docs/archive/report_v4.md`（只改連結）；README 文件索引同步。
- ⚠️ **更正：11/14 那期讀者只收到標題短訊。** 關閉人工核可是 11/14 19:42 部署，晚於當天 08:35 發行；`site/daily/2026-11-14.html`（11/14 08:35 產生）印「未核准」。第一期不需核可的是 **11/15**。所以試刊 7 期裡讀者當天拿到全文的只有 11/13、11/15。`exp3_results.md` 的「發行前核准」欄與限制已改（主指標計錯點在核可之前，數字不受影響）；本檔較早段落的「11/14 起」是當時寫的，以本段為準。
- 📌 24 期互動實況（報告 3.5，10/31–11/23）：改版 41／288 篇、CHALLENGE 實質 43 則、REVISION_DONE 44；**REBUT 0、HOLD 0、T1 爭稿 0、T3 超量 0**；總編換主稿 7 期、換入選名單 0 期；每期 2 則 PAGE_OBJECTION 是固定流程，不是真的衝突。簡報、申請單不要把 T1／T3 說成線上自然發生。
- ⚠️ 已知護欄缺口（沒修，報告已寫）：〔12/01 更正：(1) 已由 11/26 的 `DAILY_WITHHOLD_CHALLENGED=true` 補上，`challenged` 只出標題；(2) 驗證見 `docs/eval/number_check_v2_validation.md`。〕(1) 改稿後重驗仍不過（`STILL_BAD`）或縮稿丟譯名時，稿件停在 `challenged`，不會自動轉 HOLD；人工核可關閉後會**照發全文**（過去 3 篇：16038、32609、48567，都在關閉核可之前；11/15–11/23 沒有發生）。(2) 數字檢查把日期時間片段（「10 月」「1 時 04 分」）當成沒有出處：20 則數字異議有 9 則是這種、1 則是單位換算，白花一次改稿。兩個都會改線上行為（(2) 還會改請求），要做得另外排進佇列、放開關。
- ✅〔2026-12-21：老師審查已回覆，見「本次變更（2026-12-21）」〕 ~~需要問老師~~（報告 6.1／6.3 當時照實寫「沒有確認紀錄」）：實驗一～三由 AI 標註（手冊 8.1／11.5 禁止）、用本機 Codex CLI 代替正式 API（手冊 6.9／10.1）、試刊與凍結提前的方案 B 時程。有結果後改這幾句即可。
- 剩：報紙與回放頁截圖（手冊要求附圖，自動開發 session 沒有瀏覽器，互動 session 補）、封面個資由作者在印製版填。
- 測試：worktree 全套 539 passed／7 skipped；ruff 通過。不需要重載 newsroom。
- ✅ 併入 main（`11f4e1a`，2026-11-25 07:07 fast-forward）：production 全套 542 passed／4 skipped；只動文件，沒有重載；scheduler Python process 1 個。
- ➡️ 下一步：第 10 項 P0-4 簡報＋Demo 腳本。

## 本次變更（2026-11-24 夜 — 磁碟清理：舊 DB 備份已清，互動 session）

志晨授權；沒改程式、沒碰 production DB、沒重載服務。下面各段裡提到的舊備份路徑是當時寫的，以本段為準。

- ✅ **已移到垃圾桶**（連同 `-wal`／`-shm`，約 2.4 GB；垃圾桶清空後無法還原），都在 `~/Documents/Developer/Lab/`：`reddit_tracker_backups/cleanup-20261113/reddit_tracker.db`、`reddit_tracker_backups/deploy-20261114/reddit_tracker.db`、`rt-data-3d/prod-copy.db`、`rt-data-1106/prod-copy-20261105.db`（和 `data/snapshots/2026-11-05.db` sha256 相同）、`reddit_tracker-fixes-1101-data/prod-copy-20261101.db`。資料夾裡的其他檔案（`.env` 複本、查證輸出）沒動。
- 📌 **不能刪**：`data/snapshots/`（10/27 母本與實驗一快照，不在 git，腳本與測試寫死路徑）、`Lab/rt-data-1123/`（自動開發唯讀複本與 (c+) 結果）、`Lab/reddit_tracker_backups/exp1-annotate-20261106/`（實驗一標註檔）、`Lab/rt-wt-auto/`、`~/rsshub/node_modules`（RSSHub 正在用）。`deploy-20261115` 的 DB 是目前最新的部署備份，留到 2027-01-08 發表後。
- ℹ️ 另外清了 uv／pnpm／Homebrew／npm 快取。`uv cache clean` 要加 `--force`（newsroom 的 `uv run` 持有 cache lock），並避開 06:00 準備與自動開發時段。
- ✅ 清完後（21:28–21:32）：production 全套 542 passed／4 skipped；兩份快照 sha256 OK；`uv sync --dry-run` 在 production 與 worktree 都不需變更；newsroom／RSSHub PID 不變，21:31 那輪收集 5／5 成功。11/25 06:00 的準備當時還沒跑到。

## 本次變更（2026-11-24 晚 — 實驗二課後補充消融 (c+)，`claude-auto`，自動開發）

在 `~/Documents/Developer/Lab/rt-data-1123/exp2-cplus/` 跑（從 production `data/work/exp2/` 只複製 `cases.json`、`v1.json`、`results_c.json` 三個 JSON，沒讀 `*.db`）；新的 Codex 呼叫 16 次，額度檔在該目錄，線上計數沒動。

- ✅ `scripts/run_exp2.py`：新增 `--work-dir` 與 `ablation`／`ablation-report`（原本寫死 `data/work/exp2`）；`reddit_tracker/eval/exp2.py` 加 `select_cases`／`run_ablation`／`source_verdicts`／`render_ablation`。介面見 `docs/eval/EXP2_DESIGN.md`。不改線上流程與 `request_hash`。
- 📌 結果（8 篇：(c) 有 CHALLENGE 的 7 篇＋H-T807）：連帶誤刪 **3 → 0**，但擋下 **6/7 → 5/7**。**和預期相反**：H-T767 的無關來源被查核員判 KEEP，漏擋，而且 v2 正文還引用了它。寫進 `docs/eval/exp2_results.md`「課後補充消融」，正式 (a)(b)(c) 數字與結論沒動。
- 📌 判讀：問題不在開關，在查核員的「同一事件」定義比標註寬（和 H-T807 同一類）。要先做第 12 項 (3) 事件四分類，再評估 `FACT_CHECKER_PER_SOURCE`；線上維持關閉。
- ⚠️ 限制：6 篇 (c) 靠查核員救回的正常稿沒重跑，(c+) 的誤擋率沒有評估到；每個請求只跑一次，H-T767 的翻轉可能是模型抽樣差異。
- ⚠️ 附帶發現（沒修，開關關閉時不會發生）：全部 KEEP 又因百分比另起異議時，逐來源判斷不會寫進 `agent_messages`。日後要開這個開關時先補。
- 測試：`tests/test_exp2.py` 加 4 個；worktree 全套 539 passed／7 skipped、ruff 通過；(c+) 用帳本離線重播結果相同。不需要重載 newsroom（只動 `reddit_tracker/eval/`、`scripts/`、`tests/`、文件）。
- ✅ 併入 main（`e7096ae`，2026-11-24 19:07 fast-forward）：production 全套 542 passed／4 skipped；只動 `reddit_tracker/eval/`、`scripts/`、測試、文件，沒有重載；scheduler Python process 1 個。
- ➡️ 下一步：第 9 項 P0-3b 報告 v2.0（可分次，12/20 前初稿）。

## 本次變更（2026-11-24 午 — 發表申請單草稿，`claude-auto`，自動開發）

只改文件；沒呼叫模型、沒碰 production DB（出刊期數從 `rt-data-1123` 複本唯讀查）。

- ✅ `docs/presentation/application.md`：題目、約 500 字與 144 字兩版摘要、系統特色、主要結果、設備需求、AI 工具聲明、照抄前檢查、數字出處。結果照實寫（實驗一 C 沒有比 A 好、實驗二保留集 1/5、實驗三看不出一致差異）。
- 👤 **志晨要本人填、12/16 前繳交**：姓名、學號、指導老師、聯絡方式、成員分工（repo 是公開的，這些個資沒有寫進檔案）；英文題目是草擬的，題目以學校登記為準；沒有看過學校的正式表單，欄位與字數上限要照表單調整。
- ✅ `docs/eval/exp1~3_results.md` 的交接字眼（「志晨轉述」「請志晨看過改成自己的話」等）改成正式語氣，數字與結論沒動。exp1 在標註一致程度與限制兩處寫明 κ = 0.44 是 grok 對 agy 的跨模型一致程度，不是人類標註。
- ℹ️ 刻意保留兩處「AI 工具（Claude）」：exp2 分析文字的撰寫者、exp3 重複主稿的認定者。這是方法與 AI 使用揭露，不是交接字眼；拿掉會讓讀者以為是人工寫的或人工認定的。
- ℹ️ 順帶發現：README「兩種編採模式」寫兩組「差別只在撰稿與審稿方式」，和 11/24 查出的證據包差異不符，留給第 11 項一起改。
- 測試：worktree 全套 530 passed／7 skipped；ruff 通過。不需要重載 newsroom。
- ✅ 併入 main（`3cda270`，2026-11-24 13:03 fast-forward）：production 全套 533 passed／4 skipped；只動文件，沒有重載；scheduler Python process 1 個。
- ➡️ 下一步：第 8 項 P0-2 實驗二課後消融 (c+)（要呼叫 Codex，只在複本上跑）。

## 本次變更（2026-11-24 早 — 實驗三補重複主稿數與 M 組 trace，`claude-auto`，自動開發）

只讀 `rt-data-1123` 複本；沒呼叫模型、沒碰 production DB、沒改線上流程。

- ✅ `scripts/trial_metrics.py`：加「P／M 重複候選」兩欄與候選清單（`duplicate_candidates`，共用 cluster／素材或標題相似度 ≥0.15，以事件為單位）；`open_ro` 讓沒有 `-wal` 的複本也讀得到。測試 `tests/test_trial_metrics.py`（6 個）。
- ✅ 結果：7 期候選 7 對、認定重複 2 對，**P＝M**（兩組刊同一批 84 個事件，指標分不出兩組）。
- ⚠️ **原前提不成立**：11/12 P #3（54413）、11/15 P #8（69836）的 M 版都沒有 CHALLENGE；前者 M 的證據包本來就沒有那些來源，後者無關來源照刊。7 期裡 IRRELEVANT_SOURCE 只有 2 次（54480、64568），都不是有效擋錯。`exp3_results.md` 的「M 少錯來自查核員」已改寫，誠實列為混淆因素。
- ⚠️ **根因（線上仍在）**：P 用 `build_evidence`（帶當天 EntityContext、不限網域），M 用 `build_evidence_from_ids`（沒帶 context、套 `registry_domains` 白名單）。`scripts/exp3_evidence_gap.py` 重建：M 84／84、P 80／84 和資料庫 v1 一致；7 期證據來源 P 416、M 255，只有 1 個來源的稿 P 2、M 19。白名單用 feed 網址的網域，中央社（feedburner）、ETtoday、風傳媒、三立、BBC、聯合早報等正規媒體被當成「假來源」剔除（P 的證據裡有 172 個素材）。
- ✅（2026-11-24 傍晚已做，見下一段「三項決定」）~~要不要修 M 的證據包，等志晨決定~~：會改 M 記者看到的來源與 `request_hash`、也改凍結後的線上行為。建議做法：加開關（預設關閉），開啟時 M 的 `run_mas` 傳當天 `context`，白名單改成「登錄表來源 id 對應的實際文章網域」，不是 feed 網域。
- 📝 唯讀複本的小坑：`python -m reddit_tracker.daily trace` 會用讀寫方式開 WAL 複本，關閉時清掉空的 `-wal`／`-shm`，之後 `mode=ro` 打不開；資料沒變，用 `?immutable=1` 讀（`open_ro` 已處理）。
- 測試：worktree 全套 530 passed／7 skipped；ruff 通過。不需要重載 newsroom。
- ✅ 併入 main（`554d0fb`，2026-11-24 07:07 fast-forward）：production 全套 533 passed／4 skipped；只動文件、`scripts/`、測試，沒有重載；scheduler Python process 1 個。
- ➡️ 下一步：第 7 項 P0-3a 申請單草稿。

## 更早的紀錄

- 2026-09-13 – 2026-10-29：[`docs/archive/PROGRESS_2026-09_to_10-29.md`](docs/archive/PROGRESS_2026-09_to_10-29.md)
- 2026-10-30 – 2026-11-23：[`docs/archive/PROGRESS_2026-10-30_to_11-23.md`](docs/archive/PROGRESS_2026-10-30_to_11-23.md)
- v4（已廢棄）：[`docs/archive/PROGRESS_v4.md`](docs/archive/PROGRESS_v4.md)
