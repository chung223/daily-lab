# 🔗 Workbench Publish Audit — Workbench 交付閉環驗證器

**成品做好了，不等於交付出去了。**

---

## 解決什麼

本週（2026-11-22 ～ 11-28）的每日記憶檔裡，有一個反覆出現的形狀：

> **Weekly Workbench（16:00→16:22）— 未完成發布，但抓到一個真實缺口**

11-22 那天的紀錄寫得很清楚：驗收器 693 行已經做出來、測試也跑過了，
然後——「未完成：README、meta.json、複製到 `daily-lab/`、更新 `daily-lab/README.md`
與 `CHANGELOG.md`、`Lab/LOG.md`、`git commit` + `git push origin main`、Discord 送出」。

### 實測：這個卡點不是單一事件，是連續兩次

本工具在真實環境掃描的結果（見下方「驗證結果」）：

| 成品日期 | 成品在 Lab/ | 在 daily-lab/ | 上了 GitHub | LOG.md 有紀錄 |
|---|---|---|---|---|
| 2026-11-01 | ✅ | ✅ | ✅ `d2608f7a` | ✅ |
| 2026-11-08 | ✅ | ✅ | ✅ `b271126e` | ✅ |
| **2026-11-15** | ✅ | ❌ | ❌ | ❌ |
| **2026-11-22** | ✅（只有 .py） | ❌ | ❌ | ❌ |

`daily-lab` 這個對外公開的 GitHub Pages 網站，最後一筆停在 **2026-11-08**。
工作區 `Lab/` 裡卻已經躺了 **11-15 與 11-22 兩個未發佈成品**。

### 這是同一種病第三次出現

| 工具 | 檢查的範圍 | 抓到的問題 |
|---|---|---|
| `2026-11-08` cron-path-audit | cron job **引用**了什麼壞路徑 | 33 個 job 裡 15 個有問題 |
| `2026-11-22` recap-delivery-verifier | 排程的**產出**有沒有真的落地 | 2026-11-17 Daily Recap 靜默失敗 |
| **本工具** | **成品有沒有真的發佈出去** | **11-15、11-22 兩個成品卡在發佈鏈** |

前兩個工具看的都是「排程有沒有做事」。**沒有一個工具看過「做完的東西有沒有交出去」。**
這就是這個洞一直沒被補上的原因——每次都在換一個新的視角，但視角的交點（發佈鏈）沒有人站過去。

### 真正的痛點不是「忘了發」，是「忘了自己忘了」

11-22 的紀錄裡有一句：

> 「本次僅檢查，未執行更新。」——這是排程的正常行為。
>
> 但發佈不是排程的行為，發佈是**工作流**的行為。

工作流是：讀 → 改 → 驗證 → **存** → **推 Discord**。
中間那三步（存檔、寫索引、git push）沒有任何機制提醒，所以每當一輪的 token 用到後面，
或 agent session 逾時，就安靜地停在「成品做出來了」那裡。

而更關鍵的是：**這個洞是完全看不見的。**
`Lab/` 裡的檔案還在，`git status` 乾乾淨淨（因為根本沒 add 過），
排程狀態欄顯示 `completed` / `last_status=ok`。
所有現有的監控都會回報「一切正常」。

### 這個工具做什麼

掃描 `Lab/` 下所有日期命名的成品目錄，逐項驗證 **10 個發佈鏈節點**：

| # | 節點 | 檢查方式 |
|---|---|---|
| 1 | Lab/ 成品目錄存在 | 目錄命名符合 `YYYY-MM-DD-slug` |
| 2 | 成品含可執行程式 | 內含 `.py` / `.sh` |
| 3 | Lab/ 內有 README.md | 存在且非空 |
| 4 | Lab/ 內有合法 meta.json | 可解析，且含 `name` 與日期欄位 |
| 5 | daily-lab/ 有鏡像副本 | 整個成品目錄存在 |
| 6 | daily-lab/README.md 索引列有此成品 | 索引有寫 |
| 7 | daily-lab/CHANGELOG.md 有紀錄 | CHANGELOG 有寫 |
| 8 | Lab/LOG.md 有對應日期行 | LOG 有寫 |
| 9 | daily-lab git 有動到鏡像的 commit | `git log -- <dir>/` 有結果 |
| 10 | commit 已推送 origin/main | `git merge-base --is-ancestor <sha> origin/main` |

輸出每個成品的 **完整度分數（如 4/10）**、狀態（`COMPLETE` / `INCOMPLETE`）、
以及**缺哪一步、對應的修復指令是什麼**。

---

## 怎麼用

```bash
# 掃描全部成品，看完整度與缺漏（文字輸出）
python3 workbench_publish_audit.py

# 只看近期（排除 2026-10 以前的歷史包袱），並印出可直接貼上執行的修復指令
python3 workbench_publish_audit.py --since 2026-11-01 --fix-plan

# 輸出 Markdown 報表（適合丟進晨報或 Discord）
python3 workbench_publish_audit.py --format markdown --out /tmp/wb-publish-audit.md

# 輸出 JSON（適合排程或後續儀表板）
python3 workbench_publish_audit.py --format json

# 只驗證單一成品
python3 workbench_publish_audit.py --only 2026-11-22-recap-delivery-verifier

# 不做 git 檢查（離線環境）
python3 workbench_publish_audit.py --skip-git
```

### Exit code

| Code | 意義 |
|---|---|
| `0` | 所有成品皆完成發佈閉鏈 |
| `1` | 有成品未完成發佈閉鏈（可直接掛排程，失敗即告警） |
| `2` | 執行錯誤（找不到 `Lab/` 或 `daily-lab/`、篩選後無成品） |

### 特性

- **唯讀**：不修改任何檔案、不動 git、不碰排程設定
- **零依賴**：純標準函式庫（`pathlib` / `subprocess` / `json`），不用 pip
- **相容既有慣例**：`meta.json` 日期欄位接受 `date` 或 `created_at`（2026-10 以前的成品只有後者）；
  CHANGELOG 接受 `Daily Lab YYYY-MM-DD:` 或直接寫 slug；LOG.md 接受目錄名、slug 或程式底檔名
- **可直接接排程**：`exit 1` = 有人該補發佈了

---

## 驗證結果

### 單元測試

```
$ python3 test_workbench_publish_audit.py
...
Ran 25 tests in 0.230s

OK
```

25 項測試全過，涵蓋：成品列舉（只認日期命名的目錄）、`meta.json` 四種狀態
（合法／不存在／壞 JSON／缺欄位）、程式檔偵測、10 個節點的個別缺漏、
`--only` / `--since` 篩選、CLI 的 exit code 0/1/2 行為。

### 真實環境掃描

```
$ python3 workbench_publish_audit.py --format text
成品總數：10　完整：5　未完成：5

OK  2026-10-11-discord-send-shim       [10/10]  COMPLETE
OK  2026-10-18-ifye-comms-tracker      [10/10]  COMPLETE
OK  2026-10-25-discord-safe-send       [10/10]  COMPLETE
OK  2026-11-01-cron-truth-checker      [10/10]  COMPLETE
OK  2026-11-08-cron-path-audit         [10/10]  COMPLETE
!!  2026-09-27-edmoms-ifye-diagnosis   [ 9/10]  INCOMPLETE
!!  2026-10-04-cron-alive-checker      [ 9/10]  INCOMPLETE
!!  2026-11-15-outbound-reply-tracker  [ 4/10]  INCOMPLETE
!!  2026-11-22-recap-delivery-verifier [ 2/10]  INCOMPLETE
```

**抓到的三個真實缺口（皆已人工逐條回讀確認，非誤報）：**

| 成品 | 缺什麼 |
|---|---|
| 2026-11-15 | 缺鏡像、README 索引、CHANGELOG、LOG.md、commit、push（**完全沒發佈**） |
| 2026-11-22 | 連 README.md 與 meta.json 都沒寫（**只做了 .py 就停住**） |
| 2026-10-04 | LOG.md 缺該行（2026-09-27、10-04 兩筆屬歷史遺漏，當時 LOG 格式不同） |

**人工核對**：11-15 與 11-22 的每一項缺漏，都逐一比對
`Lab/` 實際檔案清單、`daily-lab/` 是否有同名目錄、`daily-lab/README.md` 索引文字、
`CHANGELOG.md` 全文（grep 不到該日期）、`Lab/LOG.md` 全部 6 個 `NEW` 條目（確實沒有 11-15／11-22）、
`git -C daily-lab log -- 2026-11-15-.../`（無輸出）、以及 `git merge-base --is-ancestor` 的結果。
**全部一致，無誤報。**

### 測試找出來的真 bug（已修）

1. **LOG.md 比對錯判**：初版用 `line.strip().startswith(date)`，但實際 LOG.md 是
   markdown 表格 / bullet 格式，資料列以 `|` 或 `-` 開頭 → 永遠比對不到，
   造成所有成品都被誤判「LOG.md 缺行」。改為先去掉表格符號再比對。
2. **`meta.json` 欄位過嚴**：初版要求 `title` 欄位，但 2026-10 以前的成品只有
   `name` / `description` / `created_at` → 6 個歷史成品全被誤判。改為寬鬆標準。
3. **CHANGELOG 比對錯判**：初版只找 slug，但實際 CHANGELOG 寫的是
   `Daily Lab 2026-11-08:` → 誤判。改為三種格式都接受。
4. **測試本身寫錯**：fixture 已自動建立 README/meta，測試卻期待它們缺失 → 修正測試，
   並拆成「缺 README+meta」獨立案例。

> 這四個 bug 都是**先在真實資料上跑出來、再回頭修的**——純靠單元測試不會發現，
> 因為測試用的是我當初假設的格式。

---

## 限制

- **唯讀**：只診斷與產出修復指令，不自動執行。自動補發佈需要寫入多個目錄，
  風險太高，應由人確認後再跑 `--fix-plan` 印出的指令
- **只看目錄命名**：`Lab/` 底下非日期命名的目錄會被忽略
- **git 檢查需本機有 `origin/main` 參照**：離線或尚未 fetch 過時會標為
  「origin/main 參照不存在，無法確認推送」
- **不驗證 README 內容品質**：只檢查存在且非空，不評估寫得好不好
- **歷史成品仍會被報為 INCOMPLETE**：2026-09-27、10-04 兩筆屬當時格式不同的遺漏，
  用 `--since` 可排除

---

## 相關成品

- `2026-11-08-cron-path-audit` — cron job 引用了什麼壞路徑
- `2026-11-22-recap-delivery-verifier` — 排程的產出有沒有真的落地
- `2026-11-01-cron-truth-checker` — cron 狀態欄 vs 實際輸出
- `2026-10-25-discord-safe-send` — Discord 發送要可驗證、去重
